# -*- coding: utf-8 -*-
"""Model scanning, View/Sheet mapping, filtering, grouping, and streaming CSV export."""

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
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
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
_MODEL_SPACE_LOWER = MODEL_SPACE_LABEL.lower()
_MODEL_SPACE_VIEW_META = (
    -1,
    MODEL_SPACE_LABEL,
    MODEL_SPACE_LABEL,
    False,
    u"",
    MODEL_SPACE_LABEL,
    MODEL_SPACE_LABEL,
    _MODEL_SPACE_LOWER,
    _MODEL_SPACE_LOWER,
    _MODEL_SPACE_LOWER,
)
_GROUP_LOWER_MAP = {
    GROUP_DETAIL_ITEMS: GROUP_DETAIL_ITEMS.lower(),
    GROUP_DETAIL_GROUPS: GROUP_DETAIL_GROUPS.lower(),
    GROUP_CAD_FILES: GROUP_CAD_FILES.lower(),
    GROUP_ANNOTATIONS: GROUP_ANNOTATIONS.lower(),
}
_CSV_CHUNK_SIZE = 512


def _make_fast_id_getter(db):
    """Return a fast ElementId -> int accessor tailored to Revit 2024+ (.Value) vs <=2023."""
    eid_cls = getattr(db, "ElementId", None) if db is not None else None
    sample = getattr(eid_cls, "InvalidElementId", None) if eid_cls is not None else None
    if sample is not None and hasattr(sample, "Value"):
        def _fast_val(eid):
            if eid is None:
                return -1
            try:
                return int(eid.Value)
            except Exception:
                return get_id_value(eid)
        return _fast_val
    if sample is not None and hasattr(sample, "IntegerValue"):
        def _fast_int_val(eid):
            if eid is None:
                return -1
            try:
                return int(eid.IntegerValue)
            except Exception:
                return get_id_value(eid)
        return _fast_int_val
    return get_id_value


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
    label = _VIEW_TYPE_LABELS.get(raw)
    if label is not None:
        return label
    if not raw:
        return u"View"
    return _CAMEL_RE.sub(r"\1 \2", raw)


def _format_sheet_view_name(sheet_number, sheet_name):
    """Format ViewSheet display name as 'Number - Name' to avoid duplicate title ambiguity."""
    num = to_text(sheet_number).strip()
    name = to_text(sheet_name).strip()
    if num and name:
        if name.startswith(num + u" - ") or name == num:
            return name
        return u"{} - {}".format(num, name)
    return num or name


def _get_element_type(doc, elem, type_cache, id_val_fn):
    """Resolve (type_id_val, ElementType) with caching by ElementId integer value."""
    if elem is None or doc is None or not hasattr(elem, "GetTypeId"):
        return -1, None
    try:
        tid = elem.GetTypeId()
    except Exception:
        return -1, None
    tid_val = id_val_fn(tid)
    if tid_val == -1:
        return -1, None
    if tid_val in type_cache:
        return tid_val, type_cache[tid_val]
    try:
        elem_type = doc.GetElement(tid)
    except Exception:
        elem_type = None
    type_cache[tid_val] = elem_type
    return tid_val, elem_type


def _resolve_group_name(doc, elem, group_name_cache, db, id_val_fn):
    """Return hosting Group name if elem belongs to a Group, else empty unicode."""
    group_id = getattr(elem, "GroupId", None)
    if group_id is None:
        return u""
    gid_val = id_val_fn(group_id)
    if gid_val == -1:
        return u""
    cached = group_name_cache.get(gid_val)
    if cached is not None:
        return cached
    gname = u""
    try:
        grp = doc.GetElement(group_id)
        if grp is not None:
            gname = get_element_name(grp, db)
    except Exception:
        gname = u""
    group_name_cache[gid_val] = gname
    return gname


def _get_import_symbol_name(elem, db):
    """Read BuiltInParameter.IMPORT_SYMBOL_NAME safely for legacy CAD imports."""
    bip = getattr(db, "BuiltInParameter", None)
    if bip is None or not hasattr(bip, "IMPORT_SYMBOL_NAME"):
        return u""
    if not hasattr(elem, "get_Parameter"):
        return u""
    try:
        param = elem.get_Parameter(bip.IMPORT_SYMBOL_NAME)
        if param is not None:
            val = param.AsString() or param.AsValueString()
            if val:
                return to_text(val).strip()
    except Exception:
        pass
    return u""


