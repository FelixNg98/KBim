# -*- coding: utf-8 -*-
"""MVVM-inspired ViewModel managing search, combined filters, detail state, and batch editing."""

try:
    from Models.parameter_item import (
        SCOPE_INSTANCE,
        SCOPE_TYPE,
        SOURCE_BUILTIN,
        SOURCE_PROJECT,
        SOURCE_SHARED,
        SOURCE_UNKNOWN,
    )
    from Service.parameter_collector import ParameterCollectorService
    from Service.parameter_editor import ParameterEditorService
    from Service.revit_compat import to_text
    from Service.selection_service import SelectionService, SelectionSnapshot
except ImportError:
    from lib.Models.parameter_item import (
        SCOPE_INSTANCE,
        SCOPE_TYPE,
        SOURCE_BUILTIN,
        SOURCE_PROJECT,
        SOURCE_SHARED,
        SOURCE_UNKNOWN,
    )
    from lib.Service.parameter_collector import ParameterCollectorService
    from lib.Service.parameter_editor import ParameterEditorService
    from lib.Service.revit_compat import to_text
    from lib.Service.selection_service import SelectionService, SelectionSnapshot


FILTER_ALL = u"All"

SCOPE_FILTER_OPTIONS = [
    FILTER_ALL,
    SCOPE_INSTANCE,
    SCOPE_TYPE,
]

STORAGE_FILTER_OPTIONS = [
    FILTER_ALL,
    u"String",
    u"Integer",
    u"Double",
    u"ElementId",
]

SOURCE_FILTER_OPTIONS = [
    FILTER_ALL,
    SOURCE_SHARED,
    SOURCE_PROJECT,
    SOURCE_BUILTIN,
    SOURCE_UNKNOWN,
]

READONLY_FILTER_OPTIONS = [
    FILTER_ALL,
    u"Editable",
    u"Read-only",
]


