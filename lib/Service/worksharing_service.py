# -*- coding: utf-8 -*-
"""Reusable Revit Worksharing inspection and TaskDialog formatting service.

Compatible with Revit 2021-2026+ and IronPython 2.7 / CPython 3.
Read-only service: performs no Revit database modifications (no Transaction required).
"""

import os

try:
    from Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


MAX_WORKSETS_IN_DIALOG = 30
MAX_ELEMENTS_IN_DIALOG = 25
MAX_SUMMARY_BUCKETS = 5


CHECKOUT_STATUS_LABELS = {
    u"OwnedByCurrentUser": u"Owned by Current User (Editable)",
    u"OwnedByOtherUser": u"Owned by Other User (Locked)",
    u"NotOwned": u"Not Owned (Available)",
}

MODEL_UPDATES_STATUS_LABELS = {
    u"CurrentWithCentral": u"Current with Central",
    u"NotYetInCentral": u"Not Yet in Central (New Local)",
    u"UpdatedInCentral": u"Updated in Central (Reload Latest!)",
    u"DeletedInCentral": u"Deleted in Central",
    u"Loading": u"Loading from Central",
    u"Unavailable": u"Unavailable (Detached / Central Unreachable)",
}

WORKSET_KIND_LABELS = {
    u"UserWorkset": u"User Workset",
    u"ViewWorkset": u"View Workset",
    u"FamilyWorkset": u"Family Workset",
    u"StandardWorkset": u"Project Standards Workset",
    u"Other": u"Other",
}


class WorksetSummary(object):
    """Snapshot of a single Revit Workset."""

    def __init__(
        self,
        workset_id=-1,
        name=u"",
        kind=u"UserWorkset",
        owner=u"",
        is_editable=False,
        is_open=True,
        is_visible_by_default=True,
        is_active=False,
    ):
        self.workset_id = int(workset_id)
        self.name = to_text(name)
        self.kind = to_text(kind)
        self.owner = to_text(owner)
        self.is_editable = bool(is_editable)
        self.is_open = bool(is_open)
        self.is_visible_by_default = bool(is_visible_by_default)
        self.is_active = bool(is_active)

    @property
    def kind_label(self):
        return WORKSET_KIND_LABELS.get(self.kind, self.kind or u"Unknown")

    def is_owned_by_other(self, current_user=u""):
        if not self.owner:
            return False
        if self.is_editable:
            return False
        cur = to_text(current_user).strip().lower()
        if cur and self.owner.strip().lower() == cur:
            return False
        return True

    def status_summary(self, current_user=u""):
        parts = [u"Open" if self.is_open else u"Closed"]
        if self.is_editable:
            if self.owner:
                parts.append(u"Editable ({0})".format(self.owner))
            else:
                parts.append(u"Editable")
        elif self.owner:
            if self.is_owned_by_other(current_user):
                parts.append(u"Owner: {0}".format(self.owner))
            else:
                parts.append(u"Owned ({0})".format(self.owner))
        else:
            parts.append(u"Not Owned")

        if not self.is_visible_by_default:
            parts.append(u"Hidden by default")
        return u" | ".join(parts)


class DocumentWorksharingInfo(object):
    """Document-level Revit worksharing metadata and User Workset summary."""

    def __init__(
        self,
        doc_title=u"",
        doc_path=u"",
        is_family_document=False,
        is_workshared=False,
        is_detached=False,
        is_cloud_model=False,
        is_central_opened_directly=False,
        model_role=u"",
        central_model_path=u"",
        current_user=u"",
        revit_version=u"",
        saved_version=u"",
        active_workset=None,
        user_worksets=None,
        warnings=None,
    ):
        self.doc_title = to_text(doc_title)
        self.doc_path = to_text(doc_path)
        self.is_family_document = bool(is_family_document)
        self.is_workshared = bool(is_workshared)
        self.is_detached = bool(is_detached)
        self.is_cloud_model = bool(is_cloud_model)
        self.is_central_opened_directly = bool(is_central_opened_directly)
        self.model_role = to_text(model_role)
        self.central_model_path = to_text(central_model_path)
        self.current_user = to_text(current_user)
        self.revit_version = to_text(revit_version)
        self.saved_version = to_text(saved_version)
        self.active_workset = active_workset
        self.user_worksets = list(user_worksets) if user_worksets else []
        self.warnings = list(warnings) if warnings else []

    @property
    def total_workset_count(self):
        return len(self.user_worksets)

    @property
    def open_workset_count(self):
        return sum(1 for ws in self.user_worksets if ws.is_open)

    @property
    def closed_workset_count(self):
        return sum(1 for ws in self.user_worksets if not ws.is_open)

    @property
    def editable_worksets(self):
        return [ws for ws in self.user_worksets if ws.is_editable]

    @property
    def editable_workset_count(self):
        return len(self.editable_worksets)

    @property
    def owned_by_others_worksets(self):
        return [ws for ws in self.user_worksets if ws.is_owned_by_other(self.current_user)]

    @property
    def owned_by_others_count(self):
        return len(self.owned_by_others_worksets)


