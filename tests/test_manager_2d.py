# -*- coding: utf-8 -*-
"""Comprehensive standalone unit tests & performance checks for 2D Element Manager."""

import ast
import io
import os
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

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
        return hash(self.Value)


FakeId.InvalidElementId = FakeId(-1)


class FakeLegacyId(object):
    """Simulates Revit 2021-2023 ElementId exposing IntegerValue instead of Value."""

    def __init__(self, val):
        self.IntegerValue = int(val)

    def __eq__(self, other):
        return isinstance(other, FakeLegacyId) and self.IntegerValue == other.IntegerValue

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self.IntegerValue)


FakeLegacyId.InvalidElementId = FakeLegacyId(-1)


class FakeParam(object):
    def __init__(self, val):
        self._val = val

    def AsString(self):
        return self._val

    def AsValueString(self):
        return self._val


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
        super_component=None,
        params=None,
    ):
        self.Id = FakeId(eid)
        self.Name = name
        self.Category = FakeCategory(category_name) if category_name else None
        self._type_id = FakeId(type_id)
        self.OwnerViewId = FakeId(owner_view_id)
        self.Pinned = bool(pinned)
        self.GroupId = FakeId(group_id)
        self._bic = bic
        self.SuperComponent = super_component
        self._params = dict(params) if params else {}
        self.IsValidObject = True

    def GetTypeId(self):
        return self._type_id

    def get_Parameter(self, bip):
        return self._params.get(bip)


