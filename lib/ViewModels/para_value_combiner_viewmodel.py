# -*- coding: utf-8 -*-
"""MVVM-inspired ViewModel coordinating Parameter Value Combiner UI state and services."""

try:
    from Models.combine_item import CombineSourceItem
    from Models.combine_result import CombinePreviewSummary, CombineValidationReport
    from Models.combine_rule import (
        OUTPUT_MODE_APPEND,
        OUTPUT_MODE_OPTIONS,
        OUTPUT_MODE_REPLACE,
        SEP_CUSTOM,
        SEP_HYPHEN_SPACED,
        SEPARATOR_PRESET_OPTIONS,
        CombineRule,
    )
    from Models.parameter_item import SCOPE_INSTANCE, SCOPE_TYPE
    from Service.parameter_collector import ParameterCollectorService
    from Service.parameter_combine_service import ParameterCombineService
    from Service.revit_compat import to_text
    from Service.selection_service import SelectionService, SelectionSnapshot
    from Utils.parameter_identity_utils import (
        find_colliding_identity_keys,
        format_parameter_choice_label,
        is_same_parameter_identity,
    )
except ImportError:
    from lib.Models.combine_item import CombineSourceItem
    from lib.Models.combine_result import CombinePreviewSummary, CombineValidationReport
    from lib.Models.combine_rule import (
        OUTPUT_MODE_APPEND,
        OUTPUT_MODE_OPTIONS,
        OUTPUT_MODE_REPLACE,
        SEP_CUSTOM,
        SEP_HYPHEN_SPACED,
        SEPARATOR_PRESET_OPTIONS,
        CombineRule,
    )
    from lib.Models.parameter_item import SCOPE_INSTANCE, SCOPE_TYPE
    from lib.Service.parameter_collector import ParameterCollectorService
    from lib.Service.parameter_combine_service import ParameterCombineService
    from lib.Service.revit_compat import to_text
    from lib.Service.selection_service import SelectionService, SelectionSnapshot
    from lib.Utils.parameter_identity_utils import (
        find_colliding_identity_keys,
        format_parameter_choice_label,
        is_same_parameter_identity,
    )


FILTER_ALL = u"All"
SOURCE_SCOPE_OPTIONS = [FILTER_ALL, SCOPE_INSTANCE, SCOPE_TYPE]


class DestinationOptionItem(object):
    """Display wrapper around ParameterItem for Destination ComboBox binding."""

    def __init__(self, parameter_item, colliding_keys=None):
        self.parameter_item = parameter_item
        base_label = format_parameter_choice_label(parameter_item, colliding_keys)
        if parameter_item.IsReadOnly:
            self.display_label = u"[Read-only] {}".format(base_label)
        elif parameter_item.StorageType != u"String":
            self.display_label = u"[Unsupported: {}] {}".format(
                parameter_item.StorageType, base_label
            )
        else:
            self.display_label = base_label

    @property
    def DisplayLabel(self):
        return self.display_label

    @property
    def IdentityKey(self):
        if self.parameter_item is None:
            return None
        return self.parameter_item.identity_key

    def __repr__(self):
        return self.display_label


