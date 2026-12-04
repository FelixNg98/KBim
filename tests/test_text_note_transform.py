# -*- coding: utf-8 -*-
"""Comprehensive unit tests for TextTransform.pushbutton (TextNote formatting & transform)."""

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

from Models.text_rename_options import (
    CASE_LOWER,
    CASE_NO_CHANGE,
    CASE_SENTENCE,
    CASE_TITLE,
    CASE_UPPER,
)
from Service.text_note_service import (
    READONLY_REASON_GROUP,
    READONLY_REASON_WORKSET,
    TextNoteService,
    format_multiline_preview,
    normalize_text_note_for_transform,
    prepare_text_note_for_revit,
)
from ViewModels.text_note_transform_viewmodel import (
    STATUS_EMPTY_RESULT,
    TextNoteTransformViewModel,
)
from tests.mock_revit_api import (
    MockDB,
    MockDocument,
    MockElement,
    MockElementId,
    MockElementType,
    MockUIDocument,
)


class MockFormatStatus(object):
    All = "FormatStatus.All"
    Mixed = "FormatStatus.Mixed"


setattr(MockFormatStatus, "None", "FormatStatus.None")


class MockCheckoutStatus(object):
    OwnedByCurrentUser = "OwnedByCurrentUser"
    OwnedByOtherUser = "OwnedByOtherUser"
    NotOwned = "NotOwned"


class MockFormattedText(object):
    def __init__(self, all_caps_status=None):
        self.all_caps_status = (
            all_caps_status
            if all_caps_status is not None
            else getattr(MockFormatStatus, "None")
        )
        self.set_all_caps_calls = []

    def GetAllCapsStatus(self):
        return self.all_caps_status

    def SetAllCapsStatus(self, value):
        self.set_all_caps_calls.append(bool(value))
        self.all_caps_status = (
            MockFormatStatus.All if value else getattr(MockFormatStatus, "None")
        )


class MockTextNote(MockElement):
    def __init__(
        self,
        elem_id,
        text,
        doc,
        type_id=9001,
        owner_view_id=8001,
        group_id=-1,
        all_caps_status=None,
    ):
        super(MockTextNote, self).__init__(
            elem_id=elem_id,
            name="TextNote {}".format(elem_id),
            category_name="Text Notes",
            type_id=type_id,
        )
        self._doc = doc
        self._text = text
        self.OwnerViewId = MockElementId(owner_view_id)
        self.GroupId = MockElementId(group_id)
        self._formatted_text = MockFormattedText(all_caps_status=all_caps_status)
        self.set_formatted_calls = 0

    @property
    def Text(self):
        return self._text

    @Text.setter
    def Text(self, value):
        if self._doc is not None and not self._doc.is_in_transaction:
            raise RuntimeError("Modification forbidden outside Transaction.")
        if value == u"":
            raise ValueError("TextNote.Text cannot be empty.")
        self._text = value

    def GetFormattedText(self):
        return self._formatted_text

    def SetFormattedText(self, fmt):
        if self._doc is not None and not self._doc.is_in_transaction:
            raise RuntimeError("Modification forbidden outside Transaction.")
        self._formatted_text = fmt
        self.set_formatted_calls += 1


class MockFilteredElementCollector(object):
    """Minimal FilteredElementCollector supporting view scope & Quick Filters."""

    def __init__(self, doc, view_id=None):
        self._doc = doc
        self._view_id = view_id
        self._class_filter = None
        self._exclude_types = False

    def OfClass(self, cls_type):
        self._class_filter = cls_type
        return self

    def WhereElementIsNotElementType(self):
        self._exclude_types = True
        return self

    def ToElements(self):
        results = []
        for elem in self._doc._elements.values():
            if self._exclude_types and getattr(elem, "IsElementType", False):
                continue
            if self._class_filter is not None and not isinstance(elem, self._class_filter):
                continue
            if self._view_id is not None:
                owner_vid = getattr(elem, "OwnerViewId", None)
                if owner_vid != self._view_id:
                    continue
            results.append(elem)
        return results


