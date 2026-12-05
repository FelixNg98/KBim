# -*- coding: utf-8 -*-
"""Revit API selection, view navigation/zoom, and transaction-safe deletion."""

try:
    from System.Collections.Generic import List as DotNetList
except ImportError:
    DotNetList = None

try:
    from Service.revit_compat import (
        create_element_id,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        create_element_id,
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )

try:
    from Manager2D.models import DeleteResult, MODEL_SPACE_LABEL
except ImportError:
    from lib.Manager2D.models import DeleteResult, MODEL_SPACE_LABEL


_NON_ACTIVATABLE_VIEW_TYPES = set(
    (
        u"Internal",
        u"ProjectBrowser",
        u"SystemBrowser",
        u"Undefined",
        u"CostReport",
        u"LoadsReport",
        u"PresureLossReport",
        u"PanelSchedule",
        u"SystemsAnalysisReport",
    )
)


def is_valid_object(obj):
    """Return True if a Revit API object is non-None and not disposed/deleted."""
    if obj is None:
        return False
    if hasattr(obj, "IsValidObject"):
        try:
            return bool(obj.IsValidObject)
        except Exception:
            return False
    return True


def same_document(doc_a, doc_b):
    """Return True if two Revit Document references point to the same open document."""
    if doc_a is None or doc_b is None:
        return False
    if doc_a is doc_b:
        return True
    try:
        if hasattr(doc_a, "Equals") and doc_a.Equals(doc_b):
            return True
    except Exception:
        pass
    try:
        if hasattr(doc_a, "GetHashCode") and hasattr(doc_b, "GetHashCode"):
            if doc_a.GetHashCode() != doc_b.GetHashCode():
                return False
            return (
                getattr(doc_a, "Title", None) == getattr(doc_b, "Title", None)
                and getattr(doc_a, "PathName", None) == getattr(doc_b, "PathName", None)
            )
    except Exception:
        pass
    return False


def _is_activatable_view(view):
    """Return True if view is a valid, non-template Revit view that can be activated."""
    if not is_valid_object(view):
        return False
    if getattr(view, "IsTemplate", False):
        return False
    vt = getattr(view, "ViewType", None)
    if vt is not None:
        vt_name = to_text(vt)
        if "." in vt_name:
            vt_name = vt_name.split(".")[-1]
        if vt_name in _NON_ACTIVATABLE_VIEW_TYPES:
            return False
    return True


def make_element_id_list(element_ids, db_module=None):
    """Wrap element_ids in .NET List[ElementId] when available, else Python list."""
    db = get_db(db_module)
    if DotNetList is not None and db is not None and hasattr(db, "ElementId"):
        try:
            id_list = DotNetList[db.ElementId]()
            for eid in element_ids:
                if eid is not None:
                    id_list.Add(eid)
            return id_list
        except Exception:
            pass
    return [eid for eid in element_ids if eid is not None]


def _dedupe_id_values(id_values):
    """Preserve order while removing duplicate or invalid integer IDs."""
    seen = set()
    unique = []
    for val in id_values or []:
        ival = int(val)
        if ival == -1 or ival in seen:
            continue
        seen.add(ival)
        unique.append(ival)
    return unique


def _resolve_existing_elements(doc, id_values, db):
    """Resolve list of (id_val, elem_id, elem) for currently existing elements and missing count."""
    found = []
    missing_count = 0
    for id_val in _dedupe_id_values(id_values):
        try:
            eid = create_element_id(id_val, db_module=db)
            elem = doc.GetElement(eid)
        except Exception:
            elem = None
            eid = None
        if elem is None or not is_valid_object(elem):
            missing_count += 1
            continue
        found.append((id_val, getattr(elem, "Id", eid), elem))
    return found, missing_count


def select_elements(doc, uidoc, id_values, db_module=None):
    """Select valid elements in Revit UI via uidoc.Selection.SetElementIds."""
    db = get_db(db_module)
    if not is_valid_object(doc) or uidoc is None or db is None:
        return 0, len(id_values or [])

    found, missing_count = _resolve_existing_elements(doc, id_values, db)
    eids = [entry[1] for entry in found]
    uidoc.Selection.SetElementIds(make_element_id_list(eids, db_module=db))
    return len(eids), missing_count


