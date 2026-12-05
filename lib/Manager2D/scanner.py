# -*- coding: utf-8 -*-
"""Model scanning, View/Sheet mapping, filtering, grouping, and CSV export for 2D Element Manager."""

import io
import re

try:
    from System.Collections.Generic import List as DotNetList
except ImportError:
    DotNetList = None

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

try:
    from Manager2D.models import (
        ALL_GROUPS,
        Element2DItem,
        GROUP_ANNOTATIONS,
        GROUP_BY_CATEGORY,
        GROUP_BY_VIEW,
        GROUP_CAD_FILES,
        GROUP_DETAIL_GROUPS,
        GROUP_DETAIL_ITEMS,
        MODEL_SPACE_LABEL,
        SHEET_FILTER_ALL,
        SHEET_FILTER_MODEL_SPACE,
        SHEET_FILTER_NOT_ON_SHEET,
        SHEET_FILTER_ON_SHEET,
        TreeNodeItem,
    )
except ImportError:
    from lib.Manager2D.models import (
        ALL_GROUPS,
        Element2DItem,
        GROUP_ANNOTATIONS,
        GROUP_BY_CATEGORY,
        GROUP_BY_VIEW,
        GROUP_CAD_FILES,
        GROUP_DETAIL_GROUPS,
        GROUP_DETAIL_ITEMS,
        MODEL_SPACE_LABEL,
        SHEET_FILTER_ALL,
        SHEET_FILTER_MODEL_SPACE,
        SHEET_FILTER_NOT_ON_SHEET,
        SHEET_FILTER_ON_SHEET,
        TreeNodeItem,
    )


_VIEW_TYPE_LABELS = {
    u"FloorPlan": u"Floor Plan",
    u"CeilingPlan": u"Ceiling Plan",
    u"EngineeringPlan": u"Structural Plan",
    u"AreaPlan": u"Area Plan",
    u"DraftingView": u"Drafting View",
    u"DrawingSheet": u"Drawing Sheet",
    u"ThreeD": u"3D View",
    u"Detail": u"Detail View",
    u"Section": u"Section",
    u"Elevation": u"Elevation",
    u"Legend": u"Legend",
    u"Rendering": u"Rendering",
    u"Walkthrough": u"Walkthrough",
    u"Schedule": u"Schedule",
    u"Report": u"Report",
}

_CAMEL_RE = re.compile(r"([a-z])([A-Z])")


def format_view_type(view):
    """Return human-readable ViewType string for a Revit View."""
    if view is None:
        return MODEL_SPACE_LABEL
    vt = getattr(view, "ViewType", None)
    if vt is None:
        return u"View"
    raw = to_text(vt)
    if "." in raw:
        raw = raw.split(".")[-1]
    if raw in _VIEW_TYPE_LABELS:
        return _VIEW_TYPE_LABELS[raw]
    if not raw:
        return u"View"
    return _CAMEL_RE.sub(r"\1 \2", raw)


def _get_element_type(doc, elem, type_cache):
    """Resolve ElementType with caching by ElementId integer value."""
    if elem is None or doc is None:
        return None
    if not hasattr(elem, "GetTypeId"):
        return None
    try:
        tid = elem.GetTypeId()
    except Exception:
        return None
    tid_val = get_id_value(tid)
    if tid_val == -1:
        return None
    if tid_val in type_cache:
        return type_cache[tid_val]
    try:
        elem_type = doc.GetElement(tid)
    except Exception:
        elem_type = None
    type_cache[tid_val] = elem_type
    return elem_type


def _resolve_group_name(doc, elem, group_name_cache, db):
    """Return hosting Group name if elem belongs to a Group, else empty unicode."""
    group_id = getattr(elem, "GroupId", None)
    if group_id is None or is_invalid_element_id(group_id, db):
        return u""
    gid_val = get_id_value(group_id)
    if gid_val == -1:
        return u""
    if gid_val in group_name_cache:
        return group_name_cache[gid_val]
    gname = u""
    try:
        grp = doc.GetElement(group_id)
        if grp is not None:
            gname = get_element_name(grp, db)
    except Exception:
        gname = u""
    group_name_cache[gid_val] = gname
    return gname