class ParaValueCombinerViewModel(object):
    """Presentation logic and state coordinator for Parameter Value Combiner."""

    def __init__(self, doc, uidoc, db_module=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = db_module

        self.selection_service = SelectionService(doc, uidoc, db_module=db_module)
        self.collector_service = ParameterCollectorService(doc, db_module=db_module)
        self.combine_service = ParameterCombineService(doc, db_module=db_module)

        self.selection_snapshot = SelectionSnapshot()
        self.all_parameters = []
        self.colliding_identity_keys = set()

        self.source_search_text = u""
        self.source_scope_filter = FILTER_ALL
        self.filtered_available_sources = []

        self.dest_search_text = u""
        self.dest_editable_string_only = True
        self.filtered_destination_options = []

        self.combine_rule = CombineRule()
        self.preview_summary = CombinePreviewSummary(
            validation_report=CombineValidationReport(is_valid=False, errors=[])
        )
        self.last_execution_result = None
        self.status_message = u"Ready."

    def bind_document(self, doc, uidoc):
        """Update active Revit Document and UIDocument references from ExternalEvent."""
        if doc is not self.doc or uidoc is not self.uidoc:
            self.doc = doc
            self.uidoc = uidoc
            self.selection_service = SelectionService(doc, uidoc, db_module=self.db)
            self.collector_service = ParameterCollectorService(doc, db_module=self.db)
            self.combine_service = ParameterCombineService(doc, db_module=self.db)

    def refresh_selection(self):
        """Reload current Revit selection, collect Parameters, and preserve rule bindings."""
        prev_dest_key = (
            self.combine_rule.destination_parameter.identity_key
            if self.combine_rule.destination_parameter is not None
            else None
        )
        prev_source_specs = []
        for item in self.combine_rule.source_items:
            if item.IsStaticText:
                prev_source_specs.append((u"static", item.static_text, u"", u""))
            elif item.IsParameter and item.parameter_item is not None:
                prev_source_specs.append(
                    (
                        u"param",
                        item.parameter_item.identity_key,
                        item.item_prefix,
                        item.item_suffix,
                    )
                )

        self.selection_snapshot = self.selection_service.get_selection_snapshot()
        if self.selection_snapshot.IsEmpty:
            self.all_parameters = []
            self.colliding_identity_keys = set()
            self.filtered_available_sources = []
            self.filtered_destination_options = []
            self.combine_rule.source_items = []
            self.combine_rule.destination_parameter = None
            self.refresh_preview()
            self.status_message = (
                u"No elements selected. Select elements in Revit and click Refresh Selection."
            )
            return

        self.all_parameters = self.collector_service.collect_parameters(
            self.selection_snapshot
        )
        self.colliding_identity_keys, _ = find_colliding_identity_keys(
            self.all_parameters
        )
        params_by_key = dict((p.identity_key, p) for p in self.all_parameters)

        rebuilt_sources = []
        for kind, key_or_text, pfx, sfx in prev_source_specs:
            if kind == u"static":
                rebuilt_sources.append(CombineSourceItem.from_static_text(key_or_text))
            else:
                matched_param = params_by_key.get(key_or_text)
                if matched_param is not None:
                    rebuilt_sources.append(
                        CombineSourceItem.from_parameter(
                            matched_param,
                            item_prefix=pfx,
                            item_suffix=sfx,
                            has_name_collision=(
                                matched_param.identity_key in self.colliding_identity_keys
                            ),
                        )
                    )
        self.combine_rule.source_items = rebuilt_sources
        self.combine_rule.reindex_sources()

        if prev_dest_key is not None and prev_dest_key in params_by_key:
            self.combine_rule.destination_parameter = params_by_key[prev_dest_key]
        else:
            self.combine_rule.destination_parameter = None

        self.apply_source_filters()
        self.apply_destination_filters()
        self.refresh_preview()
        self.status_message = (
            u"Loaded {} parameter(s) across {} selected element(s)."
        ).format(
            len(self.all_parameters),
            self.selection_snapshot.TotalSelectedCount,
        )

    def apply_source_filters(self, search_text=None, scope_filter=None):
        """Filter candidate Source Parameters using case-insensitive search and Scope filter."""
        if search_text is not None:
            self.source_search_text = to_text(search_text)
        if scope_filter is not None:
            self.source_scope_filter = to_text(scope_filter)

        q = self.source_search_text.strip().lower()
        sf = self.source_scope_filter or FILTER_ALL

        matched = []
        for p in self.all_parameters:
            if p.StorageType == u"None":
                continue
            if q and q not in p.ParameterName.lower():
                continue
            if sf != FILTER_ALL and p.Scope != sf:
                continue
            matched.append(p)

        self.filtered_available_sources = matched
        return matched

    def apply_destination_filters(self, search_text=None, editable_string_only=None):
        """Filter candidate Destination Parameters by name and Version 1 String/Editable option."""
        if search_text is not None:
            self.dest_search_text = to_text(search_text)
        if editable_string_only is not None:
            self.dest_editable_string_only = bool(editable_string_only)

        q = self.dest_search_text.strip().lower()
        current_dest = self.combine_rule.destination_parameter

        options = []
        found_current = False
        for p in self.all_parameters:
            if self.dest_editable_string_only:
                if p.StorageType != u"String" or p.IsReadOnly:
                    if not is_same_parameter_identity(p, current_dest):
                        continue
            if q and q not in p.ParameterName.lower():
                if not is_same_parameter_identity(p, current_dest):
                    continue

            opt = DestinationOptionItem(p, self.colliding_identity_keys)
            options.append(opt)
            if is_same_parameter_identity(p, current_dest):
                found_current = True

        self.filtered_destination_options = options
        if current_dest is None and options and not q:
            first_valid = None
            for opt in options:
                if (
                    opt.parameter_item.StorageType == u"String"
                    and not opt.parameter_item.IsReadOnly
                ):
                    first_valid = opt.parameter_item
                    break
            if first_valid is not None:
                self.combine_rule.destination_parameter = first_valid
        elif current_dest is not None and not found_current and not options:
            pass

        return options

    def add_source_parameter(self, parameter_item, item_prefix=u"", item_suffix=u""):
        """Append a ParameterItem to the ordered source list and refresh preview."""
        if parameter_item is None:
            return None
        new_item = CombineSourceItem.from_parameter(
            parameter_item=parameter_item,
            item_prefix=item_prefix,
            item_suffix=item_suffix,
            order_index=len(self.combine_rule.source_items) + 1,
            has_name_collision=(
                parameter_item.identity_key in self.colliding_identity_keys
            ),
        )
        self.combine_rule.source_items.append(new_item)
        self.combine_rule.reindex_sources()
        self.refresh_preview()
        return new_item

    def add_static_text_source(self, static_text):
        """Insert a fixed custom text token into the ordered source list."""
        txt = to_text(static_text)
        if txt == u"":
            return None
        new_item = CombineSourceItem.from_static_text(
            static_text=txt,
            order_index=len(self.combine_rule.source_items) + 1,
        )
        self.combine_rule.source_items.append(new_item)
        self.combine_rule.reindex_sources()
        self.refresh_preview()
        return new_item

    def update_source_item_affixes(self, index, item_prefix=None, item_suffix=None, static_text=None):
        """Update inline custom text prefix/suffix or static text on a selected source item."""
        if index < 0 or index >= len(self.combine_rule.source_items):
            return False
        target = self.combine_rule.source_items[index]
        if target.IsStaticText and static_text is not None:
            target.static_text = to_text(static_text)
        else:
            if item_prefix is not None:
                target.item_prefix = to_text(item_prefix)
            if item_suffix is not None:
                target.item_suffix = to_text(item_suffix)
        self.refresh_preview()
        return True

    def remove_source_at(self, index):
        """Remove a source item by 0-based index and reindex."""
        if index < 0 or index >= len(self.combine_rule.source_items):
            return False
        self.combine_rule.source_items.pop(index)
        self.combine_rule.reindex_sources()
        self.refresh_preview()
        return True

    def clear_sources(self):
        """Clear all selected source items."""
        self.combine_rule.source_items = []
        self.refresh_preview()

    def move_source_up(self, index):
        """Move selected source item one position earlier. Returns new index."""
        if index <= 0 or index >= len(self.combine_rule.source_items):
            return index
        items = self.combine_rule.source_items
        items[index - 1], items[index] = items[index], items[index - 1]
        self.combine_rule.reindex_sources()
        self.refresh_preview()
        return index - 1

    def move_source_down(self, index):
        """Move selected source item one position later. Returns new index."""
        items = self.combine_rule.source_items
        if index < 0 or index >= len(items) - 1:
            return index
        items[index], items[index + 1] = items[index + 1], items[index]
        self.combine_rule.reindex_sources()
        self.refresh_preview()
        return index + 1

    def update_combine_options(
        self,
        separator_preset=None,
        custom_separator=None,
        prefix=None,
        suffix=None,
        skip_empty=None,
        output_mode=None,
        append_separator=None,
    ):
        """Update separator, prefix/suffix, skip-empty, or output mode and refresh preview."""
        rule = self.combine_rule
        if separator_preset is not None:
            rule.separator_preset = to_text(separator_preset)
        if custom_separator is not None:
            rule.custom_separator = to_text(custom_separator)
        if prefix is not None:
            rule.prefix = to_text(prefix)
        if suffix is not None:
            rule.suffix = to_text(suffix)
        if skip_empty is not None:
            rule.skip_empty = bool(skip_empty)
        if output_mode is not None:
            rule.output_mode = (
                OUTPUT_MODE_APPEND
                if to_text(output_mode) == OUTPUT_MODE_APPEND
                else OUTPUT_MODE_REPLACE
            )
        if append_separator is not None:
            rule.append_separator = to_text(append_separator)

        self.refresh_preview()

    def set_destination_parameter(self, parameter_item):
        """Select the target Destination ParameterItem and refresh preview."""
        self.combine_rule.destination_parameter = parameter_item
        self.refresh_preview()

    def refresh_preview(self):
        """Recompute preview table and validation state without touching the Revit document."""
        self.preview_summary = self.combine_service.generate_preview(
            self.selection_snapshot,
            self.combine_rule,
            all_parameters=self.all_parameters,
        )
        val = self.preview_summary.validation_report
        if not val.is_valid:
            self.status_message = val.PrimaryMessage
        elif self.preview_summary.EditableCount > 0:
            self.status_message = (
                u"Preview ready: {} editable, {} unchanged, {} skipped, {} invalid/conflict."
            ).format(
                self.preview_summary.EditableCount,
                self.preview_summary.UnchangedCount,
                self.preview_summary.SkippedCount,
                self.preview_summary.InvalidCount,
            )
        else:
            self.status_message = (
                u"Preview complete: 0 elements require changes ({} unchanged, {} skipped, {} conflict)."
            ).format(
                self.preview_summary.UnchangedCount,
                self.preview_summary.SkippedCount,
                self.preview_summary.InvalidCount,
            )
        return self.preview_summary

    def execute_apply(self):
        """Run transactional parameter combination and refresh live parameter caches."""
        result = self.combine_service.apply_combine(
            self.selection_snapshot,
            self.combine_rule,
            all_parameters=self.all_parameters,
        )
        self.last_execution_result = result
        self.status_message = result.status_message
        if result.committed:
            self.refresh_preview()
        return result
