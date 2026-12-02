# -*- coding: utf-8 -*-
"""Unit tests for SelectHost host_service and XAML structure."""

import os
import sys
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
for _p in (LIB_DIR, REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from Service.host_service import (  # noqa: E402
    HostResultItem,
    collect_host_items,
    collect_unique_host_ids,
    get_host_element,
    select_elements_in_revit,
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


class MockCategory(object):
    def __init__(self, name):
        self.Name = name


class MockElement(object):
    def __init__(self, elem_id, name, category_name="Walls"):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self.Category = MockCategory(category_name) if category_name else None


class MockReference(object):
    def __init__(self, elem_id):
        self.ElementId = MockElementId(elem_id)


class MockFamilyInstance(MockElement):
    def __init__(self, elem_id, name, category_name="Doors", host=None, host_face=None):
        super(MockFamilyInstance, self).__init__(elem_id, name, category_name)
        self.Host = host
        self.HostFace = host_face


class MockDB(object):
    ElementId = MockElementId
    FamilyInstance = MockFamilyInstance


class MockDocument(object):
    def __init__(self, elements):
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
    def __init__(self, doc, selected_ids=None):
        self.Document = doc
        self.Selection = MockSelection(selected_ids)


class TestHostService(unittest.TestCase):
    def setUp(self):
        self.wall = MockElement(101, "Basic Wall 200mm", "Walls")
        self.floor = MockElement(102, "Concrete Slab 150mm", "Floors")
        self.door = MockFamilyInstance(201, "Single Door 900x2100", "Doors", host=self.wall)
        self.window = MockFamilyInstance(202, "Fixed Window 1200", "Windows", host=self.wall)
        self.fixture = MockFamilyInstance(
            203,
            "Floor Drain",
            "Plumbing Fixtures",
            host=None,
            host_face=MockReference(102),
        )
        self.free_furniture = MockFamilyInstance(204, "Desk 1400", "Furniture", host=None)

        self.doc = MockDocument(
            [self.wall, self.floor, self.door, self.window, self.fixture, self.free_furniture]
        )

    def test_get_host_element_direct_host(self):
        host = get_host_element(self.doc, self.door, db_module=MockDB)
        self.assertIs(host, self.wall)

    def test_get_host_element_host_face_fallback(self):
        host = get_host_element(self.doc, self.fixture, db_module=MockDB)
        self.assertIs(host, self.floor)

    def test_get_host_element_no_host_and_non_family(self):
        self.assertIsNone(get_host_element(self.doc, self.free_furniture, db_module=MockDB))
        self.assertIsNone(get_host_element(self.doc, self.wall, db_module=MockDB))

    def test_collect_host_items_and_unique_hosts(self):
        uidoc = MockUIDocument(
            self.doc,
            [self.door.Id, self.window.Id, self.fixture.Id, self.free_furniture.Id],
        )
        items = collect_host_items(self.doc, uidoc, db_module=MockDB)
        self.assertEqual(len(items), 4)

        self.assertTrue(items[0].HasHost)
        self.assertEqual(items[0].HostName, "Basic Wall 200mm")
        self.assertEqual(items[0].HostCategory, "Walls")
        self.assertEqual(items[0].HostIdDisplay, "101")

        self.assertTrue(items[2].HasHost)
        self.assertEqual(items[2].HostName, "Concrete Slab 150mm")
        self.assertEqual(items[2].HostIdDisplay, "102")

        self.assertFalse(items[3].HasHost)
        self.assertEqual(items[3].HostName, "No Host")
        self.assertEqual(items[3].HostIdDisplay, "-")

        # door and window share wall (101), fixture has floor (102) -> 2 unique hosts
        unique_ids = collect_unique_host_ids(items, db_module=MockDB)
        self.assertEqual([eid.Value for eid in unique_ids], [101, 102])

    def test_select_elements_in_revit_deduplicates_and_sets_selection(self):
        uidoc = MockUIDocument(self.doc, [self.door.Id])
        count = select_elements_in_revit(
            uidoc,
            [self.wall.Id, self.wall.Id, MockElementId.InvalidElementId, self.floor.Id],
            db_module=MockDB,
        )
        self.assertEqual(count, 2)
        self.assertEqual([eid.Value for eid in uidoc.Selection.last_set_ids], [101, 102])

    def test_select_host_xaml_is_valid_xml(self):
        xaml_path = os.path.join(LIB_DIR, "UI", "select_host.xaml")
        self.assertTrue(os.path.isfile(xaml_path))
        tree = ET.parse(xaml_path)
        root = tree.getroot()
        self.assertTrue(root.tag.endswith("Window"))


if __name__ == "__main__":
    unittest.main()