def build_view_and_sheet_maps(doc, db_module=None):
    """Collect Views, ViewSheets, and Viewports using Quick Filters for O(1) lookup."""
    db = get_db(db_module)
    view_map = {}
    sheet_map = {}
    view_to_sheets_set = {}

    if doc is None or db is None:
        return view_map, sheet_map, {}

    if hasattr(db, "ViewSheet"):
        try:
            sheets = (
                db.FilteredElementCollector(doc)
                .OfClass(db.ViewSheet)
                .WhereElementIsNotElementType()
                .ToElements()
            )
            for sheet in sheets:
                sid = get_id_value(getattr(sheet, "Id", None))
                if sid == -1:
                    continue
                snum = to_text(getattr(sheet, "SheetNumber", u"")).strip()
                sname = to_text(getattr(sheet, "Name", u"")).strip()
                sheet_map[sid] = {
                    "id": sid,
                    "number": snum or u"ID {}".format(sid),
                    "name": sname,
                }
        except Exception:
            pass

    if hasattr(db, "Viewport"):
        try:
            viewports = (
                db.FilteredElementCollector(doc)
                .OfClass(db.Viewport)
                .WhereElementIsNotElementType()
                .ToElements()
            )
            for vp in viewports:
                vid = get_id_value(getattr(vp, "ViewId", None))
                sid = get_id_value(getattr(vp, "SheetId", None))
                if vid == -1 or sid == -1:
                    continue
                sheet_info = sheet_map.get(sid)
                if sheet_info is None and hasattr(doc, "GetElement"):
                    try:
                        s_elem = doc.GetElement(getattr(vp, "SheetId", None))
                        if s_elem is not None:
                            snum = to_text(getattr(s_elem, "SheetNumber", u"")).strip()
                            sheet_info = {"number": snum or u"ID {}".format(sid)}
                    except Exception:
                        sheet_info = None
                if sheet_info is not None:
                    if vid not in view_to_sheets_set:
                        view_to_sheets_set[vid] = set()
                    view_to_sheets_set[vid].add(sheet_info["number"])
        except Exception:
            pass

    if hasattr(db, "View"):
        try:
            views = (
                db.FilteredElementCollector(doc)
                .OfClass(db.View)
                .WhereElementIsNotElementType()
                .ToElements()
            )
            for v in views:
                vid = get_id_value(getattr(v, "Id", None))
                if vid != -1:
                    view_map[vid] = v
        except Exception:
            pass

    view_to_sheets = {}
    for vid, snums in view_to_sheets_set.items():
        view_to_sheets[vid] = sorted(snums)

    return view_map, sheet_map, view_to_sheets


def _collect_by_class(doc, cls_obj, db):
    """Collect non-type elements of cls_obj using Quick Filter OfClass."""
    if cls_obj is None:
        return []
    try:
        return list(
            db.FilteredElementCollector(doc)
            .OfClass(cls_obj)
            .WhereElementIsNotElementType()
            .ToElements()
        )
    except Exception:
        return []


def _collect_by_category(doc, bic, db):
    """Collect non-type elements of a single BuiltInCategory using Quick Filter OfCategory."""
    if bic is None:
        return []
    try:
        return list(
            db.FilteredElementCollector(doc)
            .OfCategory(bic)
            .WhereElementIsNotElementType()
            .ToElements()
        )
    except Exception:
        return []


