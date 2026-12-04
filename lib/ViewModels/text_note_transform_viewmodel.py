# -*- coding: utf-8 -*-
"""ViewModel for transforming Revit TextNotes using the shared RenameValueWindow UI."""

try:
    from Models.text_rename_options import (
        CASE_FORMAT_OPTIONS,
        CASE_LOWER,
        CASE_NO_CHANGE,
        CASE_SENTENCE,
        CASE_TITLE,
        STATUS_CHANGED,
        STATUS_READ_ONLY,
        STATUS_SKIPPED_EMPTY,
        STATUS_UNCHANGED,
        RenamePreviewRow,
        TextRenameOptions,
    )
    from Service.revit_compat import to_text
    from Service.text_note_service import format_multiline_preview
    from Service.text_transform_service import TextTransformService
except ImportError:
    from lib.Models.text_rename_options import (
        CASE_FORMAT_OPTIONS,
        CASE_LOWER,
        CASE_NO_CHANGE,
        CASE_SENTENCE,
        CASE_TITLE,
        STATUS_CHANGED,
        STATUS_READ_ONLY,
        STATUS_SKIPPED_EMPTY,
        STATUS_UNCHANGED,
        RenamePreviewRow,
        TextRenameOptions,
    )
    from lib.Service.revit_compat import to_text
    from lib.Service.text_note_service import format_multiline_preview
    from lib.Service.text_transform_service import TextTransformService


STATUS_EMPTY_RESULT = u"Skipped (Empty)"
_LOWERING_CASE_FORMATS = set([CASE_LOWER, CASE_TITLE, CASE_SENTENCE])


class TextNotePreviewRow(RenamePreviewRow):
    """RenamePreviewRow subclass that displays multi-line TextNotes cleanly on one row."""

    @property
    def CurrentValueDisplay(self):
        return format_multiline_preview(self.current_value)

    @property
    def NewValueDisplay(self):
        return format_multiline_preview(self.new_value)


