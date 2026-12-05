# -*- coding: utf-8 -*-
"""Revit API selection, view navigation/zoom, and transaction-safe deletion for 2D Element Manager."""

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
    """Preserve order while removing duplicate integer IDs."""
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
    owner_view = None
    view_switched = False
    view_label = MODEL_SPACE_LABEL

    if owner_view_id is not None and not is_invalid_element_id(owner_view_id, db):
        try:
            owner_view = doc.GetElement(owner_view_id)
        except Exception:
            owner_view = None

        if is_valid_object(owner_view) and not getattr(owner_view, "IsTemplate", False):
            view_label = get_element_name(owner_view, db) or u"View ID {}".format(
                get_id_value(owner_view_id)
            )
            try:
                current_active = getattr(uidoc, "ActiveView", None)
                current_active_id = getattr(current_active, "Id", None)
                if get_id_value(current_active_id) != get_id_value(owner_view.Id):
                    uidoc.ActiveView = owner_view
                    view_switched = True
            except Exception as ex:
                return False, u"Could not activate view '{}': {}".format(
                    view_label, to_text(ex)
                )

    owner_val = get_id_value(owner_view_id) if owner_view_id is not None else -1
    if owner_val != -1:
        same_view_eids = [
            entry[1]
            for entry in found
            if get_id_value(getattr(entry[2], "OwnerViewId", None)) == owner_val
        ]
    else:
        same_view_eids = [primary_eid]

    if not same_view_eids:
        same_view_eids = [primary_eid]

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

    if owner_view is None:
        if zoom_warning:
            return True, u"Selected ID {} ({}). Could not zoom automatically: {}".format(
                primary_id_val, MODEL_SPACE_LABEL, zoom_warning
            )
        return True, u"Selected and zoomed to ID {} ({}).".format(
            primary_id_val, MODEL_SPACE_LABEL
        )

    prefix = u"Switched to view '{}'".format(view_label) if view_switched else u"In view '{}'".format(view_label)
    if zoom_warning:
        return True, u"{} and selected {} element(s). Zoom note: {}".format(
            prefix, len(same_view_eids), zoom_warning
        )
    if missing_count > 0:
        return True, u"{} and zoomed to {} element(s) ({} missing).".format(
            prefix, len(same_view_eids), missing_count
        )
    return True, u"{} and zoomed to {} element(s).".format(prefix, len(same_view_eids))


def _describe_delete_failure(elem, err_msg, db):
    """Build clear human-readable reason why an element failed to delete."""
    if getattr(elem, "Pinned", False):
        return u"Pinned element (unpin before deleting)"
    group_id = getattr(elem, "GroupId", None)
    if group_id is not None and not is_invalid_element_id(group_id, db):
        return u"Member of a Group (delete or ungroup the parent Group)"
    return to_text(err_msg) or u"Cannot delete element"


def delete_elements(doc, id_values, db_module=None):
    """Delete elements inside a guarded Revit Transaction with SubTransaction fallback."""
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

    # Delete Groups before non-Group elements so group members do not trigger avoidable conflicts.
    group_cls = getattr(db, "Group", None)

    def _sort_key(entry):
        _, _, elem = entry
        is_group = 0 if (group_cls is not None and isinstance(elem, group_cls)) else 1
        return (is_group, entry[0])

    ordered_entries = sorted(found, key=_sort_key)
    ordered_eids = [entry[1] for entry in ordered_entries]

    tx = db.Transaction(doc, u"Delete 2D Elements")
    tx_started_status = getattr(getattr(db, "TransactionStatus", None), "Started", None)
    tx_committed_status = getattr(getattr(db, "TransactionStatus", None), "Committed", None)

    deleted_count = 0
    failed_items = []

    try:
        start_res = tx.Start()
        if tx_started_status is not None and start_res != tx_started_status:
            raise RuntimeError(u"Could not start Revit Transaction.")

        batch_succeeded = False
        try:
            doc.Delete(make_element_id_list(ordered_eids, db_module=db))
            deleted_count = len(ordered_entries)
            batch_succeeded = True
        except Exception:
            batch_succeeded = False

        if not batch_succeeded:
            sub_cls = getattr(db, "SubTransaction", None)
            for id_val, eid, elem in ordered_entries:
                # Element may have already been removed as a dependent/member of a deleted Group.
                current_elem = None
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

        commit_res = tx.Commit()
        if tx_committed_status is not None and commit_res != tx_committed_status:
            raise RuntimeError(u"Could not commit Delete 2D Elements transaction.")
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
