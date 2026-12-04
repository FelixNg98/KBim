# -*- coding: utf-8 -*-
"""Data models for text-based batch parameter value renaming and formatting."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


CASE_NO_CHANGE = u"No Change"
CASE_UPPER = u"UPPERCASE"
CASE_LOWER = u"lowercase"
CASE_TITLE = u"Title Case"
CASE_SENTENCE = u"Sentence case"

CASE_FORMAT_OPTIONS = [
    CASE_NO_CHANGE,
    CASE_UPPER,
    CASE_LOWER,
    CASE_TITLE,
    CASE_SENTENCE,
]

STATUS_CHANGED = u"Changed"
STATUS_UNCHANGED = u"Unchanged"
STATUS_READ_ONLY = u"Skipped (Read-only)"
STATUS_SKIPPED_EMPTY = u"Skipped (Empty)"


class TextRenameOptions(object):
    """Configuration options for Find & Replace, Prefix, Suffix, and Text Formatting."""

    def __init__(
        self,
        find_text=u"",
        replace_text=u"",
        case_sensitive=False,
        use_regex=False,
        prefix=u"",
        suffix=u"",
        skip_empty=False,
        case_format=CASE_NO_CHANGE,
        trim_whitespace=False,
        collapse_spaces=False,
        remove_diacritics=False,
    ):
        self.find_text = to_text(find_text)
        self.replace_text = to_text(replace_text)
        self.case_sensitive = bool(case_sensitive)
        self.use_regex = bool(use_regex)
        self.prefix = to_text(prefix)
        self.suffix = to_text(suffix)
        self.skip_empty = bool(skip_empty)
        self.case_format = to_text(case_format or CASE_NO_CHANGE)
        self.trim_whitespace = bool(trim_whitespace)
        self.collapse_spaces = bool(collapse_spaces)
        self.remove_diacritics = bool(remove_diacritics)

    def has_any_operation(self):
        """Return True if at least one rename or formatting rule is active."""
        return bool(
            self.find_text
            or self.prefix
            or self.suffix
            or self.trim_whitespace
            or self.collapse_spaces
            or self.remove_diacritics
            or (self.case_format and self.case_format != CASE_NO_CHANGE)
        )


class RenamePreviewRow(object):
    """WPF DataGrid row representing the live rename preview for one Element or ElementType."""

    def __init__(
        self,
        target_label,
        target_id_value,
        target_kind,
        current_value,
        new_value,
        is_read_only=False,
        status_text=STATUS_UNCHANGED,
        affected_instance_count=1,
    ):
        self.target_label = to_text(target_label)
        self.target_id_value = int(target_id_value)
        self.target_kind = to_text(target_kind)
        self.current_value = to_text(current_value)
        self.new_value = to_text(new_value)
        self.is_read_only = bool(is_read_only)
        self.status_text = to_text(status_text)
        self.affected_instance_count = int(affected_instance_count)

    @property
    def TargetLabel(self):
        return self.target_label

    @property
    def CurrentValue(self):
        return self.current_value

    @property
    def CurrentValueDisplay(self):
        return self.current_value if self.current_value != u"" else u"<Empty>"

    @property
    def NewValue(self):
        return self.new_value

    @property
    def NewValueDisplay(self):
        return self.new_value if self.new_value != u"" else u"<Empty>"

    @property
    def StatusText(self):
        return self.status_text

    @property
    def IsReadOnly(self):
        return self.is_read_only

    @property
    def IsChanged(self):
        return (not self.is_read_only) and (self.status_text == STATUS_CHANGED)

    @property
    def WillModify(self):
        return self.IsChanged
