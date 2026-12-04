# -*- coding: utf-8 -*-
"""Service for validating, previewing, warning, and batch-applying Revit Parameter edits."""

import math
import re

try:
    from Models.edit_result import (
        EditPreview,
        EditPreviewItem,
        EditResult,
        ValidationResult,
    )
    from Service.parameter_collector import extract_parameter_value
    from Service.revit_compat import (
        create_element_id,
        get_category_name,
        get_db,
        get_element_name,
        get_unit_label,
        is_measurable_spec,
        to_text,
    )
except ImportError:
    from lib.Models.edit_result import (
        EditPreview,
        EditPreviewItem,
        EditResult,
        ValidationResult,
    )
    from lib.Service.parameter_collector import extract_parameter_value
    from lib.Service.revit_compat import (
        create_element_id,
        get_category_name,
        get_db,
        get_element_name,
        get_unit_label,
        is_measurable_spec,
        to_text,
    )


_INT_PATTERN = re.compile(r"^[+-]?\d+$")
_PLAIN_FLOAT_PATTERN = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")

INT32_MIN = -2147483648
INT32_MAX = 2147483647


def _try_parse_revit_unit(units, spec_id, text, db):
    """Cross-engine wrapper around DB.UnitFormatUtils.TryParse for IronPython and CPython."""
    if units is None or spec_id is None or db is None:
        return False, 0.0
    if not hasattr(db, "UnitFormatUtils") or not hasattr(db.UnitFormatUtils, "TryParse"):
        return False, 0.0

    try:
        res = db.UnitFormatUtils.TryParse(units, spec_id, text)
        if isinstance(res, tuple) and len(res) == 2:
            return bool(res[0]), float(res[1])
    except TypeError:
        pass
    except Exception:
        return False, 0.0

    try:
        res = db.UnitFormatUtils.TryParse(units, spec_id, text, 0.0)
        if isinstance(res, tuple) and len(res) == 2:
            return bool(res[0]), float(res[1])
    except Exception:
        pass

    try:
        import clr
        import System

        out_ref = clr.Reference[System.Double](0.0)
        ok = db.UnitFormatUtils.TryParse(units, spec_id, text, out_ref)
        return bool(ok), float(out_ref.Value)
    except Exception:
        return False, 0.0


