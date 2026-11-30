# -*- coding: utf-8 -*-
"""Models for Parameter Value Combiner preview rows, summaries, and execution results."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


ROW_STATUS_EDITABLE = u"Editable"
ROW_STATUS_UNCHANGED = u"Unchanged"
ROW_STATUS_SKIPPED = u"Skipped"
ROW_STATUS_INVALID = u"Invalid"
ROW_STATUS_CONFLICT = u"Conflict"


class CombinePreviewRow(object):
    """Preview outcome for a single selected Revit Element."""

    def __init__(
        self,
        element_item,
        source_values_text=u"",
        current_destination=u"",
        combined_value=u"",
        new_destination=u"",
        status=ROW_STATUS_EDITABLE,
        reason=u"",
        missing_source_names=None,
    ):
        self.element_item = element_item
        self.element_id_value = int(element_item.ElementIdValue) if element_item is not None else -1
        self.category_name = to_text(element_item.CategoryName) if element_item is not None else u""
        self.family_name = to_text(element_item.FamilyName) if element_item is not None else u""
        self.type_name = to_text(element_item.TypeName) if element_item is not None else u""
        self.raw_element_name = to_text(element_item.Name) if element_item is not None else u""
        self.type_id_value = int(element_item.type_id_value) if element_item is not None else -1

        self.source_values_text = to_text(source_values_text)
        self.current_destination = to_text(current_destination)
        self.combined_value = to_text(combined_value)
        self.new_destination = to_text(new_destination)
        self.status = to_text(status)
        self.reason = to_text(reason)
        self.missing_source_names = list(missing_source_names) if missing_source_names else []

    @property
    def ElementId(self):
        return self.element_id_value

    @property
    def ElementName(self):
        """Readable element label including Category, Family, and Type where available."""
        parts = []
        if self.category_name and self.category_name != u"<No Category>":
            parts.append(self.category_name)

        fam_type = u""
        if self.family_name and self.type_name and self.family_name != self.type_name:
            fam_type = u"{} : {}".format(self.family_name, self.type_name)
        elif self.type_name:
            fam_type = self.type_name
        elif self.raw_element_name:
            fam_type = self.raw_element_name

        if fam_type and fam_type not in parts:
            parts.append(fam_type)
        elif not parts and self.raw_element_name:
            parts.append(self.raw_element_name)

        return u" — ".join(parts) if parts else u"ID {}".format(self.element_id_value)

    @property
    def SourceValues(self):
        return self.source_values_text if self.source_values_text else u"<Empty>"

    @property
    def CurrentDestination(self):
        return self.current_destination if self.current_destination != u"" else u"<Empty>"

    @property
    def NewDestination(self):
        if self.status in (ROW_STATUS_SKIPPED, ROW_STATUS_INVALID, ROW_STATUS_CONFLICT):
            if self.new_destination == u"":
                return u"—"
        return self.new_destination if self.new_destination != u"" else u"<Empty>"

    @property
    def Status(self):
        return self.status

    @property
    def StatusDisplay(self):
        if self.reason and self.status != ROW_STATUS_EDITABLE:
            return u"{} ({})".format(self.status, self.reason)
        return self.status

    @property
    def Reason(self):
        return self.reason

    @property
    def IsEditable(self):
        return self.status == ROW_STATUS_EDITABLE

    @property
    def IsUnchanged(self):
        return self.status == ROW_STATUS_UNCHANGED

    @property
    def IsSkipped(self):
        return self.status == ROW_STATUS_SKIPPED

    @property
    def IsInvalid(self):
        return self.status in (ROW_STATUS_INVALID, ROW_STATUS_CONFLICT)


class TypeWriteImpact(object):
    """Describes how writing to a Type destination Parameter impacts selected and model instances."""

    def __init__(
        self,
        type_id_value,
        type_label,
        selected_instance_count,
        total_model_instances=None,
        planned_value=u"",
        has_conflict=False,
        conflict_values=None,
    ):
        self.type_id_value = int(type_id_value)
        self.type_label = to_text(type_label)
        self.selected_instance_count = int(selected_instance_count)
        self.total_model_instances = (
            int(total_model_instances) if total_model_instances is not None else None
        )
        self.planned_value = to_text(planned_value)
        self.has_conflict = bool(has_conflict)
        self.conflict_values = list(conflict_values) if conflict_values else []

    @property
    def ExternalInstanceCount(self):
        if self.total_model_instances is None:
            return 0
        diff = self.total_model_instances - self.selected_instance_count
        return diff if diff > 0 else 0


class CombineValidationReport(object):
    """Outcome of validating CombineRule, Source Parameters, and Destination Parameter."""

    def __init__(self, is_valid=True, errors=None, warnings=None):
        self.is_valid = bool(is_valid)
        self.errors = [to_text(e) for e in (errors or [])]
        self.warnings = [to_text(w) for w in (warnings or [])]

    @property
    def PrimaryMessage(self):
        if self.errors:
            return self.errors[0]
        if self.warnings:
            return self.warnings[0]
        return u"Configuration is valid."


class CombinePreviewSummary(object):
    """Complete preview dataset produced without modifying the Revit document."""

    def __init__(
        self,
        validation_report,
        rows=None,
        type_impacts=None,
        type_warning_message=u"",
        is_type_destination=False,
    ):
        self.validation_report = validation_report
        self.rows = list(rows) if rows else []
        self.type_impacts = list(type_impacts) if type_impacts else []
        self.type_warning_message = to_text(type_warning_message)
        self.is_type_destination = bool(is_type_destination)

    @property
    def IsValidConfiguration(self):
        return self.validation_report is not None and self.validation_report.is_valid

    @property
    def TotalElements(self):
        return len(self.rows)

    @property
    def EditableCount(self):
        return sum(1 for r in self.rows if r.status == ROW_STATUS_EDITABLE)

    @property
    def EditableTypeCount(self):
        if not self.is_type_destination:
            return 0
        editable_type_ids = set(
            r.type_id_value
            for r in self.rows
            if r.status == ROW_STATUS_EDITABLE and r.type_id_value != -1
        )
        return len(editable_type_ids)

    @property
    def UnchangedCount(self):
        return sum(1 for r in self.rows if r.status == ROW_STATUS_UNCHANGED)

    @property
    def SkippedCount(self):
        return sum(1 for r in self.rows if r.status == ROW_STATUS_SKIPPED)

    @property
    def InvalidCount(self):
        return sum(
            1 for r in self.rows if r.status in (ROW_STATUS_INVALID, ROW_STATUS_CONFLICT)
        )

    @property
    def ConflictCount(self):
        return sum(1 for r in self.rows if r.status == ROW_STATUS_CONFLICT)

    @property
    def CanApply(self):
        return self.IsValidConfiguration and self.EditableCount > 0


class CombineExecutionResult(object):
    """Post-transaction execution summary for Parameter Value Combiner."""

    def __init__(
        self,
        succeeded=False,
        committed=False,
        destination_name=u"",
        destination_scope=u"",
        total_selected=0,
        modified_count=0,
        modified_type_count=0,
        unchanged_count=0,
        skipped_count=0,
        failed_count=0,
        status_message=u"",
        issue_records=None,
    ):
        self.succeeded = bool(succeeded)
        self.committed = bool(committed)
        self.destination_name = to_text(destination_name)
        self.destination_scope = to_text(destination_scope)
        self.total_selected = int(total_selected)
        self.modified_count = int(modified_count)
        self.modified_type_count = int(modified_type_count)
        self.unchanged_count = int(unchanged_count)
        self.skipped_count = int(skipped_count)
        self.failed_count = int(failed_count)
        self.status_message = to_text(status_message)
        self.issue_records = list(issue_records) if issue_records else []

    def format_summary_report(self):
        """Format complete execution summary including counts and failure/skip reasons."""
        lines = [
            self.status_message or u"Combine operation finished.",
            u"",
            u"Total Selected Elements: {}".format(self.total_selected),
            u"Successfully Modified Elements: {}{}".format(
                self.modified_count,
                u" ({} unique Type(s) written)".format(self.modified_type_count)
                if self.modified_type_count > 0
                else u"",
            ),
            u"Unchanged Elements: {}".format(self.unchanged_count),
            u"Skipped Elements: {}".format(self.skipped_count),
            u"Failed Elements: {}".format(self.failed_count),
        ]

        if self.issue_records:
            lines.append(u"")
            lines.append(u"Details / Reasons:")
            for label, kind, reason in self.issue_records[:15]:
                lines.append(u"  • {} [{}]: {}".format(label, kind, reason))
            if len(self.issue_records) > 15:
                lines.append(
                    u"  • ... and {} additional item(s).".format(
                        len(self.issue_records) - 15
                    )
                )

        return u"\n".join(lines)
