# -*- coding: utf-8 -*-
"""Comprehensive standalone unit tests for 2D Element Manager (Manager2D)."""

import ast
import io
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from Manager2D import models  # noqa: E402
from Manager2D import revit_actions  # noqa: E402
from Manager2D import scanner  # noqa: E402


# -----------------------------------------------------------------------------
# Realistic Revit DB / UI Mocks for Manager2D
# -----------------------------------------------------------------------------

class FakeId(object):
    def __init__(self, val):
        self.Value = int(val)

    def __eq__(self, other):
        return isinstance(other, FakeId) and self.Value == other.Value

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self._value if hasattr(self, "_value") else self.Value)


FakeId.InvalidElementId = FakeId(-1)


class FakeCategory(object):
    def __init__(self, name):
        self.Name = name


class FakeElementType(object):
    def __init__(self, eid, name, family_name=None, is_masking=False):
        self.Id = FakeId(eid)
        self.Name = name
        if family_name is not None:
            self.FamilyName = family_name
        self.IsMasking = is_masking


class FakeElement(object):
    def __init__(
        self,
        eid,
        name=u"",
        category_name=u"",
        type_id=-1,
        owner_view_id=-1,
        pinned=False,
        group_id=-1,
        bic=None,
    ):
        self.Id = FakeId(eid)
        self.Name = name
        self.Category = FakeCategory(category_name) if category_name else None
        self._type_id = FakeId(type_id)
        self.OwnerViewId = FakeId(owner_view_id)
        self.Pinned = bool(pinned)
        self.GroupId = FakeId(group_id)
        self._bic = bic
        self.IsValidObject = True

    def GetTypeId(self):
        return self._type_id


class FakeFilledRegion(FakeElement):
    pass


class FakeGroup(FakeElement):
    pass


class FakeImportInstance(FakeElement):
    def __init__(
        self,
        eid,
        name=u"",
        category_name=u"",
        type_id=-1,
        owner_view_id=-1,
        is_linked=False,
        view_specific=True,
        pinned=False,
    ):
        super(FakeImportInstance, self).__init__(
            eid=eid,
            name=name,
            category_name=category_name,
            type_id=type_id,
            owner_view_id=owner_view_id,
            pinned=pinned,
        )
        self.IsLinked = bool(is_linked)
        self.ViewSpecific = bool(view_specific)


class FakeTextNote(FakeElement):
    def __init__(self, eid, text=u"", type_id=-1, owner_view_id=-1, pinned=False, group_id=-1):
        super(FakeTextNote, self).__init__(
            eid=eid,
            name=u"TextNote",
            category_name=u"Text Notes",
            type_id=type_id,
            owner_view_id=owner_view_id,
            pinned=pinned,
            group_id=group_id,
        )
        self.Text = text


class FakeIndependentTag(FakeElement):
    pass


class FakeSpatialElementTag(FakeElement):
    pass


class FakeView(FakeElement):
    def __init__(self, eid, name, view_type, is_template=False):
        super(FakeView, self).__init__(eid=eid, name=name)
        self.ViewType = view_type
        self.IsTemplate = is_template


class FakeViewSheet(FakeView):
    def __init__(self, eid, sheet_number, name):
        super(FakeViewSheet, self).__init__(eid=eid, name=name, view_type=u"DrawingSheet")
        self.SheetNumber = sheet_number


class FakeViewport(FakeElement):
    def __init__(self, eid, view_id, sheet_id):
        super(FakeViewport, self).__init__(eid=eid, name=u"Viewport")
        self.ViewId = FakeId(view_id)
        self.SheetId = FakeId(sheet_id)


class FakeBuiltInCategory(object):
    OST_DetailComponents = "OST_DetailComponents"
    OST_IOSDetailGroups = "OST_IOSDetailGroups"
    OST_IOSAttachedDetailGroups = "OST_IOSAttachedDetailGroups"
    OST_Dimensions = "OST_Dimensions"
    OST_SpotElevations = "OST_SpotElevations"
    OST_SpotCoordinates = "OST_SpotCoordinates"
    OST_SpotSlopes = "OST_SpotSlopes"
    OST_GenericAnnotation = "OST_GenericAnnotation"
    OST_Constraints = "OST_Constraints"


