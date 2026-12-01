# -*- coding: utf-8 -*-
"""Revit UI navigation, element highlighting, zooming, and V1/V2 host selection helpers."""

try:
    from System.Collections.Generic import List as DotNetList
except ImportError:
    DotNetList = None

try:
    from Service.host_relationship_service import get_host_element_v1_compat
    from Service.revit_compat import (
        create_element_id,
        get_category_name,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.host_relationship_service import get_host_element_v1_compat
    from lib.Service.revit_compat import (
        create_element_id,
        get_category_name,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


class HostNavigationService(object):
    """Encapsulates read-only Revit UIDocument selection and view zoom operations."""

    def __init__(self, doc, uidoc, db_module=None, logger=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = get_db(db_module)
        self.logger = logger

    def bind(self, doc, uidoc):
        self.doc = doc
        self.uidoc = uidoc

    def _to_valid_element_ids(self, id_values):
        """Convert integer ID values into validated Autodesk.Revit.DB.ElementId objects."""
        if self.doc is None or self.db is None:
            return []
        valid_eids = []
        seen = set()
        for raw_val in id_values or []:
            try:
                ival = int(raw_val)
            except Exception:
                continue
            if ival < 0 or ival in seen:
                continue
            seen.add(ival)
            try:
                eid = create_element_id(ival, self.db)
                if self.doc.GetElement(eid) is not None:
                    valid_eids.append(eid)
            except Exception:
                pass
        return valid_eids

    def _to_dotnet_id_list(self, element_ids):
        if DotNetList is not None and self.db is not None and hasattr(self.db, "ElementId"):
            try:
                net_list = DotNetList[self.db.ElementId]()
                for eid in element_ids:
                    net_list.Add(eid)
                return net_list
            except Exception:
                pass
        return list(element_ids)

    def select_elements(self, id_values):
        """Highlight one or more elements by integer ElementId in the active Revit UIDocument."""
        if self.uidoc is None or self.doc is None:
            return 0
        valid_eids = self._to_valid_element_ids(id_values)
        if not valid_eids:
            return 0
        try:
            id_collection = self._to_dotnet_id_list(valid_eids)
            self.uidoc.Selection.SetElementIds(id_collection)
            return len(valid_eids)
        except Exception as ex:
            if self.logger is not None:
                self.logger.log_exception(
                    u"Navigation", u"Failed to select elements in Revit.", ex
                )
            return 0

    def zoom_to_elements(self, id_values):
        """Select and zoom the active Revit view to the specified ElementId values."""
        if self.uidoc is None or self.doc is None:
            return 0
        valid_eids = self._to_valid_element_ids(id_values)
        if not valid_eids:
            return 0
        try:
            id_collection = self._to_dotnet_id_list(valid_eids)
            self.uidoc.Selection.SetElementIds(id_collection)
            self.uidoc.ShowElements(id_collection)
            return len(valid_eids)
        except Exception as ex:
            if self.logger is not None:
                self.logger.log_exception(
                    u"Navigation", u"Failed to zoom to elements in Revit.", ex
                )
            return 0

    def select_hosts_of_current_selection(self):
        """Preserved V1/V2 workflow: resolve Hosts of currently selected elements and select them in Revit."""
        if self.uidoc is None or self.doc is None:
            return [], u"No active Revit document."

        try:
            selected_ids = list(self.uidoc.Selection.GetElementIds())
        except Exception:
            selected_ids = []

        if not selected_ids:
            return [], u"Select one or more hosted elements in Revit first."

        resolved_host_ids = []
        summary_lines = []
        for eid in selected_ids:
            if is_invalid_element_id(eid, self.db):
                continue
            elem = self.doc.GetElement(eid)
            if elem is None:
                continue
            host = get_host_element_v1_compat(self.doc, elem, self.db)
            elem_id_val = get_id_value(eid)
            elem_name = get_element_name(elem, self.db)
            if host is not None:
                hid_val = get_id_value(getattr(host, "Id", None))
                if hid_val >= 0 and hid_val not in resolved_host_ids:
                    resolved_host_ids.append(hid_val)
                summary_lines.append(
                    u"{} (ID: {}) -> Host: {} [{}] (ID: {})".format(
                        elem_name,
                        elem_id_val,
                        get_element_name(host, self.db),
                        get_category_name(host),
                        hid_val,
                    )
                )
            else:
                summary_lines.append(
                    u"{} (ID: {}) -> No Host".format(elem_name, elem_id_val)
                )

        if resolved_host_ids:
            self.select_elements(resolved_host_ids)
            msg = u"Selected {} Host element(s) from {} selected instance(s).".format(
                len(resolved_host_ids), len(selected_ids)
            )
        else:
            msg = u"None of the {} selected element(s) have a resolvable Host.".format(
                len(selected_ids)
            )
        return summary_lines, msg
