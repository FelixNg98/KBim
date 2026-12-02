# -*- coding: utf-8 -*-
"""Service for resolving host elements and selecting them in Revit."""

try:
    from System.Collections.Generic import List as ClrList
except ImportError:
    ClrList = None

try:
    from Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
    )


class HostResultItem(object):
    """Row model representing a selected Revit element and its resolved host."""

    def __init__(self, element, host=None, db_module=None):
        self.element = element
        self.host = host

        self.element_id = getattr(element, "Id", None) if element is not None else None
        self.element_id_value = get_id_value(self.element_id)
        self.element_name = get_element_name(element, db_module) if element is not None else u""
        self.element_category = get_category_name(element) if element is not None else u""

        self.host_id = getattr(host, "Id", None) if host is not None else None
        self.host_id_value = get_id_value(self.host_id) if host is not None else -1
        self.host_name = get_element_name(host, db_module) if host is not None else u"No Host"
        self.host_category = get_category_name(host) if host is not None else u"-"

    @property
    def HasHost(self):
        return self.host is not None and self.host_id is not None and self.host_id_value != -1

    @property
    def ElementName(self):
        return self.element_name

    @property
    def ElementCategory(self):
        return self.element_category

    @property
    def ElementIdDisplay(self):
        return u"{}".format(self.element_id_value) if self.element_id_value != -1 else u"-"

    @property
    def HostName(self):
        return self.host_name

    @property
    def HostCategory(self):
        return self.host_category

    @property
    def HostIdDisplay(self):
        return u"{}".format(self.host_id_value) if self.HasHost else u"-"

    @property
    def StatusText(self):
        return u"Hosted" if self.HasHost else u"No Host"


def get_host_element(doc, element, db_module=None):
    """Resolve the host element of a Revit element (direct Host or HostFace)."""
    if doc is None or element is None:
        return None

    db = get_db(db_module)

    # Only check FamilyInstance when DB.FamilyInstance is available,
    # otherwise fall back to duck-typing Host / HostFace for tests.
    if db is not None and hasattr(db, "FamilyInstance"):
        try:
            if not isinstance(element, db.FamilyInstance):
                return None
        except Exception:
            pass

    # Method 1: Get Host directly
    try:
        host = getattr(element, "Host", None)
        if host is not None:
            return host
    except Exception:
        pass

    # Method 2: Get Host from HostFace
    try:
        host_face = getattr(element, "HostFace", None)
        if host_face is not None:
            host_elem_id = getattr(host_face, "ElementId", None)
            if not is_invalid_element_id(host_elem_id, db):
                host = doc.GetElement(host_elem_id)
                if host is not None:
                    return host
    except Exception:
        pass

    return None


def collect_host_items(doc, uidoc, db_module=None):
    """Collect HostResultItem entries for all currently selected Revit elements."""
    if doc is None or uidoc is None:
        return []

    db = get_db(db_module)
    try:
        selection = uidoc.Selection
        selected_ids = selection.GetElementIds() if selection is not None else []
    except Exception:
        selected_ids = []

    if not selected_ids:
        return []

    items = []
    seen_ids = set()
    for elem_id in selected_ids:
        if is_invalid_element_id(elem_id, db):
            continue
        id_val = get_id_value(elem_id)
        if id_val in seen_ids:
            continue
        seen_ids.add(id_val)

        try:
            element = doc.GetElement(elem_id)
        except Exception:
            element = None

        if element is None:
            continue

        host = get_host_element(doc, element, db_module=db)
        items.append(HostResultItem(element=element, host=host, db_module=db))

    return items


def collect_unique_host_ids(items, db_module=None):
    """Extract unique valid host ElementIds from a list of HostResultItem."""
    db = get_db(db_module)
    unique_ids = []
    seen_vals = set()
    for item in items or []:
        if not getattr(item, "HasHost", False):
            continue
        host_id = getattr(item, "host_id", None)
        if is_invalid_element_id(host_id, db):
            continue
        val = get_id_value(host_id)
        if val in seen_vals:
            continue
        seen_vals.add(val)
        unique_ids.append(host_id)
    return unique_ids


def select_elements_in_revit(uidoc, element_ids, db_module=None):
    """Set Revit's active selection to the given ElementIds. Returns count selected."""
    if uidoc is None or not element_ids:
        return 0

    db = get_db(db_module)
    valid_ids = []
    seen_vals = set()
    for eid in element_ids:
        if is_invalid_element_id(eid, db):
            continue
        val = get_id_value(eid)
        if val in seen_vals:
            continue
        seen_vals.add(val)
        valid_ids.append(eid)

    if not valid_ids:
        return 0

    if ClrList is not None and db is not None and hasattr(db, "ElementId"):
        try:
            id_collection = ClrList[db.ElementId](valid_ids)
        except Exception:
            id_collection = valid_ids
    else:
        id_collection = valid_ids

    uidoc.Selection.SetElementIds(id_collection)
    return len(valid_ids)
