# -*- coding: utf-8 -*-
"""Centralized Revit Parameter value formatting utilities for Parameter Value Combiner."""

try:
    from Service.revit_compat import (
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
except ImportError:
    from lib.Service.revit_compat import (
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


def convert_parameter_to_combine_string(doc, param, db_module=None):
    """Convert a Revit Parameter's stored value into a clean user-facing text string.

    Version 1 rules:
    - String: exact stored string (empty string if None, never 'None').
    - Integer: 'Yes'/'No' for Boolean specs, formatted integer otherwise (empty if unset).
    - Double: Revit project unit formatting via AsValueString() / UnitFormatUtils.Format(),
      never exposing raw internal Revit feet on measurable parameters.
    - ElementId: clean referenced Element name or AsValueString() (empty string if InvalidElementId/-1).

    Returns:
        tuple(has_non_empty_value, formatted_string)
    """
    db = get_db(db_module)
    if param is None:
        return False, u""

    storage_name = get_storage_type_name(getattr(param, "StorageType", None), db)
    has_value = bool(getattr(param, "HasValue", True))

    if storage_name == u"String":
        try:
            raw_str = param.AsString()
        except Exception:
            raw_str = None
        if raw_str is None:
            return False, u""
        text = to_text(raw_str)
        return (text != u""), text

    if not has_value:
        return False, u""

    if storage_name == u"Integer":
        try:
            int_val = int(param.AsInteger())
        except Exception:
            return False, u""

        defn = getattr(param, "Definition", None)
        if is_yes_no_parameter(defn, db):
            return True, (u"Yes" if int_val else u"No")

        val_str = u""
        try:
            val_str = to_text(param.AsValueString() or u"")
        except Exception:
            val_str = u""

        text = val_str if val_str else to_text(int_val)
        return (text != u""), text

    if storage_name == u"Double":
        try:
            dbl_val = float(param.AsDouble())
        except Exception:
            return False, u""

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
            val_str = formatted if formatted and formatted != u"-" and formatted != u"-0" else u"0"

        return (val_str != u""), val_str

    if storage_name == u"ElementId":
        try:
            eid = param.AsElementId()
        except Exception:
            eid = None

        if is_invalid_element_id(eid, db):
            return False, u""

        val_str = u""
        try:
            val_str = to_text(param.AsValueString() or u"")
        except Exception:
            val_str = u""

        if val_str.strip().lower() in (u"<none>", u"none"):
            return False, u""

        if not val_str and doc is not None:
            try:
                ref_elem = doc.GetElement(eid)
                if ref_elem is not None:
                    val_str = get_element_name(ref_elem, db)
            except Exception:
                val_str = u""

        if not val_str:
            eid_val = get_id_value(eid)
            if eid_val == -1:
                return False, u""
            val_str = u"ID {}".format(eid_val)

        return (val_str != u""), val_str

    try:
        fallback = to_text(param.AsValueString() or u"")
    except Exception:
        fallback = u""
    return (fallback != u""), fallback