def _collect_by_categories(doc, bic_list, db):
    """Collect non-type elements across multiple BuiltInCategories via ElementMulticategoryFilter."""
    valid_bics = [b for b in bic_list if b is not None]
    if not valid_bics:
        return []

    if hasattr(db, "ElementMulticategoryFilter") and hasattr(db, "BuiltInCategory"):
        try:
            if DotNetList is not None:
                try:
                    cat_arg = DotNetList[db.BuiltInCategory]()
                    for b in valid_bics:
                        cat_arg.Add(b)
                except Exception:
                    cat_arg = valid_bics
            else:
                cat_arg = valid_bics
            flt = db.ElementMulticategoryFilter(cat_arg)
            return list(
                db.FilteredElementCollector(doc)
                .WherePasses(flt)
                .WhereElementIsNotElementType()
                .ToElements()
            )
        except Exception:
            pass

    results = []
    for bic in valid_bics:
        results.extend(_collect_by_category(doc, bic, db))
    return results


def _resolve_owner_view_and_sheet(doc, elem, view_map, sheet_map, view_to_sheets, db):
    """Return (owner_view_id_val, view_type, view_name, on_sheet, sheet_number)."""
    owner_view_id = getattr(elem, "OwnerViewId", None)
    if owner_view_id is None or is_invalid_element_id(owner_view_id, db):
        return -1, MODEL_SPACE_LABEL, MODEL_SPACE_LABEL, False, u""

    owner_id_val = get_id_value(owner_view_id)
    if owner_id_val == -1:
        return -1, MODEL_SPACE_LABEL, MODEL_SPACE_LABEL, False, u""

    view = view_map.get(owner_id_val)
    if view is None and hasattr(doc, "GetElement"):
        try:
            view = doc.GetElement(owner_view_id)
            if view is not None:
                view_map[owner_id_val] = view
        except Exception:
            view = None

    if view is None:
        view_type = u"View"
        view_name = u"View ID {}".format(owner_id_val)
    else:
        view_type = format_view_type(view)
        view_name = get_element_name(view, db) or u"View ID {}".format(owner_id_val)

    if owner_id_val in sheet_map:
        return owner_id_val, view_type, view_name, True, sheet_map[owner_id_val]["number"]

    sheet_nums = view_to_sheets.get(owner_id_val)
    if sheet_nums:
        return owner_id_val, view_type, view_name, True, u", ".join(sheet_nums)

    return owner_id_val, view_type, view_name, False, u""


def _build_item(
    doc,
    elem,
    group_label,
    view_map,
    sheet_map,
    view_to_sheets,
    type_cache,
    group_name_cache,
    db,
    category_override=None,
    family_override=None,
    type_override=None,
    is_linked_cad=None,
    is_current_view_only=None,
    extra_notes=None,
):
    """Extract metadata from a Revit element into an Element2DItem."""
    elem_id = getattr(elem, "Id", None)
    elem_id_val = get_id_value(elem_id)
    elem_type = _get_element_type(doc, elem, type_cache)

    category_name = to_text(category_override) if category_override else get_category_name(elem)
    if family_override:
        family_name = to_text(family_override)
    else:
        family_name = get_family_name(elem, elem_type=elem_type, db_module=db)

    if type_override:
        type_name = to_text(type_override)
    elif elem_type is not None:
        type_name = get_element_name(elem_type, db)
    else:
        type_name = get_element_name(elem, db)

    owner_id_val, view_type, view_name, on_sheet, sheet_number = _resolve_owner_view_and_sheet(
        doc, elem, view_map, sheet_map, view_to_sheets, db
    )

    is_pinned = bool(getattr(elem, "Pinned", False))
    in_group_name = _resolve_group_name(doc, elem, group_name_cache, db)

    notes_parts = []
    if extra_notes:
        for note in extra_notes:
            nt = to_text(note).strip()
            if nt:
                notes_parts.append(nt)
    if in_group_name:
        notes_parts.append(u"In Group: {}".format(in_group_name))
    if is_pinned:
        notes_parts.append(u"Pinned")

    return Element2DItem(
        element_id=elem_id,
        element_id_value=elem_id_val,
        group=group_label,
        category=category_name,
        family_name=family_name,
        type_name=type_name,
        owner_view_id_value=owner_id_val,
        view_type=view_type,
        view_name=view_name,
        on_sheet=on_sheet,
        sheet_number=sheet_number,
        is_linked_cad=is_linked_cad,
        is_current_view_only=is_current_view_only,
        is_pinned=is_pinned,
        in_group_name=in_group_name,
        notes=u" | ".join(notes_parts),
    )