class ElementWorksharingInfo(object):
    """Element-level Revit worksharing tooltip, checkout, sync, and workset snapshot."""

    def __init__(
        self,
        element_id=-1,
        category_name=u"",
        family_name=u"",
        type_name=u"",
        element_name=u"",
        workset_id=-1,
        workset_name=u"",
        workset_kind=u"",
        workset_owner=u"",
        workset_is_editable=False,
        workset_is_open=True,
        creator=u"",
        last_changed_by=u"",
        owner=u"",
        checkout_status=u"NotOwned",
        model_updates_status=u"Unavailable",
        requesters=None,
        is_pinned=False,
        is_type_element=False,
    ):
        self.element_id = int(element_id)
        self.category_name = to_text(category_name)
        self.family_name = to_text(family_name)
        self.type_name = to_text(type_name)
        self.element_name = to_text(element_name)
        self.workset_id = int(workset_id)
        self.workset_name = to_text(workset_name)
        self.workset_kind = to_text(workset_kind)
        self.workset_owner = to_text(workset_owner)
        self.workset_is_editable = bool(workset_is_editable)
        self.workset_is_open = bool(workset_is_open)
        self.creator = to_text(creator)
        self.last_changed_by = to_text(last_changed_by)
        self.owner = to_text(owner)
        self.checkout_status = to_text(checkout_status)
        self.model_updates_status = to_text(model_updates_status)
        self.requesters = [to_text(r) for r in (requesters or []) if to_text(r)]
        self.is_pinned = bool(is_pinned)
        self.is_type_element = bool(is_type_element)

    @property
    def checkout_status_label(self):
        return CHECKOUT_STATUS_LABELS.get(
            self.checkout_status,
            self.checkout_status or u"Unknown",
        )

    @property
    def model_updates_status_label(self):
        return MODEL_UPDATES_STATUS_LABELS.get(
            self.model_updates_status,
            self.model_updates_status or u"Unavailable",
        )

    @property
    def workset_kind_label(self):
        return WORKSET_KIND_LABELS.get(
            self.workset_kind,
            self.workset_kind or u"Unknown",
        )

    @property
    def display_family_type(self):
        if self.family_name and self.type_name and self.family_name != self.type_name:
            return u"{0} : {1}".format(self.family_name, self.type_name)
        if self.type_name:
            return self.type_name
        if self.family_name:
            return self.family_name
        return self.element_name or u"ID {0}".format(self.element_id)

    @property
    def has_attention_flag(self):
        return (
            self.checkout_status == u"OwnedByOtherUser"
            or self.model_updates_status in (u"UpdatedInCentral", u"DeletedInCentral")
            or bool(self.requesters)
        )


class TaskDialogContent(object):
    """Structured strings ready to populate an Autodesk.Revit.UI.TaskDialog."""

    def __init__(
        self,
        title=u"Worksharing Info",
        main_instruction=u"",
        main_content=u"",
        expanded_content=u"",
        footer_text=u"",
        icon_kind=u"Information",
        full_report_text=u"",
    ):
        self.title = to_text(title)
        self.main_instruction = to_text(main_instruction)
        self.main_content = to_text(main_content)
        self.expanded_content = to_text(expanded_content)
        self.footer_text = to_text(footer_text)
        self.icon_kind = to_text(icon_kind)
        self.full_report_text = to_text(full_report_text)


# ---------------------------------------------------------------------------
# Internal Revit API Extraction Helpers
# ---------------------------------------------------------------------------

def _enum_name(value, default=u""):
    if value is None:
        return default
    raw = to_text(value).strip()
    if u"." in raw:
        raw = raw.split(u".")[-1]
    return raw or default


