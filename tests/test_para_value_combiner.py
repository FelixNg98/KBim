# -*- coding: utf-8 -*-
"""Comprehensive unit tests for Parameter Value Combiner services, ViewModel, pushbutton, and XAML."""

import ast
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
COMBINER_PB_DIR = os.path.join(
    REPO_ROOT,
    "KTool.tab",
    "Analysis.panel",
    "ParaValueCombiner.pushbutton",
)

for p in (LIB_DIR, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from Models.combine_result import (
    ROW_STATUS_CONFLICT,
    ROW_STATUS_EDITABLE,
    ROW_STATUS_INVALID,
    ROW_STATUS_SKIPPED,
    ROW_STATUS_UNCHANGED,
)
from Models.combine_rule import (
    OUTPUT_MODE_APPEND,
    OUTPUT_MODE_REPLACE,
    SEP_CUSTOM,
    SEP_HYPHEN_SPACED,
    SEP_UNDERSCORE,
)
from Models.parameter_item import SCOPE_INSTANCE, SCOPE_TYPE
from ViewModels.para_value_combiner_viewmodel import ParaValueCombinerViewModel
from tests.mock_revit_api import (
    MockBuiltInParameter,
    MockDB,
    MockDefinition,
    MockDocument,
    MockElement,
    MockElementType,
    MockInstanceBinding,
    MockParameter,
    MockSpecTypeId,
    MockStorageType,
    MockTypeBinding,
    MockUIDocument,
    MockUnitTypeId,
    MockUnitUtils,
)


GUID_ZONE_A = "11111111-2222-3333-4444-555555555555"
GUID_ZONE_B = "99999999-8888-7777-6666-555555555555"


def _build_combiner_test_model():
    """Construct a rich multi-category Revit mock document for combiner testing."""
    doc = MockDocument()

    # Project parameters
    doc.ParameterBindings.add(
        MockDefinition("Zone Code", param_id=8001), MockInstanceBinding()
    )
    doc.ParameterBindings.add(
        MockDefinition("Type Tag", param_id=8002), MockTypeBinding()
    )

    # Referenced Level elements
    lvl_01 = doc.register(MockElement(501, "Level 01", "Levels"))
    lvl_02 = doc.register(MockElement(502, "Level 02", "Levels"))

    # Door Type D1 (shared by 2 selected doors + 1 unselected door in model)
    door_type_1 = doc.register(
        MockElementType(
            elem_id=4001,
            name="Single-Flush 900x2100",
            category_name="Doors",
            family_name="M_Single-Flush",
            parameters=[
                MockParameter(
                    "Fire Rating",
                    MockStorageType.String,
                    "Fire Rated 60m",
                    param_id=-2001,
                    built_in_param=MockBuiltInParameter.DOOR_FIRE_RATING,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Type Comments",
                    MockStorageType.String,
                    "Existing Type Note",
                    param_id=-2002,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Type Tag",
                    MockStorageType.String,
                    "",
                    param_id=8002,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Width",
                    MockStorageType.Double,
                    MockUnitUtils.ConvertToInternalUnits(900.0, MockUnitTypeId.Millimeters),
                    param_id=-2003,
                    is_read_only=True,
                    built_in_param=MockBuiltInParameter.WALL_ATTR_WIDTH_PARAM,
                    spec_id=MockSpecTypeId.Length,
                    doc=doc,
                ),
                # Family parameter (param_id > 0, not shared, not project-bound, not built-in)
                MockParameter(
                    "Leaf Finish",
                    MockStorageType.String,
                    "Oak Veneer",
                    param_id=9501,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    # Door 101 (Selected)
    doc.register(
        MockElement(
            elem_id=101,
            name="Single-Flush 900x2100",
            category_name="Doors",
            type_id=4001,
            family_name="M_Single-Flush",
            parameters=[
                MockParameter(
                    "Mark",
                    MockStorageType.String,
                    "D01",
                    param_id=-1010,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_MARK,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Level",
                    MockStorageType.ElementId,
                    lvl_01.Id,
                    param_id=-1011,
                    is_read_only=True,
                    doc=doc,
                ),
                MockParameter(
                    "Comments",
                    MockStorageType.String,
                    "Fire Rated",
                    param_id=-1012,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Description",
                    MockStorageType.String,
                    "Old Desc",
                    param_id=8100,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Zone Code",
                    MockStorageType.String,
                    "Z-NORTH",
                    param_id=8001,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Shared Tag",
                    MockStorageType.String,
                    "SH-A",
                    param_id=8201,
                    is_shared=True,
                    guid=GUID_ZONE_A,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Shared Tag",
                    MockStorageType.Integer,
                    42,
                    param_id=8202,
                    is_shared=True,
                    guid=GUID_ZONE_B,
                    spec_id=MockSpecTypeId.Int.Integer,
                    doc=doc,
                ),
                MockParameter(
                    "Acoustic Rated",
                    MockStorageType.Integer,
                    1,
                    param_id=8203,
                    spec_id=MockSpecTypeId.Boolean.YesNo,
                    doc=doc,
                ),
                MockParameter(
                    "Locked Output",
                    MockStorageType.String,
                    "System Value",
                    param_id=8204,
                    is_read_only=True,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    # Door 102 (Selected, empty Comments)
    doc.register(
        MockElement(
            elem_id=102,
            name="Single-Flush 900x2100",
            category_name="Doors",
            type_id=4001,
            family_name="M_Single-Flush",
            parameters=[
                MockParameter(
                    "Mark",
                    MockStorageType.String,
                    "D02",
                    param_id=-1010,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_MARK,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Level",
                    MockStorageType.ElementId,
                    lvl_02.Id,
                    param_id=-1011,
                    is_read_only=True,
                    doc=doc,
                ),
                MockParameter(
                    "Comments",
                    MockStorageType.String,
                    "",
                    param_id=-1012,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Description",
                    MockStorageType.String,
                    "D02 - Level 02",
                    param_id=8100,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Zone Code",
                    MockStorageType.String,
                    "Z-NORTH",
                    param_id=8001,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    # Door 103 (Unselected in model, shares Type 4001 to verify model-wide Type counts)
    doc.register(
        MockElement(
            elem_id=103,
            name="Single-Flush 900x2100",
            category_name="Doors",
            type_id=4001,
            family_name="M_Single-Flush",
            parameters=[],
        )
    )

    # Room 201 (Selected, has NO ElementType and lacks Description parameter)
    doc.register(
        MockElement(
            elem_id=201,
            name="Corridor 101",
            category_name="Rooms",
            type_id=-1,
            parameters=[
                MockParameter(
                    "Mark",
                    MockStorageType.String,
                    "RM-01",
                    param_id=-1010,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_MARK,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Comments",
                    MockStorageType.String,
                    "Public Zone",
                    param_id=-1012,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    return doc


class TestParameterValueCombiner(unittest.TestCase):
    def setUp(self):
        self.doc = _build_combiner_test_model()

    @staticmethod
    def _find_param(vm, name, scope=SCOPE_INSTANCE, storage_type=None):
        for p in vm.all_parameters:
            if p.ParameterName == name and p.Scope == scope:
                if storage_type is None or p.StorageType == storage_type:
                    return p
        raise AssertionError(
            "Parameter '{}' (scope={}, storage={}) not found.".format(
                name, scope, storage_type
            )
        )

    @staticmethod
    def _get_elem_param(elem, name):
        for p in elem.Parameters:
            if p.Definition.Name == name:
                return p
        raise AssertionError("Parameter '{}' not found on element.".format(name))

    def test_parameter_discovery_origins_search_and_identity_collisions(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102, 201])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        # Verify Shared, Project, Family, and Built-in origin identification
        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        zone = self._find_param(vm, "Zone Code", SCOPE_INSTANCE)
        leaf = self._find_param(vm, "Leaf Finish", SCOPE_TYPE)
        sh_str = self._find_param(vm, "Shared Tag", SCOPE_INSTANCE, "String")
        sh_int = self._find_param(vm, "Shared Tag", SCOPE_INSTANCE, "Integer")

        self.assertEqual(mark.OriginDisplay, "Built-in")
        self.assertEqual(zone.OriginDisplay, "Project")
        self.assertEqual(leaf.OriginDisplay, "Family")
        self.assertEqual(sh_str.OriginDisplay, "Shared")
        self.assertEqual(sh_int.OriginDisplay, "Shared")
        self.assertNotEqual(sh_str.identity_key, sh_int.identity_key)
        self.assertIn(sh_str.identity_key, vm.colliding_identity_keys)
        self.assertIn(sh_int.identity_key, vm.colliding_identity_keys)

        # Case-insensitive search & Scope filter
        filtered = vm.apply_source_filters(search_text="fIrE", scope_filter=SCOPE_TYPE)
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].ParameterName, "Fire Rating")

    def test_combine_rules_skip_empty_prefix_suffix_custom_text_and_units(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        level = self._find_param(vm, "Level", SCOPE_INSTANCE)
        comments = self._find_param(vm, "Comments", SCOPE_INSTANCE)
        width = self._find_param(vm, "Width", SCOPE_TYPE)
        acoustic = self._find_param(vm, "Acoustic Rated", SCOPE_INSTANCE)
        desc = self._find_param(vm, "Description", SCOPE_INSTANCE)

        vm.add_source_parameter(mark)
        vm.add_source_parameter(level)
        vm.add_source_parameter(comments)
        vm.set_destination_parameter(desc)
        vm.update_combine_options(
            separator_preset=SEP_HYPHEN_SPACED,
            prefix="[DOOR] ",
            suffix=" - CHECKED",
            skip_empty=True,
            output_mode=OUTPUT_MODE_REPLACE,
        )

        # Preview must not open any Revit Transaction
        self.assertEqual(len(self.doc.transactions), 0)
        summary = vm.preview_summary
        self.assertTrue(summary.IsValidConfiguration)

        row_101 = summary.rows[0]
        row_102 = summary.rows[1]

        # Door 101: [DOOR] D01 - Level 01 - Fire Rated - CHECKED
        self.assertEqual(
            row_101.new_destination,
            "[DOOR] D01 - Level 01 - Fire Rated - CHECKED",
        )
        self.assertEqual(row_101.status, ROW_STATUS_EDITABLE)

        # Door 102 has empty Comments -> Skip Empty avoids double hyphen!
        self.assertEqual(
            row_102.new_destination,
            "[DOOR] D02 - Level 02 - CHECKED",
        )

        # Test source reordering (Move Up)
        vm.move_source_up(1)  # Level moves before Mark
        self.assertEqual(
            vm.preview_summary.rows[0].new_destination,
            "[DOOR] Level 01 - D01 - Fire Rated - CHECKED",
        )

        # Test unit formatting (Double Width -> '900 mm', Boolean -> 'Yes') & per-item custom label
        vm.clear_sources()
        vm.add_source_parameter(mark)
        vm.add_source_parameter(width, item_prefix="Width: ")
        vm.add_source_parameter(acoustic, item_prefix="Acoustic: ")
        vm.update_combine_options(prefix="", suffix="", separator_preset=SEP_CUSTOM, custom_separator=" | ")

        row0 = vm.preview_summary.rows[0]
        self.assertEqual(
            row0.new_destination,
            "D01 | Width: 900 mm | Acoustic: Yes",
        )
        # Door 102 lacks Acoustic Rated instance param -> skipped cleanly without dangling 'Acoustic: '
        row1 = vm.preview_summary.rows[1]
        self.assertEqual(row1.new_destination, "D02 | Width: 900 mm")

    def test_skip_empty_disabled_and_append_mode(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        comments = self._find_param(vm, "Comments", SCOPE_INSTANCE)
        desc = self._find_param(vm, "Description", SCOPE_INSTANCE)

        vm.add_source_parameter(mark)
        vm.add_source_parameter(comments)
        vm.set_destination_parameter(desc)

        # Skip Empty = False -> preserves empty slot without 'None' or 'null'
        vm.update_combine_options(
            separator_preset=SEP_UNDERSCORE,
            skip_empty=False,
            output_mode=OUTPUT_MODE_REPLACE,
        )
        self.assertEqual(vm.preview_summary.rows[1].new_destination, "D02_")
        self.assertNotIn("None", vm.preview_summary.rows[1].new_destination)

        # Append Mode with configurable append separator
        vm.update_combine_options(
            separator_preset=SEP_HYPHEN_SPACED,
            skip_empty=True,
            output_mode=OUTPUT_MODE_APPEND,
            append_separator=" // ",
        )
        self.assertEqual(
            vm.preview_summary.rows[0].new_destination,
            "Old Desc // D01 - Fire Rated",
        )

    def test_apply_instance_writes_unchanged_detection_and_missing_destination_skip(self):
        # Select Door 101, Door 102, and Room 201 (Room 201 lacks Description)
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102, 201])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        level = self._find_param(vm, "Level", SCOPE_INSTANCE)
        desc = self._find_param(vm, "Description", SCOPE_INSTANCE)

        vm.add_source_parameter(mark)
        vm.add_source_parameter(level)
        vm.set_destination_parameter(desc)
        vm.update_combine_options(separator_preset=SEP_HYPHEN_SPACED, skip_empty=True)

        preview = vm.preview_summary
        # Door 101: 'Old Desc' -> 'D01 - Level 01' (Editable)
        # Door 102: already 'D02 - Level 02' -> 'D02 - Level 02' (Unchanged!)
        # Room 201: missing Description -> Skipped!
        self.assertEqual(preview.EditableCount, 1)
        self.assertEqual(preview.UnchangedCount, 1)
        self.assertEqual(preview.SkippedCount, 1)
        self.assertEqual(preview.rows[1].status, ROW_STATUS_UNCHANGED)
        self.assertEqual(preview.rows[2].status, ROW_STATUS_SKIPPED)

        result = vm.execute_apply()
        self.assertTrue(result.succeeded)
        self.assertTrue(result.committed)
        self.assertEqual(result.total_selected, 3)
        self.assertEqual(result.modified_count, 1)
        self.assertEqual(result.unchanged_count, 1)
        self.assertEqual(result.skipped_count, 1)
        self.assertEqual(result.failed_count, 0)

        # Verify Door 102's parameter Set() was NOT called unnecessarily
        d102_desc = self._get_elem_param(self.doc.GetElement(MockDB.ElementId(102)), "Description")
        self.assertEqual(d102_desc.set_call_count, 0)

        # Verify Door 101's parameter was updated
        d101_desc = self._get_elem_param(self.doc.GetElement(MockDB.ElementId(101)), "Description")
        self.assertEqual(d101_desc.AsString(), "D01 - Level 01")
        self.assertEqual(d101_desc.set_call_count, 1)

    def test_validation_blocks_readonly_non_string_and_self_source(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        locked = self._find_param(vm, "Locked Output", SCOPE_INSTANCE)
        acoustic = self._find_param(vm, "Acoustic Rated", SCOPE_INSTANCE)
        desc = self._find_param(vm, "Description", SCOPE_INSTANCE)

        vm.add_source_parameter(mark)

        # 1. Read-only destination blocked
        vm.set_destination_parameter(locked)
        self.assertFalse(vm.preview_summary.IsValidConfiguration)
        self.assertFalse(vm.execute_apply().committed)

        # 2. Non-String destination blocked
        vm.set_destination_parameter(acoustic)
        self.assertFalse(vm.preview_summary.IsValidConfiguration)
        self.assertEqual(vm.preview_summary.rows[0].status, ROW_STATUS_INVALID)

        # 3. Destination accidentally selected as Source blocked
        vm.add_source_parameter(desc)
        vm.set_destination_parameter(desc)
        self.assertFalse(vm.preview_summary.IsValidConfiguration)

    def test_type_destination_grouping_and_instance_to_type_conflict_detection(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        zone = self._find_param(vm, "Zone Code", SCOPE_INSTANCE)
        leaf = self._find_param(vm, "Leaf Finish", SCOPE_TYPE)
        type_tag = self._find_param(vm, "Type Tag", SCOPE_TYPE)

        # Case A: Conflicting Instance values ('D01' vs 'D02') into shared Type destination
        vm.add_source_parameter(mark)
        vm.set_destination_parameter(type_tag)
        conflict_preview = vm.preview_summary
        self.assertEqual(conflict_preview.ConflictCount, 2)
        self.assertEqual(conflict_preview.rows[0].status, ROW_STATUS_CONFLICT)
        self.assertFalse(conflict_preview.CanApply)

        res_conflict = vm.execute_apply()
        self.assertFalse(res_conflict.committed)
        self.assertEqual(res_conflict.modified_count, 0)

        # Case B: Consistent values across instances ('Z-NORTH - Oak Veneer') -> single Type write!
        vm.clear_sources()
        vm.add_source_parameter(zone)
        vm.add_source_parameter(leaf)
        vm.set_destination_parameter(type_tag)

        consistent_preview = vm.preview_summary
        self.assertEqual(consistent_preview.ConflictCount, 0)
        self.assertEqual(consistent_preview.EditableCount, 2)
        self.assertEqual(consistent_preview.EditableTypeCount, 1)
        # Total model instances of Type 4001 is 3 (101, 102 selected + 103 unselected)
        self.assertIn("3 total in model", consistent_preview.type_warning_message)

        res_ok = vm.execute_apply()
        self.assertTrue(res_ok.committed)
        self.assertEqual(res_ok.modified_type_count, 1)
        self.assertEqual(res_ok.modified_count, 2)

        t_param = self._get_elem_param(self.doc.GetElement(MockDB.ElementId(4001)), "Type Tag")
        self.assertEqual(t_param.AsString(), "Z-NORTH - Oak Veneer")
        self.assertEqual(t_param.set_call_count, 1)

    def test_static_text_tokens_and_element_set_failure_rollback(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101])
        vm = ParaValueCombinerViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark = self._find_param(vm, "Mark", SCOPE_INSTANCE)
        fire_rating = self._find_param(vm, "Fire Rating", SCOPE_TYPE)
        desc = self._find_param(vm, "Description", SCOPE_INSTANCE)

        vm.add_source_parameter(mark)
        vm.add_static_text_source("RATING:")
        vm.add_source_parameter(fire_rating)
        vm.set_destination_parameter(desc)
        vm.update_combine_options(separator_preset=SEP_HYPHEN_SPACED)

        self.assertEqual(
            vm.preview_summary.rows[0].new_destination,
            "D01 - RATING: - Fire Rated 60m",
        )

        # Simulate Set() returning False on the only target -> Transaction must RollBack & not report committed!
        d101_desc = self._get_elem_param(self.doc.GetElement(MockDB.ElementId(101)), "Description")
        d101_desc.Set = lambda _v: False

        exec_res = vm.execute_apply()
        self.assertFalse(exec_res.committed)
        self.assertFalse(exec_res.succeeded)
        self.assertEqual(exec_res.modified_count, 0)
        self.assertEqual(exec_res.failed_count, 1)

    def test_pushbutton_layout_ironpython27_syntax_and_xaml_bindings(self):
        pb_entries = sorted(os.listdir(COMBINER_PB_DIR))
        self.assertEqual(
            pb_entries,
            ["bundle.yaml", "icon.dark.png", "icon.png", "script.py"],
        )

        py_files = [os.path.join(COMBINER_PB_DIR, "script.py")]
        for root, _, files in os.walk(LIB_DIR):
            for fn in files:
                if fn.endswith(".py"):
                    py_files.append(os.path.join(root, fn))

        for path in py_files:
            with open(path, "rb") as fh:
                source = fh.read().decode("utf-8")
            first_line = source.splitlines()[0] if source.splitlines() else ""
            self.assertIn("coding: utf-8", first_line, msg="Missing utf-8 header in {}".format(path))
            tree = ast.parse(source, filename=path)
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, ast.JoinedStr, msg="f-string in {}".format(path))
                if isinstance(node, ast.ClassDef):
                    self.assertGreater(len(node.bases), 0, msg="Class without base in {}".format(path))

        xaml_path = os.path.join(LIB_DIR, "UI", "para_value_combiner.xaml")
        xaml_root = ET.parse(xaml_path).getroot()
        xaml_names = set()
        for elem in xaml_root.iter():
            name_attr = elem.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Name")
            if name_attr:
                self.assertNotIn(name_attr, xaml_names, msg="Duplicate x:Name {}".format(name_attr))
                xaml_names.add(name_attr)

        win_py_path = os.path.join(LIB_DIR, "UI", "ParaValueCombinerWindow.py")
        with open(win_py_path, "r", encoding="utf-8") as fh:
            win_source = fh.read()

        referenced_controls = set(re.findall(r"self\.([A-Z][A-Za-z0-9_]+)", win_source))
        wpf_window_builtins = set(
            ["Icon", "IsLoaded", "IsVisible", "Activate", "Focus", "Show", "ShowDialog", "Close"]
        )
        missing_in_xaml = referenced_controls - xaml_names - wpf_window_builtins
        self.assertEqual(missing_in_xaml, set())


if __name__ == "__main__":
    unittest.main()