class ParameterValidator(object):
    """Validates user input strings and converts values according to Revit StorageType and Units."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def validate(self, parameter_item, raw_input):
        """Validate raw_input for parameter_item before any Transaction is started."""
        if parameter_item is None:
            return ValidationResult(
                is_valid=False,
                error_message=u"No parameter is selected.",
            )

        if parameter_item.IsReadOnly:
            return ValidationResult(
                is_valid=False,
                error_message=u"Cannot edit Read-only parameter '{}': {}".format(
                    parameter_item.ParameterName,
                    parameter_item.ReadOnlyExplanation,
                ),
            )

        text_val = to_text(raw_input if raw_input is not None else u"")
        st_name = parameter_item.StorageType

        if st_name == u"String":
            return self._validate_string(text_val)
        if st_name == u"Integer":
            return self._validate_integer(parameter_item, text_val)
        if st_name == u"Double":
            return self._validate_double(parameter_item, text_val)
        if st_name == u"ElementId":
            return self._validate_element_id(text_val)

        return ValidationResult(
            is_valid=False,
            error_message=u"Unsupported StorageType '{}' for parameter '{}'.".format(
                st_name, parameter_item.ParameterName
            ),
        )

    @staticmethod
    def _validate_string(text_val):
        display = text_val if text_val else u""
        info = (
            u"String value ready (empty string clears text)."
            if text_val == u""
            else u"String value validated ({} character(s)).".format(len(text_val))
        )
        return ValidationResult(
            is_valid=True,
            internal_value=text_val,
            formatted_value=display,
            info_message=info,
        )

    @staticmethod
    def _validate_integer(parameter_item, text_val):
        stripped = text_val.strip()
        if not stripped:
            if parameter_item.is_yes_no:
                return ValidationResult(
                    is_valid=False,
                    error_message=u"Enter a Yes/No value (Yes, No, True, False, 1, or 0).",
                )
            return ValidationResult(
                is_valid=False,
                error_message=u"Integer value cannot be empty.",
            )

        if parameter_item.is_yes_no:
            lower = stripped.lower()
            if lower in (u"1", u"yes", u"true", u"y"):
                return ValidationResult(
                    is_valid=True,
                    internal_value=1,
                    formatted_value=u"Yes",
                    info_message=u"Yes/No parameter parsed as Yes (1).",
                )
            if lower in (u"0", u"no", u"false", u"n"):
                return ValidationResult(
                    is_valid=True,
                    internal_value=0,
                    formatted_value=u"No",
                    info_message=u"Yes/No parameter parsed as No (0).",
                )
            return ValidationResult(
                is_valid=False,
                error_message=u"Invalid Yes/No input '{}'. Expected Yes, No, True, False, 1, or 0.".format(
                    stripped
                ),
            )

        if not _INT_PATTERN.match(stripped):
            return ValidationResult(
                is_valid=False,
                error_message=u"Invalid Integer '{}'. Enter a whole number without decimals or units.".format(
                    stripped
                ),
            )

        try:
            int_val = int(stripped)
        except ValueError:
            return ValidationResult(
                is_valid=False,
                error_message=u"Could not parse '{}' as an integer.".format(stripped),
            )

        if int_val < INT32_MIN or int_val > INT32_MAX:
            return ValidationResult(
                is_valid=False,
                error_message=u"Integer {} is outside Revit's 32-bit integer range ({} to {}).".format(
                    int_val, INT32_MIN, INT32_MAX
                ),
            )

        return ValidationResult(
            is_valid=True,
            internal_value=int_val,
            formatted_value=to_text(int_val),
            info_message=u"Integer value validated: {}.".format(int_val),
        )

    def _validate_double(self, parameter_item, text_val):
        stripped = text_val.strip()
        if not stripped:
            return ValidationResult(
                is_valid=False,
                error_message=u"Numerical value cannot be empty.",
            )

        spec_id = parameter_item.spec_type_id
        measurable = is_measurable_spec(spec_id, self.db)

        if measurable and self.doc is not None and self.db is not None:
            units = None
            try:
                units = self.doc.GetUnits()
            except Exception:
                units = None

            normalized_num_str = stripped
            if "," in normalized_num_str and "." not in normalized_num_str:
                normalized_num_str = normalized_num_str.replace(",", ".")

            internal_val = None
            parsed_ok = False

            if _PLAIN_FLOAT_PATTERN.match(normalized_num_str):
                try:
                    user_num = float(normalized_num_str)
                    if math.isnan(user_num) or math.isinf(user_num):
                        return ValidationResult(
                            is_valid=False,
                            error_message=u"Value must be a finite number.",
                        )
                    unit_id = parameter_item.unit_type_id
                    if unit_id is None and units is not None:
                        fmt_opts = units.GetFormatOptions(spec_id)
                        unit_id = fmt_opts.GetUnitTypeId()

                    if unit_id is not None and hasattr(self.db, "UnitUtils"):
                        internal_val = float(
                            self.db.UnitUtils.ConvertToInternalUnits(user_num, unit_id)
                        )
                        parsed_ok = True
                except Exception:
                    parsed_ok = False

            if not parsed_ok and units is not None:
                ok, parsed_dbl = _try_parse_revit_unit(units, spec_id, stripped, self.db)
                if ok and not (math.isnan(parsed_dbl) or math.isinf(parsed_dbl)):
                    internal_val = float(parsed_dbl)
                    parsed_ok = True

            if not parsed_ok or internal_val is None:
                unit_hint = parameter_item.unit_label or get_unit_label(
                    parameter_item.unit_type_id, self.db
                )
                hint_suffix = (
                    u" (Project unit: {})".format(unit_hint) if unit_hint else u""
                )
                return ValidationResult(
                    is_valid=False,
                    error_message=u"Invalid numerical/unit value '{}' for '{}'{}.".format(
                        stripped, parameter_item.ParameterTypeDisplay, hint_suffix
                    ),
                )

            formatted_disp = stripped
            if (
                units is not None
                and hasattr(self.db, "UnitFormatUtils")
                and hasattr(self.db.UnitFormatUtils, "Format")
            ):
                try:
                    formatted_disp = to_text(
                        self.db.UnitFormatUtils.Format(units, spec_id, internal_val, False)
                    )
                except Exception:
                    pass

            return ValidationResult(
                is_valid=True,
                internal_value=internal_val,
                formatted_value=formatted_disp,
                info_message=u"Converted to Revit internal units: {:.6f} (Display: {}).".format(
                    internal_val, formatted_disp
                ),
            )

        normalized = (
            stripped.replace(",", ".")
            if ("," in stripped and "." not in stripped)
            else stripped
        )
        if not _PLAIN_FLOAT_PATTERN.match(normalized):
            return ValidationResult(
                is_valid=False,
                error_message=u"Invalid number '{}'. Enter a valid decimal number.".format(
                    stripped
                ),
            )

        try:
            dbl_val = float(normalized)
        except ValueError:
            return ValidationResult(
                is_valid=False,
                error_message=u"Could not parse '{}' as a decimal number.".format(stripped),
            )

        if math.isnan(dbl_val) or math.isinf(dbl_val):
            return ValidationResult(
                is_valid=False,
                error_message=u"Numerical value must be finite.",
            )

        clean_disp = u"{:.6f}".format(dbl_val).rstrip("0").rstrip(".")
        if not clean_disp or clean_disp == u"-":
            clean_disp = u"0"

        return ValidationResult(
            is_valid=True,
            internal_value=dbl_val,
            formatted_value=clean_disp,
            info_message=u"Numeric Double value validated: {}.".format(clean_disp),
        )

    def _validate_element_id(self, text_val):
        stripped = text_val.strip()
        if not stripped:
            return ValidationResult(
                is_valid=False,
                error_message=(
                    u"ElementId input cannot be empty. Enter an existing numeric Element ID "
                    u"(or -1 / <None> where clearing is permitted)."
                ),
            )

        lower = stripped.lower()
        if lower in (u"-1", u"<none>", u"none"):
            try:
                inv_id = create_element_id(-1, self.db)
            except Exception as ex:
                return ValidationResult(is_valid=False, error_message=to_text(ex))
            return ValidationResult(
                is_valid=True,
                internal_value=inv_id,
                formatted_value=u"<None> [ID: -1]",
                info_message=(
                    u"Will set ElementId to InvalidElementId (-1 / <None>) where allowed by Revit."
                ),
            )

        if not _INT_PATTERN.match(stripped):
            return ValidationResult(
                is_valid=False,
                error_message=(
                    u"Arbitrary text '{}' is not accepted for ElementId parameters. "
                    u"Enter a valid numeric Element ID from the active document."
                ).format(stripped),
            )

        id_int = int(stripped)
        if id_int < 0:
            return ValidationResult(
                is_valid=False,
                error_message=u"Invalid Element ID {}. Use a positive Element ID or -1 for <None>.".format(
                    id_int
                ),
            )

        if self.doc is None:
            return ValidationResult(
                is_valid=False,
                error_message=u"No active Revit document available to verify Element ID.",
            )

        try:
            cand_eid = create_element_id(id_int, self.db)
            target_elem = self.doc.GetElement(cand_eid)
        except Exception as ex:
            return ValidationResult(
                is_valid=False,
                error_message=u"Failed to resolve Element ID {}: {}".format(id_int, to_text(ex)),
            )

        if target_elem is None:
            return ValidationResult(
                is_valid=False,
                error_message=u"Element ID {} does not exist in the active Revit document.".format(
                    id_int
                ),
            )

        elem_name = get_element_name(target_elem, self.db)
        cat_name = get_category_name(target_elem)
        formatted = u"{} ({}) [ID: {}]".format(elem_name, cat_name, id_int)
        return ValidationResult(
            is_valid=True,
            internal_value=cand_eid,
            formatted_value=formatted,
            info_message=u"Verified target element: {}.".format(formatted),
        )


class ParameterEditorService(object):
    """Handles Type conflict warnings, pre-edit previews, and transactional batch edits."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)
        self.validator = ParameterValidator(doc, self.db)

    @staticmethod
    def build_type_warning_message(parameter_item):
        """Generate a clear conflict warning for Type Parameters shared by selected/unselected instances."""
        if parameter_item is None or not parameter_item.IsTypeScope:
            return u""

        inst_count = parameter_item.ElementCount
        type_count = parameter_item.UniqueTypeCount

        header = (
            u"Warning: This Type Parameter ('{}') is shared by {} selected Instance(s) "
            u"across {} unique Element Type(s) and may also affect other Elements outside "
            u"the current selection."
        ).format(parameter_item.ParameterName, inst_count, type_count)

        breakdown = []
        for tg in parameter_item.associated_type_groups[:5]:
            breakdown.append(
                u"  • {} — {} selected instance(s)".format(
                    tg.DisplayLabel, tg.SelectedInstanceCount
                )
            )
        if len(parameter_item.associated_type_groups) > 5:
            breakdown.append(
                u"  • ... and {} more Element Type(s)".format(
                    len(parameter_item.associated_type_groups) - 5
                )
            )

        if breakdown:
            return header + u"\n" + u"\n".join(breakdown)
        return header

    def validate_input(self, parameter_item, raw_input):
        """Validate user input without mutating the Revit model."""
        return self.validator.validate(parameter_item, raw_input)

    def create_preview(self, parameter_item, raw_input):
        """Validate input and construct an EditPreview describing every planned target write."""
        validation = self.validator.validate(parameter_item, raw_input)
        if not validation.is_valid:
            return validation, None

        preview_items = []
        seen_type_ids = set()

        for binding in parameter_item.target_bindings:
            param = binding.parameter
            owner = binding.owner

            if parameter_item.IsTypeScope:
                if owner.type_id_value in seen_type_ids:
                    continue
                seen_type_ids.add(owner.type_id_value)
                target_label = owner.DisplayLabel
                target_id = owner.type_id_value
                target_kind = u"ElementType"
                affected_inst = owner.SelectedInstanceCount
            else:
                target_label = owner.DisplayLabel
                target_id = owner.id_value
                target_kind = u"Instance"
                affected_inst = 1

            is_ro = bool(getattr(param, "IsReadOnly", True))
            if is_ro:
                preview_items.append(
                    EditPreviewItem(
                        target_label=target_label,
                        target_id_value=target_id,
                        target_kind=target_kind,
                        old_value=binding.display_value,
                        new_value=validation.formatted_value,
                        will_modify=False,
                        skip_reason=u"Parameter is Read-only on this target",
                        affected_selected_instances=affected_inst,
                    )
                )
            else:
                preview_items.append(
                    EditPreviewItem(
                        target_label=target_label,
                        target_id_value=target_id,
                        target_kind=target_kind,
                        old_value=binding.display_value,
                        new_value=validation.formatted_value,
                        will_modify=True,
                        affected_selected_instances=affected_inst,
                    )
                )

        type_warning = (
            self.build_type_warning_message(parameter_item)
            if parameter_item.IsTypeScope
            else u""
        )

        preview = EditPreview(
            parameter_item=parameter_item,
            raw_input=raw_input,
            internal_value=validation.internal_value,
            formatted_new_value=validation.formatted_value,
            items=preview_items,
            type_warning_message=type_warning,
        )
        return validation, preview

    def apply_edit(self, parameter_item, raw_input):
        """Validate and apply batch parameter edits inside a single Revit Transaction."""
        if parameter_item is None:
            return EditResult(
                parameter_name=u"",
                scope=u"",
                succeeded=False,
                status_message=u"No parameter selected.",
            )

        validation = self.validator.validate(parameter_item, raw_input)
        if not validation.is_valid:
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=validation.error_message,
            )

        if self.doc is None or self.db is None or not hasattr(self.db, "Transaction"):
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                failed_count=len(parameter_item.target_bindings),
                status_message=u"Active Revit Document or Transaction API is unavailable.",
            )

        modifiable_bindings = [
            b for b in parameter_item.target_bindings if not getattr(b.parameter, "IsReadOnly", True)
        ]
        if not modifiable_bindings:
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=u"All target occurrences of '{}' are Read-only; no changes applied.".format(
                    parameter_item.ParameterName
                ),
            )

        tx_title = u"Batch Parameter Edit: {}".format(parameter_item.ParameterName)
        tx = self.db.Transaction(self.doc, tx_title)

        modified_count = 0
        modified_type_count = 0
        affected_instances = 0
        skipped_count = 0
        failed_count = 0
        records = []
        written_type_ids = set()

        tx.Start()
        try:
            for binding in parameter_item.target_bindings:
                param = binding.parameter
                owner = binding.owner

                if parameter_item.IsTypeScope:
                    if owner.type_id_value in written_type_ids:
                        continue
                    written_type_ids.add(owner.type_id_value)
                    label = owner.DisplayLabel
                    inst_impact = owner.SelectedInstanceCount
                else:
                    label = owner.DisplayLabel
                    inst_impact = 1

                if getattr(param, "IsReadOnly", True):
                    skipped_count += 1
                    records.append((label, u"Skipped", u"Parameter is Read-only."))
                    continue

                try:
                    set_ok = param.Set(validation.internal_value)
                    if set_ok is False:
                        failed_count += 1
                        records.append(
                            (
                                label,
                                u"Failed",
                                u"Revit rejected value '{}' for this parameter.".format(
                                    validation.formatted_value
                                ),
                            )
                        )
                    else:
                        modified_count += 1
                        affected_instances += inst_impact
                        if parameter_item.IsTypeScope:
                            modified_type_count += 1
                        records.append((label, u"Modified", validation.formatted_value))
                except Exception as ex:
                    failed_count += 1
                    records.append((label, u"Failed", to_text(ex)))

            if modified_count > 0:
                tx.Commit()
            else:
                if tx.HasStarted():
                    tx.RollBack()
        except Exception as outer_ex:
            if tx.HasStarted():
                tx.RollBack()
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                modified_count=0,
                modified_type_count=0,
                affected_instance_count=0,
                skipped_count=skipped_count,
                failed_count=max(failed_count, 1),
                status_message=u"Transaction rolled back due to error: {}".format(
                    to_text(outer_ex)
                ),
                records=records,
            )

        if modified_count > 0:
            parameter_item.refresh_cached_values(
                lambda p: extract_parameter_value(self.doc, p, self.db)
            )

        if parameter_item.IsTypeScope:
            if modified_type_count > 0:
                status_msg = (
                    u"Updated '{}' on {} unique Type(s) (affecting {} selected Instance(s))."
                ).format(
                    parameter_item.ParameterName,
                    modified_type_count,
                    affected_instances,
                )
            else:
                status_msg = u"No Element Types were modified for '{}'.".format(
                    parameter_item.ParameterName
                )
        else:
            if modified_count > 0:
                status_msg = u"Updated '{}' on {} selected Element(s).".format(
                    parameter_item.ParameterName,
                    modified_count,
                )
            else:
                status_msg = u"No Elements were modified for '{}'.".format(
                    parameter_item.ParameterName
                )

        if failed_count > 0:
            status_msg += u" ({} failed)".format(failed_count)
        if skipped_count > 0:
            status_msg += u" ({} skipped)".format(skipped_count)

        return EditResult(
            parameter_name=parameter_item.ParameterName,
            scope=parameter_item.Scope,
            succeeded=(modified_count > 0),
            modified_count=modified_count,
            modified_type_count=modified_type_count,
            affected_instance_count=affected_instances,
            skipped_count=skipped_count,
            failed_count=failed_count,
            status_message=status_msg,
            records=records,
        )

    def apply_per_target_string_edits(
        self,
        parameter_item,
        target_value_map,
        transaction_title=None,
    ):
        """Apply distinct new string values per Element (or unique ElementType) in one Transaction.

        Args:
            parameter_item: Editable String ParameterItem.
            target_value_map: dict mapping target_id_value -> new unicode string value.
            transaction_title: Optional custom Revit Transaction title.

        Returns:
            EditResult
        """
        if parameter_item is None:
            return EditResult(
                parameter_name=u"",
                scope=u"",
                succeeded=False,
                status_message=u"No parameter selected.",
            )

        if parameter_item.IsReadOnly:
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=u"Cannot rename Read-only parameter '{}': {}".format(
                    parameter_item.ParameterName,
                    parameter_item.ReadOnlyExplanation,
                ),
            )

        if parameter_item.StorageType != u"String":
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=(
                    u"Rename Value is supported only for String (text) parameters "
                    u"(selected StorageType: '{}')."
                ).format(parameter_item.StorageType),
            )

        if not target_value_map:
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=u"No value changes to apply for '{}'.".format(
                    parameter_item.ParameterName
                ),
            )

        if self.doc is None or self.db is None or not hasattr(self.db, "Transaction"):
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                failed_count=len(target_value_map),
                status_message=u"Active Revit Document or Transaction API is unavailable.",
            )

        # Pre-check if any writable target actually changes before opening a Transaction
        planned_writes = []
        seen_check_ids = set()
        for binding in parameter_item.target_bindings:
            owner = binding.owner
            target_id = owner.type_id_value if parameter_item.IsTypeScope else owner.id_value
            if parameter_item.IsTypeScope:
                if target_id in seen_check_ids:
                    continue
                seen_check_ids.add(target_id)
            if target_id not in target_value_map:
                continue
            if getattr(binding.parameter, "IsReadOnly", True):
                continue
            new_text = to_text(target_value_map[target_id])
            if new_text != binding.display_value:
                planned_writes.append((binding, target_id, new_text))

        if not planned_writes:
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                skipped_count=len(parameter_item.target_bindings),
                status_message=u"No editable values changed for '{}'.".format(
                    parameter_item.ParameterName
                ),
            )

        tx_name = to_text(
            transaction_title
            or u"Batch Rename Parameter Values: {}".format(parameter_item.ParameterName)
        )
        tx = self.db.Transaction(self.doc, tx_name)

        modified_count = 0
        modified_type_count = 0
        affected_instances = 0
        skipped_count = 0
        failed_count = 0
        records = []
        written_type_ids = set()

        tx.Start()
        try:
            for binding in parameter_item.target_bindings:
                param = binding.parameter
                owner = binding.owner

                if parameter_item.IsTypeScope:
                    target_id = owner.type_id_value
                    if target_id in written_type_ids:
                        continue
                    written_type_ids.add(target_id)
                    label = owner.DisplayLabel
                    inst_impact = owner.SelectedInstanceCount
                else:
                    target_id = owner.id_value
                    label = owner.DisplayLabel
                    inst_impact = 1

                if getattr(param, "IsReadOnly", True):
                    skipped_count += 1
                    records.append((label, u"Skipped", u"Parameter is Read-only."))
                    continue

                if target_id not in target_value_map:
                    skipped_count += 1
                    records.append((label, u"Skipped", u"Unchanged."))
                    continue

                new_val = to_text(target_value_map[target_id])
                if new_val == binding.display_value:
                    skipped_count += 1
                    records.append((label, u"Skipped", u"Unchanged."))
                    continue

                try:
                    set_ok = param.Set(new_val)
                    if set_ok is False:
                        failed_count += 1
                        records.append(
                            (
                                label,
                                u"Failed",
                                u"Revit rejected value '{}'.".format(new_val),
                            )
                        )
                    else:
                        modified_count += 1
                        affected_instances += inst_impact
                        if parameter_item.IsTypeScope:
                            modified_type_count += 1
                        records.append((label, u"Modified", new_val))
                except Exception as ex:
                    failed_count += 1
                    records.append((label, u"Failed", to_text(ex)))

            if modified_count > 0:
                tx.Commit()
            else:
                if tx.HasStarted():
                    tx.RollBack()
        except Exception as outer_ex:
            if tx.HasStarted():
                tx.RollBack()
            return EditResult(
                parameter_name=parameter_item.ParameterName,
                scope=parameter_item.Scope,
                succeeded=False,
                modified_count=0,
                modified_type_count=0,
                affected_instance_count=0,
                skipped_count=skipped_count,
                failed_count=max(failed_count, 1),
                status_message=u"Transaction rolled back due to error: {}".format(
                    to_text(outer_ex)
                ),
                records=records,
            )

        if modified_count > 0:
            parameter_item.refresh_cached_values(
                lambda p: extract_parameter_value(self.doc, p, self.db)
            )

        if parameter_item.IsTypeScope:
            if modified_type_count > 0:
                status_msg = (
                    u"Renamed '{}' on {} unique Type(s) (affecting {} selected Instance(s))."
                ).format(
                    parameter_item.ParameterName,
                    modified_type_count,
                    affected_instances,
                )
            else:
                status_msg = u"No Element Types were renamed for '{}'.".format(
                    parameter_item.ParameterName
                )
        else:
            if modified_count > 0:
                status_msg = u"Renamed '{}' on {} selected Element(s).".format(
                    parameter_item.ParameterName,
                    modified_count,
                )
            else:
                status_msg = u"No Elements were renamed for '{}'.".format(
                    parameter_item.ParameterName
                )

        if failed_count > 0:
            status_msg += u" ({} failed)".format(failed_count)
        if skipped_count > 0:
            status_msg += u" ({} skipped)".format(skipped_count)

        return EditResult(
            parameter_name=parameter_item.ParameterName,
            scope=parameter_item.Scope,
            succeeded=(modified_count > 0),
            modified_count=modified_count,
            modified_type_count=modified_type_count,
            affected_instance_count=affected_instances,
            skipped_count=skipped_count,
            failed_count=failed_count,
            status_message=status_msg,
            records=records,
        )