def build_view_and_sheet_maps(doc, db_module=None):
    """Collect Views, ViewSheets, and Viewports using minimal Quick Filter queries."""
    db = get_db(db_module)
    view_map = {}
    sheet_map = {}
    view_to_sheets_set = {}

    if doc is None or db is None:
        return view_map, sheet_map, {}

    id_val_fn = _make_fast_id_getter(db)
    view_cls = getattr(db, "View", None)
    view_sheet_cls = getattr(db, "ViewSheet", None)

    def _record_sheet(sheet, sid):
        snum = to_text(getattr(sheet, "SheetNumber", u"")).strip()
        sname = get_element_name(sheet, db).strip()
        sheet_map[sid] = {
            "id": sid,
            "number": snum or u"ID {}".format(sid),
            "name": sname,
        }

    # In Revit API, ViewSheet subclasses View: a single OfClass(View) query covers both.
    sheets_covered_by_views = False
    if view_cls is not None:
        if view_sheet_cls is not None:
            try:
                sheets_covered_by_views = issubclass(view_sheet_cls, view_cls)
            except TypeError:
                sheets_covered_by_views = False
        try:
            views = (
                db.FilteredElementCollector(doc)
                .OfClass(view_cls)
                .WhereElementIsNotElementType()
                .ToElements()
            )
            for v in views:
                vid = id_val_fn(getattr(v, "Id", None))
                if vid == -1:
                    continue
                view_map[vid] = v
                if view_sheet_cls is not None and isinstance(v, view_sheet_cls):
                    _record_sheet(v, vid)
        except Exception:
            sheets_covered_by_views = False

    if view_sheet_cls is not None and not sheets_covered_by_views:
        try:
            sheets = (
                db.FilteredElementCollector(doc)
                .OfClass(view_sheet_cls)
                .WhereElementIsNotElementType()
                .ToElements()
            )
            for sheet in sheets:
                sid = id_val_fn(getattr(sheet, "Id", None))
                if sid == -1:
                    continue
                view_map[sid] = sheet
                _record_sheet(sheet, sid)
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
                vid = id_val_fn(getattr(vp, "ViewId", None))
                sid = id_val_fn(getattr(vp, "SheetId", None))
                if vid == -1 or sid == -1:
                    continue
                sheet_info = sheet_map.get(sid)
                if sheet_info is None and hasattr(doc, "GetElement"):
                    try:
                        s_elem = doc.GetElement(getattr(vp, "SheetId", None))
                        if s_elem is not None:
                            _record_sheet(s_elem, sid)
                            sheet_info = sheet_map.get(sid)
                    except Exception:
                        sheet_info = None
                if sheet_info is not None:
                    s_set = view_to_sheets_set.get(vid)
                    if s_set is None:
                        s_set = set()
                        view_to_sheets_set[vid] = s_set
                    s_set.add(sheet_info["number"])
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