class MockWorksharingUtils(object):
    owned_by_others = set()

    @classmethod
    def GetCheckoutStatus(cls, doc, elem_id):
        if elem_id.Value in cls.owned_by_others:
            return MockCheckoutStatus.OwnedByOtherUser
        return MockCheckoutStatus.OwnedByCurrentUser


class TextNoteMockDB(MockDB):
    TextNote = MockTextNote
    FilteredElementCollector = MockFilteredElementCollector
    FormatStatus = MockFormatStatus
    CheckoutStatus = MockCheckoutStatus
    WorksharingUtils = MockWorksharingUtils


def _build_text_note_project():
    doc = MockDocument()
    doc.IsWorkshared = True
    doc.IsModifiable = False
    MockWorksharingUtils.owned_by_others = set([505])

    # Register TextNoteType and Views
    t1 = doc.register(MockElementType(9001, "2.5mm Arial", "Text Notes"))
    t2 = doc.register(MockElementType(9002, "3.5mm Bold", "Text Notes"))
    v1 = doc.register(MockElement(8001, "Floor Plan - Level 1", "Views"))
    v2 = doc.register(MockElement(8002, "Section A-A", "Views"))

    # Register a non-TextNote element to test mixed selection filtering
    wall = doc.register(MockElement(100, "Basic Wall", "Walls", type_id=3001))

    # Register TextNotes
    n1 = doc.register(
        MockTextNote(501, u"  ph\u00f2ng   kh\u00e1ch  \r", doc, type_id=9001, owner_view_id=8001)
    )
    n2 = doc.register(
        MockTextNote(
            502,
            u"LINE ONE\rLINE TWO\r",
            doc,
            type_id=9002,
            owner_view_id=8001,
            all_caps_status=MockFormatStatus.All,
        )
    )
    n3 = doc.register(
        MockTextNote(503, u"Wall-01 Note\r", doc, type_id=9001, owner_view_id=8002)
    )
    # In-Group TextNote (read-only)
    n4 = doc.register(
        MockTextNote(504, u"Grouped Note\r", doc, type_id=9001, owner_view_id=8001, group_id=777)
    )
    # Workset-owned by another user (read-only)
    n5 = doc.register(
        MockTextNote(505, u"Locked By Other User\r", doc, type_id=9002, owner_view_id=8002)
    )

    return doc, {
        "types": (t1, t2),
        "views": (v1, v2),
        "wall": wall,
        "notes": (n1, n2, n3, n4, n5),
    }


class TestTextNoteHelpers(unittest.TestCase):
    def test_normalize_and_prepare_revit_line_breaks(self):
        self.assertEqual(normalize_text_note_for_transform(u"Hello\r"), u"Hello")
        self.assertEqual(
            normalize_text_note_for_transform(u"Line 1\rLine 2\r"),
            u"Line 1\rLine 2",
        )
        self.assertEqual(
            normalize_text_note_for_transform(u"Line 1\r\nLine 2\n"),
            u"Line 1\rLine 2",
        )
        self.assertEqual(prepare_text_note_for_revit(u"A\r\nB\nC"), u"A\rB\rC")
        self.assertEqual(format_multiline_preview(u"A\rB"), u"A \u21b5 B")
        self.assertEqual(format_multiline_preview(u""), u"<Empty>")