def _format_text_preview(elem):
    """Return concise single-line preview for TextNote elements."""
    raw = to_text(getattr(elem, "Text", u""))
    normalized = u" ".join(raw.split())
    if not normalized:
        return u""
    if len(normalized) > 45:
        normalized = normalized[:42] + u"..."
    return u'Text: "{}"'.format(normalized)


def scan_2d_elements(doc, db_module=None):
    """Scan active Revit document for Detail Items, Detail Groups, CAD Files, and Annotations."""
    db = get_db(db_module)
    if doc is None or db is None:
        return []

    view_map, sheet_map, view_to_sheets = build_view_and_sheet_maps(doc, db_module=db)
    type_cache = {}
    group_name_cache = {}
    seen_ids = set()
    items = []

    def _register(elem):
        eid_val = get_id_value(getattr(elem, "Id", None))
        if eid_val == -1 or eid_val in seen_ids:
            return False
        seen_ids.add(eid_val)
        return True

    bic_enum = getattr(db, "BuiltInCategory", None)

    # 1. Filled Regions FIRST (Revit assigns FilledRegion to OST_DetailComponents;
    #    collecting them first prevents double-counting under Detail Items).
    filled_regions = _collect_by_class(doc, getattr(db, "FilledRegion", None), db)
    for fr in filled_regions:
        if not _register(fr):
            continue
        fr_type = _get_element_type(doc, fr, type_cache)
        is_masking = bool(getattr(fr_type, "IsMasking", False)) if fr_type is not None else False
        fam_label = u"Masking Region" if is_masking else u"Filled Region"
        items.append(
            _build_item(
                doc,
                fr,
                GROUP_ANNOTATIONS,
                view_map,
                sheet_map,
                view_to_sheets,
                type_cache,
                group_name_cache,
                db,
                category_override=u"Filled Regions",
                family_override=fam_label,
                extra_notes=[fam_label],
            )
        )

    # 2. Detail Items (OST_DetailComponents, excluding already-seen Filled Regions)
    if bic_enum is not None:
        detail_items = _collect_by_category(
            doc, getattr(bic_enum, "OST_DetailComponents", None), db
        )
        for di in detail_items:
            if not _register(di):
                continue
            items.append(
                _build_item(
                    doc,
                    di,
                    GROUP_DETAIL_ITEMS,
                    view_map,
                    sheet_map,
                    view_to_sheets,
                    type_cache,
                    group_name_cache,
                    db,
                )
            )

    # 3. Detail Groups (OST_IOSDetailGroups + OST_IOSAttachedDetailGroups)
    if bic_enum is not None:
        group_bics = [
            getattr(bic_enum, "OST_IOSDetailGroups", None),
            getattr(bic_enum, "OST_IOSAttachedDetailGroups", None),
        ]
        detail_groups = _collect_by_categories(doc, group_bics, db)
        for dg in detail_groups:
            if not _register(dg):
                continue
            dg_id_val = get_id_value(getattr(dg, "Id", None))
            dg_name = get_element_name(dg, db)
            if dg_id_val != -1 and dg_name:
                group_name_cache[dg_id_val] = dg_name
            dg_type = _get_element_type(doc, dg, type_cache)
            cat_name = get_category_name(dg)
            fam_label = u"Attached Detail Group" if u"attached" in cat_name.lower() else u"Detail Group"
            type_label = get_element_name(dg_type, db) if dg_type is not None else dg_name
            items.append(
                _build_item(
                    doc,
                    dg,
                    GROUP_DETAIL_GROUPS,
                    view_map,
                    sheet_map,
                    view_to_sheets,
                    type_cache,
                    group_name_cache,
                    db,
                    category_override=cat_name,
                    family_override=fam_label,
                    type_override=type_label,
                )
            )

    # 4. CAD Files (ImportInstance - distinguish IsLinked vs Import & ViewSpecific)
    cad_instances = _collect_by_class(doc, getattr(db, "ImportInstance", None), db)
    for cad in cad_instances:
        if not _register(cad):
            continue
        is_linked = bool(getattr(cad, "IsLinked", False))
        cad_kind = u"CAD Link" if is_linked else u"CAD Import"
        view_specific = bool(getattr(cad, "ViewSpecific", False))
        placement_note = u"Current View Only" if view_specific else MODEL_SPACE_LABEL

        cad_type = _get_element_type(doc, cad, type_cache)
        cad_type_name = get_element_name(cad_type, db) if cad_type is not None else u""
        raw_cat_name = get_category_name(cad)
        if (not cad_type_name or cad_type_name.startswith(u"ID ")) and raw_cat_name != u"<No Category>":
            cad_type_name = raw_cat_name

        items.append(
            _build_item(
                doc,
                cad,
                GROUP_CAD_FILES,
                view_map,
                sheet_map,
                view_to_sheets,
                type_cache,
                group_name_cache,
                db,
                category_override=cad_kind,
                family_override=cad_kind,
                type_override=cad_type_name,
                is_linked_cad=is_linked,
                is_current_view_only=view_specific,
                extra_notes=[cad_kind, placement_note],
            )
        )

    # 5a. Annotations: Text Notes
    text_notes = _collect_by_class(doc, getattr(db, "TextNote", None), db)
    for tn in text_notes:
        if not _register(tn):
            continue
        preview = _format_text_preview(tn)
        items.append(
            _build_item(
                doc,
                tn,
                GROUP_ANNOTATIONS,
                view_map,
                sheet_map,
                view_to_sheets,
                type_cache,
                group_name_cache,
                db,
                category_override=u"Text Notes",
                family_override=u"Text",
                extra_notes=[preview] if preview else None,
            )
        )

    # 5b. Annotations: Dimensions & Spot Annotations (exclude internal OST_Constraints)
    if bic_enum is not None:
        dim_bics = [
            getattr(bic_enum, "OST_Dimensions", None),
            getattr(bic_enum, "OST_SpotElevations", None),
            getattr(bic_enum, "OST_SpotCoordinates", None),
            getattr(bic_enum, "OST_SpotSlopes", None),
        ]
        dimensions = _collect_by_categories(doc, dim_bics, db)
        for dim in dimensions:
            if not _register(dim):
                continue
            items.append(
                _build_item(
                    doc,
                    dim,
                    GROUP_ANNOTATIONS,
                    view_map,
                    sheet_map,
                    view_to_sheets,
                    type_cache,
                    group_name_cache,
                    db,
                )
            )

    # 5c. Annotations: Generic Annotations
    if bic_enum is not None:
        gen_annos = _collect_by_category(
            doc, getattr(bic_enum, "OST_GenericAnnotation", None), db
        )
        for ga in gen_annos:
            if not _register(ga):
                continue
            items.append(
                _build_item(
                    doc,
                    ga,
                    GROUP_ANNOTATIONS,
                    view_map,
                    sheet_map,
                    view_to_sheets,
                    type_cache,
                    group_name_cache,
                    db,
                )
            )

    # 5d. Annotations: Tags (IndependentTag + SpatialElementTag)
    for tag_cls_name in ("IndependentTag", "SpatialElementTag"):
        tags = _collect_by_class(doc, getattr(db, tag_cls_name, None), db)
        for tag in tags:
            if not _register(tag):
                continue
            items.append(
                _build_item(
                    doc,
                    tag,
                    GROUP_ANNOTATIONS,
                    view_map,
                    sheet_map,
                    view_to_sheets,
                    type_cache,
                    group_name_cache,
                    db,
                )
            )

    items.sort(
        key=lambda x: (
            x.Group,
            x.Category.lower(),
            x.FamilyName.lower(),
            x.TypeName.lower(),
            x.ElementIdValue,
        )
    )
    return items


