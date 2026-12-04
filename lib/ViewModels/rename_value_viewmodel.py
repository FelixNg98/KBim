# -*- coding: utf-8 -*-
"""ViewModel for the Rename Parameter Values dialog (Find & Replace, Prefix, Suffix, Formatting)."""

try:
    from Models.text_rename_options import (
        CASE_FORMAT_OPTIONS,
        CASE_NO_CHANGE,
        STATUS_CHANGED,
        STATUS_READ_ONLY,
        STATUS_SKIPPED_EMPTY,
        STATUS_UNCHANGED,
        RenamePreviewRow,
        TextRenameOptions,
    )
    from Service.parameter_editor import ParameterEditorService
    from Service.revit_compat import to_text
    from Service.text_transform_service import TextTransformService
except ImportError:
    from lib.Models.text_rename_options import (
        CASE_FORMAT_OPTIONS,
        CASE_NO_CHANGE,
        STATUS_CHANGED,
        STATUS_READ_ONLY,
        STATUS_SKIPPED_EMPTY,
        STATUS_UNCHANGED,
        RenamePreviewRow,
        TextRenameOptions,
    )
    from lib.Service.parameter_editor import ParameterEditorService
    from lib.Service.revit_compat import to_text
    from lib.Service.text_transform_service import TextTransformService


class RenameValueViewModel(object):
    """Manages rename/format options and live per-target preview for a String ParameterItem."""

    def __init__(self, parameter_item):
        self.parameter_item = parameter_item
        self.options = TextRenameOptions()
        self.preview_rows = []
        self.validation_error = u""
        self.rebuild_preview()

    @property
    def ParameterName(self):
        return self.parameter_item.ParameterName if self.parameter_item is not None else u""

    @property
    def ScopeText(self):
        return self.parameter_item.Scope if self.parameter_item is not None else u""

    @property
    def IsTypeScope(self):
        return bool(self.parameter_item is not None and self.parameter_item.IsTypeScope)

    @property
    def TypeWarningText(self):
        if not self.IsTypeScope:
            return u""
        return ParameterEditorService.build_type_warning_message(self.parameter_item)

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
        """Update rename/format options and refresh live preview rows."""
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
        """Reset all rename and formatting controls back to neutral defaults."""
        self.options = TextRenameOptions()
        self.rebuild_preview()

    def rebuild_preview(self):
        """Recompute live RenamePreviewRow items across all deduplicated targets."""
        self.preview_rows = []
        self.validation_error = u""

        if self.parameter_item is None:
            return

        is_valid, err_msg = TextTransformService.validate_options(self.options)
        if not is_valid:
            self.validation_error = err_msg

        seen_type_ids = set()
        for binding in self.parameter_item.target_bindings:
            owner = binding.owner
            param = binding.parameter

            if self.IsTypeScope:
                target_id = owner.type_id_value
                if target_id in seen_type_ids:
                    continue
                seen_type_ids.add(target_id)
                target_label = owner.DisplayLabel
                target_kind = u"ElementType"
                inst_count = owner.SelectedInstanceCount
            else:
                target_id = owner.id_value
                target_label = owner.DisplayLabel
                target_kind = u"Instance"
                inst_count = 1

            old_val = to_text(binding.display_value)
            is_ro = bool(getattr(param, "IsReadOnly", True))

            if is_ro:
                self.preview_rows.append(
                    RenamePreviewRow(
                        target_label=target_label,
                        target_id_value=target_id,
                        target_kind=target_kind,
                        current_value=old_val,
                        new_value=old_val,
                        is_read_only=True,
                        status_text=STATUS_READ_ONLY,
                        affected_instance_count=inst_count,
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
                status = STATUS_CHANGED if new_val != old_val else STATUS_UNCHANGED

            self.preview_rows.append(
                RenamePreviewRow(
                    target_label=target_label,
                    target_id_value=target_id,
                    target_kind=target_kind,
                    current_value=old_val,
                    new_value=new_val,
                    is_read_only=False,
                    status_text=status,
                    affected_instance_count=inst_count,
                )
            )

    def build_target_value_map(self):
        """Return dict of {target_id_value: new_string_value} for changed writable targets only."""
        mapping = {}
        if self.validation_error:
            return mapping
        for row in self.preview_rows:
            if row.WillModify:
                mapping[row.target_id_value] = row.NewValue
        return mapping

    def build_confirmation_summary(self):
        """Build a concise confirmation message before executing the Revit Transaction."""
        changed = self.ChangedCount
        if self.IsTypeScope:
            affected_inst = sum(
                row.affected_instance_count for row in self.preview_rows if row.WillModify
            )
            return (
                u"{}\n\n"
                u"Parameter: {}\n"
                u"Unique Element Types to rename: {}\n"
                u"Selected Instances using these Types: {}\n\n"
                u"Do you want to apply these renamed Type Parameter values?"
            ).format(
                self.TypeWarningText,
                self.ParameterName,
                changed,
                affected_inst,
            )

        return (
            u"Apply renamed values to Instance Parameter?\n\n"
            u"Parameter: {}\n"
            u"Selected Elements to modify: {} (Unchanged: {}, Read-only: {})\n\n"
            u"Proceed with Revit Transaction?"
        ).format(
            self.ParameterName,
            changed,
            self.UnchangedCount,
            self.ReadOnlyCount,
        )


__all__ = [
    "RenameValueViewModel",
    "CASE_FORMAT_OPTIONS",
]
