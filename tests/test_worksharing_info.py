# -*- coding: utf-8 -*-
"""Standalone unit tests for concise WorksharingInfo (Element Ownership & History)."""

import ast
import os
import sys
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR = os.path.join(REPO_ROOT, "lib")
if LIB_DIR not in sys.path:
    sys.path.insert(0, LIB_DIR)

from Service import worksharing_service as ws_svc  # noqa: E402


class FakeElementId(object):
    def __init__(self, val):
        self.Value = int(val)

    def __eq__(self, other):
        return isinstance(other, FakeElementId) and self.Value == other.Value

    def __hash__(self):
        return hash(self.Value)


FakeElementId.InvalidElementId = FakeElementId(-1)


class FakeLegacyElementId(object):
    def __init__(self, val):
        self.IntegerValue = int(val)


class FakeTooltipInfo(object):
    def __init__(self, creator="", last_changed_by="", owner="", requesters=None):
        self.Creator = creator
        self.LastChangedBy = last_changed_by
        self.Owner = owner
        self._requesters = list(requesters) if requesters else []

    def GetRequesters(self):
        return list(self._requesters)


class FakeCategory(object):
    def __init__(self, name):
        self.Name = name


class FakeElement(object):
    def __init__(self, elem_id, category_name="Walls"):
        self.Id = elem_id
        self.Category = FakeCategory(category_name)


class FakeDocument(object):
    def __init__(self, is_workshared=True, elements=None):
        self.IsWorkshared = is_workshared
        self._elements = {}
        for elem in (elements or []):
            val = getattr(elem.Id, "Value", getattr(elem.Id, "IntegerValue", -1))
            self._elements[int(val)] = elem

    def GetElement(self, eid):
        val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
        return self._elements.get(int(val))


class FakeSelection(object):
    def __init__(self, ids):
        self._ids = list(ids)

    def GetElementIds(self):
        return list(self._ids)


class FakeUIDoc(object):
    def __init__(self, ids):
        self.Selection = FakeSelection(ids)


class FakeDBModule(object):
    ElementId = FakeElementId

    def __init__(self, tooltips=None, checkouts=None):
        self._tooltips = tooltips or {}
        self._checkouts = checkouts or {}
        parent = self

        class _WorksharingUtils(object):
            @staticmethod
            def GetWorksharingTooltipInfo(doc, eid):
                val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
                return parent._tooltips.get(int(val))

            @staticmethod
            def GetCheckoutStatus(doc, eid):
                val = getattr(eid, "Value", getattr(eid, "IntegerValue", -1))
                return parent._checkouts.get(int(val), "CheckoutStatus.NotOwned")

        self.WorksharingUtils = _WorksharingUtils


