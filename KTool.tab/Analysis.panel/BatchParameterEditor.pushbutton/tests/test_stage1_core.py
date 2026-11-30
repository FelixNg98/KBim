# -*- coding: utf-8 -*-
"""Stage 1 & Stage 2 unit tests: Selection, Type Deduplication, Classification, and Collection."""

import os
import sys
import unittest

PUSHBUTTON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PUSHBUTTON_DIR not in sys.path:
    sys.path.insert(0, PUSHBUTTON_DIR)

from models.parameter_item import (
    MULTIPLE_VALUES_TEXT,
    SCOPE_INSTANCE,
    SCOPE_TYPE,
    SOURCE_BUILTIN,
    SOURCE_PROJECT,
    SOURCE_SHARED,
    SOURCE_UNKNOWN,
)
from services.parameter_collector import ParameterCollectorService
from services.selection_service import SelectionService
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


SHARED_GUID_ACOUSTIC = "11111111-2222-3333-4444-555555555555"
SHARED_GUID_FIRE = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


class TestStage1AndStage2Core(unittest.TestCase):
    """Verifies Stage 1 Core Logic and Stage 2 Data Models before building UI."""

    def setUp(self):
        self.doc = MockDocument()

        # Register Project Parameter bindings in doc.ParameterBindings
        self.proj_inst_def = MockDefinition("Construction Zone", param_id=5001)
        self.proj_type_def = MockDefinition("Cost Code", param_id=5002)
        self.doc.ParameterBindings.add(self.proj_inst_def, MockInstanceBinding())
        self.doc.ParameterBindings.add(self.proj_type_def, MockTypeBinding())

        # Register a Material element for ElementId testing
        self.concrete_mat = self.doc.register(
            MockElement(9001, "Concrete C30/37", "Materials")
        )

        # Register WallType 200mm shared by 3 Wall instances
        self.wall_type_200 = self.doc.register(
            MockElementType(
                elem_id=2001,
                name="Generic - 200mm",
                category_name="Walls",
                family_name="Basic Wall",
                parameters=[
                    MockParameter(
                        name="Width",
                        storage_type=MockStorageType.Double,
                        value=MockUnitUtils.ConvertToInternalUnits(200.0, MockUnitTypeId.Millimeters),
                        param_id=-1001,
                        is_read_only=True,
                        built_in_param=MockBuiltInParameter.WALL_ATTR_WIDTH_PARAM,
                        spec_id=MockSpecTypeId.Length,
                        doc=self.doc,
                    ),
                    MockParameter(
                        name="Type Comments",
                        storage_type=MockStorageType.String,
                        value="Exterior Envelope",
                        param_id=-1002,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                    MockParameter(
                        name="Cost Code",
                        storage_type=MockStorageType.String,
                        value="WALL-EXT-01",
                        param_id=5002,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                    MockParameter(
                        name="Fire Rating Shared",
                        storage_type=MockStorageType.String,
                        value="EI60",
                        param_id=6001,
                        is_shared=True,
                        guid=SHARED_GUID_FIRE,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                ],
            )
        )

        # Create 3 Wall instances sharing WallType 2001 with mixed & identical values
        self.walls = []
        heights_mm = [3000.0, 3000.0, 3500.0]
        comments = ["Zone A", "Zone A", "Zone A"]
        zones = ["Sector 1", "Sector 2", "Sector 1"]
        for idx in range(3):
            w = self.doc.register(
                MockElement(
                    elem_id=101 + idx,
                    name="Generic - 200mm",
                    category_name="Walls",
                    type_id=2001,
                    family_name="Basic Wall",
                    parameters=[
                        MockParameter(
                            name="Comments",
                            storage_type=MockStorageType.String,
                            value=comments[idx],
                            param_id=-2001,
                            built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                            spec_id=MockSpecTypeId.String.Text,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Unconnected Height",
                            storage_type=MockStorageType.Double,
                            value=MockUnitUtils.ConvertToInternalUnits(
                                heights_mm[idx], MockUnitTypeId.Millimeters
                            ),
                            param_id=-2002,
                            built_in_param=MockBuiltInParameter.WALL_USER_HEIGHT_PARAM,
                            spec_id=MockSpecTypeId.Length,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Structural",
                            storage_type=MockStorageType.Integer,
                            value=1,
                            param_id=-2003,
                            built_in_param=MockBuiltInParameter.WALL_STRUCTURAL_SIGNIFICANT,
                            spec_id=MockSpecTypeId.Boolean.YesNo,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Construction Zone",
                            storage_type=MockStorageType.String,
                            value=zones[idx],
                            param_id=5001,
                            spec_id=MockSpecTypeId.String.Text,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Acoustic Rating",
                            storage_type=MockStorageType.Integer,
                            value=45,
                            param_id=6002,
                            is_shared=True,
                            guid=SHARED_GUID_ACOUSTIC,
                            spec_id=MockSpecTypeId.Int.Integer,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Structural Material",
                            storage_type=MockStorageType.ElementId,
                            value=self.concrete_mat.Id,
                            param_id=-2004,
                            built_in_param=MockBuiltInParameter.STRUCTURAL_MATERIAL_PARAM,
                            doc=self.doc,
                        ),
                        MockParameter(
                            name="Family and Type",
                            storage_type=MockStorageType.ElementId,
                            value=self.wall_type_200.Id,
                            param_id=-2005,
                            is_read_only=False,
                            built_in_param=MockBuiltInParameter.ELEM_FAMILY_AND_TYPE_PARAM,
                            doc=self.doc,
                        ),
                    ],
                )
            )
            self.walls.append(w)

        # Register a Door Type + Door Instance with a local non-shared Family parameter
        self.door_type = self.doc.register(
            MockElementType(
                elem_id=2002,
                name="0900 x 2100mm",
                category_name="Doors",
                family_name="Single-Flush",
                parameters=[
                    MockParameter(
                        name="Type Comments",
                        storage_type=MockStorageType.String,
                        value="Interior Door",
                        param_id=-1002,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_TYPE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                    MockParameter(
                        name="Fire Rating Shared",
                        storage_type=MockStorageType.String,
                        value="EI30",
                        param_id=6001,
                        is_shared=True,
                        guid=SHARED_GUID_FIRE,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                ],
            )
        )
        self.door = self.doc.register(
            MockElement(
                elem_id=104,
                name="0900 x 2100mm",
                category_name="Doors",
                type_id=2002,
                family_name="Single-Flush",
                parameters=[
                    MockParameter(
                        name="Comments",
                        storage_type=MockStorageType.String,
                        value="Zone A",
                        param_id=-2001,
                        built_in_param=MockBuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS,
                        spec_id=MockSpecTypeId.String.Text,
                        doc=self.doc,
                    ),
                    # Non-shared, non-built-in, NOT in doc.ParameterBindings -> Unknown
                    MockParameter(
                        name="Door Panel Undercut",
                        storage_type=MockStorageType.Double,
                        value=MockUnitUtils.ConvertToInternalUnits(10.0, MockUnitTypeId.Millimeters),
                        param_id=8888,
                        is_shared=False,
                        built_in_param=MockBuiltInParameter.INVALID,
                        spec_id=MockSpecTypeId.Length,
                        doc=self.doc,
                    ),
                ],
            )
        )

    def test_empty_selection_handled_gracefully(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[])
        sel_svc = SelectionService(self.doc, uidoc, db_module=MockDB)
        snapshot = sel_svc.get_selection_snapshot()

        self.assertTrue(snapshot.IsEmpty)
        self.assertEqual(snapshot.TotalSelectedCount, 0)
        self.assertEqual(snapshot.UniqueTypeCount, 0)

        col_svc = ParameterCollectorService(self.doc, db_module=MockDB)
        params = col_svc.collect_parameters(snapshot)
        self.assertEqual(params, [])

    def test_type_deduplication_and_grouping(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102, 103, 104])
        self.doc.get_element_counts.clear()

        sel_svc = SelectionService(self.doc, uidoc, db_module=MockDB)
        snapshot = sel_svc.get_selection_snapshot()

        self.assertEqual(snapshot.TotalSelectedCount, 4)
        self.assertEqual(snapshot.CategoryCount, 2)
        self.assertEqual(snapshot.UniqueTypeCount, 2)

        # WallType 2001 must be fetched via doc.GetElement ONCE despite 3 selected Wall instances!
        self.assertEqual(self.doc.get_element_counts.get(2001), 1)
        self.assertEqual(self.doc.get_element_counts.get(2002), 1)

        wall_group = snapshot.type_groups_by_id[2001]
        self.assertEqual(wall_group.SelectedInstanceCount, 3)

        col_svc = ParameterCollectorService(self.doc, db_module=MockDB)
        col_svc.collect_parameters(snapshot)

        # WallType.Parameters must only be iterated ONCE!
        self.assertEqual(self.wall_type_200.param_iter_count, 1)
        self.assertEqual(self.door_type.param_iter_count, 1)

    def test_parameter_classification_and_multiple_values(self):
        uidoc = MockUIDocument(self.doc, selected_ids=[101, 102, 103, 104])
        snapshot = SelectionService(self.doc, uidoc, db_module=MockDB).get_selection_snapshot()
        params = ParameterCollectorService(self.doc, db_module=MockDB).collect_parameters(snapshot)

        by_name_scope = dict(((p.ParameterName, p.Scope), p) for p in params)

        # 1. Built-in Instance Parameter common across all 4 elements ("Zone A")
        comments = by_name_scope[("Comments", SCOPE_INSTANCE)]
        self.assertEqual(comments.Source, SOURCE_BUILTIN)
        self.assertEqual(comments.BuiltInIdText, "ALL_MODEL_INSTANCE_COMMENTS")
        self.assertEqual(comments.ElementCount, 4)
        self.assertFalse(comments.HasMultipleValues)
        self.assertEqual(comments.CurrentValue, "Zone A")

        # 2. Built-in Instance Double Parameter on 3 Walls with different heights -> Multiple Values
        height = by_name_scope[("Unconnected Height", SCOPE_INSTANCE)]
        self.assertEqual(height.Source, SOURCE_BUILTIN)
        self.assertEqual(height.ElementCount, 3)
        self.assertTrue(height.HasMultipleValues)
        self.assertEqual(height.CurrentValue, MULTIPLE_VALUES_TEXT)
        self.assertEqual(height.unit_label, "Millimeters")

        # 3. Yes/No Integer Parameter
        structural = by_name_scope[("Structural", SCOPE_INSTANCE)]
        self.assertTrue(structural.is_yes_no)
        self.assertEqual(structural.CurrentValue, "Yes")

        # 4. Project Parameter (Instance vs Type never confused)
        zone = by_name_scope[("Construction Zone", SCOPE_INSTANCE)]
        self.assertEqual(zone.Source, SOURCE_PROJECT)
        self.assertEqual(zone.ElementCount, 3)
        self.assertTrue(zone.HasMultipleValues)
        self.assertEqual(zone.CurrentValue, MULTIPLE_VALUES_TEXT)

        cost_code = by_name_scope[("Cost Code", SCOPE_TYPE)]
        self.assertEqual(cost_code.Source, SOURCE_PROJECT)
        self.assertEqual(cost_code.Scope, SCOPE_TYPE)
        self.assertEqual(cost_code.UniqueTypeCount, 1)
        self.assertEqual(cost_code.ElementCount, 3)
        self.assertEqual(cost_code.CurrentValue, "WALL-EXT-01")

        # 5. Shared Parameter (Instance & Type)
        acoustic = by_name_scope[("Acoustic Rating", SCOPE_INSTANCE)]
        self.assertEqual(acoustic.Source, SOURCE_SHARED)
        self.assertEqual(acoustic.GuidText, SHARED_GUID_ACOUSTIC)
        self.assertEqual(acoustic.CurrentValue, "45")

        fire_shared = by_name_scope[("Fire Rating Shared", SCOPE_TYPE)]
        self.assertEqual(fire_shared.Source, SOURCE_SHARED)
        self.assertEqual(fire_shared.GuidText, SHARED_GUID_FIRE)
        self.assertEqual(fire_shared.UniqueTypeCount, 2)
        self.assertEqual(fire_shared.ElementCount, 4)
        self.assertTrue(fire_shared.HasMultipleValues)
        self.assertEqual(fire_shared.CurrentValue, MULTIPLE_VALUES_TEXT)

        # 6. Non-shared, non-built-in unbound family parameter -> Unknown (not guessed as Project!)
        undercut = by_name_scope[("Door Panel Undercut", SCOPE_INSTANCE)]
        self.assertEqual(undercut.Source, SOURCE_UNKNOWN)
        self.assertEqual(undercut.ElementCount, 1)
        self.assertEqual(undercut.CurrentValue, "10 mm")

        # 7. Read-only Width Type Parameter & Protected System ElementId Parameter
        width = by_name_scope[("Width", SCOPE_TYPE)]
        self.assertTrue(width.IsReadOnly)
        self.assertEqual(width.ReadOnlyText, "Yes")

        fam_and_type = by_name_scope[("Family and Type", SCOPE_INSTANCE)]
        self.assertTrue(fam_and_type.IsReadOnly)
        self.assertIn("protected", fam_and_type.ReadOnlyExplanation.lower())


if __name__ == "__main__":
    unittest.main()