class FakeElementMulticategoryFilter(object):
    def __init__(self, categories):
        self.categories = set(categories)


class FakeFilteredElementCollector(object):
    def __init__(self, doc):
        self._doc = doc
        self._items = list(doc._elements.values())
        self._only_instances = False

    def OfClass(self, cls_obj):
        self._items = [el for el in self._items if isinstance(el, cls_obj)]
        return self

    def OfCategory(self, bic):
        self._items = [el for el in self._items if getattr(el, "_bic", None) == bic]
        return self

    def WherePasses(self, flt):
        if isinstance(flt, FakeElementMulticategoryFilter):
            self._items = [
                el for el in self._items if getattr(el, "_bic", None) in flt.categories
            ]
        return self

    def WhereElementIsNotElementType(self):
        self._only_instances = True
        self._items = [
            el for el in self._items if not isinstance(el, FakeElementType)
        ]
        return self

    def ToElements(self):
        return list(self._items)


class FakeTransactionStatus(object):
    Started = "Started"
    Committed = "Committed"
    RolledBack = "RolledBack"


class FakeTransaction(object):
    def __init__(self, doc, name):
        self.doc = doc
        self.name = name
        self._status = None
        doc.transaction_log.append(("init", name))

    def Start(self):
        self._status = FakeTransactionStatus.Started
        self.doc.transaction_log.append(("start", self.name))
        return self._status

    def Commit(self):
        self._status = FakeTransactionStatus.Committed
        self.doc.transaction_log.append(("commit", self.name))
        return self._status

    def RollBack(self):
        self._status = FakeTransactionStatus.RolledBack
        self.doc.transaction_log.append(("rollback", self.name))
        return self._status

    def HasStarted(self):
        return self._status is not None

    def GetStatus(self):
        return self._status


class FakeSubTransaction(object):
    def __init__(self, doc):
        self.doc = doc
        self._started = False

    def Start(self):
        self._started = True
        return FakeTransactionStatus.Started

    def Commit(self):
        self._started = False
        return FakeTransactionStatus.Committed

    def RollBack(self):
        self._started = False
        return FakeTransactionStatus.RolledBack

    def HasStarted(self):
        return self._started


class FakeDB(object):
    ElementId = FakeId
    Element = FakeElement
    ElementType = FakeElementType
    BuiltInCategory = FakeBuiltInCategory
    ElementMulticategoryFilter = FakeElementMulticategoryFilter
    FilteredElementCollector = FakeFilteredElementCollector
    FilledRegion = FakeFilledRegion
    Group = FakeGroup
    ImportInstance = FakeImportInstance
    TextNote = FakeTextNote
    IndependentTag = FakeIndependentTag
    SpatialElementTag = FakeSpatialElementTag
    View = FakeView
    ViewSheet = FakeViewSheet
    Viewport = FakeViewport
    Transaction = FakeTransaction
    SubTransaction = FakeSubTransaction
    TransactionStatus = FakeTransactionStatus


