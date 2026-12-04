# -*- coding: utf-8 -*-
"""Stage 5 comprehensive test suite verifying KTool/lib shared layers, pushbutton script, and XAML."""

import ast
import math
import os
import re
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
PUSHBUTTON_DIR = os.path.join(
    REPO_ROOT,
    "KTool.tab",
    "Analysis.panel",
    "col3.stack",
    "BatchParameterEditor.pushbutton",
)

for p in (LIB_DIR, REPO_ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

from Models.parameter_item import (
    MULTIPLE_VALUES_TEXT,
    SCOPE_INSTANCE,
    SCOPE_TYPE,
    SOURCE_PROJECT,
    SOURCE_SHARED,
)
from ViewModels.batch_parameter_viewmodel import BatchParameterViewModel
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


GUID_PACKAGE = "12345678-1234-5678-1234-567812345678"
GUID_HARDWARE = "87654321-4321-8765-4321-876543218765"


def _build_multi_category_project():
    doc = MockDocument()

    doc.ParameterBindings.add(MockDefinition("Work Package", param_id=7001), MockInstanceBinding())
    doc.ParameterBindings.add(MockDefinition("Specification Ref", param_id=7002), MockTypeBinding())

    mat_concrete = doc.register(MockElement(9101, "Concrete Cast-in-Place", "Materials"))
    mat_timber = doc.register(MockElement(9102, "Oak Timber", "Materials"))
    mat_steel = doc.register(MockElement(9103, "Structural Steel S355", "Materials"))

    wall_type_a = doc.register(
        MockElementType(
            elem_id=3001,
            name="Exterior - 250mm",
            category_name="Walls",
            family_name="Basic Wall",
            parameters=[
                MockParameter(
                    "Type Comments",
                    MockStorageType.String,
                    "Ext Wall Type A",
                    param_id=-1002,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Specification Ref",
                    MockStorageType.String,
                    "SPEC-WALL-01",
                    param_id=7002,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Width",
                    MockStorageType.Double,
                    MockUnitUtils.ConvertToInternalUnits(250.0, MockUnitTypeId.Millimeters),
                    param_id=-1001,
                    is_read_only=True,
                    built_in_param=MockBuiltInParameter.WALL_ATTR_WIDTH_PARAM,
                    spec_id=MockSpecTypeId.Length,
                    doc=doc,
                ),
            ],
        )
    )

    floor_type_a = doc.register(
        MockElementType(
            elem_id=3002,
            name="RC Slab - 200mm",
            category_name="Floors",
            family_name="Floor",
            parameters=[
                MockParameter(
                    "Type Comments",
                    MockStorageType.String,
                    "Structural Slab",
                    param_id=-1002,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Specification Ref",
                    MockStorageType.String,
                    "SPEC-FLR-01",
                    param_id=7002,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    door_type_a = doc.register(
        MockElementType(
            elem_id=3003,
            name="Single-Flush 900x2100",
            category_name="Doors",
            family_name="M_Single-Flush",
            parameters=[
                MockParameter(
                    "Type Comments",
                    MockStorageType.String,
                    "Standard Door",
                    param_id=-1002,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Fire Rating",
                    MockStorageType.String,
                    "FD60",
                    param_id=-1009,
                    built_in_param=MockBuiltInParameter.DOOR_FIRE_RATING,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Hardware Set",
                    MockStorageType.String,
                    "HW-01",
                    param_id=8002,
                    is_shared=True,
                    guid=GUID_HARDWARE,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    window_type_a = doc.register(
        MockElementType(
            elem_id=3004,
            name="Fixed 1200x1500",
            category_name="Windows",
            family_name="M_Fixed",
            parameters=[
                MockParameter(
                    "Type Comments",
                    MockStorageType.String,
                    "Double Glazed",
                    param_id=-1002,
                    built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
                MockParameter(
                    "Hardware Set",
                    MockStorageType.String,
                    "HW-WIN-02",
                    param_id=8002,
                    is_shared=True,
                    guid=GUID_HARDWARE,
                    spec_id=MockSpecTypeId.String.Text,
                    doc=doc,
                ),
            ],
        )
    )

    for i in range(4):
        doc.register(
            MockElement(
                elem_id=100 + i,
                name=wall_type_a.Name,
                category_name="Walls",
                type_id=3001,
                family_name="Basic Wall",
                parameters=[
                    MockParameter(
                        "Comments",
                        MockStorageType.String,
                        "Wall Note" if i < 2 else "Other Wall Note",
                        param_id=-2001,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Unconnected Height",
                        MockStorageType.Double,
                        MockUnitUtils.ConvertToInternalUnits(3000.0 + i * 200.0, MockUnitTypeId.Millimeters),
                        param_id=-2002,
                        built_in_param=MockBuiltInParameter.WALL_USER_HEIGHT_PARAM,
                        spec_id=MockSpecTypeId.Length,
                        doc=doc,
                    ),
                    MockParameter(
                        "Structural",
                        MockStorageType.Integer,
                        1 if i % 2 == 0 else 0,
                        param_id=-2003,
                        built_in_param=MockBuiltInParameter.WALL_STRUCTURAL_SIGNIFICANT,
                        spec_id=MockSpecTypeId.Boolean.YesNo,
                        doc=doc,
                    ),
                    MockParameter(
                        "Work Package",
                        MockStorageType.String,
                        "WP-01",
                        param_id=7001,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "QA Sequence",
                        MockStorageType.Integer,
                        10 + i,
                        param_id=8001,
                        is_shared=True,
                        guid=GUID_PACKAGE,
                        spec_id=MockSpecTypeId.Int.Integer,
                        doc=doc,
                    ),
                    MockParameter(
                        "Structural Material",
                        MockStorageType.ElementId,
                        mat_concrete.Id,
                        param_id=-2004,
                        built_in_param=MockBuiltInParameter.STRUCTURAL_MATERIAL_PARAM,
                        doc=doc,
                    ),
                    MockParameter(
                        "Length",
                        MockStorageType.Double,
                        MockUnitUtils.ConvertToInternalUnits(5000.0, MockUnitTypeId.Millimeters),
                        param_id=-2009,
                        is_read_only=True,
                        built_in_param=MockBuiltInParameter.CURVE_ELEM_LENGTH,
                        spec_id=MockSpecTypeId.Length,
                        doc=doc,
                    ),
                ],
            )
        )

    for i in range(2):
        doc.register(
            MockElement(
                elem_id=200 + i,
                name=floor_type_a.Name,
                category_name="Floors",
                type_id=3002,
                family_name="Floor",
                parameters=[
                    MockParameter(
                        "Comments",
                        MockStorageType.String,
                        "Floor Slab",
                        param_id=-2001,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Work Package",
                        MockStorageType.String,
                        "WP-01",
                        param_id=7001,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Load Factor",
                        MockStorageType.Double,
                        1.35,
                        param_id=8500,
                        is_shared=False,
                        spec_id=MockSpecTypeId.Number,
                        doc=doc,
                    ),
                ],
            )
        )

    for i in range(2):
        doc.register(
            MockElement(
                elem_id=300 + i,
                name=door_type_a.Name,
                category_name="Doors",
                type_id=3003,
                family_name="M_Single-Flush",
                parameters=[
                    MockParameter(
                        "Comments",
                        MockStorageType.String,
                        "Door Comment",
                        param_id=-2001,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Mark",
                        MockStorageType.String,
                        "D-0{}".format(i + 1),
                        param_id=-2010,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_MARK,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Swing Angle",
                        MockStorageType.Double,
                        MockUnitUtils.ConvertToInternalUnits(90.0, MockUnitTypeId.Degrees),
                        param_id=8600,
                        spec_id=MockSpecTypeId.Angle,
                        doc=doc,
                    ),
                    MockParameter(
                        "Structural Material",
                        MockStorageType.ElementId,
                        mat_timber.Id,
                        param_id=-2004,
                        built_in_param=MockBuiltInParameter.STRUCTURAL_MATERIAL_PARAM,
                        doc=doc,
                    ),
                ],
            )
        )

    for i in range(2):
        doc.register(
            MockElement(
                elem_id=400 + i,
                name=window_type_a.Name,
                category_name="Windows",
                type_id=3004,
                family_name="M_Fixed",
                parameters=[
                    MockParameter(
                        "Comments",
                        MockStorageType.String,
                        "Window Comment",
                        param_id=-2001,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                    MockParameter(
                        "Mark",
                        MockStorageType.String,
                        "W-0{}".format(i + 1),
                        param_id=-2010,
                        is_read_only=(i == 1),
                        built_in_param=MockBuiltInParameter.ALL_MODEL_MARK,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=doc,
                    ),
                ],
            )
        )

    return doc, {
        "mat_concrete": mat_concrete,
        "mat_timber": mat_timber,
        "mat_steel": mat_steel,
    }


class TestStage5Comprehensive(unittest.TestCase):
    """End-to-end Stage 5 verification across lib/Models, lib/Service, lib/ViewModels, and lib/UI."""

    def setUp(self):
        self.doc, self.refs = _build_multi_category_project()
        self.all_ids = [100, 101, 102, 103, 200, 201, 300, 301, 400, 401]

    def _get_param(self, vm, name, scope):
        for p in vm.all_parameters:
            if p.ParameterName == name and p.Scope == scope:
                return p
        self.fail("Parameter ({}, {}) not found".format(name, scope))

    def test_multi_category_selection_and_refresh(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()
        self.assertTrue(vm.selection_snapshot.IsEmpty)

        uidoc.Selection.set_ids([100, 101, 102, 103])
        vm.refresh_selection()
        self.assertEqual(vm.selection_snapshot.TotalSelectedCount, 4)

        uidoc.Selection.set_ids([200, 201])
        vm.refresh_selection()
        self.assertEqual(vm.selection_snapshot.TotalSelectedCount, 2)

        uidoc.Selection.set_ids([300, 301, 400, 401])
        vm.refresh_selection()
        self.assertEqual(vm.selection_snapshot.TotalSelectedCount, 4)

        uidoc.Selection.set_ids(self.all_ids)
        vm.refresh_selection()
        self.assertEqual(vm.selection_snapshot.TotalSelectedCount, 10)
        self.assertEqual(vm.selection_snapshot.CategoryCount, 4)
        self.assertEqual(vm.selection_snapshot.UniqueTypeCount, 4)

        comments = self._get_param(vm, "Comments", SCOPE_INSTANCE)
        self.assertEqual(comments.ElementCount, 10)
        self.assertEqual(comments.CurrentValue, MULTIPLE_VALUES_TEXT)

        wp = self._get_param(vm, "Work Package", SCOPE_INSTANCE)
        self.assertEqual(wp.ElementCount, 6)
        self.assertEqual(wp.CurrentValue, "WP-01")

    def test_combined_search_and_filters_preserve_readonly_visibility(self):
        uidoc = MockUIDocument(self.doc, selected_ids=self.all_ids)
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        vm.update_filters(search_text="th")
        names = [p.ParameterName for p in vm.filtered_parameters]
        self.assertIn("Width", names)
        self.assertIn("Length", names)

        vm.update_filters(readonly_filter="Read-only")
        for p in vm.filtered_parameters:
            self.assertTrue(p.IsReadOnly)

        vm.clear_search()
        vm.update_filters(
            scope_filter=SCOPE_TYPE,
            storage_filter="String",
            source_filter=SOURCE_SHARED,
            readonly_filter="Editable",
        )
        self.assertEqual(len(vm.filtered_parameters), 1)
        self.assertEqual(vm.filtered_parameters[0].ParameterName, "Hardware Set")

    def test_batch_edit_string_and_partial_readonly_skip(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[300, 301, 400, 401])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mark_param = self._get_param(vm, "Mark", SCOPE_INSTANCE)
        self.assertFalse(mark_param.IsReadOnly)
        self.assertTrue(mark_param.IsPartiallyReadOnly)

        vm.select_parameter(mark_param)
        preview = vm.generate_preview("OPENING-X")
        self.assertEqual(preview.ModifiableCount, 3)
        self.assertEqual(preview.SkippedCount, 1)

        result = vm.execute_apply("OPENING-X")
        self.assertTrue(result.succeeded)
        self.assertEqual(result.modified_count, 3)
        self.assertEqual(result.skipped_count, 1)

    def test_batch_edit_integer_and_yes_no_semantics(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101, 102, 103])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        structural = self._get_param(vm, "Structural", SCOPE_INSTANCE)
        vm.select_parameter(structural)

        tx_before = len(self.doc.transactions)
        self.assertFalse(vm.validate_value("2").is_valid)
        self.assertFalse(vm.execute_apply("maybe").succeeded)
        self.assertEqual(len(self.doc.transactions), tx_before)

        ok_res = vm.execute_apply("No")
        self.assertTrue(ok_res.succeeded)
        self.assertEqual(structural.CurrentValue, "No")

        qa_seq = self._get_param(vm, "QA Sequence", SCOPE_INSTANCE)
        vm.select_parameter(qa_seq)
        self.assertFalse(vm.validate_value("12.5").is_valid)
        self.assertTrue(vm.execute_apply("99").succeeded)
        self.assertEqual(qa_seq.CurrentValue, "99")

    def test_batch_edit_double_units_and_unitless(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101, 200, 300])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        height = self._get_param(vm, "Unconnected Height", SCOPE_INSTANCE)
        vm.select_parameter(height)
        val_mm = vm.validate_value("4200")
        self.assertTrue(val_mm.is_valid)
        self.assertAlmostEqual(val_mm.internal_value, 4200.0 / 304.8, places=6)

        res_m = vm.execute_apply("3.6 m")
        self.assertTrue(res_m.succeeded)
        self.assertEqual(height.CurrentValue, "3600 mm")

        angle = self._get_param(vm, "Swing Angle", SCOPE_INSTANCE)
        vm.select_parameter(angle)
        self.assertTrue(vm.execute_apply("45").succeeded)
        self.assertAlmostEqual(
            angle.target_bindings[0].parameter.AsDouble(),
            math.radians(45.0),
            places=6,
        )

        load_factor = self._get_param(vm, "Load Factor", SCOPE_INSTANCE)
        vm.select_parameter(load_factor)
        self.assertTrue(vm.execute_apply("1.5").succeeded)
        self.assertEqual(load_factor.CurrentValue, "1.5")

    def test_batch_edit_element_id_safety(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101, 300])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        mat_param = self._get_param(vm, "Structural Material", SCOPE_INSTANCE)
        vm.select_parameter(mat_param)

        self.assertFalse(vm.validate_value("Concrete").is_valid)
        self.assertFalse(vm.validate_value("999999").is_valid)

        steel_id = str(self.refs["mat_steel"].Id.Value)
        res = vm.execute_apply(steel_id)
        self.assertTrue(res.succeeded)
        self.assertEqual(res.modified_count, 3)

    def test_type_parameter_warning_and_single_write_per_unique_type(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101, 102, 103, 200, 201])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        spec_ref = self._get_param(vm, "Specification Ref", SCOPE_TYPE)
        self.assertEqual(spec_ref.Source, SOURCE_PROJECT)
        vm.select_parameter(spec_ref)

        warning_text = vm.get_type_warning_text()
        self.assertIn("6 selected Instance(s)", warning_text)
        self.assertIn("2 unique Element Type(s)", warning_text)

        result = vm.execute_apply("SPEC-UNIFIED-2026")
        self.assertTrue(result.succeeded)
        self.assertEqual(result.modified_type_count, 2)
        for binding in spec_ref.target_bindings:
            self.assertEqual(binding.parameter.set_call_count, 1)

    def test_readonly_parameter_blocks_editing_cleanly(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 101])
        vm = BatchParameterViewModel(self.doc, uidoc, db_module=MockDB)
        vm.refresh_selection()

        width_type = self._get_param(vm, "Width", SCOPE_TYPE)
        vm.select_parameter(width_type)
        tx_before = len(self.doc.transactions)
        self.assertFalse(vm.execute_apply("300").succeeded)
        self.assertEqual(len(self.doc.transactions), tx_before)

    def test_ironpython27_syntax_and_lib_xaml_integrity(self):
        # Verify pushbutton contains only bundle.yaml, icon.png, icon.dark.png, script.py
        pb_entries = sorted(os.listdir(PUSHBUTTON_DIR))
        self.assertEqual(
            pb_entries,
            ["bundle.yaml", "icon.dark.png", "icon.png", "script.py"],
        )

        # Audit all .py files in lib/ and BatchParameterEditor.pushbutton/
        py_files = [os.path.join(PUSHBUTTON_DIR, "script.py")]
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
                if isinstance(node, ast.FunctionDef):
                    self.assertIsNone(node.returns, msg="Return annotation in {}".format(path))
                    for arg in node.args.args:
                        self.assertIsNone(arg.annotation, msg="Arg annotation in {}".format(path))
                self.assertNotIsInstance(node, ast.YieldFrom, msg="yield from in {}".format(path))
                if hasattr(ast, "NamedExpr"):
                    self.assertNotIsInstance(node, ast.NamedExpr, msg=":= in {}".format(path))
                if isinstance(node, ast.ClassDef):
                    self.assertGreater(len(node.bases), 0, msg="Class without base in {}".format(path))

        # Audit lib/UI/batch_parameter_editor.xaml against lib/UI/BatchParameterEditorWindow.py
        xaml_path = os.path.join(LIB_DIR, "UI", "batch_parameter_editor.xaml")
        xaml_root = ET.parse(xaml_path).getroot()
        self.assertIsNone(
            xaml_root.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Class")
        )

        xaml_names = set()
        for elem in xaml_root.iter():
            name_attr = elem.attrib.get("{http://schemas.microsoft.com/winfx/2006/xaml}Name")
            if name_attr:
                xaml_names.add(name_attr)

        win_py_path = os.path.join(LIB_DIR, "UI", "BatchParameterEditorWindow.py")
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
