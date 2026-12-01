# -*- coding: utf-8 -*-
"""Comprehensive Revit 2024 QA/QC unit & integration test suite for Host Inspector V3."""

import ast
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
HOST_INSPECTOR_PB_DIR = os.path.join(
    REPO_ROOT,
    "KTool.tab",
    "Analysis.panel",
    "HostInspector.pushbutton",
)

for p in (LIB_DIR, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from Models.host_relationship_models import (
    HOSTING_FACE_BASED,
    HOSTING_INPLACE,
    HOSTING_LEVEL_BASED,
    HOSTING_REQUIRED,
    HOSTING_WORKPLANE_BASED,
    REL_DIRECT_HOST,
    REL_FACE_HOST,
    REL_NESTED_COMPONENT,
    REL_WORKPLANE_REF,
    SCOPE_ENTIRE_PROJECT,
    SCOPE_SELECTION,
)
from Models.host_validation_models import (
    CONSISTENCY_IGNORED,
    CONSISTENCY_NORMAL,
    CONSISTENCY_WARNING,
    RULE_01_MISSING_HOST,
    RULE_02_INVALID_HOST_REF,
    RULE_03_UNEXPECTED_HOST_CAT,
    RULE_04_HOST_CONSISTENCY,
    RULE_05_HOST_DEPENDENCY,
    RULE_06_DUPLICATE_REL,
    RULE_07_UNSUPPORTED_REL,
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_NOT_EVALUATED,
    SEVERITY_WARNING,
)
from Service.host_relationship_service import get_host_element_v1_compat
from ViewModels.host_inspector_viewmodel import HostInspectorViewModel
from tests.mock_revit_api import (
    MockCategory,
    MockDB,
    MockDocument,
    MockElement,
    MockElementId,
    MockElementType,
    MockUIDocument,
)


class MockHostFaceRef(object):
    """Simulates Autodesk.Revit.DB.Reference returned by FamilyInstance.HostFace."""

    def __init__(self, element_id_val, linked_element_id_val=-1):
        self.ElementId = MockElementId(element_id_val)
        self.LinkedElementId = MockElementId(linked_element_id_val)


class MockFamily(MockElement):
    """Simulates Autodesk.Revit.DB.Family with FamilyPlacementType and HostingBehavior."""

    def __init__(
        self,
        fam_id,
        name,
        category_name,
        placement_type="OneLevelBasedHosted",
        hosting_behavior_code=1,
        is_in_place=False,
    ):
        super(MockFamily, self).__init__(fam_id, name, category_name)
        self.FamilyPlacementType = placement_type
        self.HostingBehaviorCode = hosting_behavior_code
        self.IsInPlace = is_in_place


class MockFamilySymbol(MockElementType):
    """Simulates Autodesk.Revit.DB.FamilySymbol linked to a MockFamily."""

    def __init__(self, sym_id, type_name, category_name, family):
        super(MockFamilySymbol, self).__init__(
            elem_id=sym_id,
            name=type_name,
            category_name=category_name,
            family_name=family.Name if family else "",
        )
        self.Family = family


class MockFamilyInstance(MockElement):
    """Simulates Autodesk.Revit.DB.FamilyInstance in Revit 2024."""

    def __init__(
        self,
        elem_id,
        name,
        category_name,
        symbol,
        level_id=-1,
        host=None,
        host_face=None,
        host_id_override=None,
        super_component=None,
        host_param_text="",
    ):
        super(MockFamilyInstance, self).__init__(
            elem_id=elem_id,
            name=name,
            category_name=category_name,
            type_id=symbol.Id.Value if symbol else -1,
            family_name=symbol.FamilyName if symbol else "",
        )
        self.Symbol = symbol
        self.LevelId = MockElementId(level_id)
        self.Host = host
        self.HostFace = host_face
        if host_id_override is not None:
            self.HostId = MockElementId(host_id_override)
        self.SuperComponent = super_component
        self.HostParameterText = host_param_text


class MockFilteredElementCollector(object):
    """Simulates FilteredElementCollector(doc) for read-only model collection."""

    def __init__(self, doc, view_id=None):
        self._doc = doc
        self._view_id = view_id
        self._not_type = False

    def WhereElementIsNotElementType(self):
        self._not_type = True
        return self

    def ToElements(self):
        elems = list(self._doc._elements.values())
        if self._not_type:
            elems = [
                e for e in elems if not getattr(e, "IsElementType", False)
            ]
        return elems

    def __iter__(self):
        return iter(self.ToElements())


class MockHostDB(MockDB):
    """Extended Revit 2024 DB mock supporting FamilyInstance & FilteredElementCollector."""

    FamilyInstance = MockFamilyInstance
    FilteredElementCollector = MockFilteredElementCollector


class _TrackableSelectionUIDoc(MockUIDocument):
    """Extends MockUIDocument with SetElementIds and ShowElements tracking."""

    def __init__(self, doc, selected_ids=None):
        super(_TrackableSelectionUIDoc, self).__init__(doc, selected_ids)
        self.shown_ids = []
        self.Selection.SetElementIds = self._set_element_ids

    def _set_element_ids(self, id_list):
        self.Selection._ids = list(id_list)

    def ShowElements(self, id_list):
        self.shown_ids = list(id_list)


class HostInspectorV3TestSuite(unittest.TestCase):
    """Tests all 6 major features and all 10 required Revit 2024 QA/QC scenarios."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="host_inspector_v3_test_")
        self.doc = MockDocument()
        self.doc.Title = "Revit2024_QAQC_SampleModel"

        # Register Levels and Reference Plane
        self.lvl1 = self.doc.register(MockElement(100, "Level 01", "Levels"))
        self.lvl2 = self.doc.register(MockElement(101, "Level 02", "Levels"))
        self.ref_plane = self.doc.register(
            MockElement(150, "Ceiling Grid Ref Plane", "Reference Planes")
        )

        # Register Host Elements (Wall, Ceiling, Floor)
        self.wall_type = self.doc.register(
            MockElementType(9001, "Generic - 200mm", "Walls", "Basic Wall")
        )
        self.wall_1 = self.doc.register(
            MockElement(10001, "Generic - 200mm", "Walls", type_id=9001, family_name="Basic Wall")
        )
        self.wall_1.LevelId = MockElementId(100)

        self.ceiling_type = self.doc.register(
            MockElementType(9002, "600x600 Grid", "Ceilings", "Compound Ceiling")
        )
        self.ceiling_1 = self.doc.register(
            MockElement(10002, "600x600 Grid", "Ceilings", type_id=9002, family_name="Compound Ceiling")
        )
        self.ceiling_1.LevelId = MockElementId(100)

        self.floor_type = self.doc.register(
            MockElementType(9003, "Concrete 250mm", "Floors", "Floor")
        )
        self.floor_1 = self.doc.register(
            MockElement(10003, "Concrete 250mm", "Floors", type_id=9003, family_name="Floor")
        )
        self.floor_1.LevelId = MockElementId(100)

        # Reusable Families & Symbols covering every Revit placement type
        self.fam_door = MockFamily(5001, "Single Flush", "Doors", "OneLevelBasedHosted", hosting_behavior_code=1)
        self.sym_door = self.doc.register(MockFamilySymbol(6001, "900 x 2100mm", "Doors", self.fam_door))

        self.fam_win = MockFamily(5002, "Fixed Casement", "Windows", "OneLevelBasedHosted", hosting_behavior_code=1)
        self.sym_win = self.doc.register(MockFamilySymbol(6002, "1200 x 1500mm", "Windows", self.fam_win))

        self.fam_light = MockFamily(5003, "Troffer LED", "Lighting Fixtures", "OneLevelBasedHosted", hosting_behavior_code=3)
        self.sym_light = self.doc.register(MockFamilySymbol(6003, "600x600 40W", "Lighting Fixtures", self.fam_light))

        self.fam_face_gm = MockFamily(5004, "Floor Box", "Generic Models", "WorkPlaneBased", hosting_behavior_code=5)
        self.sym_face_gm = self.doc.register(MockFamilySymbol(6004, "Recessed Power Box", "Generic Models", self.fam_face_gm))

        self.fam_wp = MockFamily(5005, "WorkPlane Sign", "Generic Models", "WorkPlaneBased", hosting_behavior_code=0)
        self.sym_wp = self.doc.register(MockFamilySymbol(6005, "Exit Plaque", "Generic Models", self.fam_wp))

        self.fam_lvl = MockFamily(5006, "Office Desk", "Furniture", "OneLevelBased", hosting_behavior_code=0)
        self.sym_lvl = self.doc.register(MockFamilySymbol(6006, "1600x800 Desk", "Furniture", self.fam_lvl))

        self.fam_unhosted_gm = MockFamily(5007, "Skid Frame", "Generic Models", "Adaptive", hosting_behavior_code=0)
        self.sym_unhosted_gm = self.doc.register(MockFamilySymbol(6007, "Modular Skid", "Generic Models", self.fam_unhosted_gm))

        self.fam_inplace = MockFamily(5008, "Custom Reception", "Casework", "OneLevelBased", hosting_behavior_code=0, is_in_place=True)
        self.sym_inplace = self.doc.register(MockFamilySymbol(6008, "Custom Reception", "Casework", self.fam_inplace))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _create_vm(self, selected_ids=None):
        uidoc = _TrackableSelectionUIDoc(self.doc, selected_ids=selected_ids)
        vm = HostInspectorViewModel(doc=self.doc, uidoc=uidoc, db_module=MockHostDB)
        # Isolate from any user APPDATA config during tests
        vm.config.clear_ignored_exceptions()
        return vm, uidoc

    def test_01_standard_hosted_tree_and_no_duplicates(self):
        """Cases 1, 2, 3, 4, 9: Wall->Doors/Window, Ceiling->Lights, Floor->Face-Based Generic Model."""
        # Wall 10001 hosts 2 Doors and 1 Window (also has HostFace pointing to same Wall -> must NOT duplicate!)
        d1 = self.doc.register(
            MockFamilyInstance(
                20001, "900 x 2100mm", "Doors", self.sym_door, level_id=100,
                host=self.wall_1, host_face=MockHostFaceRef(10001),
            )
        )
        d2 = self.doc.register(
            MockFamilyInstance(20002, "900 x 2100mm", "Doors", self.sym_door, level_id=100, host=self.wall_1)
        )
        w1 = self.doc.register(
            MockFamilyInstance(20003, "1200 x 1500mm", "Windows", self.sym_win, level_id=100, host=self.wall_1)
        )
        # Nested shared component inside Door 20001 (multi-level tree: Wall -> Door -> Vision Louver)
        nested_gm = self.doc.register(
            MockFamilyInstance(
                20099, "Vision Louver", "Generic Models", self.sym_wp, level_id=100, super_component=d1
            )
        )

        # Ceiling 10002 hosts 2 Lighting Fixtures
        l1 = self.doc.register(
            MockFamilyInstance(30001, "600x600 40W", "Lighting Fixtures", self.sym_light, level_id=100, host=self.ceiling_1)
        )
        l2 = self.doc.register(
            MockFamilyInstance(30002, "600x600 40W", "Lighting Fixtures", self.sym_light, level_id=100, host=self.ceiling_1)
        )

        # Floor 10003 hosts Face-based Generic Model via HostFace only (Host=None, HostFace=Floor 10003)
        fb_gm = self.doc.register(
            MockFamilyInstance(
                40001, "Recessed Power Box", "Generic Models", self.sym_face_gm,
                level_id=100, host=None, host_face=MockHostFaceRef(10003),
            )
        )

        vm, uidoc = self._create_vm()
        snap = vm.run_analysis()

        # Verify read-only guarantee: zero Transactions started
        self.assertEqual(len(self.doc.transactions), 0)
        self.assertFalse(self.doc.is_in_transaction)

        # Verify V1/V2 helper compatibility on both Direct Host and HostFace
        self.assertEqual(get_host_element_v1_compat(self.doc, d1, MockHostDB).Id.Value, 10001)
        self.assertEqual(get_host_element_v1_compat(self.doc, fb_gm, MockHostDB).Id.Value, 10003)

        # Verify zero Errors and zero Warnings on clean model
        self.assertEqual(snap.TotalErrors, 0)
        self.assertEqual(snap.TotalWarnings, 0)

        # Verify no duplicate relationship edges (7 direct edges: d1, d2, w1, nested_gm, l1, l2, fb_gm)
        self.assertEqual(snap.TotalDirectRelationships, 7)
        self.assertEqual(len(snap.tree_roots), 3)

        roots_by_id = dict((r.ElementIdValue, r) for r in snap.tree_roots)
        self.assertEqual(roots_by_id[10001].ChildCount, 3)  # d1, d2, w1
        self.assertEqual(roots_by_id[10002].ChildCount, 2)  # l1, l2
        self.assertEqual(roots_by_id[10003].ChildCount, 1)  # fb_gm
        self.assertEqual(roots_by_id[10003].children[0].RelationshipType, REL_FACE_HOST)

        # Verify multi-level tree depth (Wall 10001 -> Door 20001 -> Nested 20099)
        door1_node = [c for c in roots_by_id[10001].children if c.ElementIdValue == 20001][0]
        self.assertEqual(door1_node.ChildCount, 1)
        self.assertEqual(door1_node.children[0].ElementIdValue, 20099)
        self.assertEqual(door1_node.children[0].RelationshipType, REL_NESTED_COMPONENT)

        # Verify Tree Search by ID, Category, Family, Type
        vm.tree_search_text = "Troffer"
        filtered_tree = vm.apply_tree_filters()
        self.assertEqual(len(filtered_tree), 1)
        self.assertEqual(filtered_tree[0].ElementIdValue, 10002)

    def test_02_unhosted_workplane_level_and_standalone_not_flagged_as_errors(self):
        """Cases 5, 6, 7: Work-plane-based, Level-based, and Unhosted families with Host=None must NOT be Errors."""
        # Case 5: Work-plane-based family placed on Reference Plane (Host=ref_plane -> datum dependency, not physical host)
        self.doc.register(
            MockFamilyInstance(
                50001, "Exit Plaque", "Generic Models", self.sym_wp, level_id=100, host=self.ref_plane
            )
        )
        # Case 6: Level-based Furniture without Host
        self.doc.register(
            MockFamilyInstance(
                50002, "1600x800 Desk", "Furniture", self.sym_lvl, level_id=100, host=None
            )
        )
        # Case 7: Unhosted / Adaptive Generic Model without Host
        self.doc.register(
            MockFamilyInstance(
                50003, "Modular Skid", "Generic Models", self.sym_unhosted_gm, level_id=100, host=None
            )
        )
        # In-Place Casework -> should be classified as Not Evaluated under CHK-07, never Error
        self.doc.register(
            MockFamilyInstance(
                50004, "Custom Reception", "Casework", self.sym_inplace, level_id=100, host=None
            )
        )

        vm, _ = self._create_vm()
        snap = vm.run_analysis()

        self.assertEqual(snap.TotalErrors, 0)
        self.assertEqual(snap.TotalWarnings, 0)
        self.assertEqual(snap.TotalNotEvaluated, 1)  # In-Place family -> CHK-07 Not Evaluated

        # Verify datum reference is recorded as General Dependency (is_direct_host=False), not Direct Host
        wp_edges = snap.edges_by_hosted.get(50001, [])
        self.assertEqual(len(wp_edges), 1)
        self.assertFalse(wp_edges[0].is_direct_host)
        self.assertEqual(wp_edges[0].relationship_type, REL_WORKPLANE_REF)

    def test_03_missing_host_invalid_ref_unexpected_category_and_consistency(self):
        """Case 8 + Section 4 Checks 01–06 + Section 6 exact Door Walls vs Floors Consistency table."""
        # Exact Section 6 Consistency Scenario:
        # 20001 Doors Single Flush -> Walls (Normal)
        # 20002 Doors Single Flush -> Walls (Normal)
        # 20003 Doors Single Flush -> Floors (Warning + CHK-03 Unexpected Host Category + CHK-04 Consistency)
        # 20004 Doors Single Flush -> Walls (Normal)
        self.doc.register(MockFamilyInstance(20001, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.wall_1))
        self.doc.register(MockFamilyInstance(20002, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.wall_1))
        self.doc.register(MockFamilyInstance(20003, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.floor_1))
        self.doc.register(MockFamilyInstance(20004, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.wall_1))

        # Case 8a: Hosted Window missing Host (Host=None on OneLevelBasedHosted) -> CHK-01 Error
        self.doc.register(MockFamilyInstance(20005, "1200 x 1500mm", "Windows", self.sym_win, 100, host=None))

        # Case 8b: Orphaned Face-Based Generic Model with '<not associated>' -> CHK-01 Error
        self.doc.register(
            MockFamilyInstance(
                20006, "Recessed Power Box", "Generic Models", self.sym_face_gm,
                100, host=None, host_param_text="<not associated>",
            )
        )

        # Case 8c: Lighting Fixture with unresolved / deleted HostId 99999 -> CHK-02 Error
        self.doc.register(
            MockFamilyInstance(
                20007, "600x600 40W", "Lighting Fixtures", self.sym_light,
                100, host=None, host_id_override=99999,
            )
        )

        # Check 06: Duplicate relationship record attached to Door 20001
        self.doc.GetElement(20001).ExtraHostRelationships = [MockElementId(10001)]

        vm, uidoc = self._create_vm()
        snap = vm.run_analysis()

        rules_triggered = set(i.rule_id for i in snap.issues)
        self.assertIn(RULE_01_MISSING_HOST, rules_triggered)
        self.assertIn(RULE_02_INVALID_HOST_REF, rules_triggered)
        self.assertIn(RULE_03_UNEXPECTED_HOST_CAT, rules_triggered)
        self.assertIn(RULE_04_HOST_CONSISTENCY, rules_triggered)
        self.assertIn(RULE_06_DUPLICATE_REL, rules_triggered)

        # Verify Consistency statuses match Section 6 specification
        cons_by_id = dict((c.element_id_value, c) for c in snap.consistency_records)
        self.assertEqual(cons_by_id[20001].status, CONSISTENCY_NORMAL)
        self.assertEqual(cons_by_id[20002].status, CONSISTENCY_NORMAL)
        self.assertEqual(cons_by_id[20003].status, CONSISTENCY_WARNING)
        self.assertEqual(cons_by_id[20004].status, CONSISTENCY_NORMAL)

        # Verify user-configurable Ignored Exception suppresses CHK-03 and CHK-04 on 20003
        vm.ignore_consistency_pattern(cons_by_id[20003])
        cons_after = dict((c.element_id_value, c) for c in vm.snapshot.consistency_records)
        self.assertEqual(cons_after[20003].status, CONSISTENCY_IGNORED)
        remaining_20003_issues = [
            i for i in vm.snapshot.issues if i.element_id_value == 20003
        ]
        self.assertEqual(len(remaining_20003_issues), 0)

        # Verify Revit Navigation (Select & Zoom)
        cnt = vm.navigation_service.zoom_to_elements([20005, 20006])
        self.assertEqual(cnt, 2)
        self.assertEqual([eid.Value for eid in uidoc.shown_ids], [20005, 20006])

    def test_04_cycle_guard_and_fault_isolation(self):
        """Verify circular SuperComponent references never infinite-loop and broken rules don't halt engine."""
        comp_a = MockFamilyInstance(70001, "Comp A", "Generic Models", self.sym_wp, 100)
        comp_b = MockFamilyInstance(70002, "Comp B", "Generic Models", self.sym_wp, 100, super_component=comp_a)
        comp_a.SuperComponent = comp_b
        self.doc.register(comp_a)
        self.doc.register(comp_b)

        vm, _ = self._create_vm()
        snap = vm.run_analysis()
        self.assertTrue(len(snap.tree_roots) >= 1)
        # Confirm cycle was detected cleanly without RecursionError
        self.assertFalse(snap.was_cancelled)

    def test_05_xlsx_and_csv_export_preserves_ids_as_text(self):
        """Feature 6: Verify 4-sheet XLSX OpenXML structure, text Element IDs, selected-only mode, and CSV bundle."""
        self.doc.register(MockFamilyInstance(100000987654, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.wall_1))
        self.doc.register(MockFamilyInstance(100000987655, "900 x 2100mm", "Doors", self.sym_door, 100, host=self.floor_1))

        vm, _ = self._create_vm()
        vm.run_analysis()

        xlsx_path = os.path.join(self.temp_dir, "QAQC_Full.xlsx")
        res_xlsx = vm.export_report(xlsx_path, fmt="XLSX", selected_only=False)
        self.assertTrue(res_xlsx.success)
        self.assertTrue(os.path.isfile(xlsx_path))

        # Inspect generated .xlsx ZIP archive to verify all 4 sheets and inlineStr text IDs
        with zipfile.ZipFile(xlsx_path, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("xl/workbook.xml", names)
            self.assertIn("xl/worksheets/sheet1.xml", names)
            self.assertIn("xl/worksheets/sheet2.xml", names)
            self.assertIn("xl/worksheets/sheet3.xml", names)
            self.assertIn("xl/worksheets/sheet4.xml", names)

            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            sheet_names = [el.attrib.get("name") for el in wb_root.iter() if el.tag.endswith("sheet")]
            self.assertEqual(
                sheet_names,
                ["Summary", "Relationship Data", "QA-QC Issues", "Host Consistency"],
            )

            sheet2_xml = zf.read("xl/worksheets/sheet2.xml").decode("utf-8")
            # 64-bit ElementId must appear inside inlineStr <t> with text style s="2"
            self.assertIn('t="inlineStr" s="2"><is><t xml:space="preserve">100000987654</t></is>', sheet2_xml)

        # Verify CSV export bundle & empty/selected export safety
        vm.snapshot.issues[0].IsSelected = True
        csv_path = os.path.join(self.temp_dir, "QAQC_Selected.csv")
        res_csv = vm.export_report(csv_path, fmt="CSV", selected_only=True)
        self.assertTrue(res_csv.success)
        self.assertEqual(len(res_csv.file_paths), 4)
        for p in res_csv.file_paths:
            self.assertTrue(os.path.isfile(p))
        with open(csv_path, "rb") as fp:
            raw_csv = fp.read().decode("utf-8-sig")
        self.assertIn('"100000987655"', raw_csv)

    def test_06_large_project_performance_caching_and_cancellation(self):
        """Case 10: Test 2,500 FamilyInstances across 25 Walls verifying ElementType cache & cancellation."""
        walls = []
        for w_idx in range(25):
            w = self.doc.register(
                MockElement(
                    11000 + w_idx,
                    "Wall {}".format(w_idx),
                    "Walls",
                    type_id=9001,
                    family_name="Basic Wall",
                )
            )
            w.LevelId = MockElementId(100)
            walls.append(w)

        for i in range(2500):
            target_wall = walls[i % 25]
            self.doc.register(
                MockFamilyInstance(
                    300000 + i,
                    "900 x 2100mm",
                    "Doors",
                    self.sym_door,
                    level_id=100,
                    host=target_wall,
                )
            )

        self.doc.get_element_counts.clear()
        vm, _ = self._create_vm()
        snap = vm.run_analysis()

        self.assertGreaterEqual(snap.TotalElementsAnalyzed, 2525)
        self.assertEqual(snap.TotalDirectRelationships, 2500)
        # Verify FamilySymbol 6001 was looked up via doc.GetElement ONLY ONCE across all 2,500 Doors!
        self.assertEqual(self.doc.get_element_counts.get(6001, 0), 1)
        self.assertLess(snap.duration_ms, 5000.0)

        # Test safe mid-analysis cancellation
        def _cancel_on_progress(pct, msg):
            if pct >= 15:
                vm.request_cancel()

        cancelled_snap = vm.run_analysis(progress_callback=_cancel_on_progress)
        self.assertTrue(cancelled_snap.was_cancelled)
        self.assertEqual(len(self.doc.transactions), 0)

    def test_07_pushbutton_layout_ironpython27_syntax_and_xaml_bindings(self):
        """Verify pushbutton structure, IronPython 2.7 / CPython 3 syntax, and XAML x:Name bindings."""
        pb_entries = sorted(os.listdir(HOST_INSPECTOR_PB_DIR))
        self.assertEqual(
            pb_entries,
            ["bundle.yaml", "icon.dark.png", "icon.png", "script.py"],
        )

        py_files = [os.path.join(HOST_INSPECTOR_PB_DIR, "script.py")]
        for root, _, files in os.walk(LIB_DIR):
            for fn in files:
                if fn.endswith(".py"):
                    py_files.append(os.path.join(root, fn))

        for path in py_files:
            with open(path, "rb") as fh:
                source = fh.read().decode("utf-8")
            first_line = source.splitlines()[0] if source.splitlines() else ""
            self.assertIn(
                "coding: utf-8",
                first_line,
                msg="Missing utf-8 header in {}".format(path),
            )
            tree = ast.parse(source, filename=path)
            for node in ast.walk(tree):
                self.assertNotIsInstance(
                    node, ast.JoinedStr, msg="f-string in {}".format(path)
                )
                if isinstance(node, ast.ClassDef):
                    self.assertGreater(
                        len(node.bases),
                        0,
                        msg="Class without explicit base in {}".format(path),
                    )

        xaml_path = os.path.join(LIB_DIR, "UI", "host_inspector.xaml")
        xaml_root = ET.parse(xaml_path).getroot()
        xaml_names = set()
        for elem in xaml_root.iter():
            name_attr = elem.attrib.get(
                "{http://schemas.microsoft.com/winfx/2006/xaml}Name"
            )
            if name_attr:
                self.assertNotIn(
                    name_attr,
                    xaml_names,
                    msg="Duplicate x:Name {}".format(name_attr),
                )
                xaml_names.add(name_attr)

        # Also validate reusable UserControl XAML templates parse cleanly as XML
        from UI.HostInspectorControls import _CHART_CARD_XAML, _SUMMARY_CARD_XAML

        ET.fromstring(_SUMMARY_CARD_XAML.encode("utf-8"))
        ET.fromstring(_CHART_CARD_XAML.encode("utf-8"))

        win_py_path = os.path.join(LIB_DIR, "UI", "HostInspectorWindow.py")
        with open(win_py_path, "r", encoding="utf-8") as fh:
            win_source = fh.read()

        referenced_controls = set(
            re.findall(r"self\.([A-Z][A-Za-z0-9_]+)", win_source)
        )
        wpf_window_builtins = set(
            [
                "Icon",
                "IsLoaded",
                "IsVisible",
                "Activate",
                "Focus",
                "Show",
                "ShowDialog",
                "Close",
                "Resources",
                "Dispatcher",
            ]
        )
        missing_in_xaml = referenced_controls - xaml_names - wpf_window_builtins
        self.assertEqual(missing_in_xaml, set())


if __name__ == "__main__":
    unittest.main()
