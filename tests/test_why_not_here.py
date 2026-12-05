# -*- coding: utf-8 -*-
"""Comprehensive standalone unit tests for Why Not Here? (v0.5.0)."""

import ast
import os
import sys
import unittest
import xml.etree.ElementTree as ET


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from WhyNotHere import diagnostics as diag  # noqa: E402
from WhyNotHere import fixes  # noqa: E402
from WhyNotHere import models  # noqa: E402
from WhyNotHere import revit_utils as ru  # noqa: E402


# -----------------------------------------------------------------------------
# Lightweight Revit API Mocks for WhyNotHere Diagnostics & Fixes
# -----------------------------------------------------------------------------

class FakeId(object):
    def __init__(self, val):
        self.Value = int(val)

    def __eq__(self, other):
        return isinstance(other, FakeId) and self.Value == other.Value

    def __hash__(self):
        return hash(self.Value)


class FakeXYZ(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


class FakeTransform(object):
    def __init__(self, offset=(0.0, 0.0, 0.0)):
        self._offset = offset

    @property
    def Inverse(self):
        return FakeTransform((-self._offset[0], -self._offset[1], -self._offset[2]))

    def OfPoint(self, pt):
        return FakeXYZ(pt.X + self._offset[0], pt.Y + self._offset[1], pt.Z + self._offset[2])


class FakeBox(object):
    def __init__(self, min_xyz, max_xyz, transform=None):
        self.Min = FakeXYZ(*min_xyz)
        self.Max = FakeXYZ(*max_xyz)
        self.Transform = transform or FakeTransform()


class FakeParam(object):
    def __init__(self, int_val=None, dbl_val=None, eid_val=None, str_val=None, val_str=None, has_value=True, read_only=False):
        self._int = int_val
        self._dbl = dbl_val
        self._eid = eid_val
        self._str = str_val
        self._val_str = val_str
        self.HasValue = has_value
        self.IsReadOnly = read_only

    def AsInteger(self):
        return self._int

    def AsDouble(self):
        return self._dbl

    def AsElementId(self):
        return self._eid

    def AsString(self):
        return self._str

    def AsValueString(self):
        return self._val_str

    def Set(self, val):
        if self.IsReadOnly:
            raise RuntimeError("Read-only parameter")
        self._dbl = float(val)
        return True


class FakeCategory(object):
    def __init__(self, name, cat_id=-2000011, cat_type="Model"):
        self.Name = name
        self.Id = FakeId(cat_id)
        self.CategoryType = cat_type
        self.Parent = None


class FakeLevel(object):
    def __init__(self, eid, name, elevation):
        self.Id = FakeId(eid)
        self.Name = name
        self.Elevation = float(elevation)


class FakeViewRange(object):
    def __init__(self, planes):
        """planes: dict[plane_key -> (level_id_int, offset_feet)]"""
        self._planes = dict(planes)

    def GetLevelId(self, plane):
        lid, _ = self._planes.get(plane, (-1, 0.0))
        return FakeId(lid)

    def GetOffset(self, plane):
        _, off = self._planes.get(plane, (-1, 0.0))
        return float(off)

    def SetOffset(self, plane, new_offset):
        lid, _ = self._planes.get(plane, (-1, 0.0))
        self._planes[plane] = (lid, float(new_offset))


class FakeWorkset(object):
    def __init__(self, ws_id, name, is_open=True):
        self.Id = FakeId(ws_id)
        self.Name = name
        self.IsOpen = is_open


class FakeWorksetTable(object):
    def __init__(self, worksets):
        self._map = dict((ws.Id.Value, ws) for ws in worksets)

    def GetWorkset(self, ws_id):
        return self._map.get(ws_id.Value)


class FakeDefaultWsVis(object):
    def __init__(self, visible_map):
        self._visible_map = visible_map

    def IsWorksetVisible(self, ws_id):
        return self._visible_map.get(ws_id.Value, True)


class FakePhaseFilter(object):
    def __init__(self, eid, name, presentations):
        self.Id = FakeId(eid)
        self.Name = name
        self._pres = presentations

    def GetPhaseStatusPresentation(self, status):
        return self._pres.get(status, "ShowByCategory")


class FakeDesignOption(object):
    def __init__(self, eid, name, is_primary):
        self.Id = FakeId(eid)
        self.Name = name
        self.IsPrimary = is_primary


class FakeElement(object):
    def __init__(self, eid, category, bbox=None, params=None, workset_id=1, phase_status=None, owner_view_id=-1, has_parts=False):
        self.Id = FakeId(eid)
        self.Category = category
        self._bbox = bbox
        self._params = params or {}
        self.WorksetId = FakeId(workset_id)
        self._phase_status = phase_status
        self.OwnerViewId = FakeId(owner_view_id)
        self.HasAssociatedParts = has_parts
        self.IsValidObject = True
        self.Document = None
        self.Location = None
        self._hidden_in_views = set()

    def get_BoundingBox(self, view):
        return self._bbox

    def get_Parameter(self, bip):
        return self._params.get(bip)

    def GetPhaseStatus(self, phase_id):
        return self._phase_status

    def IsHidden(self, view):
        return view.Id.Value in self._hidden_in_views


class FakeView(object):
    def __init__(
        self,
        eid,
        name,
        view_type,
        crop_active=False,
        crop_box=None,
        section_box_active=False,
        section_box=None,
        view_range=None,
        params=None,
        ws_vis=None,
        parts_vis="ShowOriginalOnly",
        scale=100,
        template_id=-1,
        are_model_hidden=False,
        are_annot_hidden=False,
    ):
        self.Id = FakeId(eid)
        self.Name = name
        self.ViewType = view_type
        self.IsTemplate = False
        self.CanBePrinted = True
        self.CropBoxActive = crop_active
        self.CropBox = crop_box
        self.IsSectionBoxActive = section_box_active
        self._section_box = section_box
        self._view_range = view_range
        self._params = params or {}
        self._ws_vis = ws_vis or {}
        self.PartsVisibility = parts_vis
        self.Scale = scale
        self.ViewTemplateId = FakeId(template_id)
        self.AreModelCategoriesHidden = are_model_hidden
        self.AreAnnotationCategoriesHidden = are_annot_hidden
        self.IsValidObject = True
        self._hidden_cats = set()

    def GetViewRange(self):
        return self._view_range

    def GetSectionBox(self):
        return self._section_box

    def SetSectionBox(self, box):
        self._section_box = box

    def get_Parameter(self, bip):
        return self._params.get(bip)

    def LookupParameter(self, name):
        return self._params.get(name)

    def GetWorksetVisibility(self, ws_id):
        return self._ws_vis.get(ws_id.Value, "UseGlobalSetting")

    def SetWorksetVisibility(self, ws_id, vis):
        self._ws_vis[ws_id.Value] = vis

    def GetCategoryHidden(self, cat_id):
        return cat_id.Value in self._hidden_cats

    def SetCategoryHidden(self, cat_id, hidden):
        if hidden:
            self._hidden_cats.add(cat_id.Value)
        else:
            self._hidden_cats.discard(cat_id.Value)

    def IsTemporaryHideIsolateActive(self):
        return False


class FakeViewTemplate(object):
    def __init__(self, eid, name, non_controlled_ids=None):
        self.Id = FakeId(eid)
        self.Name = name
        self.IsTemplate = True
        self._non_controlled = [FakeId(v) for v in (non_controlled_ids or [])]

    def GetNonControlledTemplateParameterIds(self):
        return list(self._non_controlled)


class FakeDoc(object):
    def __init__(self, elements=None, is_workshared=False, worksets=None, default_ws_vis=None):
        self._elements = {}
        for el in (elements or []):
            self._elements[el.Id.Value] = el
        self.IsWorkshared = is_workshared
        self._ws_table = FakeWorksetTable(worksets or [])
        self._default_ws_vis = FakeDefaultWsVis(default_ws_vis or {})
        self.IsValidObject = True
        self.IsModifiable = False
        self.IsReadOnly = False

    def GetElement(self, eid):
        if eid is None:
            return None
        return self._elements.get(eid.Value)

    def GetWorksetTable(self):
        return self._ws_table

    def GetWorksetDefaultVisibilitySettings(self):
        return self._default_ws_vis


# -----------------------------------------------------------------------------
# Test Cases
# -----------------------------------------------------------------------------

class TestWhyNotHerePhase1Bugs(unittest.TestCase):
    def test_viewplan_cropbox_ignores_z_axis(self):
        """Regression test: ViewPlan CropBox Z must NOT cause false positive Outside Crop."""
        doc = FakeDoc()
        el = FakeElement(10, FakeCategory("Walls"), bbox=FakeBox((2, 2, 50), (4, 4, 60)))
        target = models.ElementTarget(doc, el)
        # ViewPlan crop box has Z=[-1, 0], completely different from element Z=[50, 60], but XY overlaps!
        view = FakeView(
            100, "Level 2 Plan", models.ViewType.FloorPlan,
            crop_active=True,
            crop_box=FakeBox((0, 0, -1), (10, 10, 0)),
        )
        results = diag.check_crop_or_section_box(doc, target, view)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].group, "passed")

    def test_section_behind_cut_vs_beyond_far_clip(self):
        """Section views distinguish Behind Cut Plane (no auto-fix) vs Beyond Far Clip (Far Clip fix)."""
        doc = FakeDoc()
        # Section crop box in view space: X=[0,10], Y=[0,10], Z=[-20, 0] (cut plane at Z=0, far clip at -20)
        crop = FakeBox((0, 0, -20), (10, 10, 0))
        view = FakeView(101, "Section 1", models.ViewType.Section, crop_active=True, crop_box=crop)

        # Case 1: Element strictly behind cut plane (Z = [5, 8] > 0)
        el_behind = FakeElement(11, FakeCategory("Walls"), bbox=FakeBox((2, 2, 5), (4, 4, 8)))
        res_behind = diag.check_crop_or_section_box(doc, models.ElementTarget(doc, el_behind), view)
        confirmed_titles = [r.title for r in res_behind if r.group == "confirmed"]
        self.assertTrue(any("behind" in t.lower() for t in confirmed_titles))
        behind_item = [r for r in res_behind if r.check_key == "section_behind_cut"][0]
        self.assertIsNone(behind_item.action_name)

        # Case 2: Element beyond far clip (Z = [-35, -25] < -20)
        el_far = FakeElement(12, FakeCategory("Walls"), bbox=FakeBox((2, 2, -35), (4, 4, -25)))
        res_far = diag.check_crop_or_section_box(doc, models.ElementTarget(doc, el_far), view)
        far_items = [r for r in res_far if r.check_key == "section_far_clip"]
        self.assertEqual(len(far_items), 1)
        self.assertEqual(far_items[0].group, "confirmed")

    def test_view3d_checks_both_section_box_and_crop_box(self):
        """Regression test: 3D view with active Section Box must STILL check CropBoxActive."""
        doc = FakeDoc()
        # Element is inside Section Box (0..10), but outside 2D Crop Box (20..30)
        el = FakeElement(13, FakeCategory("Walls"), bbox=FakeBox((2, 2, 2), (4, 4, 4)))
        view = FakeView(
            102, "{3D}", models.ViewType.ThreeD,
            section_box_active=True,
            section_box=FakeBox((0, 0, 0), (10, 10, 10)),
            crop_active=True,
            crop_box=FakeBox((20, 20, -10), (30, 30, 10)),
        )
        results = diag.check_crop_or_section_box(doc, models.ElementTarget(doc, el), view)
        keys = dict((r.check_key, r.group) for r in results)
        self.assertEqual(keys.get("section_box_3d"), "passed")
        self.assertEqual(keys.get("crop_region_2d"), "confirmed")

    def test_view3d_outside_section_box_offers_expand_fix(self):
        doc = FakeDoc()
        el = FakeElement(14, FakeCategory("Walls"), bbox=FakeBox((50, 50, 50), (55, 55, 55)))
        view = FakeView(
            103, "{3D}", models.ViewType.ThreeD,
            section_box_active=True,
            section_box=FakeBox((0, 0, 0), (10, 10, 10)),
        )
        results = diag.check_crop_or_section_box(doc, models.ElementTarget(doc, el), view)
        sec_item = [r for r in results if r.check_key == "section_box_3d"][0]
        self.assertEqual(sec_item.group, "confirmed")
        self.assertEqual(sec_item.action_name, models.ACTION_EXPAND_SECTION_BOX)

    def test_plan_view_range_unlimited_view_depth_no_false_positive(self):
        """Regression test: Unlimited ViewDepth (-3) must NOT report Outside View Range for elements below Bottom."""
        lvl1 = FakeLevel(200, "Level 1", 10.0)
        doc = FakeDoc(elements=[lvl1])
        vr = FakeViewRange({
            "TopClipPlane": (200, 8.0),      # 18.0
            "CutPlane": (200, 4.0),          # 14.0
            "BottomClipPlane": (200, 0.0),   # 10.0
            "ViewDepthPlane": (-3, 0.0),     # Unlimited!
        })
        # Element sits at Z=[2.0, 5.0] -> below Bottom (10.0), but ViewDepth is Unlimited!
        el = FakeElement(15, FakeCategory("Walls"), bbox=FakeBox((0, 0, 2.0), (5, 5, 5.0)))
        view = FakeView(104, "Level 1 Plan", models.ViewType.FloorPlan, view_range=vr)
        res = diag.check_plan_view_range(doc, models.ElementTarget(doc, el), view)
        self.assertEqual(res.group, "passed")

    def test_ceiling_plan_rcp_below_cut_plane_is_blocked(self):
        """RCP looks UP from Cut Plane: element below Cut Plane must be confirmed Outside view range."""
        lvl1 = FakeLevel(201, "Level 1", 0.0)
        doc = FakeDoc(elements=[lvl1])
        vr = FakeViewRange({
            "TopClipPlane": (201, 12.0),
            "CutPlane": (201, 7.5),
            "BottomClipPlane": (201, 0.0),
            "ViewDepthPlane": (201, 12.0),
        })
        # Element sits on the floor Z=[0.0, 3.0] -> below RCP Cut Plane (7.5)
        el = FakeElement(16, FakeCategory("Furniture"), bbox=FakeBox((0, 0, 0.0), (2, 2, 3.0)))
        view = FakeView(105, "Level 1 RCP", models.ViewType.CeilingPlan, view_range=vr)
        res = diag.check_plan_view_range(doc, models.ElementTarget(doc, el), view)
        self.assertEqual(res.group, "confirmed")
        self.assertEqual(res.action_name, models.ACTION_ADJUST_VIEW_RANGE)
        self.assertEqual(res.action_data.get("direction"), "lower_rcp_cut")

    def test_workset_records_previous_visibility_for_accurate_undo(self):
        """Regression test: Workset hidden by Global Default must save UseGlobalSetting for Undo."""
        ws = FakeWorkset(5, "MEP_Hidden", is_open=True)
        doc = FakeDoc(is_workshared=True, worksets=[ws], default_ws_vis={5: False})
        el = FakeElement(17, FakeCategory("Ducts"), workset_id=5)
        view = FakeView(106, "Floor Plan", models.ViewType.FloorPlan, ws_vis={5: "UseGlobalSetting"})

        res = diag.check_workset(doc, el, view)
        self.assertEqual(res.group, "confirmed")
        self.assertEqual(res.action_name, models.ACTION_SHOW_WORKSET)
        self.assertIsInstance(res.action_data, dict)
        self.assertEqual(res.action_data["previous_visibility"], "UseGlobalSetting")


