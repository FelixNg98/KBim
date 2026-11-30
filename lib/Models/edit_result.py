# -*- coding: utf-8 -*-
"""Data models for validation results, pre-transaction edit previews, and execution summaries."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


class ValidationResult(object):
    """Outcome of validating user text input against a ParameterItem's StorageType and units."""

    def __init__(
        self,
        is_valid,
        internal_value=None,
        formatted_value=u"",
        error_message=u"",
        info_message=u"",
    ):
        self.is_valid = bool(is_valid)
        self.internal_value = internal_value
        self.formatted_value = to_text(formatted_value)
        self.error_message = to_text(error_message)
        self.info_message = to_text(info_message)


class EditPreviewItem(object):
    """Single row in an EditPreview describing the planned change on one Element or ElementType."""

    def __init__(
        self,
        target_label,
        target_id_value,
        target_kind,
        old_value,
        new_value,
        will_modify=True,
        skip_reason=u"",
        affected_selected_instances=1,
    ):
        self.target_label = to_text(target_label)
        self.target_id_value = int(target_id_value)
        self.target_kind = to_text(target_kind)
        self.old_value = to_text(old_value)
        self.new_value = to_text(new_value)
        self.will_modify = bool(will_modify)
        self.skip_reason = to_text(skip_reason)
        self.affected_selected_instances = int(affected_selected_instances)

    @property
    def TargetLabel(self):
        return self.target_label

    @property
    def OldValue(self):
        return self.old_value

    @property
    def NewValue(self):
        return self.new_value

    @property
    def StatusText(self):
        if self.will_modify:
            return u"Ready"
        return u"Skip ({})".format(self.skip_reason or u"Unchanged / Read-only")


class EditPreview(object):
    """Aggregated preview before executing a batch parameter Transaction."""

    def __init__(
        self,
        parameter_item,
        raw_input,
        internal_value,
        formatted_new_value,
        items=None,
        type_warning_message=u"",
    ):
        self.parameter_item = parameter_item
        self.raw_input = to_text(raw_input)
        self.internal_value = internal_value
        self.formatted_new_value = to_text(formatted_new_value)
        self.items = list(items) if items else []
        self.type_warning_message = to_text(type_warning_message)

    @property
    def IsTypeParameter(self):
        return self.parameter_item is not None and self.parameter_item.IsTypeScope

    @property
    def AffectedElementCount(self):
        if self.parameter_item is None:
            return 0
        return self.parameter_item.ElementCount

    @property
    def UniqueTypeCount(self):
        if self.parameter_item is None:
            return 0
        return self.parameter_item.UniqueTypeCount

    @property
    def ModifiableCount(self):
        return sum(1 for item in self.items if item.will_modify)

    @property
    def SkippedCount(self):
        return sum(1 for item in self.items if not item.will_modify)

    @property
    def RequiresTypeConfirmation(self):
        return bool(self.IsTypeParameter and self.ModifiableCount > 0)

    def format_summary_text(self):
        """Build a concise human-readable preview summary for the Editing Panel."""
        if self.parameter_item is None:
            return u""
        lines = []
        if self.IsTypeParameter:
            lines.append(
                u"Preview [Type Parameter]: '{}' -> '{}'".format(
                    self.parameter_item.ParameterName, self.formatted_new_value
                )
            )
            lines.append(
                u"Unique Types to write: {} | Selected Instances affected: {} | Skipped Types: {}".format(
                    self.ModifiableCount, self.AffectedElementCount, self.SkippedCount
                )
            )
        else:
            lines.append(
                u"Preview [Instance Parameter]: '{}' -> '{}'".format(
                    self.parameter_item.ParameterName, self.formatted_new_value
                )
            )
            lines.append(
                u"Elements to modify: {} | Skipped: {}".format(
                    self.ModifiableCount, self.SkippedCount
                )
            )

        sample = self.items[:4]
        for row in sample:
            if row.will_modify:
                lines.append(
                    u"  - {}: '{}' -> '{}'".format(
                        row.target_label,
                        row.old_value or u"<Empty>",
                        row.new_value or u"<Empty>",
                    )
                )
            else:
                lines.append(
                    u"  - {}: Skipped ({})".format(row.target_label, row.skip_reason)
                )
        if len(self.items) > 4:
            lines.append(u"  ... and {} more target(s).".format(len(self.items) - 4))
        return u"\n".join(lines)


class EditResult(object):
    """Result record returned after executing a batch parameter edit Transaction."""

    def __init__(
        self,
        parameter_name,
        scope,
        succeeded=False,
        modified_count=0,
        modified_type_count=0,
        affected_instance_count=0,
        skipped_count=0,
        failed_count=0,
        status_message=u"",
        records=None,
    ):
        self.parameter_name = to_text(parameter_name)
        self.scope = to_text(scope)
        self.succeeded = bool(succeeded)
        self.modified_count = int(modified_count)
        self.modified_type_count = int(modified_type_count)
        self.affected_instance_count = int(affected_instance_count)
        self.skipped_count = int(skipped_count)
        self.failed_count = int(failed_count)
        self.status_message = to_text(status_message)
        self.records = list(records) if records else []
