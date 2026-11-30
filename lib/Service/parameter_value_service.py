# -*- coding: utf-8 -*-
"""Service for resolving Instance/Type Parameter handles and formatted values per ElementItem."""

try:
    from Service.revit_compat import (
        get_db,
        get_id_value,
        get_storage_type_name,
        is_invalid_element_id,
    )
    from Utils.parameter_format_utils import convert_parameter_to_combine_string
    from Utils.parameter_identity_utils import build_element_binding_lookup
except ImportError:
    from lib.Service.revit_compat import (
        get_db,
        get_id_value,
        get_storage_type_name,
        is_invalid_element_id,
    )
    from lib.Utils.parameter_format_utils import convert_parameter_to_combine_string
    from lib.Utils.parameter_identity_utils import build_element_binding_lookup


class ElementParameterValueInfo(object):
    """Result of resolving a ParameterItem on a specific ElementItem."""

    def __init__(
        self,
        exists=False,
        parameter=None,
        has_non_empty_value=False,
        display_value=u"",
        is_read_only=True,
        storage_type_name=u"None",
        missing_reason=u"",
    ):
        self.exists = bool(exists)
        self.parameter = parameter
        self.has_non_empty_value = bool(has_non_empty_value)
        self.display_value = display_value if display_value is not None else u""
        self.is_read_only = bool(is_read_only)
        self.storage_type_name = storage_type_name
        self.missing_reason = missing_reason


class ParameterValueService(object):
    """Reads Instance and Type Parameter values and model-wide Type counts safely."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def build_lookup_cache(self, parameter_items):
        """Pre-index ParameterTargetBindings by identity_key for fast multi-element evaluation."""
        cache = {}
        for param_item in parameter_items or []:
            if param_item is None or param_item.identity_key is None:
                continue
            cache[param_item.identity_key] = build_element_binding_lookup(param_item)
        return cache

    def read_parameter_for_element(self, elem_item, parameter_item, lookup_cache=None):
        """Retrieve a Parameter handle and clean string value for elem_item."""
        if elem_item is None or parameter_item is None:
            return ElementParameterValueInfo(
                exists=False,
                missing_reason=u"Invalid element or parameter reference.",
            )

        if lookup_cache is not None and parameter_item.identity_key in lookup_cache:
            inst_map, type_map = lookup_cache[parameter_item.identity_key]
        else:
            inst_map, type_map = build_element_binding_lookup(parameter_item)

        binding = None
        if parameter_item.IsTypeScope:
            if not elem_item.HasValidType or elem_item.type_id_value == -1:
                return ElementParameterValueInfo(
                    exists=False,
                    missing_reason=u"Element does not have a valid ElementType.",
                )
            binding = type_map.get(elem_item.type_id_value)
            if binding is None:
                return ElementParameterValueInfo(
                    exists=False,
                    missing_reason=u"Type parameter '{}' is not present on Type '{}'.".format(
                        parameter_item.ParameterName,
                        elem_item.TypeName or elem_item.type_id_value,
                    ),
                )
        else:
            if elem_item.is_element_type:
                return ElementParameterValueInfo(
                    exists=False,
                    missing_reason=u"Selected item is an ElementType, not an Instance.",
                )
            binding = inst_map.get(elem_item.ElementIdValue)
            if binding is None:
                return ElementParameterValueInfo(
                    exists=False,
                    missing_reason=u"Instance parameter '{}' does not exist on this element.".format(
                        parameter_item.ParameterName
                    ),
                )

        param = binding.parameter
        if param is None:
            return ElementParameterValueInfo(
                exists=False,
                missing_reason=u"Parameter handle is unavailable.",
            )

        has_val, text_val = convert_parameter_to_combine_string(self.doc, param, self.db)
        is_ro = bool(getattr(param, "IsReadOnly", True))
        st_name = get_storage_type_name(getattr(param, "StorageType", None), self.db)

        return ElementParameterValueInfo(
            exists=True,
            parameter=param,
            has_non_empty_value=has_val,
            display_value=text_val,
            is_read_only=is_ro,
            storage_type_name=st_name,
        )

    def count_model_instances_for_types(self, target_type_ids):
        """Count total instances in the active document for each Type ID when practical.

        Returns:
            dict mapping int(type_id_value) -> int(total_instances_in_model), or empty dict
            if document enumeration is unavailable.
        """
        type_id_set = set(int(tid) for tid in (target_type_ids or []) if int(tid) != -1)
        if not type_id_set or self.doc is None:
            return {}

        counts = dict((tid, 0) for tid in type_id_set)

        if self.db is not None and hasattr(self.db, "FilteredElementCollector"):
            try:
                collector = self.db.FilteredElementCollector(self.doc).WhereElementIsNotElementType()
                for elem in collector:
                    if elem is None:
                        continue
                    try:
                        tid = elem.GetTypeId()
                    except Exception:
                        continue
                    if is_invalid_element_id(tid, self.db):
                        continue
                    tid_val = get_id_value(tid)
                    if tid_val in counts:
                        counts[tid_val] += 1
                return counts
            except Exception:
                pass

        all_mock_elems = getattr(self.doc, "_elements", None)
        if isinstance(all_mock_elems, dict):
            try:
                for elem in all_mock_elems.values():
                    if elem is None or getattr(elem, "IsElementType", False):
                        continue
                    tid = elem.GetTypeId() if hasattr(elem, "GetTypeId") else None
                    if is_invalid_element_id(tid, self.db):
                        continue
                    tid_val = get_id_value(tid)
                    if tid_val in counts:
                        counts[tid_val] += 1
                return counts
            except Exception:
                pass

        return {}