class FakeDoc(object):
    def __init__(self, title=u"SampleProject.rvt"):
        self.Title = title
        self._elements = {}
        self.IsModifiable = False
        self.IsReadOnly = False
        self.IsValidObject = True
        self.transaction_log = []
        self.group_members = {}

    def add(self, elem):
        self._elements[elem.Id.Value] = elem
        return elem

    def GetElement(self, eid):
        if eid is None:
            return None
        val = eid.Value if hasattr(eid, "Value") else int(eid)
        return self._elements.get(val)

    def Delete(self, target):
        if isinstance(target, list):
            ids = [t.Value for t in target]
            for id_val in ids:
                el = self._elements.get(id_val)
                if el is not None and getattr(el, "Pinned", False):
                    raise RuntimeError("Element {} is pinned.".format(id_val))
                if el is not None and getattr(el, "GroupId", FakeId.InvalidElementId).Value != -1:
                    if el.GroupId.Value not in ids:
                        raise RuntimeError("Element {} belongs to a group.".format(id_val))
            for id_val in ids:
                self._delete_single(id_val)
            return target

        id_val = target.Value if hasattr(target, "Value") else int(target)
        el = self._elements.get(id_val)
        if el is None:
            raise RuntimeError("Missing element {}".format(id_val))
        if getattr(el, "Pinned", False):
            raise RuntimeError("Element {} is pinned.".format(id_val))
        if getattr(el, "GroupId", FakeId.InvalidElementId).Value != -1:
            raise RuntimeError("Element {} belongs to a group.".format(id_val))
        self._delete_single(id_val)
        return [target]

    def _delete_single(self, id_val):
        el = self._elements.pop(id_val, None)
        if el is not None:
            el.IsValidObject = False
        for member_id in self.group_members.get(id_val, []):
            m = self._elements.pop(member_id, None)
            if m is not None:
                m.IsValidObject = False


class FakeSelection(object):
    def __init__(self):
        self.selected_ids = []

    def SetElementIds(self, ids):
        self.selected_ids = [i.Value for i in ids]


class FakeUIDoc(object):
    def __init__(self, doc, active_view=None):
        self.Document = doc
        self.ActiveView = active_view
        self.Selection = FakeSelection()
        self.shown_ids = []

    def ShowElements(self, target):
        if isinstance(target, list):
            self.shown_ids = [t.Value for t in target]
        else:
            self.shown_ids = [target.Value]