class TextNoteTransformViewModel(object):
    """Manages Find & Replace, Prefix/Suffix, and Formatting preview for Revit TextNotes.

    Designed to bind directly to the shared ``RenameValueWindow`` and
    ``rename_value_dialog.xaml`` without duplicating any WPF UI code.
    """

    def __init__(self, text_note_items, scope_label=u"Selection"):
        self.text_note_items = list(text_note_items) if text_note_items else []
        self._scope_label = to_text(scope_label or u"Selection")
        self.options = TextRenameOptions()
        self.preview_rows = []
        self.validation_error = u""
        self.empty_result_count = 0
        self.rebuild_preview()

    # ------------------------------------------------------------------
    # UI metadata properties consumed by RenameValueWindow
    # ------------------------------------------------------------------
    @property
    def DialogTitle(self):
        return u"Text Note Transform"

    @property
    def HeaderTitle(self):
        return u"Text Note Transform"

    @property
    def HeaderSubtitle(self):
        return (
            u"Find & Replace, add Prefix / Suffix, and apply text formatting "
            u"to Revit TextNotes with live preview"
        )

    @property
    def ParameterName(self):
        return u"TextNote"

    @property
    def ScopeText(self):
        return self._scope_label

    @property
    def ScopeBadgeLabel(self):
        return self._scope_label

    @property
    def IsTypeScope(self):
        return False

    @property
    def TypeWarningText(self):
        return u""

    @property
    def ApplyButtonText(self):
        return u"Apply Transform"

    @property
    def FooterActionVerb(self):
        return u"transform"

    @property
    def TargetUnitLabel(self):
        return u"TextNote(s)"

    @property
    def ConfirmDialogTitle(self):
        return u"Confirm Text Note Transform"

    @property
    def ShouldClearAllCaps(self):
        """Return True when the chosen case format should clear inline AllCaps overrides."""
        return self.options.case_format in _LOWERING_CASE_FORMATS

    # ------------------------------------------------------------------
    # Live preview counters & state
    # ------------------------------------------------------------------
    @property
    def TotalTargetCount(self):
        return len(self.preview_rows)

    @property
    def ChangedCount(self):
        return sum(1 for row in self.preview_rows if row.IsChanged)

    @property
    def UnchangedCount(self):
        return sum(
            1
            for row in self.preview_rows
            if (not row.IsReadOnly) and (not row.IsChanged)
        )

    @property
    def ReadOnlyCount(self):
        return sum(1 for row in self.preview_rows if row.IsReadOnly)

    @property
    def CanApply(self):
        return (not bool(self.validation_error)) and (self.ChangedCount > 0)

    # ------------------------------------------------------------------
    # Option updates & preview recomputation
    # ------------------------------------------------------------------
    def update_options(
        self,
        find_text=None,
        replace_text=None,
        case_sensitive=None,
        use_regex=None,
        prefix=None,
        suffix=None,
        skip_empty=None,
        case_format=None,
        trim_whitespace=None,
        collapse_spaces=None,
        remove_diacritics=None,
    ):
        """Update transform/format options and refresh live preview rows."""
        if find_text is not None:
            self.options.find_text = to_text(find_text)
        if replace_text is not None:
            self.options.replace_text = to_text(replace_text)
        if case_sensitive is not None:
            self.options.case_sensitive = bool(case_sensitive)
        if use_regex is not None:
            self.options.use_regex = bool(use_regex)
        if prefix is not None:
            self.options.prefix = to_text(prefix)
        if suffix is not None:
            self.options.suffix = to_text(suffix)
        if skip_empty is not None:
            self.options.skip_empty = bool(skip_empty)
        if case_format is not None:
            self.options.case_format = to_text(case_format or CASE_NO_CHANGE)
        if trim_whitespace is not None:
            self.options.trim_whitespace = bool(trim_whitespace)
        if collapse_spaces is not None:
            self.options.collapse_spaces = bool(collapse_spaces)
        if remove_diacritics is not None:
            self.options.remove_diacritics = bool(remove_diacritics)

        self.rebuild_preview()

    def reset_options(self):
        """Reset all transform and formatting controls back to neutral defaults."""
        self.options = TextRenameOptions()
        self.rebuild_preview()

    def rebuild_preview(self):
        """Recompute live TextNotePreviewRow items across all target TextNotes."""
        self.preview_rows = []
        self.validation_error = u""
        self.empty_result_count = 0

        if not self.text_note_items:
            return

        is_valid, err_msg = TextTransformService.validate_options(self.options)
        if not is_valid:
            self.validation_error = err_msg

        for item in self.text_note_items:
            old_val = to_text(item.normalized_text)

            if item.is_read_only:
                self.preview_rows.append(
                    TextNotePreviewRow(
                        target_label=item.DisplayLabel,
                        target_id_value=item.id_value,
                        target_kind=u"TextNote",
                        current_value=old_val,
                        new_value=old_val,
                        is_read_only=True,
                        status_text=item.read_only_reason or STATUS_READ_ONLY,
                        affected_instance_count=1,
                    )
                )
                continue

            if not is_valid:
                new_val = old_val
                status = STATUS_UNCHANGED
            elif self.options.skip_empty and old_val == u"":
                new_val = old_val
                status = STATUS_SKIPPED_EMPTY
            else:
                try:
                    new_val = TextTransformService.transform(old_val, self.options)
                except Exception as ex:
                    self.validation_error = to_text(ex)
                    new_val = old_val

                # Revit API rejects setting TextNote.Text to an empty string
                if new_val == u"" and old_val != u"":
                    status = STATUS_EMPTY_RESULT
                    self.empty_result_count += 1
                elif new_val != old_val:
                    status = STATUS_CHANGED
                else:
                    status = STATUS_UNCHANGED

            self.preview_rows.append(
                TextNotePreviewRow(
                    target_label=item.DisplayLabel,
                    target_id_value=item.id_value,
                    target_kind=u"TextNote",
                    current_value=old_val,
                    new_value=new_val,
                    is_read_only=False,
                    status_text=status,
                    affected_instance_count=1,
                )
            )

    def build_target_value_map(self):
        """Return dict of {text_note_id_value: new_text} for changed writable TextNotes only."""
        mapping = {}
        if self.validation_error:
            return mapping
        for row in self.preview_rows:
            if row.WillModify and row.NewValue != u"":
                mapping[row.target_id_value] = row.NewValue
        return mapping

    def build_confirmation_summary(self):
        """Build a concise confirmation message before executing the Revit Transaction."""
        lines = [
            u"Apply text formatting / transform to Revit TextNotes?",
            u"",
            u"Scope: {}".format(self._scope_label),
            u"TextNotes to modify: {} (Unchanged: {}, Read-only: {})".format(
                self.ChangedCount,
                self.UnchangedCount,
                self.ReadOnlyCount,
            ),
        ]
        if self.empty_result_count > 0:
            lines.append(
                u"Note: {} TextNote(s) will be skipped because the transformed result is empty.".format(
                    self.empty_result_count
                )
            )
        lines.append(u"")
        lines.append(u"Proceed with Revit Transaction?")
        return u"\n".join(lines)


__all__ = [
    "TextNotePreviewRow",
    "TextNoteTransformViewModel",
    "CASE_FORMAT_OPTIONS",
]