def navigate_and_zoom(doc, uidoc, id_values, db_module=None):
    """Activate OwnerView of the target element, select it, and zoom via uidoc.ShowElements."""
    db = get_db(db_module)
    if not is_valid_object(doc) or uidoc is None or db is None:
        return False, u"Revit document or UI session is unavailable."

    found, missing_count = _resolve_existing_elements(doc, id_values, db)
    if not found:
        return False, u"Selected element(s) no longer exist in the model. Please Refresh."

    primary_id_val, primary_eid, primary_elem = found[0]
    owner_view_id = getattr(primary_elem, "OwnerViewId", None)
    has_owner_view_id = (
        owner_view_id is not None and not is_invalid_element_id(owner_view_id, db)
    )
    owner_val = get_id_value(owner_view_id) if has_owner_view_id else -1

    activatable_view = None
    view_switched = False
    view_label = MODEL_SPACE_LABEL

    if has_owner_view_id:
        raw_owner_view = None
        try:
            raw_owner_view = doc.GetElement(owner_view_id)
        except Exception:
            raw_owner_view = None

        if not _is_activatable_view(raw_owner_view):
            bad_name = (
                get_element_name(raw_owner_view, db)
                if raw_owner_view is not None
                else u"View ID {}".format(owner_val)
            )
            try:
                uidoc.Selection.SetElementIds(make_element_id_list([primary_eid], db_module=db))
            except Exception:
                pass
            return (
                False,
                u"Selected ID {}, but owner view '{}' cannot be activated (template or internal view).".format(
                    primary_id_val, bad_name
                ),
            )

        activatable_view = raw_owner_view
        view_label = get_element_name(activatable_view, db) or u"View ID {}".format(owner_val)
        try:
            current_active = getattr(uidoc, "ActiveView", None)
            current_active_id = getattr(current_active, "Id", None)
            if get_id_value(current_active_id) != get_id_value(activatable_view.Id):
                uidoc.ActiveView = activatable_view
                view_switched = True
        except Exception as ex:
            return False, u"Could not activate view '{}': {}".format(
                view_label, to_text(ex)
            )

    if has_owner_view_id:
        same_view_eids = [
            entry[1]
            for entry in found
            if get_id_value(getattr(entry[2], "OwnerViewId", None)) == owner_val
        ]
    else:
        same_view_eids = [
            entry[1]
            for entry in found
            if is_invalid_element_id(getattr(entry[2], "OwnerViewId", None), db)
        ]

    if not same_view_eids:
        same_view_eids = [primary_eid]

    other_view_count = len(found) - len(same_view_eids)
    id_list = make_element_id_list(same_view_eids, db_module=db)
    try:
        uidoc.Selection.SetElementIds(id_list)
    except Exception:
        pass

    zoom_warning = u""
    try:
        if len(same_view_eids) == 1:
            uidoc.ShowElements(same_view_eids[0])
        else:
            uidoc.ShowElements(id_list)
    except Exception as ex:
        zoom_warning = to_text(ex)

    extra_notes = []
    if other_view_count > 0:
        extra_notes.append(u"{} in other view(s)".format(other_view_count))
    if missing_count > 0:
        extra_notes.append(u"{} missing".format(missing_count))
    suffix = u" ({})".format(u", ".join(extra_notes)) if extra_notes else u""

    if activatable_view is None:
        if zoom_warning:
            return True, u"Selected {} element(s) in {}{}. Could not zoom automatically: {}".format(
                len(same_view_eids), MODEL_SPACE_LABEL, suffix, zoom_warning
            )
        return True, u"Selected and zoomed to {} element(s) in {}{}.".format(
            len(same_view_eids), MODEL_SPACE_LABEL, suffix
        )

    prefix = (
        u"Switched to view '{}'".format(view_label)
        if view_switched
        else u"In view '{}'".format(view_label)
    )
    if zoom_warning:
        return True, u"{} and selected {} element(s){}. Zoom note: {}".format(
            prefix, len(same_view_eids), suffix, zoom_warning
        )
    return True, u"{} and zoomed to {} element(s){}.".format(
        prefix, len(same_view_eids), suffix
    )


def _describe_delete_failure(elem, err_msg, db):
    """Build clear human-readable reason why an element failed to delete."""
    if getattr(elem, "Pinned", False):
        return u"Pinned element (unpin before deleting)"
    if getattr(elem, "SuperComponent", None) is not None:
        return u"Nested shared family (delete or edit the parent family instance)"
    group_id = getattr(elem, "GroupId", None)
    if group_id is not None and not is_invalid_element_id(group_id, db):
        return u"Member of a Group (delete or ungroup the parent Group)"
    return to_text(err_msg) or u"Cannot delete element"


def _is_still_present(doc, eid):
    """Return True if eid still resolves to a valid live element in doc."""
    try:
        current = doc.GetElement(eid)
    except Exception:
        return False
    return current is not None and is_valid_object(current)


