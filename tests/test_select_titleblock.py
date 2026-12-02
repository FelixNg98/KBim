# -*- coding: utf-8 -*-
"""Unit tests for SelectTitleblock titleblock_service and XAML structure."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
for _p in (LIB_DIR, REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from Service.titleblock_service import (  # noqa: E402
    SheetTitleblockItem,
    collect_sheet_titleblocks,
    collect_unique_titleblock_ids,
    filter_sheet_items,
    get_selected_sheet_id_values,
    select_titleblocks_for_sheets,
)


class MockElementId(object):
    InvalidElementId = None

    def __init__(self, value):
        self.Value = int(value)
        self.IntegerValue = int(value)

    def __eq__(self, other):
        if isinstance(other, MockElementId):
            return self.Value == other.Value
        return False

    def __hash__(self):
        return hash(self.Value)


MockElementId.InvalidElementId = MockElementId(-1)


class MockBuiltInCategory(object):
    OST_TitleBlocks = "OST_TitleBlocks"
    OST_Sheets = "OST_Sheets"


class MockBuiltInParameter(object):
    VIEWPORT_SHEET_NUMBER = "VIEWPORT_SHEET_NUMBER"
    SYMBOL_NAME_PARAM = "SYMBOL_NAME_PARAM"
    ELEM_FAMILY_PARAM = "ELEM_FAMILY_PARAM"


class MockParam(object):
    def __init__(self, value):
        self._value = value

    def AsString(self):
        return self._value


class MockElementType(object):
    def __init__(self, elem_id, name, family_name):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self.FamilyName = family_name


class MockViewSheet(object):
    def __init__(self, elem_id, sheet_number, name, is_placeholder=False):
        self.Id = MockElementId(elem_id)
        self.SheetNumber = sheet_number
        self.Name = name
        self.IsPlaceholder = is_placeholder
        self.Category = None


class MockTitleblock(object):
    def __init__(self, elem_id, owner_view_id, type_id, name="A1 Metric"):
        self.Id = MockElementId(elem_id)
        self.OwnerViewId = MockElementId(owner_view_id)
        self._type_id = MockElementId(type_id) if type_id is not None else MockElementId.InvalidElementId
        self.Name = name
        self.CategoryName = "OST_TitleBlocks"

    def GetTypeId(self):
        return self._type_id


class MockViewport(object):
    def __init__(self, elem_id, sheet_id):
        self.Id = MockElementId(elem_id)
        self.SheetId = MockElementId(sheet_id)


class MockScheduleSheetInstance(object):
    def __init__(self, elem_id, owner_view_id):
        self.Id = MockElementId(elem_id)
        self.OwnerViewId = MockElementId(owner_view_id)


class MockView(object):
    def __init__(self, elem_id, name, sheet_number=None):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self._sheet_number = sheet_number

    def get_Parameter(self, bip):
        if bip == MockBuiltInParameter.VIEWPORT_SHEET_NUMBER and self._sheet_number is not None:
            return MockParam(self._sheet_number)
        return None


class MockFilteredElementCollector(object):
    def __init__(self, doc):
        self._doc = doc
        self._elements = list(doc.all_elements)

    def OfCategory(self, bic):
        self._elements = [
            e for e in self._elements if getattr(e, "CategoryName", None) == bic
        ]
        return self

    def OfClass(self, cls):
        self._elements = [e for e in self._elements if isinstance(e, cls)]
        return self

    def WhereElementIsNotElementType(self):
        self._elements = [
            e for e in self._elements if not isinstance(e, MockElementType)
        ]
        return self

    def ToElements(self):
        return list(self._elements)


class MockDB(object):
    ElementId = MockElementId
    BuiltInCategory = MockBuiltInCategory
    BuiltInParameter = MockBuiltInParameter
    ViewSheet = MockViewSheet
    Viewport = MockViewport
    ScheduleSheetInstance = MockScheduleSheetInstance
    FilteredElementCollector = MockFilteredElementCollector


class MockDocument(object):
    def __init__(self, elements):
        self.all_elements = list(elements)
        self._by_id = dict((e.Id.Value, e) for e in elements)

    def GetElement(self, elem_id):
        if elem_id is None:
            return None
        return self._by_id.get(elem_id.Value)


class MockSelection(object):
    def __init__(self, selected_ids=None):
        self._ids = list(selected_ids) if selected_ids else []
        self.last_set_ids = None

    def GetElementIds(self):
        return list(self._ids)

    def SetElementIds(self, ids):
        self.last_set_ids = list(ids)
        self._ids = list(ids)


class MockUIDocument(object):
    def __init__(self, doc, selected_ids=None, active_view=None):
        self.Document = doc
        self.Selection = MockSelection(selected_ids)
        self.ActiveView = active_view


class TestTitleblockService(unittest.TestCase):
    def setUp(self):
        self.tb_type_a1 = MockElementType(10, "A1 Metric", "KTool_Titleblock")
        self.tb_type_a3 = MockElementType(11, "A3 Metric", "KTool_Titleblock")

        self.sheet_a10 = MockViewSheet(101, "A10", "Roof Plan")
        self.sheet_a2 = MockViewSheet(102, "A2", "Level 2 Floor Plan")
        self.sheet_a1 = MockViewSheet(103, "A1", "Ground Floor Plan")
        self.sheet_s1 = MockViewSheet(104, "S1", "Foundation Plan (No TB)")
        self.sheet_placeholder = MockViewSheet(
            105, "A99", "Placeholder Sheet", is_placeholder=True
        )

        self.tb_a1 = MockTitleblock(201, 103, 10)
        self.tb_a2 = MockTitleblock(202, 102, 10)
        self.tb_a10_1 = MockTitleblock(203, 101, 11)
        self.tb_a10_2 = MockTitleblock(204, 101, 11)

        self.viewport_a2 = MockViewport(301, 102)
        self.sched_a1 = MockScheduleSheetInstance(302, 103)
        self.plan_view_on_a1 = MockView(401, "Level 1", sheet_number="A1")
        self.unplaced_view = MockView(402, "Working 3D", sheet_number="")

        self.doc = MockDocument(
            [
                self.tb_type_a1,
                self.tb_type_a3,
                self.sheet_a10,
                self.sheet_a2,
                self.sheet_a1,
                self.sheet_s1,
                self.sheet_placeholder,
                self.tb_a1,
                self.tb_a2,
                self.tb_a10_1,
                self.tb_a10_2,
                self.viewport_a2,
                self.sched_a1,
                self.plan_view_on_a1,
                self.unplaced_view,
            ]
        )

    def test_collect_sheet_titleblocks_natural_sort_and_excludes_placeholders(self):
        items = collect_sheet_titleblocks(self.doc, db_module=MockDB)
        # Placeholder excluded -> 4 real sheets, sorted A1, A2, A10, S1
        self.assertEqual([i.SheetNumber for i in items], ["A1", "A2", "A10", "S1"])

        by_num = dict((i.SheetNumber, i) for i in items)
        self.assertTrue(by_num["A1"].HasTitleblock)
        self.assertEqual(by_num["A1"].TitleblockCount, 1)
        self.assertEqual(by_num["A1"].TitleblockDisplay, "KTool_Titleblock: A1 Metric")

        self.assertEqual(by_num["A10"].TitleblockCount, 2)
        self.assertEqual(
            by_num["A10"].TitleblockDisplay, "KTool_Titleblock: A3 Metric (2)"
        )

        self.assertFalse(by_num["S1"].HasTitleblock)
        self.assertEqual(by_num["S1"].TitleblockDisplay, "No Titleblock")

    def test_filter_sheet_items_by_number_and_name(self):
        items = collect_sheet_titleblocks(self.doc, db_module=MockDB)

        # Match by sheet number (case-insensitive)
        res_num = filter_sheet_items(items, "a1")
        self.assertEqual([i.SheetNumber for i in res_num], ["A1", "A10"])

        # Match by sheet name
        res_name = filter_sheet_items(items, "floor plan")
        self.assertEqual([i.SheetNumber for i in res_name], ["A1", "A2"])

        # Match combined "number - name"
        res_combined = filter_sheet_items(items, "a10 - roof")
        self.assertEqual([i.SheetNumber for i in res_combined], ["A10"])

        # Empty query returns all
        self.assertEqual(len(filter_sheet_items(items, "   ")), 4)

    def test_get_selected_sheet_id_values_from_selection_types(self):
        items = collect_sheet_titleblocks(self.doc, db_module=MockDB)

        # Select a ViewSheet, a Viewport, a ScheduleSheetInstance, and a placed View
        uidoc = MockUIDocument(
            self.doc,
            selected_ids=[
                self.sheet_a10.Id,
                self.viewport_a2.Id,
                self.plan_view_on_a1.Id,
            ],
        )
        selected_vals = get_selected_sheet_id_values(
            self.doc, uidoc, sheet_items=items, db_module=MockDB
        )
        self.assertEqual(selected_vals, set([101, 102, 103]))

    def test_get_selected_sheet_id_values_fallback_to_active_view(self):
        items = collect_sheet_titleblocks(self.doc, db_module=MockDB)

        # No selection, active view is a placed plan view on sheet A1
        uidoc = MockUIDocument(
            self.doc, selected_ids=[], active_view=self.plan_view_on_a1
        )
        selected_vals = get_selected_sheet_id_values(
            self.doc, uidoc, sheet_items=items, db_module=MockDB
        )
        self.assertEqual(selected_vals, set([103]))

        # Active view is a ViewSheet directly
        uidoc_sheet = MockUIDocument(
            self.doc, selected_ids=[], active_view=self.sheet_a2
        )
        self.assertEqual(
            get_selected_sheet_id_values(
                self.doc, uidoc_sheet, sheet_items=items, db_module=MockDB
            ),
            set([102]),
        )

    def test_select_titleblocks_for_sheets(self):
        items = collect_sheet_titleblocks(self.doc, db_module=MockDB)
        by_num = dict((i.SheetNumber, i) for i in items)

        uidoc = MockUIDocument(self.doc)
        count = select_titleblocks_for_sheets(
            uidoc,
            [by_num["A1"], by_num["A10"], by_num["S1"]],
            db_module=MockDB,
        )
        # A1 (201) + A10 (203, 204) + S1 (none) = 3 titleblocks
        self.assertEqual(count, 3)
        self.assertEqual(
            [eid.Value for eid in uidoc.Selection.last_set_ids], [201, 203, 204]
        )

    def test_select_titleblock_xaml_is_valid_xml(self):
        xaml_path = os.path.join(LIB_DIR, "UI", "select_titleblock.xaml")
        self.assertTrue(os.path.isfile(xaml_path))
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        self.assertTrue(root.tag.endswith("Window"))

        # Verify SearchBox exists in XAML
        names = [
            elem.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Name")
            for elem in root.iter()
        ]
        self.assertIn("SearchBox", names)
        self.assertIn("SheetGrid", names)
        self.assertIn("SelectTitleblocksButton", names)


if __name__ == "__main__":
    unittest.main()
