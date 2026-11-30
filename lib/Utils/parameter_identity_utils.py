# -*- coding: utf-8 -*-
"""Utilities for consistent Parameter identity matching and collision detection."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


def get_parameter_identity(parameter_item):
    """Return the deterministic identity_key tuple of a ParameterItem."""
    if parameter_item is None:
        return None
    return getattr(parameter_item, "identity_key", None)


def is_same_parameter_identity(param_item_a, param_item_b):
    """Return True if two ParameterItems represent the exact same scoped Parameter definition."""
    if param_item_a is None or param_item_b is None:
        return False
    key_a = get_parameter_identity(param_item_a)
    key_b = get_parameter_identity(param_item_b)
    if key_a is None or key_b is None:
        return param_item_a is param_item_b
    return key_a == key_b


def find_colliding_identity_keys(parameter_items):
    """Identify ParameterItems that share the same case-insensitive name with different definitions.

    Returns:
        tuple(set_of_colliding_identity_keys, dict_of_lower_name_to_items)
    """
    by_name = {}
    for item in parameter_items or []:
        if item is None:
            continue
        norm_name = to_text(item.ParameterName).strip().lower()
        by_name.setdefault(norm_name, []).append(item)

    colliding_keys = set()
    collisions_map = {}
    for norm_name, group in by_name.items():
        if len(group) > 1:
            collisions_map[norm_name] = group
            for item in group:
                if item.identity_key is not None:
                    colliding_keys.add(item.identity_key)

    return colliding_keys, collisions_map


def find_incompatible_same_name_groups(parameter_items):
    """Find same-name ParameterItems that also differ in StorageType or Definition source."""
    _, collisions_map = find_colliding_identity_keys(parameter_items)
    incompatible = []
    for _, group in collisions_map.items():
        storage_types = set(p.StorageType for p in group)
        scopes = set(p.Scope for p in group)
        if len(storage_types) > 1 or len(group) > len(scopes):
            incompatible.append(group)
    return incompatible


def format_parameter_choice_label(parameter_item, colliding_keys=None):
    """Format a user-friendly label that disambiguates parameters sharing the same name."""
    if parameter_item is None:
        return u""
    has_collision = (
        colliding_keys is not None and parameter_item.identity_key in colliding_keys
    )
    if not has_collision:
        return u"{} ({} · {})".format(
            parameter_item.ParameterName,
            parameter_item.Scope,
            parameter_item.StorageType,
        )

    detail = parameter_item.OriginDisplay
    if parameter_item.guid:
        detail = u"Shared {}".format(parameter_item.guid[:8])
    elif parameter_item.builtin_name:
        detail = parameter_item.builtin_name
    elif parameter_item.parameter_id_value != -1:
        detail = u"{} ID:{}".format(detail, parameter_item.parameter_id_value)

    return u"{} ({} · {} · {})".format(
        parameter_item.ParameterName,
        parameter_item.Scope,
        parameter_item.StorageType,
        detail,
    )


def build_element_binding_lookup(parameter_item):
    """Build O(1) lookup dicts mapping Element ID or Type ID to ParameterTargetBinding."""
    instance_map = {}
    type_map = {}
    if parameter_item is None:
        return instance_map, type_map

    if parameter_item.IsTypeScope:
        for binding in parameter_item.target_bindings:
            owner = binding.owner
            tid = getattr(owner, "type_id_value", -1)
            if tid != -1 and tid not in type_map:
                type_map[tid] = binding
    else:
        for binding in parameter_item.target_bindings:
            owner = binding.owner
            eid = getattr(owner, "id_value", -1)
            if eid != -1 and eid not in instance_map:
                instance_map[eid] = binding

    return instance_map, type_map
