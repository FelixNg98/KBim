# -*- coding: utf-8 -*-
"""Unit tests for GridBubbleService (view-space classification, toggling, transactions, and XAML)."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
for _p in (LIB_DIR, REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from Service.grid_bubble_service import (  # noqa: E402
    ORIENTATION_HORIZONTAL,
    ORIENTATION_VERTICAL,
    SIDE_BOTTOM,
    SIDE_LEFT,
    SIDE_RIGHT,
    SIDE_TOP,
    GridBubbleService,
    classify_grid_in_view,
    is_bubble_supported_view,
    resolve_nearest_end_in_view,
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


class MockCurve(object):
    def __init__(self, p0, p1):
        self._p0 = p0
        self._p1 = p1

    def GetEndPoint(self, idx):
        return self._p0 if idx == 0 else self._p1


class MockDatumEnds(object):
    End0 = "End0"
    End1 = "End1"


class MockDatumExtentType(object):
    ViewSpecific = "ViewSpecific"
    Model = "Model"


class MockViewType(object):
    FloorPlan = "FloorPlan"
    CeilingPlan = "CeilingPlan"
    EngineeringPlan = "EngineeringPlan"
    AreaPlan = "AreaPlan"
    Section = "Section"
    Elevation = "Elevation"
    Detail = "Detail"
    ThreeD = "ThreeD"
    DrawingSheet = "DrawingSheet"


class MockBuiltInCategory(object):
    OST_Grids = "OST_Grids"


class MockView(object):
    def __init__(
        self,
        elem_id,
        name,
        view_type=MockViewType.FloorPlan,
        right_dir=None,
        up_dir=None,
        is_template=False,
    ):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self.ViewType = view_type
        self.RightDirection = right_dir or MockXYZ(1, 0, 0)
        self.UpDirection = up_dir or MockXYZ(0, 1, 0)
        self.IsTemplate = is_template


class MockGrid(object):
    def __init__(
        self,
        elem_id,
        name,
        p0,
        p1,
        end0_vis=False,
        end1_vis=True,
        visible_in_view=True,
        end0_extent=MockDatumExtentType.Model,
        end1_extent=MockDatumExtentType.Model,
    ):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self.Curve = MockCurve(p0, p1)
        self._bubbles = {MockDatumEnds.End0: bool(end0_vis), MockDatumEnds.End1: bool(end1_vis)}
        self._extents = {MockDatumEnds.End0: end0_extent, MockDatumEnds.End1: end1_extent}
        self._visible_in_view = visible_in_view

    def CanBeVisibleInView(self, view):
        return self._visible_in_view

    def GetCurvesInView(self, extent_type, view):
        return [self.Curve]

    def IsBubbleVisibleInView(self, end, view):
        return bool(self._bubbles.get(end, False))

    def ShowBubbleInView(self, end, view):
        self._bubbles[end] = True

    def HideBubbleInView(self, end, view):
        self._bubbles[end] = False

    def GetDatumExtentTypeInView(self, end, view):
        return self._extents.get(end, MockDatumExtentType.Model)

    def SetDatumExtentType(self, end, view, extent_type):
        self._extents[end] = extent_type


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
    def __init__(self, doc, view_id=None):
        self.doc = doc
        self.view_id = view_id
        self._items = []

    def OfCategory(self, cat):
        if cat == MockBuiltInCategory.OST_Grids:
            self._items = list(self.doc.grids)
        return self

    def WhereElementIsNotElementType(self):
        return self

    def ToElements(self):
        return list(self._items)


class MockDB(object):
    ElementId = MockElementId
    DatumEnds = MockDatumEnds
    DatumExtentType = MockDatumExtentType
    ViewType = MockViewType
    BuiltInCategory = MockBuiltInCategory
    Transaction = MockTransaction
    FilteredElementCollector = MockFilteredElementCollector
    Grid = MockGrid


class MockSelection(object):
    def __init__(self, ids=None):
        self._ids = list(ids or [])

    def GetElementIds(self):
        return list(self._ids)


class MockUIDocument(object):
    def __init__(self, doc, selected_ids=None):
        self.Document = doc
        self.Selection = MockSelection(selected_ids)


class MockDocument(object):
    def __init__(self, grids=None):
        self.grids = list(grids or [])
        self.transactions = []
        self.IsModifiable = False


class TestGridBubbleService(unittest.TestCase):
    def setUp(self):
        self.plan_view = MockView(1, "Level 1", MockViewType.FloorPlan)
        # Grid 1 drawn bottom -> top (End0=Bottom, End1=Top)
        self.g1 = MockGrid(101, "1", MockXYZ(0, 0, 0), MockXYZ(0, 10, 0), end0_vis=False, end1_vis=True)
        # Grid 2 drawn top -> bottom (REVERSED! End0=Top, End1=Bottom)
        self.g2 = MockGrid(102, "2", MockXYZ(10, 10, 0), MockXYZ(10, 0, 0), end0_vis=False, end1_vis=True)
        # Grid A drawn left -> right (End0=Left, End1=Right)
        self.ga = MockGrid(103, "A", MockXYZ(0, 0, 0), MockXYZ(10, 0, 0), end0_vis=True, end1_vis=False)
        # Grid B drawn right -> left (REVERSED! End0=Right, End1=Left)
        self.gb = MockGrid(104, "B", MockXYZ(10, 10, 0), MockXYZ(0, 10, 0), end0_vis=False, end1_vis=True)

        self.doc = MockDocument([self.g1, self.g2, self.ga, self.gb])
        self.service = GridBubbleService(self.doc, db_module=MockDB)

    def test_supported_view_types(self):
        self.assertTrue(is_bubble_supported_view(self.plan_view, db_module=MockDB))
        self.assertTrue(
            is_bubble_supported_view(MockView(2, "Sec 1", MockViewType.Section), db_module=MockDB)
        )
        self.assertFalse(
            is_bubble_supported_view(MockView(3, "3D", MockViewType.ThreeD), db_module=MockDB)
        )
        self.assertFalse(
            is_bubble_supported_view(
                MockView(4, "Template", MockViewType.FloorPlan, is_template=True),
                db_module=MockDB,
            )
        )

    def test_classifies_reversed_grids_in_plan_view(self):
        c1 = classify_grid_in_view(self.g1, self.plan_view, db_module=MockDB)
        self.assertEqual(c1["orientation"], ORIENTATION_VERTICAL)
        self.assertEqual(c1["sides"][SIDE_TOP], MockDatumEnds.End1)
        self.assertEqual(c1["sides"][SIDE_BOTTOM], MockDatumEnds.End0)

        c2 = classify_grid_in_view(self.g2, self.plan_view, db_module=MockDB)
        self.assertEqual(c2["orientation"], ORIENTATION_VERTICAL)
        self.assertEqual(c2["sides"][SIDE_TOP], MockDatumEnds.End0)
        self.assertEqual(c2["sides"][SIDE_BOTTOM], MockDatumEnds.End1)

        cb = classify_grid_in_view(self.gb, self.plan_view, db_module=MockDB)
        self.assertEqual(cb["orientation"], ORIENTATION_HORIZONTAL)
        self.assertEqual(cb["sides"][SIDE_LEFT], MockDatumEnds.End1)
        self.assertEqual(cb["sides"][SIDE_RIGHT], MockDatumEnds.End0)

    def test_classifies_vertical_grids_in_elevation_view(self):
        elev_view = MockView(
            5,
            "South Elevation",
            MockViewType.Elevation,
            right_dir=MockXYZ(1, 0, 0),
            up_dir=MockXYZ(0, 0, 1),
        )
        g_elev = MockGrid(201, "1", MockXYZ(0, 0, 0), MockXYZ(0, 0, 15))
        info = classify_grid_in_view(g_elev, elev_view, db_module=MockDB)
        self.assertEqual(info["orientation"], ORIENTATION_VERTICAL)
        self.assertEqual(info["sides"][SIDE_BOTTOM], MockDatumEnds.End0)
        self.assertEqual(info["sides"][SIDE_TOP], MockDatumEnds.End1)

    def test_smart_toggle_side_aligns_mixed_then_turns_off(self):
        grids = [self.g1, self.g2, self.ga, self.gb]
        # Initially: g1 Top=ON (End1), g2 Top=OFF (End0) -> Mixed (1/2 ON)
        summary = self.service.inspect_bubbles(grids, self.plan_view)
        self.assertEqual(summary.vertical_count, 2)
        self.assertEqual(summary.horizontal_count, 2)
        self.assertEqual(summary.sides[SIDE_TOP].visible, 1)
        self.assertEqual(summary.sides[SIDE_TOP].total, 2)

        # First toggle Top -> turns BOTH Top bubbles ON
        changed, new_state, errors = self.service.toggle_side(grids, self.plan_view, SIDE_TOP)
        self.assertEqual(changed, 2)
        self.assertTrue(new_state)
        self.assertEqual(errors, [])
        self.assertTrue(self.g1.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))
        self.assertTrue(self.g2.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))

        # Second toggle Top -> all are ON, so turns BOTH Top bubbles OFF
        changed2, new_state2, _ = self.service.toggle_side(grids, self.plan_view, SIDE_TOP)
        self.assertEqual(changed2, 2)
        self.assertFalse(new_state2)
        self.assertFalse(self.g1.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))
        self.assertFalse(self.g2.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))

    def test_show_both_hide_all_and_swap_ends(self):
        grids = [self.g1, self.ga]
        changed, errors = self.service.set_both_ends(grids, self.plan_view, show=True)
        self.assertEqual(changed, 2)
        self.assertEqual(errors, [])
        self.assertTrue(self.g1.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))
        self.assertTrue(self.g1.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))

        self.service.set_both_ends(grids, self.plan_view, show=False)
        self.assertFalse(self.g1.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))
        self.assertFalse(self.g1.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))

        # Set asymmetric state and swap
        self.g1.ShowBubbleInView(MockDatumEnds.End1, self.plan_view)
        self.service.swap_ends([self.g1], self.plan_view)
        self.assertTrue(self.g1.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))
        self.assertFalse(self.g1.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))

    def test_selected_grids_in_view_filters_non_grids_and_duplicates(self):
        uidoc = MockUIDocument(
            self.doc,
            selected_ids=[MockElementId(101), MockElementId(999), MockElementId(101), MockElementId(104)],
        )
        selected = self.service.get_selected_grids_in_view(uidoc, self.plan_view)
        self.assertEqual([g.Name for g in selected], ["1", "B"])

    def test_refuses_nested_transaction_when_doc_modifiable(self):
        self.doc.IsModifiable = True
        with self.assertRaises(RuntimeError):
            self.service.set_both_ends([self.g1], self.plan_view, show=True)

    def test_resolve_nearest_end_for_angled_and_curved_grids_ignores_depth(self):
        # 45-degree angled grid from (0,0,0) to (10,10,0)
        angled = MockGrid(301, "D1", MockXYZ(0, 0, 0), MockXYZ(10, 10, 0), end0_vis=False, end1_vis=False)
        # Curved (arc) grid whose endpoints are at (0,0,0) and (20,5,0)
        curved = MockGrid(302, "C1", MockXYZ(0, 0, 0), MockXYZ(20, 5, 0), end0_vis=True, end1_vis=False)

        # Pick point near the far end at a completely different Z elevation (Z=50)
        ref_far = MockXYZ(15, 8, 50)
        self.assertEqual(
            resolve_nearest_end_in_view(angled, ref_far, self.plan_view, db_module=MockDB),
            MockDatumEnds.End1,
        )
        self.assertEqual(
            resolve_nearest_end_in_view(curved, ref_far, self.plan_view, db_module=MockDB),
            MockDatumEnds.End1,
        )

        # Pick point near the origin end
        ref_near = MockXYZ(-1, 1, 50)
        self.assertEqual(
            resolve_nearest_end_in_view(angled, ref_near, self.plan_view, db_module=MockDB),
            MockDatumEnds.End0,
        )
        self.assertEqual(
            resolve_nearest_end_in_view(curved, ref_near, self.plan_view, db_module=MockDB),
            MockDatumEnds.End0,
        )

    def test_toggle_nearest_end_smart_toggle_on_angled_and_curved_grids(self):
        angled = MockGrid(301, "D1", MockXYZ(0, 0, 0), MockXYZ(10, 10, 0), end0_vis=False, end1_vis=False)
        curved = MockGrid(302, "C1", MockXYZ(12, 10, 0), MockXYZ(0, 2, 0), end0_vis=True, end1_vis=False)
        ref_top_right = MockXYZ(11, 11, 0)  # Near angled.End1 (OFF) and curved.End0 (ON)

        # Mixed state -> aligns both nearest ends ON
        changed, new_state, errors = self.service.toggle_nearest_end(
            [angled, curved], self.plan_view, ref_top_right
        )
        self.assertEqual(changed, 2)
        self.assertTrue(new_state)
        self.assertEqual(errors, [])
        self.assertTrue(angled.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))
        self.assertTrue(curved.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))

        # Second toggle at same end -> both are ON, so turns both nearest ends OFF
        changed2, new_state2, _ = self.service.toggle_nearest_end(
            [angled, curved], self.plan_view, ref_top_right
        )
        self.assertEqual(changed2, 2)
        self.assertFalse(new_state2)
        self.assertFalse(angled.IsBubbleVisibleInView(MockDatumEnds.End1, self.plan_view))
        self.assertFalse(curved.IsBubbleVisibleInView(MockDatumEnds.End0, self.plan_view))

    def test_inspect_and_toggle_extents_2d_3d(self):
        grids = [self.g1, self.g2]
        # Initially both grids are 3D (Model)
        s0 = self.service.inspect_extents(grids, self.plan_view)
        self.assertTrue(s0.all_3d)
        self.assertFalse(s0.all_2d)
        self.assertFalse(s0.next_target_is_3d)

        # Toggle 3D -> 2D
        changed, is_3d, errors = self.service.toggle_extents_2d_3d(grids, self.plan_view)
        self.assertEqual(changed, 2)
        self.assertFalse(is_3d)
        self.assertEqual(errors, [])
        s1 = self.service.inspect_extents(grids, self.plan_view)
        self.assertTrue(s1.all_2d)
        self.assertTrue(s1.next_target_is_3d)

        # Toggle 2D -> 3D
        changed2, is_3d_2, errors2 = self.service.toggle_extents_2d_3d(grids, self.plan_view)
        self.assertEqual(changed2, 2)
        self.assertTrue(is_3d_2)
        self.assertEqual(errors2, [])
        s2 = self.service.inspect_extents(grids, self.plan_view)
        self.assertTrue(s2.all_3d)

        # Mixed state (g1=2D, g2=3D) -> aligns to 2D first
        self.g1.SetDatumExtentType(MockDatumEnds.End0, self.plan_view, MockDatumExtentType.ViewSpecific)
        self.g1.SetDatumExtentType(MockDatumEnds.End1, self.plan_view, MockDatumExtentType.ViewSpecific)
        s_mixed = self.service.inspect_extents(grids, self.plan_view)
        self.assertEqual(s_mixed.grids_2d, 1)
        self.assertEqual(s_mixed.grids_3d, 1)
        self.assertFalse(s_mixed.next_target_is_3d)

        changed3, is_3d_3, _ = self.service.toggle_extents_2d_3d(grids, self.plan_view)
        self.assertEqual(changed3, 2)
        self.assertFalse(is_3d_3)
        self.assertTrue(self.service.inspect_extents(grids, self.plan_view).all_2d)


class TestGridBubbleToggleXaml(unittest.TestCase):
    def test_xaml_parses_and_contains_required_controls(self):
        xaml_path = os.path.join(REPO_ROOT, "lib", "UI", "grid_bubble_toggle.xaml")
        self.assertTrue(os.path.isfile(xaml_path))
        tree = ET.parse(xaml_path)
        root = tree.getroot()

        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
        names = set(elem.attrib.get(x_ns) for elem in root.iter() if elem.attrib.get(x_ns))

        required = (
            "ViewSubtitleText",
            "ScopeViewRadio",
            "ScopeSelectedRadio",
            "PickGridsButton",
            "TopButton",
            "TopButtonTitle",
            "TopButtonStatus",
            "LeftButton",
            "LeftButtonTitle",
            "LeftButtonStatus",
            "CenterCountText",
            "CenterBreakdownText",
            "RightButton",
            "RightButtonTitle",
            "RightButtonStatus",
            "BottomButton",
            "BottomButtonTitle",
            "BottomButtonStatus",
            "ShowBothButton",
            "SwapEndsButton",
            "HideAllButton",
            "CustomToggleButton",
            "ToggleExtentsButton",
            "StatusText",
            "CloseButton",
        )
        for ctrl in required:
            self.assertIn(ctrl, names, "Missing control x:Name='{}' in grid_bubble_toggle.xaml".format(ctrl))

    def test_directional_buttons_have_uniform_dimensions(self):
        xaml_path = os.path.join(REPO_ROOT, "lib", "UI", "grid_bubble_toggle.xaml")
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        x_ns = "{http://schemas.microsoft.com/winfx/2006/xaml}Name"

        by_name = dict(
            (elem.attrib.get(x_ns), elem) for elem in root.iter() if elem.attrib.get(x_ns)
        )
        sizes = set()
        for btn_name in ("TopButton", "RightButton", "BottomButton", "LeftButton"):
            elem = by_name[btn_name]
            sizes.add((elem.attrib.get("Width"), elem.attrib.get("Height")))
        self.assertEqual(len(sizes), 1, "Directional buttons must have identical Width and Height: {}".format(sizes))
        self.assertNotIn((None, None), sizes)


if __name__ == "__main__":
    unittest.main()