def compute_group_counts(items):
    """Return summary counts per group and sheet placement state."""
    counts = {
        GROUP_DETAIL_ITEMS: 0,
        GROUP_DETAIL_GROUPS: 0,
        GROUP_CAD_FILES: 0,
        GROUP_ANNOTATIONS: 0,
        "total": 0,
        "on_sheet": 0,
        "not_on_sheet": 0,
        "model_space": 0,
    }
    for item in items:
        counts["total"] += 1
        if item.Group in counts:
            counts[item.Group] += 1
        if item.OnSheet:
            counts["on_sheet"] += 1
        elif item.OwnerViewIdValue == -1:
            counts["model_space"] += 1
        else:
            counts["not_on_sheet"] += 1
    return counts


def filter_2d_items(
    items,
    enabled_groups=None,
    search_text=u"",
    sheet_filter=SHEET_FILTER_ALL,
):
    """Filter scanned 2D items by group checkboxes, sheet status, and search tokens."""
    if enabled_groups is None:
        group_set = set(ALL_GROUPS)
    else:
        group_set = set(enabled_groups)

    query = to_text(search_text).strip().lower()
    tokens = [tok for tok in query.split() if tok]

    results = []
    for item in items:
        if item.Group not in group_set:
            continue

        if sheet_filter == SHEET_FILTER_ON_SHEET and not item.OnSheet:
            continue
        elif sheet_filter == SHEET_FILTER_NOT_ON_SHEET and (
            item.OnSheet or item.OwnerViewIdValue == -1
        ):
            continue
        elif sheet_filter == SHEET_FILTER_MODEL_SPACE and item.OwnerViewIdValue != -1:
            continue

        if tokens:
            matched = True
            for tok in tokens:
                if tok not in item.SearchBlob:
                    matched = False
                    break
            if not matched:
                continue

        results.append(item)

    return results