def _convert_model_path(model_path, db):
    if model_path is None:
        return u""
    if db is not None and hasattr(db, "ModelPathUtils"):
        try:
            converted = db.ModelPathUtils.ConvertModelPathToUserVisiblePath(model_path)
            if converted:
                return to_text(converted)
        except Exception:
            pass
    try:
        return to_text(model_path)
    except Exception:
        return u""


def _extract_basic_file_info(doc_path, db):
    """Safely extract BasicFileInfo metadata from an on-disk RVT file and dispose it."""
    result = {
        "is_central": False,
        "is_local": False,
        "is_created_local": False,
        "central_path": u"",
        "saved_version": u"",
    }
    if not doc_path or db is None or not hasattr(db, "BasicFileInfo"):
        return result
    try:
        if not os.path.isfile(doc_path):
            return result
    except Exception:
        return result

    bfi = None
    try:
        bfi = db.BasicFileInfo.Extract(doc_path)
        if bfi is not None:
            result["is_central"] = bool(getattr(bfi, "IsCentral", False))
            result["is_local"] = bool(getattr(bfi, "IsLocal", False))
            result["is_created_local"] = bool(getattr(bfi, "IsCreatedLocal", False))
            result["central_path"] = to_text(getattr(bfi, "CentralPath", u"")).strip()
            fmt = to_text(getattr(bfi, "Format", u"")).strip()
            saved = to_text(getattr(bfi, "SavedInVersion", u"")).strip()
            result["saved_version"] = fmt or saved
    except Exception:
        pass
    finally:
        if bfi is not None and hasattr(bfi, "Dispose"):
            try:
                bfi.Dispose()
            except Exception:
                pass
    return result


def _workset_to_summary(ws, active_ws_id_val=-1):
    if ws is None:
        return None
    ws_id_val = get_id_value(getattr(ws, "Id", None))
    return WorksetSummary(
        workset_id=ws_id_val,
        name=to_text(getattr(ws, "Name", u"")),
        kind=_enum_name(getattr(ws, "Kind", None), u"UserWorkset"),
        owner=to_text(getattr(ws, "Owner", u"")).strip(),
        is_editable=bool(getattr(ws, "IsEditable", False)),
        is_open=bool(getattr(ws, "IsOpen", True)),
        is_visible_by_default=bool(getattr(ws, "IsVisibleByDefault", True)),
        is_active=(ws_id_val != -1 and ws_id_val == active_ws_id_val),
    )


def _resolve_central_model_path(doc, is_cloud, bfi_info, db):
    central_path = u""
    if hasattr(doc, "GetWorksharingCentralModelPath"):
        try:
            mp = doc.GetWorksharingCentralModelPath()
            central_path = _convert_model_path(mp, db)
        except Exception:
            central_path = u""

    if not central_path and is_cloud and hasattr(doc, "GetCloudModelPath"):
        try:
            cmp_path = doc.GetCloudModelPath()
            central_path = _convert_model_path(cmp_path, db)
        except Exception:
            central_path = u""

    if not central_path and bfi_info.get("central_path"):
        central_path = bfi_info["central_path"]

    return central_path


def _is_element_type(elem, db):
    if elem is None:
        return False
    if db is not None and hasattr(db, "ElementType"):
        try:
            if isinstance(elem, db.ElementType):
                return True
        except Exception:
            pass
    return bool(getattr(elem, "IsElementType", False))


def _resolve_element_workset(doc, elem, db):
    """Resolve Workset object or fallback name for a Revit Element."""
    ws_id_val = -1
    ws = None
    ws_table = None

    if doc is not None and hasattr(doc, "GetWorksetTable"):
        try:
            ws_table = doc.GetWorksetTable()
        except Exception:
            ws_table = None

    try:
        ws_id = getattr(elem, "WorksetId", None)
    except Exception:
        ws_id = None

    if ws_id is not None:
        ws_id_val = get_id_value(ws_id)
        if ws_table is not None and ws_id_val != -1:
            try:
                ws = ws_table.GetWorkset(ws_id)
            except Exception:
                ws = None

    if ws is not None:
        return (
            ws_id_val,
            to_text(getattr(ws, "Name", u"")),
            _enum_name(getattr(ws, "Kind", None), u""),
            to_text(getattr(ws, "Owner", u"")).strip(),
            bool(getattr(ws, "IsEditable", False)),
            bool(getattr(ws, "IsOpen", True)),
        )

    # Fallback via BuiltInParameter.ELEM_PARTITION_PARAM
    if db is not None and hasattr(db, "BuiltInParameter"):
        bip = getattr(db.BuiltInParameter, "ELEM_PARTITION_PARAM", None)
        if bip is not None and hasattr(elem, "get_Parameter"):
            try:
                param = elem.get_Parameter(bip)
                if param is not None:
                    ws_name = to_text(param.AsValueString() or param.AsString()).strip()
                    if ws_id_val == -1 and hasattr(param, "AsInteger"):
                        try:
                            ws_id_val = int(param.AsInteger())
                        except Exception:
                            pass
                    if ws_name:
                        return (ws_id_val, ws_name, u"", u"", False, True)
            except Exception:
                pass

    return (ws_id_val, u"(None)", u"", u"", False, True)