def _build_sample_doc():
    doc = FakeDoc(u"Tower_A_AR.rvt")

    # Views & Sheets
    view_l1 = doc.add(FakeView(10, u"Level 1 - Floor Plan", u"FloorPlan"))
    view_sec = doc.add(FakeView(11, u"Section A-A", u"Section"))
    view_leg = doc.add(FakeView(12, u"Legend - Door Types", u"Legend"))
    sheet_a101 = doc.add(FakeViewSheet(20, u"A101", u"Level 1 Plan"))
    sheet_a102 = doc.add(FakeViewSheet(21, u"A102", u"Sections & Legends"))

    # Viewports: Level 1 on A101; Legend on A101 & A102; Section A-A not on any sheet
    doc.add(FakeViewport(30, view_l1.Id.Value, sheet_a101.Id.Value))
    doc.add(FakeViewport(31, view_leg.Id.Value, sheet_a101.Id.Value))
    doc.add(FakeViewport(32, view_leg.Id.Value, sheet_a102.Id.Value))

    # ElementTypes
    doc.add(FakeElementType(100, u"Steel Stud 92mm", family_name=u"M_Metal Stud Section"))
    doc.add(FakeElementType(101, u"Diagonal Crosshatch", family_name=u"Filled region", is_masking=False))
    doc.add(FakeElementType(102, u"Masking", family_name=u"Filled region", is_masking=True))
    doc.add(FakeElementType(103, u"Typical Toilet Detail", family_name=u"Detail Group"))
    doc.add(FakeElementType(104, u"SitePlan_Survey.dwg"))
    doc.add(FakeElementType(105, u"Legacy_Detail.dwg"))
    doc.add(FakeElementType(106, u"Arial 2.5mm", family_name=u"Text"))
    doc.add(FakeElementType(107, u"Linear - 2.5mm Arial", family_name=u"Linear Dimension Style"))
    doc.add(FakeElementType(108, u"North Arrow 1", family_name=u"M_North Arrow"))
    doc.add(FakeElementType(109, u"Standard Tag", family_name=u"M_Door Tag"))
    doc.add(FakeElementType(110, u"Room Tag w/ Area", family_name=u"M_Room Tag"))

    # 1. Detail Item (OST_DetailComponents)
    doc.add(
        FakeElement(
            1001,
            name=u"Steel Stud 92mm",
            category_name=u"Detail Items",
            type_id=100,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_DetailComponents,
        )
    )

    # 2. Filled Region & Masking Region (also OST_DetailComponents in Revit -> must NOT duplicate)
    doc.add(
        FakeFilledRegion(
            1002,
            name=u"Diagonal Crosshatch",
            category_name=u"Detail Items",
            type_id=101,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_DetailComponents,
        )
    )
    doc.add(
        FakeFilledRegion(
            1003,
            name=u"Masking",
            category_name=u"Detail Items",
            type_id=102,
            owner_view_id=11,
            bic=FakeBuiltInCategory.OST_DetailComponents,
        )
    )

    # 3. Detail Group & Member inside group
    doc.add(
        FakeGroup(
            1004,
            name=u"Typical Toilet Detail",
            category_name=u"Detail Groups",
            type_id=103,
            owner_view_id=11,
            bic=FakeBuiltInCategory.OST_IOSDetailGroups,
        )
    )
    doc.add(
        FakeElement(
            1005,
            name=u"Steel Stud 92mm",
            category_name=u"Detail Items",
            type_id=100,
            owner_view_id=11,
            group_id=1004,
            bic=FakeBuiltInCategory.OST_DetailComponents,
        )
    )
    doc.group_members[1004] = [1005]

    # 4. CAD Link (Current View Only) & CAD Import (3D / Model Space)
    doc.add(
        FakeImportInstance(
            1006,
            name=u"SitePlan_Survey.dwg",
            category_name=u"SitePlan_Survey.dwg",
            type_id=104,
            owner_view_id=10,
            is_linked=True,
            view_specific=True,
            pinned=True,
        )
    )
    doc.add(
        FakeImportInstance(
            1007,
            name=u"Legacy_Detail.dwg",
            category_name=u"Legacy_Detail.dwg",
            type_id=105,
            owner_view_id=-1,
            is_linked=False,
            view_specific=False,
        )
    )

    # 5. Annotations: TextNote, Dimension, Internal Constraint (ignored), Generic Annotation, Tags
    doc.add(
        FakeTextNote(
            1008,
            text=u"NOTE: Verify waterproofing membrane at slab edge",
            type_id=106,
            owner_view_id=20,  # Placed directly on Sheet A101!
        )
    )
    doc.add(
        FakeElement(
            1009,
            name=u"Linear - 2.5mm Arial",
            category_name=u"Dimensions",
            type_id=107,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_Dimensions,
        )
    )
    doc.add(
        FakeElement(
            1010,
            name=u"Constraint",
            category_name=u"Constraints",
            type_id=-1,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_Constraints,
        )
    )
    doc.add(
        FakeElement(
            1011,
            name=u"North Arrow 1",
            category_name=u"Generic Annotations",
            type_id=108,
            owner_view_id=12,  # Legend on A101, A102
            bic=FakeBuiltInCategory.OST_GenericAnnotation,
        )
    )
    doc.add(
        FakeIndependentTag(
            1012,
            name=u"Standard Tag",
            category_name=u"Door Tags",
            type_id=109,
            owner_view_id=10,
        )
    )
    doc.add(
        FakeSpatialElementTag(
            1013,
            name=u"Room Tag w/ Area",
            category_name=u"Room Tags",
            type_id=110,
            owner_view_id=10,
        )
    )

    return doc, FakeUIDoc(doc, active_view=view_sec)


