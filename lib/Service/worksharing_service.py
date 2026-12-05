# -*- coding: utf-8 -*-
"""Concise Revit Element Ownership & History inspection service.

Compatible with Revit 2021-2026+ and IronPython 2.7 / CPython 3.
Read-only service: performs no Revit database modifications (no Transaction required).
"""

try:
    from Service.revit_compat import (
        get_category_name,
        get_db,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


MAX_ELEMENTS_IN_DIALOG = 25
MAX_SUMMARY_BUCKETS = 5


CHECKOUT_STATUS_LABELS = {
    u"OwnedByCurrentUser": u"Owned by You (Editable)",
    u"OwnedByOtherUser": u"Owned by Other User (Locked)",
    u"NotOwned": u"Not Owned (Available)",
}


class ElementOwnershipInfo(object):
    """Concise snapshot of a Revit Element's Ownership & History."""

    def __init__(
        self,
        element_id=-1,
        category_name=u"",
        creator=u"",
        last_changed_by=u"",
        owner=u"",
        checkout_status=u"NotOwned",
        requesters=None,
    ):
        self.element_id = int(element_id)
        self.category_name = to_text(category_name)
        self.creator = to_text(creator)
        self.last_changed_by = to_text(last_changed_by)
        self.owner = to_text(owner)
        self.checkout_status = to_text(checkout_status)
        self.requesters = [to_text(r) for r in (requesters or []) if to_text(r)]

    @property
    def checkout_status_label(self):
        return CHECKOUT_STATUS_LABELS.get(
            self.checkout_status,
            self.checkout_status or u"Unknown",
        )

    @property
    def is_locked_by_other(self):
        return self.checkout_status == u"OwnedByOtherUser"


class TaskDialogContent(object):
    """Minimal structured strings for an Autodesk.Revit.UI.TaskDialog."""

    def __init__(
        self,
        title=u"Worksharing Info",
        main_instruction=u"",
        main_content=u"",
        expanded_content=u"",
        icon_kind=u"Information",
    ):
        self.title = to_text(title)
        self.main_instruction = to_text(main_instruction)
        self.main_content = to_text(main_content)
        self.expanded_content = to_text(expanded_content)
        self.icon_kind = to_text(icon_kind)


def _enum_name(value, default=u""):
    if value is None:
        return default
    raw = to_text(value).strip()
    if u"." in raw:
        raw = raw.split(u".")[-1]
    return raw or default


def collect_element_ownership_info(doc, elem, db_module=None):
    """Collect Creator, LastChangedBy, Owner, CheckoutStatus, and Requesters for an element."""
    db = get_db(db_module)
    if doc is None or elem is None:
        return None

    elem_id = getattr(elem, "Id", None)
    elem_id_val = get_id_value(elem_id)
    cat_name = get_category_name(elem)

    creator = u""
    last_changed_by = u""
    owner = u""
    requesters = []
    checkout_status = u"NotOwned"

    if bool(getattr(doc, "IsWorkshared", False)) and db is not None and hasattr(db, "WorksharingUtils") and elem_id is not None:
        ws_utils = db.WorksharingUtils

        if hasattr(ws_utils, "GetWorksharingTooltipInfo"):
            try:
                tip = ws_utils.GetWorksharingTooltipInfo(doc, elem_id)
                if tip is not None:
                    creator = to_text(getattr(tip, "Creator", u"")).strip()
                    last_changed_by = to_text(getattr(tip, "LastChangedBy", u"")).strip()
                    owner = to_text(getattr(tip, "Owner", u"")).strip()
                    if hasattr(tip, "GetRequesters"):
                        try:
                            raw_reqs = tip.GetRequesters()
                            if raw_reqs:
                                requesters = [to_text(r).strip() for r in raw_reqs if to_text(r).strip()]
                        except Exception:
                            requesters = []
            except Exception:
                pass

        if hasattr(ws_utils, "GetCheckoutStatus"):
            try:
                raw_checkout = ws_utils.GetCheckoutStatus(doc, elem_id)
                checkout_status = _enum_name(raw_checkout, u"NotOwned")
            except Exception:
                checkout_status = u"NotOwned"

    return ElementOwnershipInfo(
        element_id=elem_id_val,
        category_name=cat_name,
        creator=creator,
        last_changed_by=last_changed_by,
        owner=owner,
        checkout_status=checkout_status,
        requesters=requesters,
    )


def collect_selected_elements_ownership_info(doc, uidoc, db_module=None):
    """Collect ElementOwnershipInfo for all currently selected elements."""
    db = get_db(db_module)
    if doc is None or uidoc is None:
        return []

    try:
        selection = uidoc.Selection
        raw_ids = selection.GetElementIds() if selection is not None else []
    except Exception:
        raw_ids = []

    if not raw_ids:
        return []

    results = []
    seen_ids = set()
    for eid in raw_ids:
        if is_invalid_element_id(eid, db):
            continue
        eid_val = get_id_value(eid)
        if eid_val in seen_ids:
            continue
        seen_ids.add(eid_val)

        try:
            elem = doc.GetElement(eid)
        except Exception:
            elem = None
        if elem is None:
            continue

        info = collect_element_ownership_info(doc, elem, db_module=db)
        if info is not None:
            results.append(info)

    return results


def _format_count_buckets(values, max_buckets=MAX_SUMMARY_BUCKETS):
    counts = {}
    for val in values:
        key = val if val else u"(None)"
        counts[key] = counts.get(key, 0) + 1

    sorted_items = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0].lower()))
    shown = sorted_items[:max_buckets]
    parts = [u"{0} ({1})".format(k, c) for k, c in shown]
    remaining = len(sorted_items) - len(shown)
    if remaining > 0:
        parts.append(u"+{0} more".format(remaining))
    return u", ".join(parts) if parts else u"(None)"


