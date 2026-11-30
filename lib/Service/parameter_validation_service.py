# -*- coding: utf-8 -*-
"""Validation service for Parameter Value Combiner rules, scopes, and write safety."""

try:
    from Models.combine_result import CombineValidationReport
    from Service.revit_compat import get_db, get_storage_type_name, to_text
    from Utils.parameter_identity_utils import (
        find_incompatible_same_name_groups,
        is_same_parameter_identity,
    )
except ImportError:
    from lib.Models.combine_result import CombineValidationReport
    from lib.Service.revit_compat import get_db, get_storage_type_name, to_text
    from lib.Utils.parameter_identity_utils import (
        find_incompatible_same_name_groups,
        is_same_parameter_identity,
    )


SUPPORTED_SOURCE_STORAGE_TYPES = set([
    u"String",
    u"Integer",
    u"Double",
    u"ElementId",
])

SUPPORTED_DESTINATION_STORAGE_TYPES = set([
    u"String",
])


class ParameterValidationService(object):
    """Validates source parameters, destination compatibility, scope rules, and write operations."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def validate_rule(self, selection_snapshot, combine_rule, all_parameters=None):
        """Validate selection, source parameters, combine rule, and destination parameter."""
        errors = []
        warnings = []

        if selection_snapshot is None or selection_snapshot.IsEmpty:
            errors.append(
                u"No Revit Elements are selected. Select one or more elements and click Refresh Selection."
            )
            return CombineValidationReport(is_valid=False, errors=errors, warnings=warnings)

        if combine_rule is None:
            errors.append(u"Combine configuration is missing.")
            return CombineValidationReport(is_valid=False, errors=errors, warnings=warnings)

        if not combine_rule.source_items:
            errors.append(u"Select at least one Source Parameter to combine.")

        seen_source_keys = set()
        duplicate_source_names = []
        selected_param_items = []
        has_instance_source = False

        for item in combine_rule.source_items:
            if item.IsStaticText:
                continue
            p_item = item.parameter_item
            if p_item is None:
                errors.append(u"One of the selected Source Parameters could not be resolved.")
                continue

            selected_param_items.append(p_item)
            if p_item.IsInstanceScope:
                has_instance_source = True

            if p_item.StorageType not in SUPPORTED_SOURCE_STORAGE_TYPES:
                errors.append(
                    u"Source parameter '{}' ({}) has unsupported StorageType '{}'.".format(
                        p_item.ParameterName,
                        p_item.Scope,
                        p_item.StorageType,
                    )
                )

            if p_item.identity_key in seen_source_keys:
                dup_label = u"{} ({})".format(p_item.ParameterName, p_item.Scope)
                if dup_label not in duplicate_source_names:
                    duplicate_source_names.append(dup_label)
            else:
                seen_source_keys.add(p_item.identity_key)

            if p_item.ElementCount < selection_snapshot.TotalSelectedCount:
                warnings.append(
                    u"Source parameter '{}' ({}) exists on {} of {} selected elements; missing values will be handled per rule.".format(
                        p_item.ParameterName,
                        p_item.Scope,
                        p_item.ElementCount,
                        selection_snapshot.TotalSelectedCount,
                    )
                )

        if duplicate_source_names:
            warnings.append(
                u"Duplicate Source Parameter(s) in order list: {}.".format(
                    u", ".join(duplicate_source_names)
                )
            )

        incompat_groups = find_incompatible_same_name_groups(selected_param_items)
        for group in incompat_groups:
            sample_name = group[0].ParameterName
            details = u", ".join(
                u"{}/{}".format(p.Scope, p.StorageType) for p in group
            )
            warnings.append(
                u"Selected sources include multiple definitions named '{}' ({}). Identity keys are tracked separately.".format(
                    sample_name, details
                )
            )

        dest = combine_rule.destination_parameter
        if dest is None:
            errors.append(u"Select a Destination Parameter.")
            return CombineValidationReport(
                is_valid=(len(errors) == 0),
                errors=errors,
                warnings=warnings,
            )

        if dest.StorageType not in SUPPORTED_DESTINATION_STORAGE_TYPES:
            errors.append(
                u"Destination parameter '{}' has StorageType '{}'. Version 1 only supports String destination parameters.".format(
                    dest.ParameterName, dest.StorageType
                )
            )

        if dest.IsReadOnly:
            errors.append(
                u"Destination parameter '{}' ({}) is Read-only: {}".format(
                    dest.ParameterName,
                    dest.Scope,
                    dest.ReadOnlyExplanation,
                )
            )
        elif dest.IsPartiallyReadOnly:
            warnings.append(
                u"Destination parameter '{}' is Read-only on some selected elements; read-only occurrences will be skipped.".format(
                    dest.ParameterName
                )
            )

        for item in combine_rule.source_items:
            if item.IsParameter and is_same_parameter_identity(item.parameter_item, dest):
                errors.append(
                    u"Destination parameter '{}' ({}) is also selected as a Source Parameter. Remove it from Source Parameters (or choose 'Append' mode to preserve existing destination values).".format(
                        dest.ParameterName, dest.Scope
                    )
                )
                break

        if dest.ElementCount < selection_snapshot.TotalSelectedCount:
            warnings.append(
                u"Destination parameter '{}' ({}) is missing on {} of {} selected element(s); those elements will be skipped.".format(
                    dest.ParameterName,
                    dest.Scope,
                    selection_snapshot.TotalSelectedCount - dest.ElementCount,
                    selection_snapshot.TotalSelectedCount,
                )
            )

        if dest.IsTypeScope:
            warnings.append(
                u"Destination '{}' is a Type Parameter. Modifying it updates shared ElementType(s) and may affect unselected instances in the model.".format(
                    dest.ParameterName
                )
            )
            if has_instance_source:
                warnings.append(
                    u"Instance source parameter(s) are combined into Type destination '{}'. If instances of the same Type produce different values, that Type will be marked as a Conflict and skipped.".format(
                        dest.ParameterName
                    )
                )

        return CombineValidationReport(
            is_valid=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
        )

    def validate_live_destination_write(self, param_handle, new_value):
        """Re-verify destination DB.Parameter handle immediately prior to calling Set()."""
        if param_handle is None:
            return False, u"Destination parameter handle is missing."

        if bool(getattr(param_handle, "IsReadOnly", True)):
            return False, u"Destination parameter is Read-only."

        st_name = get_storage_type_name(getattr(param_handle, "StorageType", None), self.db)
        if st_name != u"String":
            return (
                False,
                u"Incompatible destination StorageType '{}' (expected String).".format(st_name),
            )

        if new_value is None:
            return False, u"Combined value evaluated to None."

        return True, u""