class TestWhyNotHerePhase2Diagnostics(unittest.TestCase):
    def test_master_category_toggle_detected(self):
        doc = FakeDoc()
        el = FakeElement(20, FakeCategory("Walls", cat_type="Model"))
        view = FakeView(110, "Plan", models.ViewType.FloorPlan, are_model_hidden=True)
        res = diag.check_master_category_visibility(doc, models.ElementTarget(doc, el), view)
        self.assertEqual(res.group, "confirmed")
        self.assertEqual(res.action_name, models.ACTION_SHOW_MASTER_CATEGORY)
        self.assertEqual(res.action_data["property"], "AreModelCategoriesHidden")

    def test_structural_view_hides_non_bearing_wall(self):
        old_get_bip = diag.get_built_in_parameter
        try:
            diag.get_built_in_parameter = lambda name: name
            el = FakeElement(
                21,
                FakeCategory("Walls"),
                params={"WALL_STRUCTURAL_SIGNIFICANT": FakeParam(int_val=0)},
            )
            view = FakeView(
                111,
                "Struct Plan",
                models.ViewType.EngineeringPlan,
                params={"Discipline": FakeParam(val_str="Structural")},
            )
            res = diag.check_structural_wall_discipline(models.ElementTarget(FakeDoc(), el), view)
            self.assertEqual(res.group, "confirmed")
            self.assertIn("Non-structural wall", res.title)
        finally:
            diag.get_built_in_parameter = old_get_bip

    def test_parts_visibility_original_vs_parts(self):
        doc = FakeDoc()
        el_orig = FakeElement(22, FakeCategory("Walls"), has_parts=True)
        view_parts_only = FakeView(112, "Parts Plan", models.ViewType.FloorPlan, parts_vis="ShowPartsOnly")
        res1 = diag.check_parts_visibility(models.ElementTarget(doc, el_orig), view_parts_only)
        self.assertEqual(res1.group, "confirmed")
        self.assertIn("Parts only", res1.title)

        el_part = FakeElement(23, FakeCategory("Parts"))
        view_orig_only = FakeView(113, "Orig Plan", models.ViewType.FloorPlan, parts_vis="ShowOriginalOnly")
        res2 = diag.check_parts_visibility(models.ElementTarget(doc, el_part), view_orig_only)
        self.assertEqual(res2.group, "confirmed")
        self.assertIn("Part hidden", res2.title)

    def test_view_scale_coarser_than_hides_marker(self):
        old_get_bip = diag.get_built_in_parameter
        try:
            diag.get_built_in_parameter = lambda name: name
            el = FakeElement(
                24,
                FakeCategory("Sections"),
                params={"SECTION_COARSER_SCALE_PULLDOWN_METRIC": FakeParam(int_val=100)},
            )
            view_coarse = FakeView(114, "Site 1:200", models.ViewType.FloorPlan, scale=200)
            res = diag.check_view_scale(models.ElementTarget(FakeDoc(), el), view_coarse)
            self.assertEqual(res.group, "confirmed")
            self.assertIn("1:100", res.title)

            view_fine = FakeView(115, "Detail 1:50", models.ViewType.FloorPlan, scale=50)
            res_ok = diag.check_view_scale(models.ElementTarget(FakeDoc(), el), view_fine)
            self.assertEqual(res_ok.group, "passed")
        finally:
            diag.get_built_in_parameter = old_get_bip

    def test_non_mep_above_cut_in_floor_plan_flagged_possible(self):
        lvl1 = FakeLevel(202, "Level 1", 0.0)
        doc = FakeDoc(elements=[lvl1])
        vr = FakeViewRange({
            "TopClipPlane": (202, 10.0),
            "CutPlane": (202, 4.0),
            "BottomClipPlane": (202, 0.0),
            "ViewDepthPlane": (202, 0.0),
        })
        # Non-MEP beam/furniture sitting completely between Cut (4.0) and Top (10.0)
        el = FakeElement(25, FakeCategory("Furniture"), bbox=FakeBox((0, 0, 6.0), (2, 2, 8.0)))
        view = FakeView(116, "Level 1", models.ViewType.FloorPlan, view_range=vr)
        res = diag.check_plan_view_range(doc, models.ElementTarget(doc, el), view)
        self.assertEqual(res.group, "possible")
        self.assertEqual(res.check_key, "view_range_above_cut")

    def test_phase_filter_dont_show_confirmed(self):
        old_get_bip = diag.get_built_in_parameter
        try:
            diag.get_built_in_parameter = lambda name: name
            pf = FakePhaseFilter(301, "Show New Only", {"Existing": "DontShow", "New": "ShowByCategory"})
            doc = FakeDoc(elements=[pf])
            el = FakeElement(
                26,
                FakeCategory("Walls"),
                params={"PHASE_CREATED": FakeParam(eid_val=FakeId(1)), "PHASE_DEMOLISHED": FakeParam(eid_val=FakeId(-1))},
                phase_status="Existing",
            )
            view = FakeView(
                117,
                "New Construction Plan",
                models.ViewType.FloorPlan,
                params={"VIEW_PHASE": FakeParam(eid_val=FakeId(2)), "VIEW_PHASE_FILTER": FakeParam(eid_val=FakeId(301))},
            )
            res = diag.check_phase(doc, el, view)
            self.assertEqual(res.group, "confirmed")
            self.assertIn("Phase Filter", res.title)
        finally:
            diag.get_built_in_parameter = old_get_bip

    def test_classify_vertical_position_handles_unlimited_top(self):
        case = diag.classify_vertical_position(
            min_z=6.0, max_z=8.0, cut_z=4.0, top_z=None, bottom_z=0.0, view_depth_z=0.0, tolerance=0.01
        )
        self.assertEqual(case, "entirely_above_cut_inside_top")