class TestManager2DScanner(unittest.TestCase):
    def setUp(self):
        self.doc, self.uidoc = _build_sample_doc()
        self.items = scanner.scan_2d_elements(self.doc, db_module=FakeDB)
        self.by_id = dict((it.ElementIdValue, it) for it in self.items)

    def test_scan_classification_and_deduplication(self):
        # 1010 (OST_Constraints) must be excluded; 1001..1009, 1011..1013 = 12 items
        self.assertEqual(len(self.items), 12)
        self.assertNotIn(1010, self.by_id)

        # Detail Items
        self.assertEqual(self.by_id[1001].Group, models.GROUP_DETAIL_ITEMS)
        self.assertEqual(self.by_id[1001].FamilyName, u"M_Metal Stud Section")
        self.assertEqual(self.by_id[1001].TypeName, u"Steel Stud 92mm")

        # Filled Region & Masking Region classified ONLY under Annotations (not duplicated)
        self.assertEqual(self.by_id[1002].Group, models.GROUP_ANNOTATIONS)
        self.assertEqual(self.by_id[1002].Category, u"Filled Regions")
        self.assertEqual(self.by_id[1002].FamilyName, u"Filled Region")

        self.assertEqual(self.by_id[1003].Group, models.GROUP_ANNOTATIONS)
        self.assertEqual(self.by_id[1003].FamilyName, u"Masking Region")

        # Detail Groups & Group membership note on child item
        self.assertEqual(self.by_id[1004].Group, models.GROUP_DETAIL_GROUPS)
        self.assertIn(u"In Group: Typical Toilet Detail", self.by_id[1005].Notes)

        # CAD Link vs CAD Import + Current View Only vs 3D / Model Space
        cad_link = self.by_id[1006]
        self.assertEqual(cad_link.Group, models.GROUP_CAD_FILES)
        self.assertTrue(cad_link.IsLinkedCad)
        self.assertTrue(cad_link.IsCurrentViewOnly)
        self.assertTrue(cad_link.IsPinned)
        self.assertIn(u"CAD Link", cad_link.Notes)
        self.assertIn(u"Current View Only", cad_link.Notes)
        self.assertIn(u"Pinned", cad_link.Notes)

        cad_import = self.by_id[1007]
        self.assertEqual(cad_import.Group, models.GROUP_CAD_FILES)
        self.assertFalse(cad_import.IsLinkedCad)
        self.assertFalse(cad_import.IsCurrentViewOnly)
        self.assertEqual(cad_import.ViewName, models.MODEL_SPACE_LABEL)
        self.assertEqual(cad_import.SheetStatus, models.MODEL_SPACE_LABEL)
        self.assertIn(u"CAD Import", cad_import.Notes)
        self.assertIn(models.MODEL_SPACE_LABEL, cad_import.Notes)

        # Annotations: TextNote, Dimension, Generic Annotation, Tags
        self.assertEqual(self.by_id[1008].Group, models.GROUP_ANNOTATIONS)
        self.assertIn(u"Verify waterproofing", self.by_id[1008].Notes)
        self.assertEqual(self.by_id[1009].Group, models.GROUP_ANNOTATIONS)
        self.assertEqual(self.by_id[1011].Group, models.GROUP_ANNOTATIONS)
        self.assertEqual(self.by_id[1012].Group, models.GROUP_ANNOTATIONS)
        self.assertEqual(self.by_id[1013].Group, models.GROUP_ANNOTATIONS)

    def test_view_and_sheet_status_mapping(self):
        # Level 1 placed on A101
        self.assertTrue(self.by_id[1001].OnSheet)
        self.assertEqual(self.by_id[1001].SheetNumber, u"A101")
        self.assertEqual(self.by_id[1001].ViewType, u"Floor Plan")

        # Section A-A not placed on sheet
        self.assertFalse(self.by_id[1003].OnSheet)
        self.assertEqual(self.by_id[1003].SheetStatus, u"Not on Sheet")

        # Legend placed on A101 and A102
        self.assertTrue(self.by_id[1011].OnSheet)
        self.assertEqual(self.by_id[1011].SheetNumber, u"A101, A102")

        # TextNote placed directly on Sheet A101
        self.assertTrue(self.by_id[1008].OnSheet)
        self.assertEqual(self.by_id[1008].SheetNumber, u"A101")
        self.assertEqual(self.by_id[1008].ViewType, u"Drawing Sheet")

        # CAD Import with InvalidElementId -> 3D / Model Space
        self.assertFalse(self.by_id[1007].OnSheet)
        self.assertEqual(self.by_id[1007].OwnerViewIdValue, -1)
        self.assertEqual(self.by_id[1007].ViewName, models.MODEL_SPACE_LABEL)

    def test_filtering_and_group_counts(self):
        counts = scanner.compute_group_counts(self.items)
        self.assertEqual(counts["total"], 12)
        self.assertEqual(counts[models.GROUP_DETAIL_ITEMS], 2)
        self.assertEqual(counts[models.GROUP_DETAIL_GROUPS], 1)
        self.assertEqual(counts[models.GROUP_CAD_FILES], 2)
        self.assertEqual(counts[models.GROUP_ANNOTATIONS], 7)

        cad_only = scanner.filter_2d_items(
            self.items, enabled_groups=[models.GROUP_CAD_FILES]
        )
        self.assertEqual(len(cad_only), 2)

        by_sheet = scanner.filter_2d_items(
            self.items, sheet_filter=models.SHEET_FILTER_ON_SHEET, search_text=u"A102"
        )
        self.assertEqual([x.ElementIdValue for x in by_sheet], [1011])

        by_model_space = scanner.filter_2d_items(
            self.items, sheet_filter=models.SHEET_FILTER_MODEL_SPACE
        )
        self.assertEqual([x.ElementIdValue for x in by_model_space], [1007])

        by_id = scanner.filter_2d_items(self.items, search_text=u"1006 link")
        self.assertEqual([x.ElementIdValue for x in by_id], [1006])

    def test_tree_building_and_checkbox_propagation(self):
        cat_roots = scanner.build_tree_nodes(self.items, group_by=models.GROUP_BY_CATEGORY)
        self.assertTrue(len(cat_roots) > 0)
        total_leaves = sum(len(r.collect_leaf_items()) for r in cat_roots)
        self.assertEqual(total_leaves, 12)

        # Toggle first root node checked -> all descendant leaves checked
        first_root = cat_roots[0]
        first_root.IsChecked = True
        checked_items = first_root.collect_checked_items()
        self.assertEqual(len(checked_items), first_root.Count)
        first_root.IsChecked = False
        self.assertEqual(len(first_root.collect_checked_items()), 0)

        view_roots = scanner.build_tree_nodes(self.items, group_by=models.GROUP_BY_VIEW)
        vt_titles = [r.Title for r in view_roots]
        self.assertIn(u"Floor Plan", vt_titles)
        self.assertIn(models.MODEL_SPACE_LABEL, vt_titles)

    def test_csv_export_utf8_bom_and_escaping(self):
        # Add an item with Vietnamese characters, comma, and double quotes
        vn_item = models.Element2DItem(
            element_id_value=9999,
            group=models.GROUP_ANNOTATIONS,
            category=u"Text Notes",
            family_name=u"Text",
            type_name=u"Ghi chú, \"Đặc biệt\"",
            owner_view_id_value=10,
            view_type=u"Floor Plan",
            view_name=u"Mặt bằng tầng 1",
            on_sheet=True,
            sheet_number=u"A101",
            notes=u"Chi tiết tường, cột",
        )
        fd, tmp_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            count = scanner.export_items_to_csv([vn_item], tmp_path)
            self.assertEqual(count, 1)
            with io.open(tmp_path, "rb") as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            text = raw[3:].decode("utf-8")
            self.assertIn(u'"Ghi chú, ""Đặc biệt"""', text)
            self.assertIn(u"Mặt bằng tầng 1", text)
            self.assertIn(u'"Chi tiết tường, cột"', text)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