# ---------------------------------------------------------------------------
# Public Collection API
# ---------------------------------------------------------------------------

def collect_document_worksharing_info(doc, app=None, db_module=None):
    """Collect document-level worksharing metadata and all User Worksets."""
    db = get_db(db_module)
    if doc is None:
        return DocumentWorksharingInfo(model_role=u"No Active Document")

    doc_title = to_text(getattr(doc, "Title", u""))
    doc_path = to_text(getattr(doc, "PathName", u""))
    is_family = bool(getattr(doc, "IsFamilyDocument", False))
    is_workshared = bool(getattr(doc, "IsWorkshared", False))
    is_detached = bool(getattr(doc, "IsDetached", False))
    is_cloud = bool(getattr(doc, "IsModelInCloud", False))

    current_user = u""
    revit_version = u""
    if app is not None:
        current_user = to_text(getattr(app, "Username", u"")).strip()
        revit_version = to_text(getattr(app, "VersionNumber", u"")).strip()
        if not revit_version:
            revit_version = to_text(getattr(app, "VersionName", u"")).strip()

    bfi_info = _extract_basic_file_info(doc_path, db)
    saved_version = bfi_info.get("saved_version", u"")
    is_central_direct = bool(is_workshared and not is_detached and not is_cloud and bfi_info.get("is_central", False))

    warnings = []
    if is_family:
        model_role = u"Family Document (Non-Workshared)"
    elif not is_workshared:
        model_role = u"Non-Workshared Project"
    elif is_detached:
        model_role = u"Detached from Central"
        warnings.append(u"Model is detached from Central. Sync status with Central is unavailable.")
    elif is_cloud:
        model_role = u"Cloud Workshared Model (ACC / BIM 360)"
    elif is_central_direct:
        model_role = u"Central Model (Opened Directly!)"
        warnings.append(
            u"You opened the Central Model directly instead of creating a local copy. "
            u"Avoid working directly in the Central file."
        )
    elif bfi_info.get("is_local") or bfi_info.get("is_created_local"):
        model_role = u"Workshared Local Model"
    elif not doc_path:
        model_role = u"Workshared Model (Not Saved Yet)"
    else:
        model_role = u"Workshared Model"

    central_model_path = u""
    active_workset = None
    user_worksets = []

    if is_workshared:
        central_model_path = _resolve_central_model_path(doc, is_cloud, bfi_info, db)

        active_ws_id_val = -1
        ws_table = None
        if hasattr(doc, "GetWorksetTable"):
            try:
                ws_table = doc.GetWorksetTable()
            except Exception:
                ws_table = None

        if ws_table is not None:
            try:
                active_ws_id = ws_table.GetActiveWorksetId()
                active_ws_id_val = get_id_value(active_ws_id)
                active_ws_obj = ws_table.GetWorkset(active_ws_id)
                active_workset = _workset_to_summary(active_ws_obj, active_ws_id_val)
            except Exception:
                active_workset = None

        if db is not None and hasattr(db, "FilteredWorksetCollector") and hasattr(db, "WorksetKind"):
            try:
                collector = db.FilteredWorksetCollector(doc).OfKind(db.WorksetKind.UserWorkset)
                raw_worksets = collector.ToWorksets() if hasattr(collector, "ToWorksets") else list(collector)
                for ws in raw_worksets:
                    summary = _workset_to_summary(ws, active_ws_id_val)
                    if summary is not None:
                        user_worksets.append(summary)
            except Exception:
                pass

        user_worksets.sort(key=lambda item: item.name.lower())

    return DocumentWorksharingInfo(
        doc_title=doc_title,
        doc_path=doc_path,
        is_family_document=is_family,
        is_workshared=is_workshared,
        is_detached=is_detached,
        is_cloud_model=is_cloud,
        is_central_opened_directly=is_central_direct,
        model_role=model_role,
        central_model_path=central_model_path,
        current_user=current_user,
        revit_version=revit_version,
        saved_version=saved_version,
        active_workset=active_workset,
        user_worksets=user_worksets,
        warnings=warnings,
    )