class FakeFilledRegion(FakeElement):
    def __init__(self, *args, **kwargs):
        is_masking_inst = kwargs.pop("is_masking", None)
        super(FakeFilledRegion, self).__init__(*args, **kwargs)
        if is_masking_inst is not None:
            self.IsMasking = bool(is_masking_inst)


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
        params=None,
    ):
        super(FakeImportInstance, self).__init__(
            eid=eid,
            name=name,
            category_name=category_name,
            type_id=type_id,
            owner_view_id=owner_view_id,
            pinned=pinned,
            params=params,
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
    def __init__(self, *args, **kwargs):
        self.IsOrphaned = bool(kwargs.pop("is_orphaned", False))
        super(FakeIndependentTag, self).__init__(*args, **kwargs)


class FakeSpatialElementTag(FakeElement):
    def __init__(self, *args, **kwargs):
        self.IsOrphaned = bool(kwargs.pop("is_orphaned", False))
        super(FakeSpatialElementTag, self).__init__(*args, **kwargs)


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


class FakeBuiltInParameter(object):
    SYMBOL_NAME_PARAM = "SYMBOL_NAME_PARAM"
    ELEM_FAMILY_PARAM = "ELEM_FAMILY_PARAM"
    IMPORT_SYMBOL_NAME = "IMPORT_SYMBOL_NAME"


class FakeElementMulticategoryFilter(object):
    def __init__(self, categories):
        self.categories = set(categories)


class FakeFilteredElementCollector(object):
    def __init__(self, doc):
        self._doc = doc
        self._items = list(doc._elements.values())
        self._only_instances = False
        doc.collector_calls += 1

    def OfClass(self, cls_obj):
        self._doc.collector_classes.append(cls_obj.__name__)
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
        self._snapshot = None

    def Start(self):
        self._started = True
        self._snapshot = dict(self.doc._elements)
        self.doc.subtransaction_log.append("start")
        return FakeTransactionStatus.Started

    def Commit(self):
        self._started = False
        self._snapshot = None
        self.doc.subtransaction_log.append("commit")
        return FakeTransactionStatus.Committed

    def RollBack(self):
        if self._snapshot is not None:
            for el in self._snapshot.values():
                el.IsValidObject = True
            self.doc._elements = self._snapshot
        self._started = False
        self._snapshot = None
        self.doc.subtransaction_log.append("rollback")
        return FakeTransactionStatus.RolledBack

    def HasStarted(self):
        return self._started


class FakeDB(object):
    ElementId = FakeId
    Element = FakeElement
    ElementType = FakeElementType
    BuiltInCategory = FakeBuiltInCategory
    BuiltInParameter = FakeBuiltInParameter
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
    def __init__(self, title=u"SampleProject.rvt", path_name=u"C:\\Projects\\Sample.rvt"):
        self.Title = title
        self.PathName = path_name
        self._elements = {}
        self.IsModifiable = False
        self.IsReadOnly = False
        self.IsValidObject = True
        self.transaction_log = []
        self.subtransaction_log = []
        self.delete_calls = []
        self.group_members = {}
        self.collector_calls = 0
        self.collector_classes = []
        self.get_element_calls = 0
        self.partial_batch_fail = False

    def add(self, elem):
        self._elements[elem.Id.Value] = elem
        return elem

    def GetElement(self, eid):
        self.get_element_calls += 1
        if eid is None:
            return None
        val = eid.Value if hasattr(eid, "Value") else int(eid)
        return self._elements.get(val)

    def _check_deletable(self, el, batch_id_set):
        if getattr(el, "Pinned", False):
            raise RuntimeError("Element {} is pinned.".format(el.Id.Value))
        if getattr(el, "SuperComponent", None) is not None:
            raise RuntimeError("Element {} is a nested shared family.".format(el.Id.Value))
        gid_val = getattr(el, "GroupId", FakeId.InvalidElementId).Value
        if gid_val != -1 and gid_val not in batch_id_set:
            raise RuntimeError("Element {} belongs to a group.".format(el.Id.Value))

    def Delete(self, target):
        if isinstance(target, list):
            ids = [t.Value for t in target]
            self.delete_calls.append(("batch", list(ids)))
            id_set = set(ids)
            if self.partial_batch_fail:
                # Simulate mid-batch deletion before hitting a pinned item to test SubTransaction rollback!
                for id_val in ids:
                    el = self._elements.get(id_val)
                    if el is not None:
                        self._check_deletable(el, id_set)
                        self._delete_single(id_val)
                return target
            for id_val in ids:
                el = self._elements.get(id_val)
                if el is not None:
                    self._check_deletable(el, id_set)
            for id_val in ids:
                self._delete_single(id_val)
            return target

        id_val = target.Value if hasattr(target, "Value") else int(target)
        self.delete_calls.append(("single", id_val))
        el = self._elements.get(id_val)
        if el is None:
            raise RuntimeError("Missing element {}".format(id_val))
        self._check_deletable(el, set([id_val]))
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
    doc.add(FakeView(13, u"Arch Plan Template", u"FloorPlan", is_template=True))
    sheet_a101 = doc.add(FakeViewSheet(20, u"A101", u"Level 1 Plan"))
    sheet_a102 = doc.add(FakeViewSheet(21, u"A102", u"Sections & Legends"))

    # Viewports: Level 1 on A101; Legend on A101 & A102; Section A-A not on any sheet
    doc.add(FakeViewport(30, view_l1.Id.Value, sheet_a101.Id.Value))
    doc.add(FakeViewport(31, view_leg.Id.Value, sheet_a101.Id.Value))
    doc.add(FakeViewport(32, view_leg.Id.Value, sheet_a102.Id.Value))

    # ElementTypes
    doc.add(FakeElementType(100, u"Steel Stud 92mm", family_name=u"M_Metal Stud Section"))
    # Opaque Filled Region type has IsMasking=True on TYPE, while instance IsMasking=False!
    doc.add(FakeElementType(101, u"Solid Opaque Hatch", family_name=u"Filled region", is_masking=True))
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
    host_di = doc.add(
        FakeElement(
            1001,
            name=u"Steel Stud 92mm",
            category_name=u"Detail Items",
            type_id=100,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_DetailComponents,
        )
    )

    # 2. Opaque Filled Region (instance IsMasking=False, type IsMasking=True) & true Masking Region
    doc.add(
        FakeFilledRegion(
            1002,
            name=u"Solid Opaque Hatch",
            category_name=u"Detail Items",
            type_id=101,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_DetailComponents,
            is_masking=False,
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
            is_masking=True,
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
            is_orphaned=True,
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
    # 6. Nested shared Detail Item (cannot be deleted directly)
    doc.add(
        FakeElement(
            1014,
            name=u"Steel Stud 92mm",
            category_name=u"Detail Items",
            type_id=100,
            owner_view_id=10,
            bic=FakeBuiltInCategory.OST_DetailComponents,
            super_component=host_di,
        )
    )
    # 7. Generic Annotation placed directly on Sheet A101
    doc.add(
        FakeElement(
            1015,
            name=u"North Arrow 1",
            category_name=u"Generic Annotations",
            type_id=108,
            owner_view_id=20,  # Placed directly on Sheet A101!
            bic=FakeBuiltInCategory.OST_GenericAnnotation,
        )
    )

    return doc, FakeUIDoc(doc, active_view=view_sec)


class TestManager2DScanner(unittest.TestCase):
    def setUp(self):
        self.doc, self.uidoc = _build_sample_doc()
        self.items = scanner.scan_2d_elements(self.doc, db_module=FakeDB)
        self.by_id = dict((it.ElementIdValue, it) for it in self.items)

    def test_single_view_collector_covers_view_sheets(self):
        # ViewSheet subclasses View -> should NOT issue a separate OfClass(ViewSheet) query!
        self.assertIn("FakeView", self.doc.collector_classes)
        self.assertNotIn("FakeViewSheet", self.doc.collector_classes)

    def test_scan_classification_dedup_and_generic_annotations_only(self):
        # Excluded: FilledRegions (1002, 1003), TextNote (1008), Dimensions (1009),
        # Constraints (1010), Tags (1012, 1013).
        # Included: Detail Items (1001, 1005, 1014), Detail Group (1004),
        # CAD Files (1006, 1007), Generic Annotations (1011, 1015) = 8 items.
        self.assertEqual(len(self.items), 8)
        for excluded_id in (1002, 1003, 1008, 1009, 1010, 1012, 1013):
            self.assertNotIn(excluded_id, self.by_id)

        # Detail Items & Nested shared family flag (FilledRegions must NOT leak into Detail Items)
        self.assertEqual(self.by_id[1001].Group, models.GROUP_DETAIL_ITEMS)
        self.assertEqual(self.by_id[1001].FamilyName, u"M_Metal Stud Section")
        self.assertEqual(self.by_id[1001].TypeName, u"Steel Stud 92mm")
        self.assertFalse(self.by_id[1001].IsNested)

        self.assertTrue(self.by_id[1014].IsNested)
        self.assertIn(u"Nested", self.by_id[1014].Notes)

        # Detail Groups & Group membership note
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

        # Generic Annotations only under Annotations group
        ann_items = [it for it in self.items if it.Group == models.GROUP_ANNOTATIONS]
        self.assertEqual(sorted([it.ElementIdValue for it in ann_items]), [1011, 1015])
        self.assertEqual(self.by_id[1011].Category, u"Generic Annotations")
        self.assertEqual(self.by_id[1011].FamilyName, u"M_North Arrow")
        self.assertEqual(self.by_id[1011].TypeName, u"North Arrow 1")

    def test_legacy_cad_import_symbol_name_fallback(self):
        doc = FakeDoc()
        doc.add(FakeView(10, u"Plan L1", u"FloorPlan"))
        doc.add(
            FakeImportInstance(
                2001,
                name=u"",
                category_name=u"",
                type_id=-1,
                owner_view_id=10,
                is_linked=False,
                view_specific=False,  # OwnerViewId is valid -> treated as Current View Only
                params={FakeBuiltInParameter.IMPORT_SYMBOL_NAME: FakeParam(u"OldSurvey.dxf")},
            )
        )
        items = scanner.scan_2d_elements(doc, db_module=FakeDB)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].TypeName, u"OldSurvey.dxf")
        self.assertTrue(items[0].IsCurrentViewOnly)

    def test_view_and_sheet_status_mapping_including_sheet_title_format(self):
        # Level 1 placed on A101
        self.assertTrue(self.by_id[1001].OnSheet)
        self.assertEqual(self.by_id[1001].SheetNumber, u"A101")
        self.assertEqual(self.by_id[1001].ViewType, u"Floor Plan")

        # Section A-A not placed on sheet
        self.assertFalse(self.by_id[1004].OnSheet)
        self.assertEqual(self.by_id[1004].SheetStatus, u"Not on Sheet")

        # Legend placed on A101 and A102
        self.assertTrue(self.by_id[1011].OnSheet)
        self.assertEqual(self.by_id[1011].SheetNumber, u"A101, A102")

        # Generic Annotation placed directly on Sheet A101 -> ViewName includes sheet number!
        self.assertTrue(self.by_id[1015].OnSheet)
        self.assertEqual(self.by_id[1015].SheetNumber, u"A101")
        self.assertEqual(self.by_id[1015].ViewType, u"Drawing Sheet")
        self.assertEqual(self.by_id[1015].ViewName, u"A101 - Level 1 Plan")

        # CAD Import with InvalidElementId -> 3D / Model Space
        self.assertFalse(self.by_id[1007].OnSheet)
        self.assertEqual(self.by_id[1007].OwnerViewIdValue, -1)
        self.assertEqual(self.by_id[1007].ViewName, models.MODEL_SPACE_LABEL)

    def test_filtering_and_group_counts(self):
        counts = scanner.compute_group_counts(self.items)
        self.assertEqual(counts["total"], 8)
        self.assertEqual(counts[models.GROUP_DETAIL_ITEMS], 3)
        self.assertEqual(counts[models.GROUP_DETAIL_GROUPS], 1)
        self.assertEqual(counts[models.GROUP_CAD_FILES], 2)
        self.assertEqual(counts[models.GROUP_ANNOTATIONS], 2)

        # Empty enabled_groups fast path
        self.assertEqual(scanner.filter_2d_items(self.items, enabled_groups=[]), [])

        # Search by group name still matches
        in_grp = scanner.filter_2d_items(self.items, search_text=u"typical toilet")
        self.assertIn(1004, [x.ElementIdValue for x in in_grp])
        self.assertIn(1005, [x.ElementIdValue for x in in_grp])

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

    def test_tree_incremental_checked_count_and_partial_propagation(self):
        cat_roots = scanner.build_tree_nodes(self.items, group_by=models.GROUP_BY_CATEGORY)
        detail_root = [r for r in cat_roots if r.Title == u"Detail Items"][0]
        self.assertEqual(detail_root.Count, 3)
        self.assertEqual(detail_root.CheckedCount, 0)

        # Locate the 3 leaf nodes under Detail Items
        type_node = detail_root.Children[0].Children[0]
        leaves = type_node.Children
        self.assertEqual(len(leaves), 3)

        # Check 1 leaf -> CheckedCount becomes 1, parent remains unchecked
        leaves[0].IsChecked = True
        self.assertEqual(type_node.CheckedCount, 1)
        self.assertEqual(detail_root.CheckedCount, 1)
        self.assertFalse(detail_root.IsChecked)
        self.assertEqual(len(detail_root.collect_checked_items()), 1)

        # Check parent while partially checked -> must propagate to remaining 2 leaves!
        detail_root.IsChecked = True
        self.assertEqual(detail_root.CheckedCount, 3)
        self.assertTrue(all(lf.IsChecked for lf in leaves))
        self.assertEqual(len(detail_root.collect_checked_items()), 3)

        # Uncheck 1 leaf -> parent updates to False, CheckedCount = 2
        leaves[1].IsChecked = False
        self.assertFalse(detail_root.IsChecked)
        self.assertEqual(detail_root.CheckedCount, 2)
        self.assertEqual(len(detail_root.collect_checked_items()), 2)

        # Uncheck parent while partially checked -> clears all leaves
        detail_root.IsChecked = False
        self.assertEqual(detail_root.CheckedCount, 0)
        self.assertEqual(detail_root.collect_checked_items(), [])

    def test_fast_id_getter_supports_legacy_integer_value(self):
        class LegacyDB(object):
            ElementId = FakeLegacyId

        fn = scanner._make_fast_id_getter(LegacyDB)
        self.assertEqual(fn(FakeLegacyId(42)), 42)
        self.assertEqual(fn(FakeLegacyId.InvalidElementId), -1)
        self.assertEqual(fn(None), -1)

    def test_csv_export_streaming_utf8_bom_and_escaping(self):
        rows = []
        for idx in range(600):  # exceeds _CSV_CHUNK_SIZE (512) to verify multi-chunk streaming
            rows.append(
                models.Element2DItem(
                    element_id_value=9000 + idx,
                    group=models.GROUP_ANNOTATIONS,
                    category=u"Text Notes",
                    family_name=u"Text",
                    type_name=u'Ghi chú, "Đặc biệt"' if idx == 0 else u"Arial 2.5mm",
                    owner_view_id_value=10,
                    view_type=u"Floor Plan",
                    view_name=u"Mặt bằng tầng 1",
                    on_sheet=True,
                    sheet_number=u"A101",
                    notes=u"Chi tiết tường, cột" if idx == 0 else u"",
                )
            )
        fd, tmp_path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            count = scanner.export_items_to_csv(rows, tmp_path)
            self.assertEqual(count, 600)
            with io.open(tmp_path, "rb") as f:
                raw = f.read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
            text = raw[3:].decode("utf-8")
            lines = text.splitlines()
            self.assertEqual(len(lines), 601)  # header + 600 rows
            self.assertIn(u'"Ghi chú, ""Đặc biệt"""', lines[1])
            self.assertIn(u"Mặt bằng tầng 1", lines[1])
            self.assertIn(u'"Chi tiết tường, cột"', lines[1])
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_large_model_scan_caching_and_performance(self):
        doc = FakeDoc(u"MegaProject.rvt")
        for v_idx in range(50):
            doc.add(FakeView(100 + v_idx, u"Plan Level {}".format(v_idx), u"FloorPlan"))
        for t_idx in range(20):
            doc.add(FakeElementType(500 + t_idx, u"Type {}".format(t_idx), family_name=u"Fam {}".format(t_idx)))
        # 5,000 instances sharing 20 types across 50 views
        for i in range(5000):
            doc.add(
                FakeElement(
                    10000 + i,
                    name=u"Inst",
                    category_name=u"Detail Items",
                    type_id=500 + (i % 20),
                    owner_view_id=100 + (i % 50),
                    bic=FakeBuiltInCategory.OST_DetailComponents,
                )
            )
        t0 = time.time()
        scanned = scanner.scan_2d_elements(doc, db_module=FakeDB)
        elapsed = time.time() - t0
        self.assertEqual(len(scanned), 5000)
        # Type cache should only call doc.GetElement once per unique type (20), NOT 5,000 times!
        self.assertLessEqual(doc.get_element_calls, 25)
        self.assertLess(elapsed, 2.0)

        # Build tree & verify O(1) unchecked pruning
        roots = scanner.build_tree_nodes(scanned, group_by=models.GROUP_BY_CATEGORY)
        self.assertEqual(roots[0].Count, 5000)
        self.assertEqual(roots[0].collect_checked_items(), [])


class TestManager2DRevitActions(unittest.TestCase):
    def setUp(self):
        self.doc, self.uidoc = _build_sample_doc()

    def test_same_document_helper(self):
        other_doc = FakeDoc(u"Other.rvt", u"C:\\Projects\\Other.rvt")
        self.assertTrue(revit_actions.same_document(self.doc, self.doc))
        self.assertFalse(revit_actions.same_document(self.doc, other_doc))
        self.assertFalse(revit_actions.same_document(self.doc, None))

    def test_select_and_navigate_switches_active_view_and_reports_other_views(self):
        sel_count, missing = revit_actions.select_elements(
            self.doc, self.uidoc, [1001, 99999], db_module=FakeDB
        )
        self.assertEqual(sel_count, 1)
        self.assertEqual(missing, 1)
        self.assertEqual(self.uidoc.Selection.selected_ids, [1001])

        # Navigate with elements spanning Level 1 (1001) and Section A-A (1003)
        ok, msg = revit_actions.navigate_and_zoom(
            self.doc, self.uidoc, [1001, 1003], db_module=FakeDB
        )
        self.assertTrue(ok)
        self.assertEqual(self.uidoc.ActiveView.Id.Value, 10)
        self.assertEqual(self.uidoc.shown_ids, [1001])
        self.assertIn(u"Level 1 - Floor Plan", msg)
        self.assertIn(u"1 in other view(s)", msg)

    def test_navigate_rejects_template_view_cleanly(self):
        self.doc.add(
            FakeElement(
                1099,
                name=u"TemplateItem",
                category_name=u"Detail Items",
                type_id=100,
                owner_view_id=13,  # Arch Plan Template (IsTemplate=True)
                bic=FakeBuiltInCategory.OST_DetailComponents,
            )
        )
        ok, msg = revit_actions.navigate_and_zoom(
            self.doc, self.uidoc, [1099], db_module=FakeDB
        )
        self.assertFalse(ok)
        self.assertIn(u"cannot be activated", msg)
        self.assertEqual(self.uidoc.ActiveView.Id.Value, 11)

    def test_navigate_model_space_element_gracefully(self):
        ok, msg = revit_actions.navigate_and_zoom(
            self.doc, self.uidoc, [1007], db_module=FakeDB
        )
        self.assertTrue(ok)
        self.assertIn(models.MODEL_SPACE_LABEL, msg)
        self.assertEqual(self.uidoc.shown_ids, [1007])

    def test_delete_batch_omits_redundant_group_members(self):
        # Select Group 1004 AND its member 1005 -> batch call should only pass [1004]
        res = revit_actions.delete_elements(
            self.doc, [1004, 1005], db_module=FakeDB
        )
        self.assertEqual(res.deleted_count, 2)
        self.assertEqual(res.failed_items, [])
        self.assertEqual(self.doc.delete_calls, [("batch", [1004])])
        self.assertIsNone(self.doc.GetElement(FakeId(1004)))
        self.assertIsNone(self.doc.GetElement(FakeId(1005)))

    def test_delete_mid_batch_failure_rolls_back_subtransaction_and_reports_reasons(self):
        # Enable mid-batch mutation before throwing to verify batch SubTransaction RollBack!
        self.doc.partial_batch_fail = True
        # 1001 = normal, 1004 = group (contains 1005), 1006 = pinned CAD, 1014 = nested shared family
        res = revit_actions.delete_elements(
            self.doc, [1001, 1004, 1006, 1014], db_module=FakeDB
        )
        self.assertEqual(res.deleted_count, 2)
        self.assertEqual(len(res.failed_items), 2)
        fail_map = dict(res.failed_items)
        self.assertIn(u"Pinned", fail_map[1006])
        self.assertIn(u"Nested shared family", fail_map[1014])

        self.assertIn("rollback", self.doc.subtransaction_log)
        self.assertIn(("commit", u"Delete 2D Elements"), self.doc.transaction_log)
        self.assertIsNone(self.doc.GetElement(FakeId(1001)))
        self.assertIsNone(self.doc.GetElement(FakeId(1004)))
        self.assertIsNone(self.doc.GetElement(FakeId(1005)))
        self.assertIsNotNone(self.doc.GetElement(FakeId(1006)))
        self.assertIsNotNone(self.doc.GetElement(FakeId(1014)))

    def test_delete_rolls_back_empty_transaction_when_all_fail(self):
        res = revit_actions.delete_elements(
            self.doc, [1006, 1014], db_module=FakeDB
        )
        self.assertEqual(res.deleted_count, 0)
        self.assertEqual(len(res.failed_items), 2)
        self.assertIn(("rollback", u"Delete 2D Elements"), self.doc.transaction_log)
        self.assertNotIn(("commit", u"Delete 2D Elements"), self.doc.transaction_log)

    def test_delete_guards_modifiable_and_readonly_document(self):
        self.doc.IsModifiable = True
        with self.assertRaises(RuntimeError):
            revit_actions.delete_elements(self.doc, [1001], db_module=FakeDB)
        self.doc.IsModifiable = False
        self.doc.IsReadOnly = True
        with self.assertRaises(RuntimeError):
            revit_actions.delete_elements(self.doc, [1001], db_module=FakeDB)


class TestManager2DStaticCompliance(unittest.TestCase):
    def test_dual_import_via_lib_namespace(self):
        import lib.Manager2D as pkg
        self.assertEqual(pkg.TOOL_NAME, models.TOOL_NAME)

    def test_no_fstrings_or_py3_annotations_in_manager2d_python_files(self):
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
                self.assertFalse(
                    isinstance(node, ast.AnnAssign),
                    "type annotation assignment in {} (breaks IronPython 2.7)".format(path),
                )
                if isinstance(node, ast.FunctionDef):
                    self.assertIsNone(
                        node.returns,
                        "return annotation in {} (breaks IronPython 2.7)".format(path),
                    )
                    for arg in node.args.args:
                        self.assertIsNone(
                            arg.annotation,
                            "arg annotation in {} (breaks IronPython 2.7)".format(path),
                        )

    def test_xaml_valid_controls_and_virtualization_attributes(self):
        xaml_path = os.path.join(
            REPO_ROOT,
            "KTool.tab",
            "Analysis.panel",
            "Manager2D.pushbutton",
            "Manager2D.xaml",
        )
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        by_name = {}
        for elem in root.iter():
            for attr_key, attr_val in elem.attrib.items():
                if attr_key.endswith("}Name") or attr_key == "Name":
                    by_name[attr_val] = elem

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
            self.assertIn(req, by_name, "Missing control '{}' in Manager2D.xaml".format(req))

        tv = by_name["ElementTreeView"]
        self.assertEqual(tv.attrib.get("ScrollViewer.CanContentScroll"), "True")
        self.assertEqual(tv.attrib.get("VirtualizingStackPanel.IsVirtualizing"), "True")

        dg = by_name["ElementDataGrid"]
        self.assertEqual(dg.attrib.get("ScrollViewer.CanContentScroll"), "True")
        self.assertEqual(dg.attrib.get("VirtualizingPanel.IsVirtualizing"), "True")
        self.assertEqual(dg.attrib.get("VirtualizingPanel.IsVirtualizingWhenGrouping"), "True")


if __name__ == "__main__":
    unittest.main()
