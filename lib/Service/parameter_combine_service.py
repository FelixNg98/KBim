# -*- coding: utf-8 -*-
"""Core combination, preview, and transactional execution service for Parameter Value Combiner."""

try:
    from Models.combine_result import (
        ROW_STATUS_CONFLICT,
        ROW_STATUS_EDITABLE,
        ROW_STATUS_INVALID,
        ROW_STATUS_SKIPPED,
        ROW_STATUS_UNCHANGED,
        CombineExecutionResult,
        CombinePreviewRow,
        CombinePreviewSummary,
        TypeWriteImpact,
    )
    from Service.parameter_collector import extract_parameter_value
    from Service.parameter_validation_service import ParameterValidationService
    from Service.parameter_value_service import ParameterValueService
    from Service.revit_compat import get_db, to_text
except ImportError:
    from lib.Models.combine_result import (
        ROW_STATUS_CONFLICT,
        ROW_STATUS_EDITABLE,
        ROW_STATUS_INVALID,
        ROW_STATUS_SKIPPED,
        ROW_STATUS_UNCHANGED,
        CombineExecutionResult,
        CombinePreviewRow,
        CombinePreviewSummary,
        TypeWriteImpact,
    )
    from lib.Service.parameter_collector import extract_parameter_value
    from lib.Service.parameter_validation_service import ParameterValidationService
    from lib.Service.parameter_value_service import ParameterValueService
    from lib.Service.revit_compat import get_db, to_text