class TestManager2DRevitActions(unittest.TestCase):
    def setUp(self):
        self.doc, self.uidoc = _build_sample_doc()

    def test_select_and_navigate_switches_active_view_and_zooms(self):
        # Active view starts as Section A-A (11); element 1001 is in Floor Plan (10)
        sel_count, missing = revit_actions.select_elements(
            self.doc, self.uidoc, [1001, 99999], db_module=FakeDB
        )
        self.assertEqual(sel_count, 1)
        self.assertEqual(missing, 1)
        self.assertEqual(self.uidoc.Selection.selected_ids, [1001])

        ok, msg = revit_actions.navigate_and_zoom(
            self.doc, self.uidoc, [1001], db_module=FakeDB
        )
        self.assertTrue(ok)
        self.assertEqual(self.uidoc.ActiveView.Id.Value, 10)
        self.assertEqual(self.uidoc.shown_ids, [1001])
        self.assertIn(u"Level 1 - Floor Plan", msg)

    def test_navigate_model_space_element_gracefully(self):
        ok, msg = revit_actions.navigate_and_zoom(
            self.doc, self.uidoc, [1007], db_module=FakeDB
        )
        self.assertTrue(ok)
        self.assertIn(models.MODEL_SPACE_LABEL, msg)
        self.assertEqual(self.uidoc.shown_ids, [1007])

    def test_delete_elements_with_transaction_and_partial_failure(self):
        # 1001 = normal detail item, 1004 = detail group (contains 1005), 1006 = pinned CAD link
        res = revit_actions.delete_elements(
            self.doc, [1001, 1004, 1006], db_module=FakeDB
        )
        self.assertEqual(res.deleted_count, 2)
        self.assertEqual(len(res.failed_items), 1)
        self.assertEqual(res.failed_items[0][0], 1006)
        self.assertIn(u"Pinned", res.failed_items[0][1])

        # Verify Transaction lifecycle
        self.assertIn(("start", u"Delete 2D Elements"), self.doc.transaction_log)
        self.assertIn(("commit", u"Delete 2D Elements"), self.doc.transaction_log)

        # Verify 1001, 1004, and child 1005 are deleted while 1006 remains
        self.assertIsNone(self.doc.GetElement(FakeId(1001)))
        self.assertIsNone(self.doc.GetElement(FakeId(1004)))
        self.assertIsNone(self.doc.GetElement(FakeId(1005)))
        self.assertIsNotNone(self.doc.GetElement(FakeId(1006)))

    def test_delete_guards_modifiable_document(self):
        self.doc.IsModifiable = True
        with self.assertRaises(RuntimeError):
            revit_actions.delete_elements(self.doc, [1001], db_module=FakeDB)


