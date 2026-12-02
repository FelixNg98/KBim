# -*- coding: utf-8 -*-
"""Unit tests for QC_Level pure logic and XAML validity."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from Service import qc_level_logic as qcl  # noqa: E402


class _IdWithValue(object):
    def __init__(self, val):
        self.Value = val


class _IdWithIntVal(object):
    def __init__(self, val):
        self.IntegerValue = val


class _FakeLevel(object):
    def __init__(self, name):
        self.Name = name


class TestQCLevelLogic(unittest.TestCase):
    def test_get_id_value_supports_revit_2024_and_legacy(self):
        self.assertEqual(qcl.get_id_value(_IdWithValue(123456)), 123456)
        self.assertEqual(qcl.get_id_value(_IdWithIntVal(789)), 789)
        self.assertEqual(qcl.get_id_value(None), -1)

    def test_compute_expected_level_picks_highest_below_or_equal(self):
        l1 = _FakeLevel("Level 1")
        l2 = _FakeLevel("Level 2")
        l3 = _FakeLevel("Level 3")
        level_elevs = [(l1, 0.0), (l2, 10.0), (l3, 20.0)]

        self.assertIs(qcl.compute_expected_level(10.0, level_elevs, l1), l2)
        self.assertIs(qcl.compute_expected_level(15.5, level_elevs, l1), l2)
        self.assertIs(qcl.compute_expected_level(25.0, level_elevs, l1), l3)

    def test_compute_expected_level_falls_back_to_min_level(self):
        l1 = _FakeLevel("Level 1")
        l2 = _FakeLevel("Level 2")
        level_elevs = [(l1, 0.0), (l2, 10.0)]

        self.assertIs(qcl.compute_expected_level(-5.0, level_elevs, l1), l1)

    def test_filter_mismatch_items(self):
        items = [
            qcl.LevelMismatchItem(
                None, _IdWithValue(101), "Doors", "Single-Flush: 36x84",
                "Level 1", None, "Level 2", 12.5
            ),
            qcl.LevelMismatchItem(
                None, _IdWithValue(102), "Furniture", "Desk: 60x30",
                "Level 2", None, "Level 1", 2.0
            ),
            qcl.LevelMismatchItem(
                None, _IdWithValue(103), "Doors", "Double-Glass: 72x84",
                "Level 1", None, "Level 3", 22.0
            ),
        ]

        self.assertEqual(len(qcl.filter_mismatch_items(items)), 3)
        self.assertEqual(
            [i.ElementIdDisplay for i in qcl.filter_mismatch_items(items, category_filter="Doors")],
            ["101", "103"],
        )
        self.assertEqual(
            [i.ElementIdDisplay for i in qcl.filter_mismatch_items(items, level_filter="Level 1")],
            ["102"],
        )
        self.assertEqual(
            [i.ElementIdDisplay for i in qcl.filter_mismatch_items(items, search_text="desk")],
            ["102"],
        )
        self.assertEqual(
            [i.ElementIdDisplay for i in qcl.filter_mismatch_items(items, search_text="103")],
            ["103"],
        )

    def test_xaml_is_well_formed_and_has_expected_controls(self):
        xaml_path = os.path.join(LIB_DIR, "UI", "qc_level.xaml")
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        names = set()
        for elem in root.iter():
            for attr_key, attr_val in elem.attrib.items():
                if attr_key.endswith("Name"):
                    names.add(attr_val)

        expected = {
            "SubtitleText",
            "RescanButton",
            "SummaryText",
            "CategoryFilterCombo",
            "LevelFilterCombo",
            "SearchBox",
            "ClearFiltersButton",
            "MismatchedGrid",
            "EmptyStateText",
            "StatusText",
            "SelectSelectedButton",
            "CreateQCButton",
            "CloseButton",
        }
        self.assertTrue(expected.issubset(names))


if __name__ == "__main__":
    unittest.main()