class TestElementOwnershipAndHistory(unittest.TestCase):
    def test_not_workshared_dialog(self):
        dlg = ws_svc.build_not_workshared_dialog_content()
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertIn("not workshared", dlg.main_instruction.lower())
        self.assertEqual(dlg.expanded_content, "")

    def test_single_element_ownership_and_history_minimal(self):
        wall = FakeElement(FakeElementId(123456), category_name="Walls")
        doc = FakeDocument(is_workshared=True, elements=[wall])
        db = FakeDBModule(
            tooltips={
                123456: FakeTooltipInfo(
                    creator="architect.a",
                    last_changed_by="user.b",
                    owner="user.b",
                    requesters=["khanh.bim"],
                )
            },
            checkouts={123456: "CheckoutStatus.OwnedByOtherUser"},
        )

        info = ws_svc.collect_element_ownership_info(doc, wall, db_module=db)
        self.assertEqual(info.element_id, 123456)
        self.assertEqual(info.creator, "architect.a")
        self.assertEqual(info.last_changed_by, "user.b")
        self.assertEqual(info.owner, "user.b")
        self.assertEqual(info.requesters, ["khanh.bim"])
        self.assertTrue(info.is_locked_by_other)

        dlg = ws_svc.build_element_dialog_content(info)
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertEqual(dlg.main_instruction, "Walls (ID: 123456)")
        self.assertIn("Creator:          architect.a", dlg.main_content)
        self.assertIn("Last Changed By:  user.b", dlg.main_content)
        self.assertIn("Current Owner:    user.b", dlg.main_content)
        self.assertIn("Checkout Status:  Owned by Other User (Locked)", dlg.main_content)
        self.assertIn("Edit Requests:    khanh.bim", dlg.main_content)
        self.assertEqual(dlg.expanded_content, "")
        self.assertNotIn("Workset", dlg.main_content)
        self.assertNotIn("Central Sync", dlg.main_content)

    def test_single_element_without_requesters_omits_edit_requests_line(self):
        col = FakeElement(FakeLegacyElementId(777), category_name="Structural Columns")
        doc = FakeDocument(is_workshared=True, elements=[col])
        db = FakeDBModule(
            tooltips={777: FakeTooltipInfo(creator="eng.1", last_changed_by="eng.2", owner="")},
            checkouts={777: "CheckoutStatus.NotOwned"},
        )

        info = ws_svc.collect_element_ownership_info(doc, col, db_module=db)
        dlg = ws_svc.build_element_dialog_content(info)
        self.assertEqual(dlg.icon_kind, "Information")
        self.assertNotIn("Edit Requests", dlg.main_content)

    def test_multi_element_selection_dedup_and_summary(self):
        elements = []
        tooltips = {}
        checkouts = {}
        ids = []
        for idx in range(1, 31):
            eid = FakeElementId(1000 + idx)
            elements.append(FakeElement(eid, category_name="Walls"))
            tooltips[1000 + idx] = FakeTooltipInfo(
                creator="userA" if idx % 2 == 0 else "userB",
                last_changed_by="khanh",
                owner="otherUser" if idx == 1 else "",
            )
            checkouts[1000 + idx] = (
                "CheckoutStatus.OwnedByOtherUser" if idx == 1 else "CheckoutStatus.NotOwned"
            )
            ids.append(eid)

        ids.append(FakeElementId(1001))
        ids.append(FakeElementId.InvalidElementId)

        doc = FakeDocument(is_workshared=True, elements=elements)
        uidoc = FakeUIDoc(ids)
        db = FakeDBModule(tooltips=tooltips, checkouts=checkouts)

        selected = ws_svc.collect_selected_elements_ownership_info(doc, uidoc, db_module=db)
        self.assertEqual(len(selected), 30)

        dlg = ws_svc.build_multi_element_dialog_content(selected)
        self.assertEqual(dlg.icon_kind, "Warning")
        self.assertIn("30 Selected Elements", dlg.main_instruction)
        self.assertIn("Creators:", dlg.main_content)
        self.assertIn("Last Changed By:", dlg.main_content)
        self.assertIn("Current Owners:", dlg.main_content)
        self.assertIn("Checkout Status:", dlg.main_content)
        self.assertIn("... and 5 more element(s).", dlg.expanded_content)


class TestBundleAndCompatibility(unittest.TestCase):
    def test_bundle_files_exist(self):
        bundle_dir = os.path.join(
            REPO_ROOT,
            "KTool.tab",
            "Analysis.panel",
            "WorksharingInfo.pushbutton",
        )
        for fname in ("script.py", "bundle.yaml", "README.md", "icon.png", "icon.dark.png"):
            self.assertTrue(os.path.isfile(os.path.join(bundle_dir, fname)))

    def test_ironpython_compatible_syntax_no_fstrings(self):
        files_to_check = [
            os.path.join(LIB_DIR, "Service", "worksharing_service.py"),
            os.path.join(
                REPO_ROOT,
                "KTool.tab",
                "Analysis.panel",
                "WorksharingInfo.pushbutton",
                "script.py",
            ),
        ]
        for fpath in files_to_check:
            with open(fpath, "r", encoding="utf-8") as fh:
                source = fh.read()
            tree = ast.parse(source, filename=fpath)
            for node in ast.walk(tree):
                self.assertFalse(
                    isinstance(node, ast.JoinedStr),
                    "f-string found in {0}".format(fpath),
                )


if __name__ == "__main__":
    unittest.main()