def _get_view_meta(doc, owner_view_id, view_map, sheet_map, view_to_sheets, view_meta_cache, db, id_val_fn):
    """Resolve and cache per-view metadata tuple to avoid repeating COM calls per instance."""
    if owner_view_id is None:
        return _MODEL_SPACE_VIEW_META
    owner_id_val = id_val_fn(owner_view_id)
    if owner_id_val == -1:
        return _MODEL_SPACE_VIEW_META

    cached = view_meta_cache.get(owner_id_val)
    if cached is not None:
        return cached

    view = view_map.get(owner_id_val)
    if view is None and hasattr(doc, "GetElement"):
        try:
            view = doc.GetElement(owner_view_id)
            if view is not None:
                view_map[owner_id_val] = view
        except Exception:
            view = None

    sheet_info = sheet_map.get(owner_id_val)
    if sheet_info is not None:
        view_type = format_view_type(view) if view is not None else u"Drawing Sheet"
        view_name = _format_sheet_view_name(sheet_info["number"], sheet_info["name"])
        on_sheet = True
        sheet_number = sheet_info["number"]
    else:
        if view is None:
            view_type = u"View"
            view_name = u"View ID {}".format(owner_id_val)
        else:
            view_type = format_view_type(view)
            view_name = get_element_name(view, db) or u"View ID {}".format(owner_id_val)

        sheet_nums = view_to_sheets.get(owner_id_val)
        if sheet_nums:
            on_sheet = True
            sheet_number = u", ".join(sheet_nums)
        else:
            on_sheet = False
            sheet_number = u""

    if on_sheet and sheet_number:
        sheet_status = sheet_number
        view_group_key = u"{} \u2014 {}  [Sheet: {}]".format(view_type, view_name, sheet_number)
    else:
        sheet_status = u"Not on Sheet"
        view_group_key = u"{} \u2014 {}  [Not on Sheet]".format(view_type, view_name)

    vt_lower = view_type.lower()
    vn_lower = view_name.lower()
    sheet_status_lower = sheet_status.lower()
    if on_sheet and sheet_number:
        view_search_lower = u"{} {} {}".format(vt_lower, vn_lower, sheet_status_lower)
    else:
        view_search_lower = u"{} {} not on sheet".format(vt_lower, vn_lower)

    meta = (
        owner_id_val,
        view_type,
        view_name,
        on_sheet,
        sheet_number,
        sheet_status,
        view_group_key,
        vt_lower,
        vn_lower,
        view_search_lower,
    )
    view_meta_cache[owner_id_val] = meta
    return meta


def _get_type_meta(
    elem,
    tid_val,
    elem_type,
    type_meta_cache,
    db,
    category_override=None,
    family_override=None,
    type_override=None,
):
    """Resolve and cache (category, family, type, cat_lower, fam_lower, type_lower) per ElementType."""
    cache_key = None
    if tid_val != -1 and type_override is None:
        cache_key = (tid_val, category_override, family_override)
        cached = type_meta_cache.get(cache_key)
        if cached is not None:
            return cached

    category_name = to_text(category_override) if category_override else get_category_name(elem)
    if not category_name:
        category_name = u"<No Category>"

    if family_override:
        family_name = to_text(family_override)
    else:
        family_name = get_family_name(elem, elem_type=elem_type, db_module=db) or category_name

    if type_override:
        type_name = to_text(type_override)
    elif elem_type is not None:
        type_name = get_element_name(elem_type, db) or u"<No Type>"
    else:
        type_name = get_element_name(elem, db) or u"<No Type>"

    cat_lower = category_name.lower()
    fam_lower = family_name.lower()
    type_lower = type_name.lower()
    meta = (
        category_name,
        family_name,
        type_name,
        cat_lower,
        fam_lower,
        type_lower,
        u"{} {} {}".format(cat_lower, fam_lower, type_lower),
    )
    if cache_key is not None:
        type_meta_cache[cache_key] = meta
    return meta


def _is_masking_filled_region(fr, fr_type):
    """Distinguish true Masking Region from opaque Filled Region.

    In Revit API, ``FilledRegion.IsMasking`` (instance) identifies whether the
    placed element is a Masking Region, whereas ``FilledRegionType.IsMasking``
    also returns True for regular Filled Regions with an opaque background.
    """
    if hasattr(fr, "IsMasking"):
        try:
            return bool(fr.IsMasking)
        except Exception:
            pass
    if fr_type is not None and hasattr(fr_type, "IsMasking"):
        try:
            return bool(fr_type.IsMasking)
        except Exception:
            pass
    return False


