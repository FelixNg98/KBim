# -*- coding: utf-8 -*-
"""Service for collecting and aggregating Instance and Type Parameters across selected Elements."""

from models.parameter_item import (
    SCOPE_INSTANCE,
    SCOPE_TYPE,
    ParameterItem,
)
from services.parameter_classifier import ParameterClassifier
from services.revit_compat import (
    get_db,
    get_element_name,
    get_id_value,
    get_parameter_spec_type_id,
    get_storage_type_name,
    is_invalid_element_id,
    is_measurable_spec,
    is_yes_no_parameter,
    to_text,
)


def extract_parameter_value(doc, param, db_module=None):
    """Read a normalized comparison key and human-readable display string from a Parameter.

    Returns:
        tuple: (raw_comparison_key, display_string)
    """
    db = get_db(db_module)
    if param is None:
        return ("none", None), u""

    storage_name = get_storage_type_name(getattr(param, "StorageType", None), db)
    has_value = bool(getattr(param, "HasValue", True))

    if storage_name == u"String":
        try:
            raw_str = param.AsString()
        except Exception:
            raw_str = None
        val_text = to_text(raw_str) if raw_str is not None else u""
        return ("str", val_text), val_text

    if not has_value:
        return ("unset", None), u""

    if storage_name == u"Integer":
        try:
            int_val = int(param.AsInteger())
        except Exception:
            return ("unset", None), u""

        defn = getattr(param, "Definition", None)
        if is_yes_no_parameter(defn, db):
            return ("int", 1 if int_val else 0), (u"Yes" if int_val else u"No")

        val_str = u""
        try:
            val_str = to_text(param.AsValueString() or u"")
        except Exception:
            val_str = u""
        return ("int", int_val), (val_str if val_str else to_text(int_val))

    if storage_name == u"Double":
        try:
            dbl_val = float(param.AsDouble())
        except Exception:
            return ("unset", None), u""

        # Round to 1e-9 internal units (~0.0000003 mm) so floating-point precision noise
        # does not produce false 'Multiple Values' results.
        normalized_dbl = round(dbl_val, 9)
        if normalized_dbl == 0.0:
            normalized_dbl = 0.0

        val_str = u""
        try:
            val_str = to_text(param.AsValueString() or u"")
        except Exception:
            val_str = u""

        if not val_str and doc is not None and db is not None:
            spec_id = get_parameter_spec_type_id(getattr(param, "Definition", None))
            if (
                spec_id is not None
                and is_measurable_spec(spec_id, db)
                and hasattr(db, "UnitFormatUtils")
                and hasattr(db.UnitFormatUtils, "Format")
            ):
                try:
                    val_str = to_text(
                        db.UnitFormatUtils.Format(doc.GetUnits(), spec_id, dbl_val, False)
                    )
                except Exception:
                    val_str = u""

        if not val_str:
            formatted = u"{:.6f}".format(dbl_val).rstrip("0").rstrip(".")
            val_str = formatted if formatted and formatted != u"-" else u"0"

        return ("dbl", normalized_dbl), val_str

    if storage_name == u"ElementId":
        try:
            eid = param.AsElementId()
        except Exception:
            eid = None

        if is_invalid_element_id(eid, db):
            return ("eid", -1), u"<None>"

        eid_val = get_id_value(eid)
        val_str = u""
        try:
            val_str = to_text(param.AsValueString() or u"")
        except Exception:
            val_str = u""

        if not val_str and doc is not None:
            try:
                ref_elem = doc.GetElement(eid)
                if ref_elem is not None:
                    val_str = get_element_name(ref_elem, db)
            except Exception:
                val_str = u""

        if val_str:
            return ("eid", eid_val), u"{} [ID: {}]".format(val_str, eid_val)
        return ("eid", eid_val), u"ID {}".format(eid_val)

    # StorageType.None or unrecognized
    try:
        fallback = to_text(param.AsValueString() or u"")
    except Exception:
        fallback = u""
    return ("other", fallback), fallback


class ParameterCollectorService(object):
    """Collects Instance and deduplicated Type Parameters for a SelectionSnapshot."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)
        self.classifier = ParameterClassifier(doc, self.db)

    def collect_parameters(self, selection_snapshot):
        """Collect and aggregate all Instance and Type Parameters from a SelectionSnapshot.

        Type Parameters are collected once per unique TypeGroupInfo, avoiding duplicate
        ElementType lookups or redundant Parameter iterations when multiple instances share a Type.
        """
        if selection_snapshot is None or selection_snapshot.IsEmpty:
            return []

        self.classifier.refresh_project_bindings()
        items_by_key = {}

        # 1. Collect Instance Parameters from non-type selected Elements
        for elem_item in selection_snapshot.element_items:
            if elem_item.is_element_type:
                continue

            elem = elem_item.element
            if elem is None:
                continue

            try:
                param_set = elem.Parameters
            except Exception:
                param_set = None

            if not param_set:
                continue

            for param in param_set:
                if param is None:
                    continue
                classification = self.classifier.classify(param, SCOPE_INSTANCE)
                if classification is None:
                    continue

                param_item = self._get_or_create_item(items_by_key, classification)
                raw_key, disp_val = extract_parameter_value(self.doc, param, self.db)
                param_item.add_instance_binding(elem_item, param, raw_key, disp_val)

        # 2. Collect Type Parameters once per unique ElementType group
        for type_group in selection_snapshot.type_groups:
            elem_type = type_group.element_type
            if elem_type is None:
                continue

            try:
                type_param_set = elem_type.Parameters
            except Exception:
                type_param_set = None

            if not type_param_set:
                continue

            for param in type_param_set:
                if param is None:
                    continue
                classification = self.classifier.classify(param, SCOPE_TYPE)
                if classification is None:
                    continue

                param_item = self._get_or_create_item(items_by_key, classification)
                raw_key, disp_val = extract_parameter_value(self.doc, param, self.db)
                param_item.add_type_binding(type_group, param, raw_key, disp_val)

        result = list(items_by_key.values())
        result.sort(
            key=lambda p: (
                p.ParameterName.lower(),
                0 if p.IsInstanceScope else 1,
                p.Source.lower(),
            )
        )
        return result

    def refresh_parameter_item_values(self, parameter_item):
        """Refresh cached values on a single ParameterItem after an edit operation."""
        if parameter_item is None:
            return
        parameter_item.refresh_cached_values(
            lambda p: extract_parameter_value(self.doc, p, self.db)
        )

    @staticmethod
    def _get_or_create_item(items_by_key, classification):
        param_item = items_by_key.get(classification.identity_key)
        if param_item is None:
            param_item = ParameterItem(
                identity_key=classification.identity_key,
                name=classification.name,
                scope=classification.scope,
                source=classification.source,
                storage_type_enum=classification.storage_type_enum,
                storage_type_name=classification.storage_type_name,
                parameter_id_value=classification.parameter_id_value,
                parameter_type_label=classification.parameter_type_label,
                spec_type_id=classification.spec_type_id,
                unit_type_id=classification.unit_type_id,
                unit_label=classification.unit_label,
                guid=classification.guid,
                builtin_name=classification.builtin_name,
                is_yes_no=classification.is_yes_no,
                tool_is_read_only=classification.tool_is_read_only,
                tool_read_only_reason=classification.tool_read_only_reason,
                source_note=classification.source_note,
            )
            items_by_key[classification.identity_key] = param_item
        return param_item