class TestWhyNotHerePhase3HelpersAndUI(unittest.TestCase):
    def test_merge_results_preserves_undo_history_until_reappears(self):
        fixed_item = models.CheckResult("confirmed", "Hidden category", "desc", check_key="cat:1")
        fixed_item.fixed = True
        history = {"cat:1": fixed_item}

        # Recheck shows cat:1 now passed -> keep fixed_item (with Undo) instead of passed duplicate
        rechecked = [
            models.CheckResult("passed", "Category is visible", "ok", check_key="cat:1"),
            models.CheckResult("passed", "Inside view range", "ok", check_key="view_range"),
        ]
        merged = diag.merge_results_with_fixed_history(rechecked, history)
        self.assertEqual(len(merged), 2)
        self.assertTrue(merged[0].fixed)

        # If blocker reappears as confirmed, drop from fixed_history
        rechecked_reappeared = [
            models.CheckResult("confirmed", "Hidden category", "still hidden", check_key="cat:1"),
        ]
        merged2 = diag.merge_results_with_fixed_history(rechecked_reappeared, history)
        self.assertEqual(len(history), 0)
        self.assertEqual(len(merged2), 1)
        self.assertFalse(merged2[0].fixed)

    def test_format_report_markdown_contains_sections(self):
        el = FakeElement(42, FakeCategory("Doors"))
        target = models.ElementTarget(FakeDoc(), el)
        report = models.AnalysisReport(
            results=[
                models.CheckResult("confirmed", "Hidden category", "Doors hidden", evidence="Category: Doors"),
                models.CheckResult("possible", "Plan Region", "Overlap"),
                models.CheckResult("passed", "Inside view range", "OK"),
            ],
            template_name="ARCH_PLAN",
            actual_visibility=False,
        )
        md = diag.format_report_markdown(target, "Level 1", report)
        self.assertIn("Doors - ID 42", md)
        self.assertIn("ARCH_PLAN", md)
        self.assertIn("NOT present in target view", md)
        self.assertIn("Confirmed Blockers (1)", md)
        self.assertIn("Possible Issues (1)", md)
        self.assertIn("Passed Checks (1)", md)

    def test_view_choice_tags_and_grouping(self):
        detail_view = FakeView(300, "Wall Section Callout", models.ViewType.Detail)
        choice = models.ViewChoice(detail_view, is_active=True, is_open=True, sheet_number="A101", has_template=True)
        self.assertEqual(choice.type_group, "Details & Callouts")
        self.assertIn("Active", choice.display_name)
        self.assertIn("Sheet A101", choice.display_name)
        self.assertIn("Template", choice.display_name)

    def test_xaml_white_background_and_all_controls_and_resources(self):
        xaml_path = os.path.join(
            REPO_ROOT, "KTool.tab", "Analysis.panel", "WhyNotHere.pushbutton", "WhyNotHere.xaml"
        )
        tree = ET.parse(xaml_path)
        root = tree.getroot()

        # Verify pure white background as requested by user
        self.assertEqual(root.attrib.get("Background", "").upper(), "#FFFFFF")

        names = set()
        resource_keys = set()
        for elem in root.iter():
            for attr_key, attr_val in elem.attrib.items():
                if attr_key.endswith("Name"):
                    names.add(attr_val)
                if attr_key.endswith("Key"):
                    resource_keys.add(attr_val)

        # Verify all required theme resource keys exist
        for req_key in models.REQUIRED_RESOURCE_KEYS:
            self.assertIn(req_key, resource_keys, "Missing XAML resource key: " + req_key)

        # Verify all expected UI control x:Names exist
        expected_controls = {
            "BtnPickElement",
            "BtnPickLinked",
            "BtnUseSelection",
            "TxtElementId",
            "BtnFindId",
            "TxtElementTitle",
            "TxtElementSubtitle",
            "PanelHeaderTarget",
            "TxtHeaderTargetView",
            "InputPanel",
            "BtnRefreshViews",
            "TxtSearch",
            "BtnClearSearch",
            "ComboViewType",
            "ChkOpenViewsOnly",
            "TxtViewMatchCount",
            "ListViews",
            "TxtTargetSummary",
            "ResultsPanel",
            "BadgeResultMarker",
            "TxtResultMarker",
            "TxtBlockerCount",
            "PanelPossibleSummary",
            "BadgePossibleMarker",
            "TxtPossibleSummaryMarker",
            "TxtPossibleSummary",
            "BtnFixAll",
            "BtnCopyReport",
            "BorderActualVisBanner",
            "TxtActualVisBanner",
            "BorderTemplateBanner",
            "TxtTemplateBanner",
            "PanelConfirmed",
            "BorderPossibleIssues",
            "BtnPossibleToggle",
            "TxtPossibleCount",
            "TxtPossibleChevron",
            "PanelPossibleItems",
            "BtnPassedToggle",
            "TxtPassedCount",
            "TxtPassedChevron",
            "PanelPassedItems",
            "TxtStatus",
            "BtnBack",
            "BtnOpenView",
            "BtnCancel",
            "BtnAnalyze",
            "BtnRecheck",
            "BtnClose",
        }
        missing = expected_controls - names
        self.assertFalse(missing, "Missing XAML controls: {0}".format(sorted(missing)))

    def test_script_opens_ui_without_blocking_pick(self):
        """Ensure script.py does NOT call pick_host_element_target on startup."""
        script_path = os.path.join(
            REPO_ROOT, "KTool.tab", "Analysis.panel", "WhyNotHere.pushbutton", "script.py"
        )
        with open(script_path, "r") as fh:
            src = fh.read()
        self.assertNotIn("get_initial_element_target", src)
        self.assertNotIn("pick_host_element_target", src)
        self.assertIn("WhyNotHereWindow", src)

    def test_ironpython27_ast_compatibility(self):
        """Ensure all WhyNotHere Python modules avoid Python 3-only syntax."""
        py_files = [
            os.path.join(LIB_DIR, "WhyNotHere", "__init__.py"),
            os.path.join(LIB_DIR, "WhyNotHere", "models.py"),
            os.path.join(LIB_DIR, "WhyNotHere", "revit_utils.py"),
            os.path.join(LIB_DIR, "WhyNotHere", "diagnostics.py"),
            os.path.join(LIB_DIR, "WhyNotHere", "fixes.py"),
            os.path.join(LIB_DIR, "WhyNotHere", "ui.py"),
            os.path.join(REPO_ROOT, "KTool.tab", "Analysis.panel", "WhyNotHere.pushbutton", "script.py"),
        ]
        forbidden_nodes = tuple(
            node_cls for node_cls in (
                getattr(ast, "JoinedStr", None),
                getattr(ast, "FormattedValue", None),
                getattr(ast, "AnnAssign", None),
                getattr(ast, "AsyncFunctionDef", None),
                getattr(ast, "Await", None),
                getattr(ast, "NamedExpr", None),
            ) if node_cls is not None
        )
        for path in py_files:
            self.assertTrue(os.path.isfile(path), "Missing file: " + path)
            with open(path, "r") as fh:
                tree = ast.parse(fh.read(), filename=path)
            for node in ast.walk(tree):
                self.assertNotIsInstance(
                    node, forbidden_nodes,
                    "Python 3-only syntax {0} found in {1}".format(type(node).__name__, path)
                )
                if isinstance(node, ast.FunctionDef):
                    self.assertIsNone(node.returns, "Return annotation in " + path)
                    for arg in node.args.args:
                        self.assertIsNone(arg.annotation, "Arg annotation in " + path)


if __name__ == "__main__":
    unittest.main()