def _format_text_preview(elem):
    """Return concise single-line preview for TextNote elements."""
    raw = to_text(getattr(elem, "Text", u""))
    if not raw:
        return u""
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

    id_val_fn = _make_fast_id_getter(db)
    view_map, sheet_map, view_to_sheets = build_view_and_sheet_maps(doc, db_module=db)
    type_cache = {}
    type_meta_cache = {}
    view_meta_cache = {}
    group_name_cache = {}
    search_prefix_cache = {}
    seen_ids = set()
    items = []

    def _append_item(
        elem,
        elem_id,
        elem_id_val,
        group_label,
        tid_val,
        elem_type,
        category_override=None,
        family_override=None,
        type_override=None,
        is_linked_cad=None,
        is_current_view_only=None,
        extra_notes=None,
        check_super_component=False,
    ):
        (
            category_name,
            family_name,
            type_name,
            cat_lower,
            fam_lower,
            type_lower,
            type_search_lower,
        ) = _get_type_meta(
            elem,
            tid_val,
            elem_type,
            type_meta_cache,
            db,
            category_override=category_override,
            family_override=family_override,
            type_override=type_override,
        )

        (
            owner_id_val,
            view_type,
            view_name,
            on_sheet,
            sheet_number,
            sheet_status,
            view_group_key,
            vt_lower,
            vn_lower,
            view_search_lower,
        ) = _get_view_meta(
            doc,
            getattr(elem, "OwnerViewId", None),
            view_map,
            sheet_map,
            view_to_sheets,
            view_meta_cache,
            db,
            id_val_fn,
        )

        is_pinned = bool(getattr(elem, "Pinned", False))
        in_group_name = _resolve_group_name(doc, elem, group_name_cache, db, id_val_fn)
        is_nested = (
            getattr(elem, "SuperComponent", None) is not None
            if check_super_component
            else False
        )

        notes_parts = []
        if extra_notes:
            for note in extra_notes:
                if note:
                    nt = to_text(note).strip()
                    if nt:
                        notes_parts.append(nt)
        if in_group_name:
            notes_parts.append(u"In Group: {}".format(in_group_name))
        if is_nested:
            notes_parts.append(u"Nested")
        if is_pinned:
            notes_parts.append(u"Pinned")

        prefix_key = (group_label, type_search_lower, owner_id_val)
        search_prefix = search_prefix_cache.get(prefix_key)
        if search_prefix is None:
            grp_lower = _GROUP_LOWER_MAP.get(group_label, group_label.lower())
            search_prefix = u"{} {} {}".format(grp_lower, type_search_lower, view_search_lower)
            search_prefix_cache[prefix_key] = search_prefix

        items.append(
            Element2DItem(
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
                is_nested=is_nested,
                notes=u" | ".join(notes_parts) if notes_parts else u"",
                sheet_status=sheet_status,
                view_group_key=view_group_key,
                cat_lower=cat_lower,
                fam_lower=fam_lower,
                type_lower=type_lower,
                view_type_lower=vt_lower,
                view_name_lower=vn_lower,
                search_prefix_lower=search_prefix,
            )
        )

    bic_enum = getattr(db, "BuiltInCategory", None)

    # 1. Detail Groups FIRST (pre-populates group_name_cache so group members skip doc.GetElement).
    if bic_enum is not None:
        group_bics = [
            getattr(bic_enum, "OST_IOSDetailGroups", None),
            getattr(bic_enum, "OST_IOSAttachedDetailGroups", None),
        ]
        for dg in _collect_by_categories(doc, group_bics, db):
            eid = getattr(dg, "Id", None)
            eid_val = id_val_fn(eid)
            if eid_val == -1 or eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            dg_name = get_element_name(dg, db)
            if dg_name:
                group_name_cache[eid_val] = dg_name
            tid_val, dg_type = _get_element_type(doc, dg, type_cache, id_val_fn)
            cat_name = get_category_name(dg)
            fam_label = (
                u"Attached Detail Group"
                if u"attached" in cat_name.lower()
                else u"Detail Group"
            )
            type_label = get_element_name(dg_type, db) if dg_type is not None else dg_name
            _append_item(
                dg,
                eid,
                eid_val,
                GROUP_DETAIL_GROUPS,
                tid_val,
                dg_type,
                category_override=cat_name,
                family_override=fam_label,
                type_override=type_label,
            )

    # 2. Filled Regions BEFORE OST_DetailComponents (Revit assigns FilledRegion to OST_DetailComponents;
    #    recording them in seen_ids first prevents double-counting under Detail Items).
    for fr in _collect_by_class(doc, getattr(db, "FilledRegion", None), db):
        eid = getattr(fr, "Id", None)
        eid_val = id_val_fn(eid)
        if eid_val == -1 or eid_val in seen_ids:
            continue
        seen_ids.add(eid_val)

        tid_val, fr_type = _get_element_type(doc, fr, type_cache, id_val_fn)
        is_masking = _is_masking_filled_region(fr, fr_type)
        fam_label = u"Masking Region" if is_masking else u"Filled Region"
        _append_item(
            fr,
            eid,
            eid_val,
            GROUP_ANNOTATIONS,
            tid_val,
            fr_type,
            category_override=u"Filled Regions",
            family_override=fam_label,
            extra_notes=(fam_label,),
        )

    # 3. Detail Items (OST_DetailComponents, excluding already-seen Filled Regions)
    if bic_enum is not None:
        for di in _collect_by_category(
            doc, getattr(bic_enum, "OST_DetailComponents", None), db
        ):
            eid = getattr(di, "Id", None)
            eid_val = id_val_fn(eid)
            if eid_val == -1 or eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            tid_val, di_type = _get_element_type(doc, di, type_cache, id_val_fn)
            _append_item(
                di,
                eid,
                eid_val,
                GROUP_DETAIL_ITEMS,
                tid_val,
                di_type,
                check_super_component=True,
            )

    # 4. CAD Files (ImportInstance — distinguish IsLinked vs Import & ViewSpecific)
    for cad in _collect_by_class(doc, getattr(db, "ImportInstance", None), db):
        eid = getattr(cad, "Id", None)
        eid_val = id_val_fn(eid)
        if eid_val == -1 or eid_val in seen_ids:
            continue
        seen_ids.add(eid_val)

        is_linked = bool(getattr(cad, "IsLinked", False))
        cad_kind = u"CAD Link" if is_linked else u"CAD Import"
        owner_id_val = id_val_fn(getattr(cad, "OwnerViewId", None))
        view_specific = bool(getattr(cad, "ViewSpecific", False)) or (owner_id_val != -1)
        placement_note = u"Current View Only" if view_specific else MODEL_SPACE_LABEL

        tid_val, cad_type = _get_element_type(doc, cad, type_cache, id_val_fn)
        cad_type_name = get_element_name(cad_type, db) if cad_type is not None else u""
        if not cad_type_name or cad_type_name.startswith(u"ID "):
            sym_name = _get_import_symbol_name(cad, db)
            if sym_name:
                cad_type_name = sym_name
        if not cad_type_name or cad_type_name.startswith(u"ID "):
            raw_cat_name = get_category_name(cad)
            if raw_cat_name != u"<No Category>":
                cad_type_name = raw_cat_name

        _append_item(
            cad,
            eid,
            eid_val,
            GROUP_CAD_FILES,
            tid_val,
            cad_type,
            category_override=cad_kind,
            family_override=cad_kind,
            type_override=cad_type_name,
            is_linked_cad=is_linked,
            is_current_view_only=view_specific,
            extra_notes=(cad_kind, placement_note),
        )

    # 5a. Annotations: Text Notes
    for tn in _collect_by_class(doc, getattr(db, "TextNote", None), db):
        eid = getattr(tn, "Id", None)
        eid_val = id_val_fn(eid)
        if eid_val == -1 or eid_val in seen_ids:
            continue
        seen_ids.add(eid_val)

        tid_val, tn_type = _get_element_type(doc, tn, type_cache, id_val_fn)
        preview = _format_text_preview(tn)
        _append_item(
            tn,
            eid,
            eid_val,
            GROUP_ANNOTATIONS,
            tid_val,
            tn_type,
            category_override=u"Text Notes",
            family_override=u"Text",
            extra_notes=(preview,) if preview else None,
        )

    # 5b. Annotations: Dimensions & Spot Annotations (exclude internal OST_Constraints)
    if bic_enum is not None:
        dim_bics = [
            getattr(bic_enum, "OST_Dimensions", None),
            getattr(bic_enum, "OST_SpotElevations", None),
            getattr(bic_enum, "OST_SpotCoordinates", None),
            getattr(bic_enum, "OST_SpotSlopes", None),
        ]
        for dim in _collect_by_categories(doc, dim_bics, db):
            eid = getattr(dim, "Id", None)
            eid_val = id_val_fn(eid)
            if eid_val == -1 or eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            tid_val, dim_type = _get_element_type(doc, dim, type_cache, id_val_fn)
            _append_item(
                dim,
                eid,
                eid_val,
                GROUP_ANNOTATIONS,
                tid_val,
                dim_type,
            )

    # 5c. Annotations: Generic Annotations
    if bic_enum is not None:
        for ga in _collect_by_category(
            doc, getattr(bic_enum, "OST_GenericAnnotation", None), db
        ):
            eid = getattr(ga, "Id", None)
            eid_val = id_val_fn(eid)
            if eid_val == -1 or eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            tid_val, ga_type = _get_element_type(doc, ga, type_cache, id_val_fn)
            _append_item(
                ga,
                eid,
                eid_val,
                GROUP_ANNOTATIONS,
                tid_val,
                ga_type,
                check_super_component=True,
            )

    # 5d. Annotations: Tags (IndependentTag + SpatialElementTag)
    for tag_cls_name in ("IndependentTag", "SpatialElementTag"):
        for tag in _collect_by_class(doc, getattr(db, tag_cls_name, None), db):
            eid = getattr(tag, "Id", None)
            eid_val = id_val_fn(eid)
            if eid_val == -1 or eid_val in seen_ids:
                continue
            seen_ids.add(eid_val)

            tid_val, tag_type = _get_element_type(doc, tag, type_cache, id_val_fn)
            is_orphaned = bool(getattr(tag, "IsOrphaned", False))
            _append_item(
                tag,
                eid,
                eid_val,
                GROUP_ANNOTATIONS,
                tid_val,
                tag_type,
                extra_notes=(u"Orphaned",) if is_orphaned else None,
            )

    items.sort(
        key=lambda x: (
            x.Group,
            x._cat_lower,
            x._fam_lower,
            x._type_lower,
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
        "total": len(items),
        "on_sheet": 0,
        "not_on_sheet": 0,
        "model_space": 0,
    }
    on_sheet = 0
    not_on_sheet = 0
    model_space = 0
    for item in items:
        grp = item.Group
        if grp in counts:
            counts[grp] += 1
        if item.OnSheet:
            on_sheet += 1
        elif item.OwnerViewIdValue == -1:
            model_space += 1
        else:
            not_on_sheet += 1
    counts["on_sheet"] = on_sheet
    counts["not_on_sheet"] = not_on_sheet
    counts["model_space"] = model_space
    return counts


def filter_2d_items(
    items,
    enabled_groups=None,
    search_text=u"",
    sheet_filter=SHEET_FILTER_ALL,
):
    """Filter scanned 2D items by group checkboxes, sheet status, and search tokens."""
    if enabled_groups is None:
        all_groups_enabled = True
        group_set = None
    else:
        group_set = set(enabled_groups)
        if not group_set:
            return []
        all_groups_enabled = len(group_set) == len(ALL_GROUPS) and all(
            g in group_set for g in ALL_GROUPS
        )

    query = to_text(search_text).strip().lower()
    tokens = query.split() if query else []
    check_sheet = sheet_filter != SHEET_FILTER_ALL

    if all_groups_enabled and not check_sheet and not tokens:
        return list(items)

    single_token = tokens[0] if len(tokens) == 1 else None
    results = []
    append = results.append

    for item in items:
        if not all_groups_enabled and item.Group not in group_set:
            continue

        if check_sheet:
            if sheet_filter == SHEET_FILTER_ON_SHEET:
                if not item.OnSheet:
                    continue
            elif sheet_filter == SHEET_FILTER_NOT_ON_SHEET:
                if item.OnSheet or item.OwnerViewIdValue == -1:
                    continue
            elif sheet_filter == SHEET_FILTER_MODEL_SPACE:
                if item.OwnerViewIdValue != -1:
                    continue

        if single_token is not None:
            if single_token not in item.SearchBlob:
                continue
        elif tokens:
            blob = item.SearchBlob
            matched = True
            for tok in tokens:
                if tok not in blob:
                    matched = False
                    break
            if not matched:
                continue

        append(item)

    return results


def sort_items_for_grouping(items, group_by=GROUP_BY_CATEGORY):
    """Return items sorted cleanly using pre-lowercased keys."""
    if group_by == GROUP_BY_VIEW:
        return sorted(
            items,
            key=lambda x: (
                x._vt_lower,
                x._vn_lower,
                x._cat_lower,
                x._fam_lower,
                x._type_lower,
                x.ElementIdValue,
            ),
        )
    return sorted(
        items,
        key=lambda x: (
            x._cat_lower,
            x._fam_lower,
            x._type_lower,
            x._vn_lower,
            x.ElementIdValue,
        ),
    )


def build_tree_nodes(items, group_by=GROUP_BY_CATEGORY, already_sorted=False):
    """Build hierarchical TreeNodeItem list for TreeView display."""
    if not items:
        return []
    ordered = items if already_sorted else sort_items_for_grouping(items, group_by=group_by)
    if group_by == GROUP_BY_VIEW:
        return _build_view_tree(ordered)
    return _build_category_tree(ordered)


def _build_category_tree(sorted_items):
    """Group items by Category > Family > Type > Instances."""
    cat_nodes = {}
    ordered_cats = []

    for item in sorted_items:
        cat_key = item.Category
        cat_entry = cat_nodes.get(cat_key)
        if cat_entry is None:
            cat_node = TreeNodeItem(
                title=cat_key,
                subtitle=item.Group,
                node_kind=u"branch",
                is_expanded=True,
            )
            cat_entry = (cat_node, {})
            cat_nodes[cat_key] = cat_entry
            ordered_cats.append(cat_node)

        cat_node, fam_map = cat_entry
        fam_key = item.FamilyName
        fam_entry = fam_map.get(fam_key)
        if fam_entry is None:
            fam_node = TreeNodeItem(
                title=fam_key,
                node_kind=u"branch",
                is_expanded=False,
            )
            cat_node.add_child(fam_node)
            fam_entry = (fam_node, {})
            fam_map[fam_key] = fam_entry

        fam_node, type_map = fam_entry
        type_key = item.TypeName
        type_node = type_map.get(type_key)
        if type_node is None:
            type_node = TreeNodeItem(
                title=type_key,
                node_kind=u"branch",
                is_expanded=False,
            )
            fam_node.add_child(type_node)
            type_map[type_key] = type_node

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


def _build_view_tree(sorted_items):
    """Group items by View Type > View Name > Elements."""
    vt_nodes = {}
    ordered_vts = []

    for item in sorted_items:
        vt_key = item.ViewType
        vt_entry = vt_nodes.get(vt_key)
        if vt_entry is None:
            vt_node = TreeNodeItem(
                title=vt_key,
                node_kind=u"branch",
                is_expanded=True,
            )
            vt_entry = (vt_node, {})
            vt_nodes[vt_key] = vt_entry
            ordered_vts.append(vt_node)

        vt_node, view_map = vt_entry
        view_key = (item.OwnerViewIdValue, item.ViewName)
        view_node = view_map.get(view_key)
        if view_node is None:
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
    if u"," in text or u'"' in text or u"\n" in text or u"\r" in text:
        if u'"' in text:
            text = text.replace(u'"', u'""')
        return u'"{}"'.format(text)
    return text


def export_items_to_csv(items, file_path):
    """Stream Element2DItem rows to a UTF-8 BOM CSV file (Excel & IronPython 2.7 safe)."""
    headers = (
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
    )
    exported = 0
    chunk = [u",".join([_csv_escape(h) for h in headers])]

    with io.open(file_path, "wb", buffering=65536) as handle:
        handle.write(b"\xef\xbb\xbf")
        for item in items:
            chunk.append(
                u",".join(
                    (
                        _csv_escape(item.ElementIdText),
                        _csv_escape(item.Group),
                        _csv_escape(item.Category),
                        _csv_escape(item.FamilyName),
                        _csv_escape(item.TypeName),
                        _csv_escape(item.ViewType),
                        _csv_escape(item.ViewName),
                        u"Yes" if item.OnSheet else u"No",
                        _csv_escape(item.SheetNumber),
                        _csv_escape(item.Notes),
                    )
                )
            )
            exported += 1
            if len(chunk) >= _CSV_CHUNK_SIZE:
                handle.write((u"\r\n".join(chunk) + u"\r\n").encode("utf-8"))
                chunk = []

        if chunk:
            handle.write((u"\r\n".join(chunk) + u"\r\n").encode("utf-8"))

    return exported