class TestTextNoteServiceAndViewModel(unittest.TestCase):
    def setUp(self):
        self.doc, self.refs = _build_text_note_project()
        self.service = TextNoteService(self.doc, db_module=TextNoteMockDB)

    def test_collect_selection_view_and_project_scopes(self):
        # Mixed selection: wall (100) + duplicate 501 + 502
        uidoc = MockUIDocument(self.doc, selected_ids=[100, 501, 501, 502])
        selected = self.service.get_selected_text_notes(uidoc)
        self.assertEqual([n.Id.Value for n in selected], [501, 502])

        # Active view 8001 has notes 501, 502, 504
        view1 = self.refs["views"][0]
        view_notes = self.service.get_text_notes_in_view(view1)
        self.assertEqual(sorted(n.Id.Value for n in view_notes), [501, 502, 504])

        # Entire project has all 5 TextNotes (wall excluded)
        all_notes = self.service.get_all_text_notes_in_project()
        self.assertEqual(sorted(n.Id.Value for n in all_notes), [501, 502, 503, 504, 505])

    def test_build_items_readonly_detection_and_caching(self):
        all_notes = self.service.get_all_text_notes_in_project()
        items = self.service.build_text_note_items(all_notes)
        by_id = dict((it.id_value, it) for it in items)

        self.assertEqual(len(items), 5)
        self.assertEqual(by_id[501].type_name, u"2.5mm Arial")
        self.assertEqual(by_id[501].view_name, u"Floor Plan - Level 1")
        self.assertFalse(by_id[501].is_read_only)

        self.assertTrue(by_id[504].is_read_only)
        self.assertEqual(by_id[504].read_only_reason, READONLY_REASON_GROUP)

        self.assertTrue(by_id[505].is_read_only)
        self.assertEqual(by_id[505].read_only_reason, READONLY_REASON_WORKSET)

        # Cached lookups: type 9001 and view 8001 each looked up once
        self.assertEqual(self.doc.get_element_counts[9001], 1)
        self.assertEqual(self.doc.get_element_counts[8001], 1)

    def test_viewmodel_live_preview_transform_and_apply_transaction(self):
        all_notes = self.service.get_all_text_notes_in_project()
        items = self.service.build_text_note_items(all_notes)
        vm = TextNoteTransformViewModel(items, scope_label=u"Entire Project (5)")

        self.assertEqual(vm.TotalTargetCount, 5)
        self.assertEqual(vm.ReadOnlyCount, 2)
        self.assertEqual(vm.ChangedCount, 0)
        self.assertFalse(vm.CanApply)
        self.assertEqual(vm.DialogTitle, u"Text Note Transform")
        self.assertEqual(vm.ApplyButtonText, u"Apply Transform")
        self.assertFalse(vm.IsTypeScope)

        # Apply diacritics removal + trim + collapse spaces + Title Case + suffix
        vm.update_options(
            suffix=u" (TYP)",
            trim_whitespace=True,
            collapse_spaces=True,
            remove_diacritics=True,
            case_format=CASE_TITLE,
        )
        self.assertTrue(vm.CanApply)
        self.assertTrue(vm.ShouldClearAllCaps)
        self.assertEqual(vm.ChangedCount, 3)
        self.assertEqual(vm.ReadOnlyCount, 2)

        # Verify multi-line preview uses return symbol while NewValue keeps \r
        row_502 = [r for r in vm.preview_rows if r.target_id_value == 502][0]
        self.assertEqual(row_502.CurrentValueDisplay, u"LINE ONE \u21b5 LINE TWO")
        self.assertEqual(row_502.NewValue, u"Line One\rLine Two (Typ)")
        self.assertEqual(row_502.NewValueDisplay, u"Line One \u21b5 Line Two (Typ)")

        target_map = vm.build_target_value_map()
        self.assertEqual(target_map[501], u"Phong Khach (Typ)")
        self.assertEqual(target_map[502], u"Line One\rLine Two (Typ)")
        self.assertEqual(target_map[503], u"Wall-01 Note (Typ)")
        self.assertNotIn(504, target_map)
        self.assertNotIn(505, target_map)

        result = self.service.apply_text_transforms(
            items,
            target_map,
            clear_all_caps=vm.ShouldClearAllCaps,
        )
        self.assertTrue(result.succeeded)
        self.assertEqual(result.modified_count, 3)
        self.assertEqual(result.skipped_count, 2)
        self.assertEqual(result.failed_count, 0)
        self.assertEqual(len(self.doc.transactions), 1)
        self.assertTrue(self.doc.transactions[0].committed)

        # Verify Revit elements were updated and inline AllCaps cleared on 502
        self.assertEqual(self.doc.GetElement(501).Text, u"Phong Khach (Typ)")
        self.assertEqual(self.doc.GetElement(502).Text, u"Line One\rLine Two (Typ)")
        self.assertEqual(self.doc.GetElement(502).set_formatted_calls, 1)
        self.assertEqual(
            self.doc.GetElement(502).GetFormattedText().GetAllCapsStatus(),
            getattr(MockFormatStatus, "None"),
        )
        self.assertEqual(self.doc.GetElement(504).Text, u"Grouped Note\r")

    def test_empty_result_guard_and_invalid_regex(self):
        n3 = self.doc.GetElement(503)
        items = self.service.build_text_note_items([n3])
        vm = TextNoteTransformViewModel(items, scope_label=u"Selection (1)")

        # Invalid regex disables apply and surfaces validation error
        vm.update_options(find_text=u"[bad(", use_regex=True)
        self.assertFalse(vm.CanApply)
        self.assertIn(u"Invalid regex", vm.validation_error)

        # Replacing entire text with empty string must be skipped (Revit forbids empty TextNote)
        vm.update_options(find_text=u"Wall-01 Note", replace_text=u"", use_regex=False)
        self.assertEqual(vm.validation_error, u"")
        self.assertEqual(vm.empty_result_count, 1)
        self.assertEqual(vm.ChangedCount, 0)
        self.assertFalse(vm.CanApply)
        self.assertEqual(vm.preview_rows[0].StatusText, STATUS_EMPTY_RESULT)
        self.assertEqual(vm.build_target_value_map(), {})

    def test_nested_transaction_guard(self):
        self.doc.IsModifiable = True
        items = self.service.build_text_note_items([self.doc.GetElement(501)])
        res = self.service.apply_text_transforms(items, {501: u"Updated"})
        self.assertFalse(res.succeeded)
        self.assertEqual(res.modified_count, 0)
        self.assertTrue(any(u"nested Transaction" in err for err in res.errors))

    def test_xaml_reuse_and_ironpython27_ast_integrity(self):
        # Verify RenameValueWindow references match rename_value_dialog.xaml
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

        self.assertIn("HeaderTitleText", xaml_names)
        self.assertIn("HeaderSubtitleText", xaml_names)

        win_path = os.path.join(LIB_DIR, "UI", "RenameValueWindow.py")
        with open(win_path, "r", encoding="utf-8") as fh:
            win_src = fh.read()

        referenced = set(re.findall(r"self\.([A-Z][A-Za-z0-9_]+)", win_src))
        wpf_builtins = set(["Icon", "Owner", "Close", "ShowDialog"])
        self.assertEqual(referenced - xaml_names - wpf_builtins, set())

        # Audit strict IronPython 2.7 AST syntax on all new/modified files
        files_to_audit = [
            os.path.join(LIB_DIR, "Service", "text_note_service.py"),
            os.path.join(LIB_DIR, "ViewModels", "text_note_transform_viewmodel.py"),
            os.path.join(LIB_DIR, "UI", "RenameValueWindow.py"),
            os.path.join(
                REPO_ROOT,
                "KTool.tab",
                "Analysis.panel",
                "col3.stack",
                "TextTransform.pushbutton",
                "script.py",
            ),
        ]
        for path in files_to_audit:
            self.assertTrue(os.path.isfile(path), msg="Missing file: {}".format(path))
            with open(path, "rb") as fh:
                source = fh.read().decode("utf-8")
            tree = ast.parse(source, filename=path)
            for node in ast.walk(tree):
                self.assertNotIsInstance(
                    node, ast.JoinedStr, msg="f-string found in {}".format(path)
                )
                if isinstance(node, ast.ClassDef):
                    self.assertGreater(
                        len(node.bases),
                        0,
                        msg="Class without explicit base in {}".format(path),
                    )


if __name__ == "__main__":
    unittest.main()