def collect_element_worksharing_info(doc, elem, db_module=None):
    """Collect worksharing tooltip, checkout, central sync, and workset info for one Element."""
    db = get_db(db_module)
    if doc is None or elem is None:
        return None

    elem_id = getattr(elem, "Id", None)
    elem_id_val = get_id_value(elem_id)
    is_type = _is_element_type(elem, db)
    cat_name = get_category_name(elem)
    elem_name = get_element_name(elem, db)

    elem_type = None
    if is_type:
        elem_type = elem
        type_name = elem_name
        family_name = get_family_name(None, elem, db)
    else:
        try:
            type_id = elem.GetTypeId()
        except Exception:
            type_id = None
        if not is_invalid_element_id(type_id, db):
            try:
                elem_type = doc.GetElement(type_id)
            except Exception:
                elem_type = None
        type_name = get_element_name(elem_type, db) if elem_type is not None else u""
        family_name = get_family_name(elem, elem_type, db)

    is_pinned = bool(getattr(elem, "Pinned", False))

    ws_id_val, ws_name, ws_kind, ws_owner, ws_editable, ws_open = _resolve_element_workset(doc, elem, db)

    creator = u""
    last_changed_by = u""
    owner = u""
    requesters = []
    checkout_status = u"NotOwned"
    model_updates_status = u"Unavailable"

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

        if hasattr(ws_utils, "GetModelUpdatesStatus"):
            try:
                raw_updates = ws_utils.GetModelUpdatesStatus(doc, elem_id)
                model_updates_status = _enum_name(raw_updates, u"Unavailable")
            except Exception:
                model_updates_status = u"Unavailable"

    return ElementWorksharingInfo(
        element_id=elem_id_val,
        category_name=cat_name,
        family_name=family_name,
        type_name=type_name,
        element_name=elem_name,
        workset_id=ws_id_val,
        workset_name=ws_name,
        workset_kind=ws_kind,
        workset_owner=ws_owner,
        workset_is_editable=ws_editable,
        workset_is_open=ws_open,
        creator=creator,
        last_changed_by=last_changed_by,
        owner=owner,
        checkout_status=checkout_status,
        model_updates_status=model_updates_status,
        requesters=requesters,
        is_pinned=is_pinned,
        is_type_element=is_type,
    )


def collect_selected_elements_worksharing_info(doc, uidoc, db_module=None):
    """Collect ElementWorksharingInfo for all currently selected elements in Revit."""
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

        info = collect_element_worksharing_info(doc, elem, db_module=db)
        if info is not None:
            results.append(info)

    return results


# ---------------------------------------------------------------------------
# TaskDialog & Report Formatting
# ---------------------------------------------------------------------------

def _build_footer(doc_info):
    parts = []
    if doc_info.current_user:
        parts.append(u"User: {0}".format(doc_info.current_user))
    if doc_info.is_workshared and doc_info.active_workset is not None:
        parts.append(u"Active Workset: {0}".format(doc_info.active_workset.name))
    if doc_info.revit_version:
        parts.append(u"Revit {0}".format(doc_info.revit_version))
    return u"  |  ".join(parts) if parts else u"KTool | Worksharing Info"


def _format_workset_lines(doc_info, limit=None):
    lines = []
    total = doc_info.total_workset_count
    if total == 0:
        return [u"(No user worksets found)"]

    items = doc_info.user_worksets if limit is None else doc_info.user_worksets[:limit]
    for ws in items:
        prefix = u"* [Active] " if ws.is_active else u"- "
        lines.append(
            u"{0}{1}  ({2})".format(
                prefix,
                ws.name,
                ws.status_summary(doc_info.current_user),
            )
        )
    if limit is not None and total > limit:
        lines.append(
            u"... and {0} more workset(s). Use 'Copy full report' to export all.".format(
                total - limit
            )
        )
    return lines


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