def build_not_workshared_dialog_content():
    """Build concise TaskDialogContent when active document is not workshared."""
    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=u"This document is not workshared.",
        main_content=u"Element Ownership & History is only available in workshared models.",
        expanded_content=u"",
        icon_kind=u"Warning",
    )


def build_element_dialog_content(elem_info):
    """Build concise TaskDialogContent for a single element's Ownership & History."""
    instruction = u"{0} (ID: {1})".format(
        elem_info.category_name or u"Element",
        elem_info.element_id,
    )
    icon_kind = u"Warning" if (elem_info.is_locked_by_other or elem_info.requesters) else u"Information"

    lines = [
        u"Creator:          {0}".format(elem_info.creator or u"(Unknown)"),
        u"Last Changed By:  {0}".format(elem_info.last_changed_by or u"(Unknown)"),
        u"Current Owner:    {0}".format(elem_info.owner or u"(None)"),
        u"Checkout Status:  {0}".format(elem_info.checkout_status_label),
    ]
    if elem_info.requesters:
        lines.append(u"Edit Requests:    {0}".format(u", ".join(elem_info.requesters)))

    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=instruction,
        main_content=u"\n".join(lines),
        expanded_content=u"",
        icon_kind=icon_kind,
    )


def build_multi_element_dialog_content(elem_infos):
    """Build concise TaskDialogContent for multiple selected elements' Ownership & History."""
    if len(elem_infos) == 1:
        return build_element_dialog_content(elem_infos[0])

    count = len(elem_infos)
    instruction = u"{0} Selected Elements — Ownership & History".format(count)

    any_attention = any(e.is_locked_by_other or e.requesters for e in elem_infos)
    icon_kind = u"Warning" if any_attention else u"Information"

    lines = [
        u"Creators:         {0}".format(_format_count_buckets([e.creator or u"(Unknown)" for e in elem_infos])),
        u"Last Changed By:  {0}".format(_format_count_buckets([e.last_changed_by or u"(Unknown)" for e in elem_infos])),
        u"Current Owners:   {0}".format(_format_count_buckets([e.owner or u"(None)" for e in elem_infos])),
        u"Checkout Status:  {0}".format(_format_count_buckets([e.checkout_status_label for e in elem_infos])),
    ]

    shown = elem_infos[:MAX_ELEMENTS_IN_DIALOG]
    detail_lines = []
    for e in shown:
        detail_lines.append(
            u"- ID {0} | Creator: {1} | Last: {2} | Owner: {3}".format(
                e.element_id,
                e.creator or u"?",
                e.last_changed_by or u"?",
                e.owner or u"None",
            )
        )
    if count > MAX_ELEMENTS_IN_DIALOG:
        detail_lines.append(u"... and {0} more element(s).".format(count - MAX_ELEMENTS_IN_DIALOG))

    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=instruction,
        main_content=u"\n".join(lines),
        expanded_content=u"\n".join(detail_lines),
        icon_kind=icon_kind,
    )