class ParameterCombineService(object):
    """Combines source Parameter values, builds non-mutating previews, and executes safe Transactions."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)
        self.value_service = ParameterValueService(doc, db_module=self.db)
        self.validation_service = ParameterValidationService(doc, db_module=self.db)

    def evaluate_element_sources(self, elem_item, combine_rule, lookup_cache=None):
        """Read and combine source items for a single ElementItem.

        Returns:
            tuple(combined_string, source_summary_text, existing_param_count, total_param_sources, missing_names)
        """
        if combine_rule is None or not combine_rule.source_items:
            return u"", u"", 0, 0, []

        segments = []
        summary_parts = []
        existing_param_count = 0
        total_param_sources = 0
        missing_names = []
        has_static_non_empty = False

        for src_item in combine_rule.source_items:
            if src_item.IsStaticText:
                literal = to_text(src_item.static_text)
                summary_parts.append(u'"{}"'.format(literal))
                if combine_rule.skip_empty and literal == u"":
                    continue
                if literal != u"":
                    has_static_non_empty = True
                segments.append(literal)
                continue

            p_item = src_item.parameter_item
            if p_item is None:
                continue

            total_param_sources += 1
            val_info = self.value_service.read_parameter_for_element(
                elem_item, p_item, lookup_cache=lookup_cache
            )

            if not val_info.exists:
                missing_names.append(p_item.ParameterName)
                summary_parts.append(u"{}: <Missing>".format(p_item.ParameterName))
                if not combine_rule.skip_empty:
                    fallback = combine_rule.empty_fallback
                    segments.append(
                        u"{}{}{}".format(src_item.item_prefix, fallback, src_item.item_suffix)
                    )
                continue

            existing_param_count += 1
            if val_info.has_non_empty_value:
                summary_parts.append(
                    u"{}: {}".format(p_item.ParameterName, val_info.display_value)
                )
                wrapped = u"{}{}{}".format(
                    src_item.item_prefix,
                    val_info.display_value,
                    src_item.item_suffix,
                )
                segments.append(wrapped)
            else:
                summary_parts.append(u"{}: <Empty>".format(p_item.ParameterName))
                if not combine_rule.skip_empty:
                    fallback = combine_rule.empty_fallback
                    segments.append(
                        u"{}{}{}".format(src_item.item_prefix, fallback, src_item.item_suffix)
                    )

        sep = combine_rule.EffectiveSeparator
        if combine_rule.skip_empty and not segments and not has_static_non_empty:
            combined_text = u""
        else:
            core = sep.join(segments)
            combined_text = u"{}{}{}".format(
                combine_rule.prefix, core, combine_rule.suffix
            )

        summary_text = u" | ".join(summary_parts)
        return (
            combined_text,
            summary_text,
            existing_param_count,
            total_param_sources,
            missing_names,
        )

    @staticmethod
    def resolve_output_value(current_dest_value, combined_value, combine_rule):
        """Compute final destination value according to Replace Existing or Append mode."""
        curr = to_text(current_dest_value)
        comb = to_text(combined_value)

        if combine_rule is None or combine_rule.IsReplaceMode:
            return comb

        if comb == u"":
            return curr
        if curr == u"":
            return comb
        return u"{}{}{}".format(curr, combine_rule.append_separator, comb)

    def generate_preview(self, selection_snapshot, combine_rule, all_parameters=None):
        """Calculate expected combination results across selected Elements without touching Revit DB."""
        validation_report = self.validation_service.validate_rule(
            selection_snapshot, combine_rule, all_parameters=all_parameters
        )

        if selection_snapshot is None or selection_snapshot.IsEmpty or combine_rule is None:
            return CombinePreviewSummary(validation_report=validation_report, rows=[])

        relevant_params = []
        for s_item in combine_rule.source_items:
            if s_item.IsParameter and s_item.parameter_item is not None:
                relevant_params.append(s_item.parameter_item)
        dest_param = combine_rule.destination_parameter
        if dest_param is not None:
            relevant_params.append(dest_param)

        lookup_cache = self.value_service.build_lookup_cache(relevant_params)
        rows = []

        for elem_item in selection_snapshot.element_items:
            (
                combined_val,
                source_summary,
                existing_src_count,
                total_param_sources,
                missing_srcs,
            ) = self.evaluate_element_sources(
                elem_item, combine_rule, lookup_cache=lookup_cache
            )

            if dest_param is None:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=u"",
                        combined_value=combined_val,
                        new_destination=combined_val,
                        status=ROW_STATUS_INVALID,
                        reason=u"No Destination Parameter selected.",
                        missing_source_names=missing_srcs,
                    )
                )
                continue

            dest_info = self.value_service.read_parameter_for_element(
                elem_item, dest_param, lookup_cache=lookup_cache
            )

            if not dest_info.exists:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=u"<Missing>",
                        combined_value=combined_val,
                        new_destination=u"",
                        status=ROW_STATUS_SKIPPED,
                        reason=dest_info.missing_reason
                        or u"Destination parameter is missing on this element.",
                        missing_source_names=missing_srcs,
                    )
                )
                continue

            current_dest = dest_info.display_value
            if not validation_report.is_valid:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=current_dest,
                        combined_value=combined_val,
                        new_destination=self.resolve_output_value(
                            current_dest, combined_val, combine_rule
                        ),
                        status=ROW_STATUS_INVALID,
                        reason=validation_report.PrimaryMessage,
                        missing_source_names=missing_srcs,
                    )
                )
                continue

            if dest_info.is_read_only:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=current_dest,
                        combined_value=combined_val,
                        new_destination=u"",
                        status=ROW_STATUS_SKIPPED,
                        reason=u"Destination parameter '{}' is Read-only on this element.".format(
                            dest_param.ParameterName
                        ),
                        missing_source_names=missing_srcs,
                    )
                )
                continue

            has_static_items = any(i.IsStaticText for i in combine_rule.source_items)
            if total_param_sources > 0 and existing_src_count == 0 and not has_static_items:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=current_dest,
                        combined_value=u"",
                        new_destination=u"",
                        status=ROW_STATUS_SKIPPED,
                        reason=u"None of the selected Source Parameters exist on this element.",
                        missing_source_names=missing_srcs,
                    )
                )
                continue

            new_dest = self.resolve_output_value(current_dest, combined_val, combine_rule)
            if new_dest == current_dest:
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=current_dest,
                        combined_value=combined_val,
                        new_destination=new_dest,
                        status=ROW_STATUS_UNCHANGED,
                        reason=u"New value is identical to current destination value.",
                        missing_source_names=missing_srcs,
                    )
                )
            else:
                note = u"Ready to update."
                if missing_srcs:
                    note = u"Ready (missing source(s) omitted: {}).".format(
                        u", ".join(missing_srcs)
                    )
                rows.append(
                    CombinePreviewRow(
                        element_item=elem_item,
                        source_values_text=source_summary,
                        current_destination=current_dest,
                        combined_value=combined_val,
                        new_destination=new_dest,
                        status=ROW_STATUS_EDITABLE,
                        reason=note,
                        missing_source_names=missing_srcs,
                    )
                )

        is_type_dest = dest_param is not None and dest_param.IsTypeScope
        type_impacts = []
        type_warning_msg = u""

        if is_type_dest and validation_report.is_valid:
            type_impacts, type_warning_msg = self._reconcile_type_destination_rows(
                selection_snapshot, dest_param, rows
            )

        return CombinePreviewSummary(
            validation_report=validation_report,
            rows=rows,
            type_impacts=type_impacts,
            type_warning_message=type_warning_msg,
            is_type_destination=is_type_dest,
        )

    def _reconcile_type_destination_rows(self, selection_snapshot, dest_param, rows):
        """Group Type-destination rows by Type ID, detect conflicts, and build impact summary."""
        rows_by_type_id = {}
        for row in rows:
            if row.status in (ROW_STATUS_EDITABLE, ROW_STATUS_UNCHANGED) and row.type_id_value != -1:
                rows_by_type_id.setdefault(row.type_id_value, []).append(row)

        model_counts = self.value_service.count_model_instances_for_types(
            list(rows_by_type_id.keys())
        )

        impacts = []
        conflict_type_count = 0

        for tid, grouped_rows in rows_by_type_id.items():
            distinct_values = []
            for r in grouped_rows:
                if r.new_destination not in distinct_values:
                    distinct_values.append(r.new_destination)

            tg = selection_snapshot.type_groups_by_id.get(tid)
            type_label = tg.DisplayLabel if tg is not None else u"Type ID {}".format(tid)
            sel_count = tg.SelectedInstanceCount if tg is not None else len(grouped_rows)
            total_model = model_counts.get(tid)

            if len(distinct_values) > 1:
                conflict_type_count += 1
                sample_vals = u", ".join(
                    u"'{}'".format(v if v != u"" else u"<Empty>")
                    for v in distinct_values[:3]
                )
                if len(distinct_values) > 3:
                    sample_vals += u", ..."

                conflict_reason = (
                    u"Type conflict on {}: selected instances produce different combined values ({})."
                ).format(type_label, sample_vals)

                for r in grouped_rows:
                    r.status = ROW_STATUS_CONFLICT
                    r.reason = conflict_reason

                impacts.append(
                    TypeWriteImpact(
                        type_id_value=tid,
                        type_label=type_label,
                        selected_instance_count=sel_count,
                        total_model_instances=total_model,
                        planned_value=u"",
                        has_conflict=True,
                        conflict_values=distinct_values,
                    )
                )
            else:
                planned = distinct_values[0] if distinct_values else u""
                any_editable = any(r.status == ROW_STATUS_EDITABLE for r in grouped_rows)
                if any_editable and total_model is not None and total_model > sel_count:
                    extra = total_model - sel_count
                    for r in grouped_rows:
                        if r.status == ROW_STATUS_EDITABLE:
                            r.reason = (
                                u"Shared Type write ({} selected + {} unselected instance(s) in model)."
                            ).format(sel_count, extra)
                elif any_editable and sel_count > 1:
                    for r in grouped_rows:
                        if r.status == ROW_STATUS_EDITABLE:
                            r.reason = u"Shared Type write ({} selected instances).".format(
                                sel_count
                            )

                impacts.append(
                    TypeWriteImpact(
                        type_id_value=tid,
                        type_label=type_label,
                        selected_instance_count=sel_count,
                        total_model_instances=total_model,
                        planned_value=planned,
                        has_conflict=False,
                    )
                )

        lines = [
            u"Warning: Destination '{}' is a Type Parameter. Modifying a Type Parameter updates the ElementType once per Type ID and affects all instances of that Type (including unselected elements in the project).".format(
                dest_param.ParameterName
            )
        ]
        for imp in impacts[:6]:
            if imp.has_conflict:
                lines.append(
                    u"  • {} — CONFLICT ({} selected instances have differing source values; will not be modified)".format(
                        imp.type_label, imp.selected_instance_count
                    )
                )
            elif imp.total_model_instances is not None:
                lines.append(
                    u"  • {} — {} selected instance(s) ({} total in model)".format(
                        imp.type_label,
                        imp.selected_instance_count,
                        imp.total_model_instances,
                    )
                )
            else:
                lines.append(
                    u"  • {} — {} selected instance(s)".format(
                        imp.type_label, imp.selected_instance_count
                    )
                )
        if len(impacts) > 6:
            lines.append(u"  • ... and {} more Element Type(s).".format(len(impacts) - 6))

        if conflict_type_count > 0:
            lines.append(
                u"Note: {} Element Type(s) have conflicting Instance source values and will be skipped.".format(
                    conflict_type_count
                )
            )

        return impacts, u"\n".join(lines)

    def apply_combine(self, selection_snapshot, combine_rule, all_parameters=None):
        """Re-validate preview results, start a Revit Transaction, and apply combined values safely."""
        total_selected = (
            selection_snapshot.TotalSelectedCount
            if selection_snapshot is not None
            else 0
        )
        dest_param = (
            combine_rule.destination_parameter if combine_rule is not None else None
        )
        dest_name = dest_param.ParameterName if dest_param is not None else u""
        dest_scope = dest_param.Scope if dest_param is not None else u""

        preview = self.generate_preview(
            selection_snapshot, combine_rule, all_parameters=all_parameters
        )
        if not preview.IsValidConfiguration:
            err_msg = preview.validation_report.PrimaryMessage
            return CombineExecutionResult(
                succeeded=False,
                committed=False,
                destination_name=dest_name,
                destination_scope=dest_scope,
                total_selected=total_selected,
                failed_count=total_selected,
                status_message=u"Validation failed: {}".format(err_msg),
                issue_records=[(u"Configuration", u"Invalid", err_msg)],
            )

        if self.doc is None or self.db is None or not hasattr(self.db, "Transaction"):
            return CombineExecutionResult(
                succeeded=False,
                committed=False,
                destination_name=dest_name,
                destination_scope=dest_scope,
                total_selected=total_selected,
                failed_count=total_selected,
                status_message=u"Active Revit Document or Transaction API is unavailable.",
            )

        unchanged_count = 0
        skipped_count = 0
        failed_count = 0
        issue_records = []
        editable_rows = []

        for row in preview.rows:
            elem_label = u"ID {} ({})".format(row.ElementId, row.ElementName)
            if row.status == ROW_STATUS_UNCHANGED:
                unchanged_count += 1
            elif row.status == ROW_STATUS_SKIPPED:
                skipped_count += 1
                issue_records.append((elem_label, u"Skipped", row.reason))
            elif row.status in (ROW_STATUS_INVALID, ROW_STATUS_CONFLICT):
                failed_count += 1
                issue_records.append((elem_label, row.status, row.reason))
            elif row.status == ROW_STATUS_EDITABLE:
                editable_rows.append(row)

        if not editable_rows:
            msg = u"No changes to commit ({} unchanged, {} skipped, {} conflict/invalid).".format(
                unchanged_count, skipped_count, failed_count
            )
            return CombineExecutionResult(
                succeeded=False,
                committed=False,
                destination_name=dest_name,
                destination_scope=dest_scope,
                total_selected=total_selected,
                modified_count=0,
                modified_type_count=0,
                unchanged_count=unchanged_count,
                skipped_count=skipped_count,
                failed_count=failed_count,
                status_message=msg,
                issue_records=issue_records,
            )

        lookup_cache = self.value_service.build_lookup_cache([dest_param])
        tx_title = u"Combine Parameters -> {}".format(dest_name)
        tx = self.db.Transaction(self.doc, tx_title)

        modified_count = 0
        modified_type_count = 0
        committed = False
        type_write_outcomes = {}

        tx.Start()
        try:
            for row in editable_rows:
                elem_item = row.element_item
                elem_label = u"ID {} ({})".format(row.ElementId, row.ElementName)

                if dest_param.IsTypeScope:
                    tid = row.type_id_value
                    if tid in type_write_outcomes:
                        prev_state, prev_reason = type_write_outcomes[tid]
                        if prev_state == u"modified":
                            modified_count += 1
                        elif prev_state == u"unchanged":
                            unchanged_count += 1
                        elif prev_state == u"skipped":
                            skipped_count += 1
                            issue_records.append((elem_label, u"Skipped", prev_reason))
                        else:
                            failed_count += 1
                            issue_records.append((elem_label, u"Failed", prev_reason))
                        continue

                live_dest = self.value_service.read_parameter_for_element(
                    elem_item, dest_param, lookup_cache=lookup_cache
                )
                if not live_dest.exists:
                    reason = (
                        live_dest.missing_reason
                        or u"Destination parameter is no longer available."
                    )
                    skipped_count += 1
                    issue_records.append((elem_label, u"Skipped", reason))
                    if dest_param.IsTypeScope:
                        type_write_outcomes[row.type_id_value] = (u"skipped", reason)
                    continue

                ok_write, write_err = self.validation_service.validate_live_destination_write(
                    live_dest.parameter, row.new_destination
                )
                if not ok_write:
                    if live_dest.is_read_only:
                        skipped_count += 1
                        issue_records.append((elem_label, u"Skipped", write_err))
                        if dest_param.IsTypeScope:
                            type_write_outcomes[row.type_id_value] = (u"skipped", write_err)
                    else:
                        failed_count += 1
                        issue_records.append((elem_label, u"Failed", write_err))
                        if dest_param.IsTypeScope:
                            type_write_outcomes[row.type_id_value] = (u"failed", write_err)
                    continue

                if live_dest.display_value == row.new_destination:
                    unchanged_count += 1
                    if dest_param.IsTypeScope:
                        type_write_outcomes[row.type_id_value] = (u"unchanged", u"")
                    continue

                try:
                    set_ok = live_dest.parameter.Set(row.new_destination)
                    if set_ok is False:
                        fail_msg = u"Revit rejected writing '{}' to '{}'.".format(
                            row.new_destination, dest_name
                        )
                        failed_count += 1
                        issue_records.append((elem_label, u"Failed", fail_msg))
                        if dest_param.IsTypeScope:
                            type_write_outcomes[row.type_id_value] = (u"failed", fail_msg)
                    else:
                        modified_count += 1
                        if dest_param.IsTypeScope:
                            modified_type_count += 1
                            type_write_outcomes[row.type_id_value] = (u"modified", u"")
                except Exception as elem_ex:
                    err_txt = to_text(elem_ex)
                    failed_count += 1
                    issue_records.append((elem_label, u"Failed", err_txt))
                    if dest_param.IsTypeScope:
                        type_write_outcomes[row.type_id_value] = (u"failed", err_txt)

            if modified_count > 0:
                tx.Commit()
                committed = True
            else:
                if tx.HasStarted():
                    tx.RollBack()
                committed = False

        except Exception as critical_ex:
            if tx.HasStarted():
                tx.RollBack()
            crit_msg = to_text(critical_ex)
            issue_records.append((u"Transaction", u"Rolled Back", crit_msg))
            return CombineExecutionResult(
                succeeded=False,
                committed=False,
                destination_name=dest_name,
                destination_scope=dest_scope,
                total_selected=total_selected,
                modified_count=0,
                modified_type_count=0,
                unchanged_count=unchanged_count,
                skipped_count=skipped_count,
                failed_count=max(failed_count, 1),
                status_message=u"Transaction rolled back due to critical error: {}".format(
                    crit_msg
                ),
                issue_records=issue_records,
            )

        if committed:
            dest_param.refresh_cached_values(
                lambda p: extract_parameter_value(self.doc, p, self.db)
            )
            if dest_param.IsTypeScope:
                summary = (
                    u"Successfully updated Type Parameter '{}' on {} unique Type(s) ({} selected Element(s))."
                ).format(dest_name, modified_type_count, modified_count)
            else:
                summary = u"Successfully updated '{}' on {} selected Element(s).".format(
                    dest_name, modified_count
                )
        else:
            summary = u"No changes were committed for '{}'.".format(dest_name)

        return CombineExecutionResult(
            succeeded=committed,
            committed=committed,
            destination_name=dest_name,
            destination_scope=dest_scope,
            total_selected=total_selected,
            modified_count=modified_count if committed else 0,
            modified_type_count=modified_type_count if committed else 0,
            unchanged_count=unchanged_count,
            skipped_count=skipped_count,
            failed_count=failed_count,
            status_message=summary,
            issue_records=issue_records,
        )