def _format_doc_context_block(doc_info):
    active_ws_text = u"(None)"
    if doc_info.active_workset is not None:
        active_ws_text = u"{0} ({1})".format(
            doc_info.active_workset.name,
            doc_info.active_workset.status_summary(doc_info.current_user),
        )
    central_text = doc_info.central_model_path or u"(None — Detached / Unsaved)"
    local_text = doc_info.doc_path or u"(Not saved yet)"

    lines = [
        u"[Document Worksharing Context]",
        u"Document:        {0}".format(doc_info.doc_title or u"(Untitled)"),
        u"Model Mode:      {0}".format(doc_info.model_role),
        u"Central Path:    {0}".format(central_text),
        u"Local Path:      {0}".format(local_text),
        u"Active Workset:  {0}".format(active_ws_text),
        u"User Worksets:   {0} total ({1} open, {2} closed, {3} editable, {4} owned by others)".format(
            doc_info.total_workset_count,
            doc_info.open_workset_count,
            doc_info.closed_workset_count,
            doc_info.editable_workset_count,
            doc_info.owned_by_others_count,
        ),
    ]
    return u"\n".join(lines)


def build_document_dialog_content(doc_info):
    """Build TaskDialogContent for Document-level Worksharing Overview."""
    footer = _build_footer(doc_info)

    if not doc_info.is_workshared:
        main_lines = [
            u"Document:        {0}".format(doc_info.doc_title or u"(Untitled)"),
            u"Model Mode:      {0}".format(doc_info.model_role),
            u"File Path:       {0}".format(doc_info.doc_path or u"(Not saved yet)"),
            u"Current User:    {0}".format(doc_info.current_user or u"(Unknown)"),
        ]
        if doc_info.revit_version:
            main_lines.append(u"Revit Version:   {0}".format(doc_info.revit_version))
        if doc_info.saved_version:
            main_lines.append(u"Saved Format:    Revit {0}".format(doc_info.saved_version))
        main_lines.append(u"")
        main_lines.append(
            u"Worksharing info (Creator, Last Changed By, Owner, Checkout Status, "
            u"Central Model, and Worksets) is only available in workshared projects."
        )
        main_content = u"\n".join(main_lines)
        return TaskDialogContent(
            title=u"Worksharing Info",
            main_instruction=u"This document is not workshared.",
            main_content=main_content,
            expanded_content=u"",
            footer_text=footer,
            icon_kind=u"Warning",
            full_report_text=u"Worksharing Info — Not Workshared\n\n{0}".format(main_content),
        )

    # Workshared document
    if doc_info.is_central_opened_directly:
        instruction = u"WARNING: Central Model Opened Directly!"
        icon_kind = u"Warning"
    elif doc_info.is_detached:
        instruction = u"Workshared Model (Detached from Central)"
        icon_kind = u"Warning"
    else:
        instruction = u"Workshared Model — {0}".format(doc_info.doc_title or u"Active Document")
        icon_kind = u"Information"

    active_ws_text = u"(None)"
    if doc_info.active_workset is not None:
        active_ws_text = u"{0} ({1})".format(
            doc_info.active_workset.name,
            doc_info.active_workset.status_summary(doc_info.current_user),
        )

    main_lines = [
        u"Document:        {0}".format(doc_info.doc_title or u"(Untitled)"),
        u"Model Mode:      {0}".format(doc_info.model_role),
        u"Central Path:    {0}".format(doc_info.central_model_path or u"(None — Detached / Unsaved)"),
        u"Local Path:      {0}".format(doc_info.doc_path or u"(Not saved yet)"),
        u"Current User:    {0}".format(doc_info.current_user or u"(Unknown)"),
    ]
    if doc_info.saved_version:
        main_lines.append(u"Saved Format:    Revit {0}".format(doc_info.saved_version))

    main_lines.extend([
        u"",
        u"Active Workset:  {0}".format(active_ws_text),
        u"User Worksets:   {0} total  |  {1} open  |  {2} closed  |  {3} editable  |  {4} owned by others".format(
            doc_info.total_workset_count,
            doc_info.open_workset_count,
            doc_info.closed_workset_count,
            doc_info.editable_workset_count,
            doc_info.owned_by_others_count,
        ),
    ])

    editable = doc_info.editable_worksets
    if editable:
        ed_names = [ws.name for ws in editable[:5]]
        suffix = u" (+{0} more)".format(len(editable) - 5) if len(editable) > 5 else u""
        main_lines.append(u"Editable by You: {0}{1}".format(u", ".join(ed_names), suffix))

    others = doc_info.owned_by_others_worksets
    if others:
        other_labels = [u"{0} ({1})".format(ws.name, ws.owner) for ws in others[:5]]
        suffix = u" (+{0} more)".format(len(others) - 5) if len(others) > 5 else u""
        main_lines.append(u"Owned by Others: {0}{1}".format(u", ".join(other_labels), suffix))

    if doc_info.warnings:
        main_lines.append(u"")
        for warn in doc_info.warnings:
            main_lines.append(u"[!] {0}".format(warn))

    main_content = u"\n".join(main_lines)

    expanded_header = u"User Worksets ({0}):".format(doc_info.total_workset_count)
    expanded_dialog = expanded_header + u"\n" + u"\n".join(
        _format_workset_lines(doc_info, limit=MAX_WORKSETS_IN_DIALOG)
    )
    expanded_full = expanded_header + u"\n" + u"\n".join(
        _format_workset_lines(doc_info, limit=None)
    )
    full_report = u"{0}\n\n{1}\n\n{2}".format(instruction, main_content, expanded_full)

    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=instruction,
        main_content=main_content,
        expanded_content=expanded_dialog,
        footer_text=footer,
        icon_kind=icon_kind,
        full_report_text=full_report,
    )


