# -*- coding: utf-8 -*-
"""Revit TextNote collection, inspection, and batch transformation service.

Compatible with Revit 2021 - 2025+ and both IronPython 2.7 and CPython 3.
"""

try:
    from Service.revit_compat import (
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


READONLY_REASON_GROUP = u"Skipped (In Group)"
READONLY_REASON_WORKSET = u"Skipped (Workset)"
READONLY_REASON_GENERIC = u"Skipped (Read-only)"


def normalize_text_note_for_transform(raw_text):
    """Normalize Revit TextNote.Text for user-friendly text transformation.

    Revit TextNote.Text separates lines with ``\\r`` and typically appends a
    trailing ``\\r`` paragraph terminator. Stripping that single trailing ``\\r``
    prevents Suffix additions from jumping to a new line and avoids false diffs
    when Trim Whitespace is enabled.
    """
    text = to_text(raw_text)
    if not text:
        return u""
    normalized = text.replace(u"\r\n", u"\r").replace(u"\n", u"\r")
    if normalized.endswith(u"\r"):
        normalized = normalized[:-1]
    return normalized


def prepare_text_note_for_revit(text):
    """Convert transformed text back to Revit TextNote line-break format (``\\r``)."""
    value = to_text(text)
    if not value:
        return u""
    return value.replace(u"\r\n", u"\r").replace(u"\n", u"\r")


def format_multiline_preview(text):
    """Format multi-line text onto one readable line for WPF DataGrid preview cells."""
    value = to_text(text)
    if value == u"":
        return u"<Empty>"
    return value.replace(u"\r\n", u" \u21b5 ").replace(u"\r", u" \u21b5 ").replace(u"\n", u" \u21b5 ")


class TextNoteItem(object):
    """Lightweight representation of a single Revit TextNote target."""

    def __init__(
        self,
        element,
        element_id,
        id_value,
        raw_text,
        type_name=u"",
        view_name=u"",
        is_read_only=False,
        read_only_reason=u"",
    ):
        self.element = element
        self.element_id = element_id
        self.id_value = int(id_value)
        self.raw_text = to_text(raw_text)
        self.normalized_text = normalize_text_note_for_transform(self.raw_text)
        self.type_name = to_text(type_name)
        self.view_name = to_text(view_name)
        self.is_read_only = bool(is_read_only)
        self.read_only_reason = to_text(read_only_reason)

    @property
    def DisplayLabel(self):
        """Concise target label displayed in the Live Preview DataGrid."""
        parts = [u"ID {}".format(self.id_value)]
        if self.type_name:
            parts.append(self.type_name)
        if self.view_name:
            parts.append(self.view_name)
        return u" | ".join(parts)


class TextNoteTransformResult(object):
    """Summary returned after applying TextNote transformations in a Revit Transaction."""

    def __init__(
        self,
        succeeded=True,
        modified_count=0,
        skipped_count=0,
        failed_count=0,
        errors=None,
    ):
        self.succeeded = bool(succeeded)
        self.modified_count = int(modified_count)
        self.skipped_count = int(skipped_count)
        self.failed_count = int(failed_count)
        self.errors = list(errors) if errors else []

    @property
    def SummaryMessage(self):
        lines = [
            u"TextNote transform completed." if self.succeeded else u"TextNote transform failed.",
            u"",
            u"Modified: {}".format(self.modified_count),
            u"Skipped: {}".format(self.skipped_count),
        ]
        if self.failed_count > 0:
            lines.append(u"Failed: {}".format(self.failed_count))
        if self.errors:
            lines.append(u"")
            lines.append(u"Details:")
            for err in self.errors[:10]:
                lines.append(u"- {}".format(to_text(err)))
            if len(self.errors) > 10:
                lines.append(u"... and {} more.".format(len(self.errors) - 10))
        return u"\n".join(lines)


class TextNoteService(object):
    """Collects, inspects, and batch-transforms Autodesk.Revit.DB.TextNote elements."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def is_text_note(self, elem):
        """Return True if elem is an Autodesk.Revit.DB.TextNote instance."""
        if elem is None:
            return False
        if self.db is not None and hasattr(self.db, "TextNote"):
            try:
                if isinstance(elem, self.db.TextNote):
                    return True
            except Exception:
                pass
        # Fallback for mock objects or wrapped types when TextNote class is absent
        try:
            cat = getattr(elem, "Category", None)
            if cat is not None and hasattr(cat, "Id") and self.db is not None:
                if hasattr(self.db, "BuiltInCategory") and hasattr(self.db.BuiltInCategory, "OST_TextNotes"):
                    bic_val = int(self.db.BuiltInCategory.OST_TextNotes)
                    if get_id_value(cat.Id) == bic_val:
                        return hasattr(elem, "Text")
        except Exception:
            pass
        return False

    def get_selected_text_notes(self, uidoc):
        """Return deduplicated TextNote elements from the active Revit selection."""
        if self.doc is None or uidoc is None:
            return []

        try:
            selection = uidoc.Selection
            raw_ids = selection.GetElementIds() if selection is not None else []
        except Exception:
            raw_ids = []

        if not raw_ids:
            return []

        notes = []
        seen_ids = set()
        for eid in raw_ids:
            if is_invalid_element_id(eid, self.db):
                continue
            eid_val = get_id_value(eid)
            if eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            try:
                elem = self.doc.GetElement(eid)
            except Exception:
                elem = None

            if self.is_text_note(elem):
                notes.append(elem)

        return notes

    def get_text_notes_in_view(self, view):
        """Collect all TextNote elements visible in the given view using Quick Filters."""
        if self.doc is None or view is None or self.db is None:
            return []

        view_id = getattr(view, "Id", None)
        if is_invalid_element_id(view_id, self.db):
            return []

        collector = self.db.FilteredElementCollector(self.doc, view_id)
        if hasattr(self.db, "TextNote"):
            collector = collector.OfClass(self.db.TextNote)
        elif hasattr(self.db, "BuiltInCategory") and hasattr(self.db.BuiltInCategory, "OST_TextNotes"):
            collector = collector.OfCategory(self.db.BuiltInCategory.OST_TextNotes)

        return list(collector.WhereElementIsNotElementType().ToElements())

    def get_all_text_notes_in_project(self):
        """Collect all TextNote elements in the document using Quick Filters."""
        if self.doc is None or self.db is None:
            return []

        collector = self.db.FilteredElementCollector(self.doc)
        if hasattr(self.db, "TextNote"):
            collector = collector.OfClass(self.db.TextNote)
        elif hasattr(self.db, "BuiltInCategory") and hasattr(self.db.BuiltInCategory, "OST_TextNotes"):
            collector = collector.OfCategory(self.db.BuiltInCategory.OST_TextNotes)

        return list(collector.WhereElementIsNotElementType().ToElements())

    def _check_read_only(self, text_note):
        """Check whether a TextNote cannot be directly edited (in Group or owned by another user)."""
        try:
            group_id = getattr(text_note, "GroupId", None)
            if group_id is not None and not is_invalid_element_id(group_id, self.db):
                return True, READONLY_REASON_GROUP
        except Exception:
            pass

        try:
            if (
                getattr(self.doc, "IsWorkshared", False)
                and self.db is not None
                and hasattr(self.db, "WorksharingUtils")
                and hasattr(self.db, "CheckoutStatus")
            ):
                status = self.db.WorksharingUtils.GetCheckoutStatus(self.doc, text_note.Id)
                if status == self.db.CheckoutStatus.OwnedByOtherUser:
                    return True, READONLY_REASON_WORKSET
        except Exception:
            pass

        return False, u""

    def build_text_note_items(self, text_notes):
        """Build sorted, deduplicated TextNoteItem list with cached Type and View names."""
        if not text_notes:
            return []

        type_name_cache = {}
        view_name_cache = {}
        seen_ids = set()
        items = []

        for note in text_notes:
            if not self.is_text_note(note):
                continue

            eid = getattr(note, "Id", None)
            if is_invalid_element_id(eid, self.db):
                continue
            eid_val = get_id_value(eid)
            if eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            # Resolve TextNoteType name (cached per type id)
            type_name = u""
            try:
                type_id = note.GetTypeId()
                if not is_invalid_element_id(type_id, self.db):
                    tid_val = get_id_value(type_id)
                    if tid_val not in type_name_cache:
                        type_elem = self.doc.GetElement(type_id)
                        type_name_cache[tid_val] = (
                            get_element_name(type_elem, self.db) if type_elem is not None else u""
                        )
                    type_name = type_name_cache[tid_val]
            except Exception:
                type_name = u""

            # Resolve OwnerView name (cached per view id)
            view_name = u""
            try:
                owner_view_id = getattr(note, "OwnerViewId", None)
                if not is_invalid_element_id(owner_view_id, self.db):
                    vid_val = get_id_value(owner_view_id)
                    if vid_val not in view_name_cache:
                        view_elem = self.doc.GetElement(owner_view_id)
                        view_name_cache[vid_val] = (
                            get_element_name(view_elem, self.db) if view_elem is not None else u""
                        )
                    view_name = view_name_cache[vid_val]
            except Exception:
                view_name = u""

            try:
                raw_text = note.Text
            except Exception:
                raw_text = u""

            is_ro, ro_reason = self._check_read_only(note)

            items.append(
                TextNoteItem(
                    element=note,
                    element_id=eid,
                    id_value=eid_val,
                    raw_text=raw_text,
                    type_name=type_name,
                    view_name=view_name,
                    is_read_only=is_ro,
                    read_only_reason=ro_reason,
                )
            )

        items.sort(key=lambda it: (it.view_name.lower(), it.type_name.lower(), it.id_value))
        return items

    def _clear_inline_all_caps(self, text_note):
        """Clear inline AllCaps formatting if present so lowercase/Title/Sentence case displays."""
        if not hasattr(text_note, "GetFormattedText") or not hasattr(text_note, "SetFormattedText"):
            return
        try:
            fmt = text_note.GetFormattedText()
            if fmt is None:
                return
            none_status = None
            if self.db is not None and hasattr(self.db, "FormatStatus"):
                none_status = getattr(self.db.FormatStatus, "None", None)
            current_status = fmt.GetAllCapsStatus()
            if none_status is None or current_status != none_status:
                fmt.SetAllCapsStatus(False)
                text_note.SetFormattedText(fmt)
        except Exception:
            # Non-fatal: plain text update already succeeded
            pass

    def apply_text_transforms(
        self,
        text_note_items,
        target_value_map,
        clear_all_caps=False,
        transaction_name=u"Transform Text Notes",
    ):
        """Apply mapped text strings to Revit TextNotes inside a single Transaction.

        Args:
            text_note_items: Sequence of TextNoteItem instances.
            target_value_map: Dict of ``{element_id_value: new_text}``.
            clear_all_caps: If True, clears inline FormattedText AllCaps status
                so lowercase, Title Case, or Sentence case changes take visual effect.
            transaction_name: Name displayed in Revit's Undo stack.

        Returns:
            TextNoteTransformResult
        """
        if self.doc is None or self.db is None:
            return TextNoteTransformResult(
                succeeded=False,
                errors=[u"Active Revit document is unavailable."],
            )

        if not target_value_map:
            return TextNoteTransformResult(
                succeeded=True,
                modified_count=0,
                skipped_count=len(text_note_items or []),
            )

        if getattr(self.doc, "IsModifiable", False):
            return TextNoteTransformResult(
                succeeded=False,
                errors=[u"Document already has an open Transaction; cannot start nested Transaction."],
            )

        modified_count = 0
        skipped_count = 0
        failed_count = 0
        errors = []

        tx = self.db.Transaction(self.doc, transaction_name)
        try:
            tx.Start()
            for item in text_note_items:
                if item.id_value not in target_value_map:
                    skipped_count += 1
                    continue

                if item.is_read_only:
                    skipped_count += 1
                    continue

                new_val = to_text(target_value_map[item.id_value])
                if new_val == u"":
                    skipped_count += 1
                    errors.append(
                        u"ID {}: Skipped because Revit TextNote cannot be empty.".format(
                            item.id_value
                        )
                    )
                    continue

                revit_text = prepare_text_note_for_revit(new_val)
                try:
                    item.element.Text = revit_text
                    if clear_all_caps:
                        self._clear_inline_all_caps(item.element)
                    item.raw_text = revit_text
                    item.normalized_text = normalize_text_note_for_transform(revit_text)
                    modified_count += 1
                except Exception as elem_err:
                    failed_count += 1
                    errors.append(
                        u"ID {}: {}".format(item.id_value, to_text(elem_err))
                    )

            tx.Commit()
            return TextNoteTransformResult(
                succeeded=(failed_count == 0 or modified_count > 0),
                modified_count=modified_count,
                skipped_count=skipped_count,
                failed_count=failed_count,
                errors=errors,
            )
        except Exception as tx_err:
            try:
                if hasattr(tx, "HasStarted") and tx.HasStarted():
                    tx.RollBack()
            except Exception:
                pass
            errors.append(u"Transaction failed: {}".format(to_text(tx_err)))
            return TextNoteTransformResult(
                succeeded=False,
                modified_count=0,
                skipped_count=skipped_count,
                failed_count=max(failed_count, 1),
                errors=errors,
            )


__all__ = [
    "READONLY_REASON_GROUP",
    "READONLY_REASON_WORKSET",
    "READONLY_REASON_GENERIC",
    "normalize_text_note_for_transform",
    "prepare_text_note_for_revit",
    "format_multiline_preview",
    "TextNoteItem",
    "TextNoteTransformResult",
    "TextNoteService",
]
