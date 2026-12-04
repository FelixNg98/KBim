# -*- coding: utf-8 -*-
"""Comprehensive unit tests for Batch Parameter Editor's Rename Value feature."""

import ast
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
for p in (LIB_DIR, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from Models.parameter_item import SCOPE_INSTANCE, SCOPE_TYPE
from Models.text_rename_options import (
    CASE_LOWER,
    CASE_NO_CHANGE,
    CASE_SENTENCE,
    CASE_TITLE,
    CASE_UPPER,
    TextRenameOptions,
)
from Service.text_transform_service import TextTransformService
from ViewModels.batch_parameter_viewmodel import BatchParameterViewModel
from ViewModels.rename_value_viewmodel import RenameValueViewModel
from tests.mock_revit_api import MockDB, MockUIDocument
from tests.test_stage5_comprehensive import _build_multi_category_project


class TestTextTransformService(unittest.TestCase):
    """Tests Find & Replace, Prefix, Suffix, and Text Formatting transformations."""

    def test_find_and_replace_case_insensitive_and_sensitive(self):
        opts_ci = TextRenameOptions(find_text=u"wall", replace_text=u"Partition", case_sensitive=False)
        self.assertEqual(
            TextTransformService.transform(u"Wall Note - wall 01", opts_ci),
            u"Partition Note - Partition 01",
        )

        opts_cs = TextRenameOptions(find_text=u"wall", replace_text=u"Partition", case_sensitive=True)
        self.assertEqual(
            TextTransformService.transform(u"Wall Note - wall 01", opts_cs),
            u"Wall Note - Partition 01",
        )

        # Backslash in literal replacement must not raise regex group errors
        opts_bs = TextRenameOptions(find_text=u"A", replace_text=u"C:\\Temp\\1", case_sensitive=False)
        self.assertEqual(TextTransformService.transform(u"a-01", opts_bs), u"C:\\Temp\\1-01")

    def test_regex_find_and_replace_and_invalid_pattern(self):
        opts = TextRenameOptions(
            find_text=r"D-(\d+)",
            replace_text=r"DOOR_\1",
            use_regex=True,
            case_sensitive=False,
        )
        ok, err = TextTransformService.validate_options(opts)
        self.assertTrue(ok)
        self.assertEqual(err, u"")
        self.assertEqual(TextTransformService.transform(u"d-01", opts), u"DOOR_01")

        bad_opts = TextRenameOptions(find_text=r"[unclosed(", use_regex=True)
        ok_bad, err_bad = TextTransformService.validate_options(bad_opts)
        self.assertFalse(ok_bad)
        self.assertIn(u"Invalid regex", err_bad)

    def test_prefix_suffix_and_skip_empty(self):
        opts = TextRenameOptions(prefix=u"ARC_", suffix=u"_R1", skip_empty=False)
        self.assertEqual(TextTransformService.transform(u"W01", opts), u"ARC_W01_R1")
        self.assertEqual(TextTransformService.transform(u"", opts), u"ARC__R1")

        opts_skip = TextRenameOptions(prefix=u"ARC_", suffix=u"_R1", skip_empty=True)
        self.assertEqual(TextTransformService.transform(u"", opts_skip), u"")
        self.assertEqual(TextTransformService.transform(u"W01", opts_skip), u"ARC_W01_R1")

    def test_text_formatting_cases_whitespace_and_vietnamese_diacritics(self):
        # Trim + collapse spaces + prefix/suffix + UPPERCASE
        opts_upper = TextRenameOptions(
            prefix=u"L1 - ",
            suffix=u" (rev)",
            trim_whitespace=True,
            collapse_spaces=True,
            case_format=CASE_UPPER,
        )
        self.assertEqual(
            TextTransformService.transform(u"   main   corridor   ", opts_upper),
            u"L1 - MAIN CORRIDOR (REV)",
        )

        # lowercase
        opts_lower = TextRenameOptions(case_format=CASE_LOWER)
        self.assertEqual(TextTransformService.transform(u"WALL TYPE A", opts_lower), u"wall type a")

        # Title Case
        opts_title = TextRenameOptions(case_format=CASE_TITLE)
        self.assertEqual(
            TextTransformService.transform(u"exterior_wall-type a", opts_title),
            u"Exterior_Wall-Type A",
        )

        # Sentence case
        opts_sentence = TextRenameOptions(case_format=CASE_SENTENCE)
        self.assertEqual(
            TextTransformService.transform(u"EXTERIOR WALL. SECOND LINE!", opts_sentence),
            u"Exterior wall. Second line!",
        )

        # Vietnamese diacritics removal + Title Case
        opts_vn = TextRenameOptions(
            remove_diacritics=True,
            trim_whitespace=True,
            collapse_spaces=True,
            case_format=CASE_TITLE,
        )
        self.assertEqual(
            TextTransformService.transform(u"  Ph\u00f2ng   kh\u00e1ch - T\u1ea7ng 1 \u0110\u1eb9p ", opts_vn),
            u"Phong Khach - Tang 1 Dep",
        )


class TestRenameValueWorkflow(unittest.TestCase):
    """End-to-end ViewModel and Transaction tests for Rename Value in Batch Parameter Editor."""

    def setUp(self):
        self.doc, self.refs = _build_multi_category_project()
        self.all_ids = [100, 101, 102, 103, 200, 201, 300, 301, 400, 401]

    def _get_param(self, vm, name, scope):
        for p in vm.all_parameters:
            if p.ParameterName == name and p.Scope == scope:
                return p
        self.fail("Parameter ({}, {}) not found".format(name, scope))

    def test_can_rename_only_editable_string_parameters(self):
        uidoc = MockUIDocument(self.doc, selected_ids=self.all_ids)
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        # Editable String -> allowed
        vm.select_parameter(self._get_param(vm, "Comments", SCOPE_INSTANCE))
        ok, _ = vm.can_rename_selected_parameter()
        self.assertTrue(ok)

        # Editable Double -> disallowed
        vm.select_parameter(self._get_param(vm, "Unconnected Height", SCOPE_INSTANCE))
        ok_dbl, msg_dbl = vm.can_rename_selected_parameter()
        self.assertFalse(ok_dbl)
        self.assertIn("String", msg_dbl)

        # Editable Integer -> disallowed
        vm.select_parameter(self._get_param(vm, "Structural", SCOPE_INSTANCE))
        ok_int, _ = vm.can_rename_selected_parameter()
        self.assertFalse(ok_int)

        # Read-only parameter -> disallowed
        vm.select_parameter(self._get_param(vm, "Width", SCOPE_TYPE))
        ok_ro, _ = vm.can_rename_selected_parameter()
        self.assertFalse(ok_ro)

    def test_instance_rename_with_partial_readonly_and_distinct_per_target_values(self):
        # Doors 300, 301 (D-01, D-02) + Windows 400, 401 (W-01 editable, W-02 read-only)
        uidoc = MockUIDocument(self.doc, selected_ids=[300, 301, 400, 401])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark_param = self._get_param(vm, "Mark", SCOPE_INSTANCE)
        vm.select_parameter(mark_param)

        rename_vm = RenameValueViewModel(mark_param)
        self.assertEqual(rename_vm.TotalTargetCount, 4)
        self.assertEqual(rename_vm.ReadOnlyCount, 1)
        self.assertFalse(rename_vm.CanApply)

        rename_vm.update_options(
            find_text=u"-",
            replace_text=u"_",
            prefix=u"L01_",
            suffix=u"_FIN",
            case_format=CASE_UPPER,
        )
        self.assertTrue(rename_vm.CanApply)
        self.assertEqual(rename_vm.ChangedCount, 3)
        self.assertEqual(rename_vm.ReadOnlyCount, 1)

        target_map = rename_vm.build_target_value_map()
        self.assertEqual(target_map[300], u"L01_D_01_FIN")
        self.assertEqual(target_map[301], u"L01_D_02_FIN")
        self.assertEqual(target_map[400], u"L01_W_01_FIN")
        self.assertNotIn(401, target_map)  # Read-only window excluded

        result = vm.execute_per_target_rename(target_map)
        self.assertTrue(result.succeeded)
        self.assertEqual(result.modified_count, 3)
        self.assertEqual(result.skipped_count, 1)
        self.assertEqual(vm.successful_modifications, 3)

        # Verify distinct values were written per element in Revit
        self.assertEqual(self.doc.GetElement(300).get_Parameter(MockDB.BuiltInParameter.ALL_MODEL_MARK).AsString(), u"L01_D_01_FIN")
        self.assertEqual(self.doc.GetElement(301).get_Parameter(MockDB.BuiltInParameter.ALL_MODEL_MARK).AsString(), u"L01_D_02_FIN")
        self.assertEqual(self.doc.GetElement(400).get_Parameter(MockDB.BuiltInParameter.ALL_MODEL_MARK).AsString(), u"L01_W_01_FIN")
        self.assertEqual(self.doc.GetElement(401).get_Parameter(MockDB.BuiltInParameter.ALL_MODEL_MARK).AsString(), u"W-02")

        # Reset returns to clean state
        rename_vm.reset_options()
        self.assertEqual(rename_vm.options.case_format, CASE_NO_CHANGE)
        self.assertEqual(rename_vm.ChangedCount, 0)

    def test_type_parameter_rename_deduplicates_writes_and_shows_warning(self):
        # 4 Walls (Type 3001: SPEC-WALL-01) + 2 Floors (Type 3002: SPEC-FLR-01)
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101, 102, 103, 200, 201])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        spec_param = self._get_param(vm, "Specification Ref", SCOPE_TYPE)
        vm.select_parameter(spec_param)

        rename_vm = RenameValueViewModel(spec_param)
        self.assertTrue(rename_vm.IsTypeScope)
        self.assertEqual(rename_vm.TotalTargetCount, 2)
        self.assertIn("6 selected Instance(s)", rename_vm.TypeWarningText)
        self.assertIn("2 unique Element Type(s)", rename_vm.TypeWarningText)

        rename_vm.update_options(find_text=u"SPEC-", replace_text=u"BIM-", suffix=u"-2026")
        self.assertEqual(rename_vm.ChangedCount, 2)

        confirm_text = rename_vm.build_confirmation_summary()
        self.assertIn("outside the current selection", confirm_text)

        target_map = rename_vm.build_target_value_map()
        self.assertEqual(target_map[3001], u"BIM-WALL-01-2026")
        self.assertEqual(target_map[3002], u"BIM-FLR-01-2026")

        result = vm.execute_per_target_rename(target_map)
        self.assertTrue(result.succeeded)
        self.assertEqual(result.modified_type_count, 2)
        self.assertEqual(result.affected_instance_count, 6)

        # Strictly 1 write per unique ElementType
        for binding in spec_param.target_bindings:
            self.assertEqual(binding.parameter.set_call_count, 1)

    def test_rename_dialog_xaml_and_ironpython27_integrity(self):
        # Check XAML control names match RenameValueWindow.py
        xaml_path = os.path.join(LIB_DIR, "UI", "rename_value_dialog.xaml")
        xaml_root = ET.parse(xaml_path).getroot()
        self.assertIsNone(
            xaml_root.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Class")
        )
        xaml_names = set()
        for elem in xaml_root.iter():
            name_attr = elem.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Name")
            if name_attr:
                xaml_names.add(name_attr)

        win_path = os.path.join(LIB_DIR, "UI", "RenameValueWindow.py")
        with open(win_path, "r", encoding="utf-8") as fh:
            win_src = fh.read()

        referenced = set(re.findall(r"self\.([A-Z][A-Za-z0-9_]+)", win_src))
        wpf_builtins = set(["Icon", "Owner", "Close", "ShowDialog"])
        self.assertEqual(referenced - xaml_names - wpf_builtins, set())

        # Verify strict IronPython 2.7 AST syntax on all new/modified Rename Value modules
        files_to_audit = [
            os.path.join(LIB_DIR, "Models", "text_rename_options.py"),
            os.path.join(LIB_DIR, "Service", "text_transform_service.py"),
            os.path.join(LIB_DIR, "ViewModels", "rename_value_viewmodel.py"),
            os.path.join(LIB_DIR, "UI", "RenameValueWindow.py"),
        ]
        for path in files_to_audit:
            with open(path, "rb") as fh:
                source = fh.read().decode("utf-8")
            tree = ast.parse(source, filename=path)
            for node in ast.walk(tree):
                self.assertNotIsInstance(node, ast.JoinedStr, msg="f-string in {}".format(path))
                if isinstance(node, ast.ClassDef):
                    self.assertGreater(len(node.bases), 0, msg="Class without base in {}".format(path))


if __name__ == "__main__":
    unittest.main()