def sort_items_for_grouping(items, group_by=GROUP_BY_CATEGORY):
    """Return items sorted cleanly according to the selected grouping mode."""
    if group_by == GROUP_BY_VIEW:
        return sorted(
            items,
            key=lambda x: (
                x.ViewType.lower(),
                x.ViewName.lower(),
                x.Category.lower(),
                x.FamilyName.lower(),
                x.TypeName.lower(),
                x.ElementIdValue,
            ),
        )
    return sorted(
        items,
        key=lambda x: (
            x.Category.lower(),
            x.FamilyName.lower(),
            x.TypeName.lower(),
            x.ViewName.lower(),
            x.ElementIdValue,
        ),
    )


def build_tree_nodes(items, group_by=GROUP_BY_CATEGORY):
    """Build hierarchical TreeNodeItem list for TreeView display."""
    if group_by == GROUP_BY_VIEW:
        return _build_view_tree(items)
    return _build_category_tree(items)


def _build_category_tree(items):
    """Group items by Category > Family > Type > Instances."""
    cat_nodes = {}
    ordered_cats = []

    for item in sort_items_for_grouping(items, GROUP_BY_CATEGORY):
        cat_key = item.Category
        if cat_key not in cat_nodes:
            cat_node = TreeNodeItem(
                title=cat_key,
                subtitle=item.Group,
                node_kind=u"branch",
                is_expanded=True,
            )
            cat_nodes[cat_key] = (cat_node, {})
            ordered_cats.append(cat_node)

        cat_node, fam_map = cat_nodes[cat_key]
        fam_key = item.FamilyName
        if fam_key not in fam_map:
            fam_node = TreeNodeItem(
                title=fam_key,
                node_kind=u"branch",
                is_expanded=False,
            )
            cat_node.add_child(fam_node)
            fam_map[fam_key] = (fam_node, {})

        fam_node, type_map = fam_map[fam_key]
        type_key = item.TypeName
        if type_key not in type_map:
            type_node = TreeNodeItem(
                title=type_key,
                node_kind=u"branch",
                is_expanded=False,
            )
            fam_node.add_child(type_node)
            type_map[type_key] = type_node

        type_node = type_map[type_key]
        if item.OnSheet:
            sub = u"View: {}  [Sheet: {}]".format(item.ViewName, item.SheetNumber)
        else:
            sub = u"View: {}  [{}]".format(item.ViewName, item.SheetStatus)
        if item.Notes:
            sub = u"{}  |  {}".format(sub, item.Notes)

        leaf = TreeNodeItem(
            title=u"ID {}".format(item.ElementIdText),
            subtitle=sub,
            node_kind=u"leaf",
            item=item,
        )
        type_node.add_child(leaf)

    for cat_node in ordered_cats:
        cat_node.recalculate_count()
    return ordered_cats