class TestManager2DStaticCompliance(unittest.TestCase):
    def test_no_fstrings_in_manager2d_python_files(self):
        targets = [
            os.path.join(LIB_DIR, "Manager2D", "__init__.py"),
            os.path.join(LIB_DIR, "Manager2D", "models.py"),
            os.path.join(LIB_DIR, "Manager2D", "scanner.py"),
            os.path.join(LIB_DIR, "Manager2D", "revit_actions.py"),
            os.path.join(LIB_DIR, "Manager2D", "ui.py"),
            os.path.join(
                REPO_ROOT,
                "KTool.tab",
                "Analysis.panel",
                "Manager2D.pushbutton",
                "script.py",
            ),
        ]
        for path in targets:
            with io.open(path, "r", encoding="utf-8") as f:
                src = f.read()
            tree = ast.parse(src, filename=path)
            for node in ast.walk(tree):
                self.assertFalse(
                    isinstance(node, ast.JoinedStr),
                    "f-string found in {} (breaks IronPython 2.7)".format(path),
                )

    def test_xaml_valid_and_required_controls_present(self):
        xaml_path = os.path.join(
            REPO_ROOT,
            "KTool.tab",
            "Analysis.panel",
            "Manager2D.pushbutton",
            "Manager2D.xaml",
        )
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        names = set()
        for elem in root.iter():
            for attr_key, attr_val in elem.attrib.items():
                if attr_key.endswith("}Name") or attr_key == "Name":
                    names.add(attr_val)

        required = [
            "SearchBox",
            "SheetFilterCombo",
            "ClearFiltersButton",
            "ChkDetailItems",
            "ChkDetailGroups",
            "ChkCadFiles",
            "ChkAnnotations",
            "RadioTreeView",
            "RadioDataGrid",
            "RadioGroupCategory",
            "RadioGroupView",
            "ElementTreeView",
            "ElementDataGrid",
            "NavigateButton",
            "SelectButton",
            "DeleteButton",
            "RefreshButton",
            "ExportCsvButton",
            "CloseButton",
            "StatusText",
        ]
        for req in required:
            self.assertIn(req, names, "Missing control '{}' in Manager2D.xaml".format(req))


if __name__ == "__main__":
    unittest.main()
