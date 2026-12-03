# -*- coding: utf-8 -*-
"""Unit tests for GridGenerator service, naming/spacing parsers, Revit mocks, and XAML."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
for _p in (LIB_DIR, REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from Service.grid_service import (  # noqa: E402
    BUBBLE_BOTH,
    BUBBLE_END,
    BUBBLE_START,
    DIR_NEGATIVE,
    DIR_POSITIVE,
    AxisConfig,
    GridGeneratorService,
    build_grid_plan,
    generate_sequence_names,
    parse_spacing_pattern,
    resolve_axis_names,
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


class MockXYZ(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class MockLine(object):
    def __init__(self, p0, p1):
        self.p0 = p0
        self.p1 = p1

    @staticmethod
    def CreateBound(p0, p1):
        if abs(p0.X - p1.X) < 1e-9 and abs(p0.Y - p1.Y) < 1e-9 and abs(p0.Z - p1.Z) < 1e-9:
            raise ValueError("Zero-length line")
        return MockLine(p0, p1)


class MockGridType(object):
    def __init__(self, elem_id, name):
        self.Id = MockElementId(elem_id)
        self.Name = name


class MockGrid(object):
    _next_id = 1000

    def __init__(self, line, name="", type_id=None):
        MockGrid._next_id += 1
        self.Id = MockElementId(MockGrid._next_id)
        self.Curve = line
        self.Name = name
        self._type_id = type_id if type_id is not None else MockElementId(10)
        self.bubbles = {}

    def GetTypeId(self):
        return self._type_id

    def ChangeTypeId(self, new_type_id):
        self._type_id = new_type_id
        return MockElementId.InvalidElementId

    def ShowBubbleInView(self, end, view):
        self.bubbles[end] = True

    def HideBubbleInView(self, end, view):
        self.bubbles[end] = False

    @staticmethod
    def Create(doc, line):
        grid = MockGrid(line=line)
        doc.created_grids.append(grid)
        return grid


class MockDatumEnds(object):
    End0 = "End0"
    End1 = "End1"


class MockViewType(object):
    FloorPlan = "FloorPlan"
    CeilingPlan = "CeilingPlan"
    EngineeringPlan = "EngineeringPlan"
    AreaPlan = "AreaPlan"
    ThreeD = "ThreeD"


class MockView(object):
    def __init__(self, view_type):
        self.ViewType = view_type


class MockBuiltInCategory(object):
    OST_Grids = "OST_Grids"


class MockSpecTypeId(object):
    Length = "SpecTypeId.Length"


class MockUnitTypeId(object):
    Millimeters = "UnitTypeId.Millimeters"
    Meters = "UnitTypeId.Meters"
    Feet = "UnitTypeId.Feet"


class MockFormatOptions(object):
    def __init__(self, unit_id):
        self._unit_id = unit_id

    def GetUnitTypeId(self):
        return self._unit_id


class MockUnits(object):
    def __init__(self, unit_id):
        self._unit_id = unit_id

    def GetFormatOptions(self, spec_id):
        return MockFormatOptions(self._unit_id)


class MockUnitUtils(object):
    _FACTORS = {
        MockUnitTypeId.Millimeters: 304.8,
        MockUnitTypeId.Meters: 0.3048,
        MockUnitTypeId.Feet: 1.0,
    }

    @classmethod
    def ConvertToInternalUnits(cls, val, unit_id):
        return float(val) / cls._FACTORS[unit_id]

    @classmethod
    def ConvertFromInternalUnits(cls, val, unit_id):
        return float(val) * cls._FACTORS[unit_id]


class MockTransaction(object):
    def __init__(self, doc, name):
        self.doc = doc
        self.name = name
        self.started = False
        self.committed = False
        self.rolled_back = False
        doc.transactions.append(self)

    def Start(self):
        self.started = True

    def Commit(self):
        self.committed = True

    def RollBack(self):
        self.rolled_back = True


class MockFilteredElementCollector(object):
    def __init__(self, doc):
        self.doc = doc
        self._items = []

    def OfClass(self, cls):
        if cls is MockGridType:
            self._items = list(self.doc.grid_types)
        return self

    def OfCategory(self, cat):
        if cat == MockBuiltInCategory.OST_Grids:
            self._items = list(self.doc.existing_grids)
        return self

    def WhereElementIsNotElementType(self):
        return self

    def ToElements(self):
        return list(self._items)


class MockDB(object):
    ElementId = MockElementId
    XYZ = MockXYZ
    Line = MockLine
    Grid = MockGrid
    GridType = MockGridType
    DatumEnds = MockDatumEnds
    ViewType = MockViewType
    BuiltInCategory = MockBuiltInCategory
    SpecTypeId = MockSpecTypeId
    UnitTypeId = MockUnitTypeId
    UnitUtils = MockUnitUtils
    Transaction = MockTransaction
    FilteredElementCollector = MockFilteredElementCollector


class MockDocument(object):
    def __init__(self, unit_id=MockUnitTypeId.Millimeters, existing_grids=None, grid_types=None):
        self._units = MockUnits(unit_id)
        self.existing_grids = list(existing_grids or [])
        self.grid_types = list(grid_types or [])
        self.created_grids = []
        self.transactions = []
        self.IsModifiable = False

    def GetUnits(self):
        return self._units


class TestSpacingParser(unittest.TestCase):
    def test_plain_comma_list(self):
        self.assertEqual(parse_spacing_pattern("6000, 4500, 6000"), [6000.0, 4500.0, 6000.0])

    def test_multiplier_star_and_x(self):
        self.assertEqual(
            parse_spacing_pattern("2*8000, 4500; 2x6000"),
            [8000.0, 8000.0, 4500.0, 6000.0, 6000.0],
        )

    def test_decimal_and_whitespace(self):
        self.assertEqual(parse_spacing_pattern("3*6.5 4.25"), [6.5, 6.5, 6.5, 4.25])

    def test_rejects_empty_and_zero_and_negative(self):
        with self.assertRaises(ValueError):
            parse_spacing_pattern("   ")
        with self.assertRaises(ValueError):
            parse_spacing_pattern("6000, 0, 6000")
        with self.assertRaises(ValueError):
            parse_spacing_pattern("2*-5000")
        with self.assertRaises(ValueError):
            parse_spacing_pattern("0*6000")

    def test_rejects_excessive_count_guard(self):
        with self.assertRaises(ValueError):
            parse_spacing_pattern("6000*4")


class TestNamingGenerator(unittest.TestCase):
    def test_numeric_and_zero_padded(self):
        self.assertEqual(generate_sequence_names(4, "1"), ["1", "2", "3", "4"])
        self.assertEqual(generate_sequence_names(3, "01", prefix="X-"), ["X-01", "X-02", "X-03"])

    def test_alpha_with_skip_io_and_rollover(self):
        names = generate_sequence_names(10, "G", skip_io=True)
        self.assertEqual(names, ["G", "H", "J", "K", "L", "M", "N", "P", "Q", "R"])
        rollover = generate_sequence_names(3, "Y", skip_io=False)
        self.assertEqual(rollover, ["Y", "Z", "AA"])

    def test_alpha_lowercase_and_alphanumeric(self):
        self.assertEqual(generate_sequence_names(3, "a", skip_io=True), ["a", "b", "c"])
        self.assertEqual(generate_sequence_names(3, "GL-1", suffix="a"), ["GL-1a", "GL-2a", "GL-3a"])
        self.assertEqual(generate_sequence_names(3, "Y-A", skip_io=True), ["Y-A", "Y-B", "Y-C"])

    def test_custom_names_override_and_mismatch(self):
        names = resolve_axis_names(4, "1", prefix="S-", custom_names_text="1, 1A, 2, 3")
        self.assertEqual(names, ["S-1", "S-1A", "S-2", "S-3"])
        with self.assertRaises(ValueError):
            resolve_axis_names(4, "1", custom_names_text="1, 2")


class TestGridPlanAndService(unittest.TestCase):
    def test_orthogonal_plan_coordinates_and_direction(self):
        x_cfg = AxisConfig(
            enabled=True,
            spacing_text="6000, 4000",
            start_name="1",
            direction=DIR_POSITIVE,
        )
        y_cfg = AxisConfig(
            enabled=True,
            spacing_text="5000, 5000",
            start_name="A",
            direction=DIR_NEGATIVE,
        )
        plan = build_grid_plan(x_cfg, y_cfg, origin_x=1000, origin_y=2000, extension=1500)
        self.assertTrue(plan.is_valid)
        self.assertEqual(len(plan.grid_specs), 6)

        by_name = dict((s.name, s) for s in plan.grid_specs)
        # Vertical grid 1 at x=1000, y from 500 to 13500
        self.assertAlmostEqual(by_name["1"].start_x, 1000.0)
        self.assertAlmostEqual(by_name["1"].start_y, 500.0)
        self.assertAlmostEqual(by_name["1"].end_y, 13500.0)
        self.assertAlmostEqual(by_name["3"].start_x, 11000.0)

        # Horizontal grid A (Top -> Bottom) at y = 2000 + 10000 = 12000
        self.assertAlmostEqual(by_name["A"].start_y, 12000.0)
        self.assertAlmostEqual(by_name["C"].start_y, 2000.0)
        self.assertAlmostEqual(by_name["A"].start_x, -500.0)
        self.assertAlmostEqual(by_name["A"].end_x, 12500.0)

    def test_conflict_and_duplicate_detection(self):
        x_cfg = AxisConfig(enabled=True, spacing_text="6000", start_name="A")
        y_cfg = AxisConfig(enabled=True, spacing_text="6000", start_name="A")
        plan = build_grid_plan(x_cfg, y_cfg, existing_names=set(["A"]))
        self.assertFalse(plan.is_valid)
        self.assertIn("A", plan.duplicate_names)
        self.assertIn("A", plan.conflicting_names)

    def test_create_grids_in_mock_revit_document(self):
        gt_default = MockGridType(10, "6.5mm Bubble")
        gt_custom = MockGridType(20, "8mm Bubble")
        existing = [MockGrid(MockLine(MockXYZ(0, 0, 0), MockXYZ(0, 10, 0)), name="99")]
        doc = MockDocument(
            unit_id=MockUnitTypeId.Millimeters,
            existing_grids=existing,
            grid_types=[gt_custom, gt_default],
        )
        service = GridGeneratorService(doc, db_module=MockDB)

        self.assertEqual(service.get_length_unit_symbol(), "mm")
        self.assertEqual(service.get_existing_grid_names(), set(["99"]))
        self.assertEqual([gt.Name for gt in service.get_grid_types()], ["6.5mm Bubble", "8mm Bubble"])

        plan = build_grid_plan(
            AxisConfig(enabled=True, spacing_text="3048", start_name="1"),
            AxisConfig(enabled=True, spacing_text="3048", start_name="A"),
            origin_x=0.0,
            origin_y=0.0,
            extension=304.8,
            existing_names=service.get_existing_grid_names(),
        )
        plan_view = MockView(MockViewType.FloorPlan)
        created, errors = service.create_grids(
            plan=plan,
            grid_type_id=gt_custom.Id,
            bubble_mode=BUBBLE_BOTH,
            active_view=plan_view,
        )

        self.assertEqual(len(errors), 0)
        self.assertEqual(len(created), 4)
        self.assertEqual(len(doc.transactions), 1)
        self.assertTrue(doc.transactions[0].committed)
        self.assertEqual([g.Name for g in created], ["1", "2", "A", "B"])
        self.assertEqual(created[0].GetTypeId(), gt_custom.Id)
        self.assertEqual(created[0].bubbles, {MockDatumEnds.End0: True, MockDatumEnds.End1: True})
        # 3048 mm = 10 ft, 304.8 mm = 1 ft
        self.assertAlmostEqual(created[1].Curve.p0.X, 10.0)
        self.assertAlmostEqual(created[0].Curve.p0.Y, -1.0)
        self.assertAlmostEqual(created[0].Curve.p1.Y, 11.0)

    def test_refuses_nested_transaction_when_doc_is_modifiable(self):
        doc = MockDocument()
        doc.IsModifiable = True
        service = GridGeneratorService(doc, db_module=MockDB)
        plan = build_grid_plan(
            AxisConfig(enabled=True, spacing_text="6000", start_name="1"),
            AxisConfig(enabled=False),
        )
        with self.assertRaises(RuntimeError):
            service.create_grids(plan)

    def test_bubble_modes_start_and_end(self):
        doc = MockDocument()
        service = GridGeneratorService(doc, db_module=MockDB)
        plan = build_grid_plan(
            AxisConfig(enabled=True, spacing_text="6000", start_name="1"),
            AxisConfig(enabled=False),
        )
        plan_view = MockView(MockViewType.FloorPlan)
        created_end, _ = service.create_grids(plan, bubble_mode=BUBBLE_END, active_view=plan_view)
        self.assertEqual(created_end[0].bubbles, {MockDatumEnds.End0: False, MockDatumEnds.End1: True})

        created_start, _ = service.create_grids(plan, bubble_mode=BUBBLE_START, active_view=plan_view)
        self.assertEqual(created_start[0].bubbles, {MockDatumEnds.End0: True, MockDatumEnds.End1: False})


class TestGridGeneratorXaml(unittest.TestCase):
    def test_xaml_parses_and_contains_required_controls(self):
        xaml_path = os.path.join(REPO_ROOT, "lib", "UI", "grid_generator.xaml")
        self.assertTrue(os.path.isfile(xaml_path))
        tree = ET.parse(xaml_path)
        root = tree.getroot()

        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
        names = set()
        for elem in root.iter():
            val = elem.attrib.get(x_ns)
            if val:
                names.add(val)

        required = (
            "UnitBadgeText",
            "XEnableCheckBox",
            "XDirectionComboBox",
            "XInputsPanel",
            "XSpacingLabel",
            "XSpacingTextBox",
            "XStartNameTextBox",
            "XPrefixTextBox",
            "XSuffixTextBox",
            "XSkipIOCheckBox",
            "XCustomNamesTextBox",
            "XCustomNamesWatermark",
            "XPreviewBorder",
            "XPreviewText",
            "YEnableCheckBox",
            "YDirectionComboBox",
            "YInputsPanel",
            "YSpacingLabel",
            "YSpacingTextBox",
            "YStartNameTextBox",
            "YPrefixTextBox",
            "YSuffixTextBox",
            "YSkipIOCheckBox",
            "YCustomNamesTextBox",
            "YCustomNamesWatermark",
            "YPreviewBorder",
            "YPreviewText",
            "GridTypeComboBox",
            "OriginXLabel",
            "OriginXTextBox",
            "OriginYLabel",
            "OriginYTextBox",
            "PickOriginButton",
            "ExtensionLabel",
            "ExtensionTextBox",
            "BubbleModeComboBox",
            "SummaryBorder",
            "SummaryText",
            "StatusText",
            "CancelButton",
            "CreateButton",
        )
        for ctrl_name in required:
            self.assertIn(ctrl_name, names, "Missing control x:Name='{}' in grid_generator.xaml".format(ctrl_name))


if __name__ == "__main__":
    unittest.main()