def build_element_dialog_content(doc_info, elem_info):
    """Build TaskDialogContent for a single Element's Worksharing Info."""
    if not doc_info.is_workshared:
        return build_document_dialog_content(doc_info)

    instruction = u"{0} — {1} (ID: {2})".format(
        elem_info.category_name,
        elem_info.display_family_type,
        elem_info.element_id,
    )
    icon_kind = (
        u"Warning"
        if (elem_info.has_attention_flag or doc_info.is_detached or doc_info.is_central_opened_directly)
        else u"Information"
    )

    ws_status_parts = [u"Open" if elem_info.workset_is_open else u"Closed"]
    if elem_info.workset_is_editable:
        ws_status_parts.append(u"Editable")
    elif elem_info.workset_owner:
        ws_status_parts.append(u"Owner: {0}".format(elem_info.workset_owner))
    else:
        ws_status_parts.append(u"Not Owned")

    ws_display = elem_info.workset_name or u"(None)"
    if elem_info.workset_kind:
        ws_display = u"{0} ({1})".format(ws_display, elem_info.workset_kind_label)

    req_text = u", ".join(elem_info.requesters) if elem_info.requesters else u"None"

    main_lines = [
        u"[Element Ownership & History]",
        u"Creator:          {0}".format(elem_info.creator or u"(Unknown)"),
        u"Last Changed By:  {0}".format(elem_info.last_changed_by or u"(Unknown)"),
        u"Current Owner:    {0}".format(elem_info.owner or u"(None)"),
        u"Checkout Status:  {0}".format(elem_info.checkout_status_label),
        u"Central Sync:     {0}".format(elem_info.model_updates_status_label),
        u"Edit Requests:    {0}".format(req_text),
        u"",
        u"[Workset & Element]",
        u"Workset:          {0}".format(ws_display),
        u"Workset Status:   {0}".format(u" | ".join(ws_status_parts)),
        u"Category:         {0}".format(elem_info.category_name),
        u"Family / Type:    {0}".format(elem_info.display_family_type),
        u"Pinned:           {0}".format(u"Yes" if elem_info.is_pinned else u"No"),
    ]

    if elem_info.model_updates_status == u"UpdatedInCentral":
        main_lines.append(u"")
        main_lines.append(u"[!] This element was modified in Central. Run Reload Latest before editing.")
    elif elem_info.model_updates_status == u"DeletedInCentral":
        main_lines.append(u"")
        main_lines.append(u"[!] This element was deleted in Central.")
    elif elem_info.checkout_status == u"OwnedByOtherUser":
        main_lines.append(u"")
        main_lines.append(
            u"[!] Currently borrowed/owned by '{0}'. Place an Editing Request to modify it.".format(
                elem_info.owner or u"another user"
            )
        )

    main_content = u"\n".join(main_lines)
    expanded_content = _format_doc_context_block(doc_info)
    full_report = u"{0}\n\n{1}\n\n{2}".format(instruction, main_content, expanded_content)

    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=instruction,
        main_content=main_content,
        expanded_content=expanded_content,
        footer_text=_build_footer(doc_info),
        icon_kind=icon_kind,
        full_report_text=full_report,
    )