def _build_view_tree(items):
    """Group items by View Type > View Name > Elements."""
    vt_nodes = {}
    ordered_vts = []

    for item in sort_items_for_grouping(items, GROUP_BY_VIEW):
        vt_key = item.ViewType
        if vt_key not in vt_nodes:
            vt_node = TreeNodeItem(
                title=vt_key,
                node_kind=u"branch",
                is_expanded=True,
            )
            vt_nodes[vt_key] = (vt_node, {})
            ordered_vts.append(vt_node)

        vt_node, view_map = vt_nodes[vt_key]
        view_key = (item.OwnerViewIdValue, item.ViewName)
        if view_key not in view_map:
            if item.OnSheet:
                view_sub = u"[Sheet: {}]".format(item.SheetNumber)
            elif item.OwnerViewIdValue == -1:
                view_sub = u"[{}]".format(MODEL_SPACE_LABEL)
            else:
                view_sub = u"[Not on Sheet]"

            view_node = TreeNodeItem(
                title=item.ViewName,
                subtitle=view_sub,
                node_kind=u"branch",
                is_expanded=False,
            )
            vt_node.add_child(view_node)
            view_map[view_key] = view_node

        view_node = view_map[view_key]
        leaf_title = u"[ID {}] {} : {}".format(
            item.ElementIdText, item.FamilyName, item.TypeName
        )
        leaf_sub = item.Category
        if item.Notes:
            leaf_sub = u"{}  |  {}".format(leaf_sub, item.Notes)

        leaf = TreeNodeItem(
            title=leaf_title,
            subtitle=leaf_sub,
            node_kind=u"leaf",
            item=item,
        )
        view_node.add_child(leaf)

    for vt_node in ordered_vts:
        vt_node.recalculate_count()
    return ordered_vts


def _csv_escape(value):
    """Escape a single CSV cell per RFC 4180."""
    text = to_text(value)
    if u'"' in text:
        text = text.replace(u'"', u'""')
    if any(ch in text for ch in (u",", u'"', u"\n", u"\r")):
        return u'"{}"'.format(text)
    return text


def export_items_to_csv(items, file_path):
    """Export Element2DItem rows to a UTF-8 BOM CSV file compatible with Excel & IronPython 2.7."""
    headers = [
        u"ElementId",
        u"Group",
        u"Category",
        u"Family Name",
        u"Type Name",
        u"View Type",
        u"View Name",
        u"On Sheet",
        u"Sheet Number",
        u"Notes",
    ]
    lines = [u",".join([_csv_escape(h) for h in headers])]
    exported = 0
    for item in items:
        row = [
            item.ElementIdText,
            item.Group,
            item.Category,
            item.FamilyName,
            item.TypeName,
            item.ViewType,
            item.ViewName,
            u"Yes" if item.OnSheet else u"No",
            item.SheetNumber,
            item.Notes,
        ]
        lines.append(u",".join([_csv_escape(cell) for cell in row]))
        exported += 1

    payload = (u"\r\n".join(lines) + u"\r\n").encode("utf-8")
    with io.open(file_path, "wb") as handle:
        handle.write(b"\xef\xbb\xbf")
        handle.write(payload)
    return exported