def delete_elements(doc, id_values, db_module=None):
    """Delete elements inside a guarded Revit Transaction with SubTransaction safety.

    - Orders Group instances before non-groups and omits members whose parent Group
      is also selected during the initial batch call.
    - Wraps the batch ``doc.Delete`` inside a ``SubTransaction`` so any mid-batch
      exception rolls back cleanly before per-element fallback deletion.
    - Rolls back the outer ``Transaction`` when zero elements are deleted to avoid
      polluting Revit's Undo stack with empty entries.
    """
    db = get_db(db_module)
    if not is_valid_object(doc) or db is None:
        raise RuntimeError(u"Revit document is no longer valid.")
    if getattr(doc, "IsModifiable", False):
        raise RuntimeError(
            u"Revit already has an active transaction in progress. Finish the current command first."
        )
    if getattr(doc, "IsReadOnly", False):
        raise RuntimeError(u"Revit document is read-only and cannot be modified.")

    unique_ids = _dedupe_id_values(id_values)
    if not unique_ids:
        return DeleteResult(0, 0, 0, [], u"No elements selected to delete.")

    found, missing_count = _resolve_existing_elements(doc, unique_ids, db)
    if not found:
        return DeleteResult(
            requested_count=len(unique_ids),
            deleted_count=0,
            already_missing_count=missing_count,
            failed_items=[],
            summary_text=u"Selected element(s) were already deleted or missing.",
        )

    group_cls = getattr(db, "Group", None)
    selected_group_ids = set()
    for id_val, _, elem in found:
        if group_cls is not None and isinstance(elem, group_cls):
            selected_group_ids.add(id_val)

    def _sort_key(entry):
        is_group = 0 if entry[0] in selected_group_ids else 1
        return (is_group, entry[0])

    ordered_entries = sorted(found, key=_sort_key)

    # Exclude group members from the batch call when their parent Group is also selected.
    batch_eids = []
    for id_val, eid, elem in ordered_entries:
        gid = getattr(elem, "GroupId", None)
        gid_val = get_id_value(gid) if gid is not None else -1
        if gid_val != -1 and gid_val in selected_group_ids:
            continue
        batch_eids.append(eid)
    if not batch_eids:
        batch_eids = [entry[1] for entry in ordered_entries]

    tx = db.Transaction(doc, u"Delete 2D Elements")
    tx_started_status = getattr(getattr(db, "TransactionStatus", None), "Started", None)
    tx_committed_status = getattr(getattr(db, "TransactionStatus", None), "Committed", None)
    sub_cls = getattr(db, "SubTransaction", None)

    deleted_count = 0
    failed_items = []

    try:
        start_res = tx.Start()
        if tx_started_status is not None and start_res != tx_started_status:
            raise RuntimeError(u"Could not start Revit Transaction.")

        batch_succeeded = False
        if sub_cls is not None:
            batch_sub = sub_cls(doc)
            try:
                batch_sub.Start()
                doc.Delete(make_element_id_list(batch_eids, db_module=db))
                batch_sub.Commit()
                batch_succeeded = True
            except Exception:
                try:
                    if batch_sub.HasStarted():
                        batch_sub.RollBack()
                except Exception:
                    pass
                batch_succeeded = False
        else:
            try:
                doc.Delete(make_element_id_list(batch_eids, db_module=db))
                batch_succeeded = True
            except Exception:
                batch_succeeded = False

        if batch_succeeded:
            for id_val, eid, elem in ordered_entries:
                if _is_still_present(doc, eid):
                    current = doc.GetElement(eid)
                    failed_items.append(
                        (
                            id_val,
                            _describe_delete_failure(
                                current or elem, u"Element remained in model after delete", db
                            ),
                        )
                    )
                else:
                    deleted_count += 1
        else:
            for id_val, eid, _ in ordered_entries:
                try:
                    current_elem = doc.GetElement(eid)
                except Exception:
                    current_elem = None
                if current_elem is None or not is_valid_object(current_elem):
                    deleted_count += 1
                    continue

                if sub_cls is not None:
                    sub = sub_cls(doc)
                    try:
                        sub.Start()
                        doc.Delete(eid)
                        sub.Commit()
                        if _is_still_present(doc, eid):
                            failed_items.append(
                                (
                                    id_val,
                                    _describe_delete_failure(
                                        current_elem, u"Element remained in model", db
                                    ),
                                )
                            )
                        else:
                            deleted_count += 1
                    except Exception as ex:
                        try:
                            if sub.HasStarted():
                                sub.RollBack()
                        except Exception:
                            pass
                        failed_items.append(
                            (id_val, _describe_delete_failure(current_elem, ex, db))
                        )
                else:
                    try:
                        doc.Delete(eid)
                        deleted_count += 1
                    except Exception as ex:
                        failed_items.append(
                            (id_val, _describe_delete_failure(current_elem, ex, db))
                        )

        if deleted_count > 0:
            commit_res = tx.Commit()
            if tx_committed_status is not None and commit_res != tx_committed_status:
                raise RuntimeError(u"Could not commit Delete 2D Elements transaction.")
        else:
            tx.RollBack()
    except Exception:
        try:
            if hasattr(tx, "HasStarted") and tx.HasStarted():
                if tx_started_status is None or tx.GetStatus() == tx_started_status:
                    tx.RollBack()
        except Exception:
            pass
        raise

    summary = u"Deleted {} element(s)".format(deleted_count)
    if missing_count:
        summary += u" | {} already missing".format(missing_count)
    if failed_items:
        summary += u" | {} failed".format(len(failed_items))

    return DeleteResult(
        requested_count=len(unique_ids),
        deleted_count=deleted_count,
        already_missing_count=missing_count,
        failed_items=failed_items,
        summary_text=summary,
    )