def build_multi_element_dialog_content(doc_info, elem_infos):
    """Build TaskDialogContent summarizing Worksharing Info across multiple selected elements."""
    if not doc_info.is_workshared:
        return build_document_dialog_content(doc_info)

    if len(elem_infos) == 1:
        return build_element_dialog_content(doc_info, elem_infos[0])

    count = len(elem_infos)
    instruction = u"{0} Selected Elements — Worksharing Summary".format(count)

    any_attention = any(e.has_attention_flag for e in elem_infos)
    icon_kind = (
        u"Warning"
        if (any_attention or doc_info.is_detached or doc_info.is_central_opened_directly)
        else u"Information"
    )

    ws_summary = _format_count_buckets([e.workset_name or u"(None)" for e in elem_infos])
    checkout_summary = _format_count_buckets([e.checkout_status_label for e in elem_infos])
    owner_summary = _format_count_buckets([e.owner or u"(None)" for e in elem_infos])
    creator_summary = _format_count_buckets([e.creator or u"(Unknown)" for e in elem_infos])
    last_changed_summary = _format_count_buckets([e.last_changed_by or u"(Unknown)" for e in elem_infos])
    sync_summary = _format_count_buckets([e.model_updates_status_label for e in elem_infos])

    out_of_date = sum(
        1 for e in elem_infos if e.model_updates_status in (u"UpdatedInCentral", u"DeletedInCentral")
    )
    owned_by_others = sum(1 for e in elem_infos if e.checkout_status == u"OwnedByOtherUser")
    with_requests = sum(1 for e in elem_infos if e.requesters)

    main_lines = [
        u"Selected Elements: {0}".format(count),
        u"",
        u"Worksets:          {0}".format(ws_summary),
        u"Checkout Status:   {0}".format(checkout_summary),
        u"Current Owners:    {0}".format(owner_summary),
        u"Creators:          {0}".format(creator_summary),
        u"Last Changed By:   {0}".format(last_changed_summary),
        u"Central Sync:      {0}".format(sync_summary),
    ]

    alerts = []
    if out_of_date > 0:
        alerts.append(u"{0} element(s) out of date / deleted in Central (Reload Latest recommended).".format(out_of_date))
    if owned_by_others > 0:
        alerts.append(u"{0} element(s) currently owned by other user(s).".format(owned_by_others))
    if with_requests > 0:
        alerts.append(u"{0} element(s) have pending editing request(s).".format(with_requests))

    if alerts:
        main_lines.append(u"")
        for alert_msg in alerts:
            main_lines.append(u"[!] {0}".format(alert_msg))

    main_content = u"\n".join(main_lines)

    def _build_element_lines(limit):
        shown = elem_infos if limit is None else elem_infos[:limit]
        detail_lines = [u"[Selected Elements ({0})]".format(count)]
        for e in shown:
            detail_lines.append(
                u"- ID {0} | {1} | WS: {2} | Creator: {3} | Last: {4} | Owner: {5} | {6}".format(
                    e.element_id,
                    e.category_name,
                    e.workset_name or u"(None)",
                    e.creator or u"?",
                    e.last_changed_by or u"?",
                    e.owner or u"None",
                    e.model_updates_status_label,
                )
            )
        if limit is not None and count > limit:
            detail_lines.append(
                u"... and {0} more element(s). Use 'Copy full report' to export all.".format(
                    count - limit
                )
            )
        detail_lines.append(u"")
        detail_lines.append(_format_doc_context_block(doc_info))
        return u"\n".join(detail_lines)

    expanded_dialog = _build_element_lines(MAX_ELEMENTS_IN_DIALOG)
    expanded_full = _build_element_lines(None)
    full_report = u"{0}\n\n{1}\n\n{2}".format(instruction, main_content, expanded_full)

    return TaskDialogContent(
        title=u"Worksharing Info",
        main_instruction=instruction,
        main_content=main_content,
        expanded_content=expanded_dialog,
        footer_text=_build_footer(doc_info),
        icon_kind=icon_kind,
        full_report_text=full_report,
    )