class BatchParameterViewModel(object):
    """Presentation logic and state coordinator for Batch Parameter Editor."""

    def __init__(self, doc, uidoc, db_module=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = db_module

        self.selection_service = SelectionService(doc, uidoc, db_module=db_module)
        self.collector_service = ParameterCollectorService(doc, db_module=db_module)
        self.editor_service = ParameterEditorService(doc, db_module=db_module)

        self.selection_snapshot = SelectionSnapshot()
        self.all_parameters = []
        self.filtered_parameters = []
        self.selected_parameter = None

        self.search_text = u""
        self.scope_filter = FILTER_ALL
        self.storage_filter = FILTER_ALL
        self.source_filter = FILTER_ALL
        self.readonly_filter = FILTER_ALL

        self.last_validation = None
        self.current_preview = None
        self.feedback_text = u""
        self.feedback_kind = u"info"

        self.status_message = u"Ready."
        self.successful_modifications = 0
        self.skipped_parameters = 0
        self.failed_modifications = 0

    def bind_document(self, doc, uidoc):
        """Update active Revit Document and UIDocument references (e.g. from ExternalEvent)."""
        if doc is not self.doc or uidoc is not self.uidoc:
            self.doc = doc
            self.uidoc = uidoc
            self.selection_service = SelectionService(doc, uidoc, db_module=self.db)
            self.collector_service = ParameterCollectorService(doc, db_module=self.db)
            self.editor_service = ParameterEditorService(doc, db_module=self.db)

    def refresh_selection(self):
        """Reload the active Revit selection and collect all Instance and Type Parameters."""
        previous_key = (
            self.selected_parameter.identity_key
            if self.selected_parameter is not None
            else None
        )

        self.selection_snapshot = self.selection_service.get_selection_snapshot()
        if self.selection_snapshot.IsEmpty:
            self.all_parameters = []
            self.filtered_parameters = []
            self.selected_parameter = None
            self.last_validation = None
            self.current_preview = None
            self.feedback_text = u""
            self.status_message = (
                u"No elements selected. Select elements in Revit and click Refresh Selection."
            )
            return

        self.all_parameters = self.collector_service.collect_parameters(
            self.selection_snapshot
        )
        self.apply_filters(preserve_identity_key=previous_key)
        self.status_message = (
            u"Loaded {} parameter(s) from {} selected element(s) ({} unique type(s))."
        ).format(
            len(self.all_parameters),
            self.selection_snapshot.TotalSelectedCount,
            self.selection_snapshot.UniqueTypeCount,
        )

    def update_filters(
        self,
        search_text=None,
        scope_filter=None,
        storage_filter=None,
        source_filter=None,
        readonly_filter=None,
    ):
        """Update one or more search/filter criteria and recompute filtered_parameters."""
        if search_text is not None:
            self.search_text = to_text(search_text)
        if scope_filter is not None:
            self.scope_filter = to_text(scope_filter)
        if storage_filter is not None:
            self.storage_filter = to_text(storage_filter)
        if source_filter is not None:
            self.source_filter = to_text(source_filter)
        if readonly_filter is not None:
            self.readonly_filter = to_text(readonly_filter)

        prev_key = (
            self.selected_parameter.identity_key
            if self.selected_parameter is not None
            else None
        )
        self.apply_filters(preserve_identity_key=prev_key)

    def clear_search(self):
        """Reset search query text while preserving active dropdown filters."""
        self.update_filters(search_text=u"")

    def apply_filters(self, preserve_identity_key=None):
        """Filter all_parameters using case-insensitive partial search + all 4 ComboBox filters."""
        query_lower = self.search_text.strip().lower()
        scope_f = self.scope_filter or FILTER_ALL
        storage_f = self.storage_filter or FILTER_ALL
        source_f = self.source_filter or FILTER_ALL
        ro_f = self.readonly_filter or FILTER_ALL

        matched = []
        restored_selection = None

        for item in self.all_parameters:
            if query_lower and query_lower not in item.ParameterName.lower():
                continue

            if scope_f != FILTER_ALL and item.Scope != scope_f:
                continue

            if storage_f != FILTER_ALL and item.StorageType != storage_f:
                continue

            if source_f != FILTER_ALL and item.Source != source_f:
                continue

            if ro_f == u"Editable" and item.IsReadOnly:
                continue
            if ro_f == u"Read-only" and not item.IsReadOnly:
                continue

            matched.append(item)
            if preserve_identity_key is not None and item.identity_key == preserve_identity_key:
                restored_selection = item

        self.filtered_parameters = matched
        if restored_selection is not None:
            self.select_parameter(restored_selection)
        elif self.selected_parameter not in matched:
            self.select_parameter(matched[0] if matched else None)

    def select_parameter(self, param_item):
        """Set the active ParameterItem for the Detail and Editing panels."""
        changed = param_item is not self.selected_parameter
        self.selected_parameter = param_item
        if changed:
            self.last_validation = None
            self.current_preview = None
            if param_item is None:
                self.feedback_text = u""
                self.feedback_kind = u"info"
            elif param_item.IsReadOnly:
                self.feedback_text = param_item.ReadOnlyExplanation
                self.feedback_kind = u"info"
            else:
                self.feedback_text = self.get_input_hint(param_item)
                self.feedback_kind = u"info"

    @staticmethod
    def get_input_hint(param_item):
        """Return contextual guidance for editing the selected ParameterItem."""
        if param_item is None:
            return u"Select an editable parameter from the table to enter a new value."
        if param_item.IsReadOnly:
            return param_item.ReadOnlyExplanation

        st = param_item.StorageType
        if st == u"String":
            return u"Enter text value (leave blank to set an empty string)."
        if st == u"Integer":
            if param_item.is_yes_no:
                return u"Yes/No parameter: enter Yes, No, True, False, 1, or 0."
            return u"Enter a whole integer number (e.g. 1, 100, -5)."
        if st == u"Double":
            if param_item.unit_label:
                return (
                    u"Enter value in project units ({}) or include an explicit unit symbol."
                ).format(param_item.unit_label)
            return u"Enter a decimal number (e.g. 1.5, 0, -2.25)."
        if st == u"ElementId":
            return (
                u"Enter an existing numeric Element ID in this project (or -1 / <None> where allowed)."
            )
        return u"Unsupported parameter storage type."

    def get_type_warning_text(self):
        """Return Type Parameter conflict warning string if selected parameter has Type scope."""
        if self.selected_parameter is None or not self.selected_parameter.IsTypeScope:
            return u""
        return self.editor_service.build_type_warning_message(self.selected_parameter)

    def validate_value(self, raw_input):
        """Validate user input for the currently selected ParameterItem."""
        self.current_preview = None
        validation = self.editor_service.validate_input(
            self.selected_parameter, raw_input
        )
        self.last_validation = validation
        if validation.is_valid:
            self.feedback_kind = u"valid"
            self.feedback_text = validation.info_message or (
                u"Valid value: {}".format(validation.formatted_value)
            )
            self.status_message = u"Validation passed for '{}'.".format(
                self.selected_parameter.ParameterName
            )
        else:
            self.feedback_kind = u"error"
            self.feedback_text = validation.error_message
            self.status_message = u"Validation failed."
        return validation

    def generate_preview(self, raw_input):
        """Validate input and construct an EditPreview for the selected ParameterItem."""
        validation, preview = self.editor_service.create_preview(
            self.selected_parameter, raw_input
        )
        self.last_validation = validation
        self.current_preview = preview

        if not validation.is_valid or preview is None:
            self.feedback_kind = u"error"
            self.feedback_text = validation.error_message
            self.status_message = u"Cannot generate preview: invalid value."
            return None

        self.feedback_kind = u"preview"
        self.feedback_text = preview.format_summary_text()
        self.status_message = u"Preview ready for '{}' ({} target(s)).".format(
            self.selected_parameter.ParameterName,
            preview.ModifiableCount,
        )
        return preview

    def prepare_apply(self, raw_input):
        """Validate input before Apply and return (ValidationResult, EditPreview or None)."""
        validation, preview = self.editor_service.create_preview(
            self.selected_parameter, raw_input
        )
        self.last_validation = validation
        self.current_preview = preview
        if not validation.is_valid or preview is None:
            self.feedback_kind = u"error"
            self.feedback_text = validation.error_message
            self.status_message = u"Edit blocked: invalid value."
            return validation, None
        return validation, None if preview is None else preview

    def execute_apply(self, raw_input):
        """Execute the batch parameter edit inside a Revit Transaction and update counters."""
        result = self.editor_service.apply_edit(self.selected_parameter, raw_input)
        return self._record_edit_result(result)

    def can_rename_selected_parameter(self):
        """Return (can_rename, reason_text) for enabling the Rename Value button."""
        param = self.selected_parameter
        if param is None:
            return False, u"Select a String (text) parameter to rename its values."
        if param.IsReadOnly:
            return False, param.ReadOnlyExplanation
        if param.StorageType != u"String":
            return (
                False,
                u"Rename Value (Find & Replace, Prefix, Suffix, Text Format) is only available "
                u"for String (text) parameters (selected: {}).".format(param.StorageType),
            )
        return (
            True,
            u"Open Rename Value tool for '{}' (Find & Replace, Prefix, Suffix, Text Formatting).".format(
                param.ParameterName
            ),
        )

    def execute_per_target_rename(self, target_value_map):
        """Execute per-target renamed String values inside a Revit Transaction and update counters."""
        result = self.editor_service.apply_per_target_string_edits(
            self.selected_parameter,
            target_value_map,
        )
        return self._record_edit_result(result)

    def _record_edit_result(self, result):
        self.status_message = result.status_message
        self.current_preview = None

        if result.succeeded:
            self.successful_modifications += result.modified_count
            self.skipped_parameters += result.skipped_count
            self.failed_modifications += result.failed_count
            self.feedback_kind = u"valid"
            lines = [result.status_message]
            for label, state, detail in result.records[:4]:
                lines.append(u"  • {}: {} ({})".format(label, state, detail))
            if len(result.records) > 4:
                lines.append(u"  • ... and {} more.".format(len(result.records) - 4))
            self.feedback_text = u"\n".join(lines)
        else:
            self.skipped_parameters += result.skipped_count
            self.failed_modifications += result.failed_count
            self.feedback_kind = u"error"
            lines = [result.status_message]
            for label, state, detail in result.records[:4]:
                if state != u"Modified":
                    lines.append(u"  • {}: {} — {}".format(label, state, detail))
            self.feedback_text = u"\n".join(lines)

        return result

    def cancel_pending_edit(self):
        """Clear any staged validation or preview state in the Editing Panel."""
        self.last_validation = None
        self.current_preview = None
        if self.selected_parameter is not None:
            if self.selected_parameter.IsReadOnly:
                self.feedback_text = self.selected_parameter.ReadOnlyExplanation
            else:
                self.feedback_text = self.get_input_hint(self.selected_parameter)
        else:
            self.feedback_text = u""
        self.feedback_kind = u"info"
        self.status_message = u"Pending edit cleared."
