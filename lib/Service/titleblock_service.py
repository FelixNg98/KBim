# -*- coding: utf-8 -*-
"""Service for collecting sheets, resolving titleblocks, and selecting them in Revit."""

import re

try:
    from Service.host_service import select_elements_in_revit
    from Service.revit_compat import (
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.host_service import select_elements_in_revit
    from lib.Service.revit_compat import (
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


def _natural_sort_key(text):
    """Natural sort key so sheet numbers like A1, A2, A10 sort intuitively."""
    raw = to_text(text).lower()
    parts = re.split(r"(\d+)", raw)
    return [int(p) if p.isdigit() else p for p in parts]


def _get_titleblock_display_name(doc, titleblock, db_module=None):
    """Return 'Family: Type' (or best available name) for a titleblock instance."""
    if titleblock is None:
        return u""

    db = get_db(db_module)
    elem_type = None
    try:
        type_id = titleblock.GetTypeId()
        if doc is not None and not is_invalid_element_id(type_id, db):
            elem_type = doc.GetElement(type_id)
    except Exception:
        elem_type = None

    fam_name = get_family_name(titleblock, elem_type, db)
    type_name = get_element_name(elem_type, db) if elem_type is not None else get_element_name(titleblock, db)

    if fam_name and type_name and fam_name != type_name:
        return u"{}: {}".format(fam_name, type_name)
    return type_name or fam_name or u"Titleblock"


class SheetTitleblockItem(object):
    """Row model representing a Revit ViewSheet and its placed Titleblock instances."""

    def __init__(
        self,
        sheet,
        sheet_number,
        sheet_name,
        titleblocks=None,
        titleblock_labels=None,
        is_selected=False,
    ):
        self.sheet = sheet
        self.sheet_id = getattr(sheet, "Id", None) if sheet is not None else None
        self.sheet_id_value = get_id_value(self.sheet_id)
        self.sheet_number = to_text(sheet_number)
        self.sheet_name = to_text(sheet_name)

        self.titleblocks = list(titleblocks) if titleblocks else []
        self.titleblock_ids = [
            getattr(tb, "Id", None)
            for tb in self.titleblocks
            if getattr(tb, "Id", None) is not None
        ]
        self._titleblock_labels = list(titleblock_labels) if titleblock_labels else []
        self._is_selected = bool(is_selected)

    @property
    def IsSelected(self):
        return self._is_selected

    @IsSelected.setter
    def IsSelected(self, value):
        self._is_selected = bool(value)

    @property
    def SheetNumber(self):
        return self.sheet_number

    @property
    def SheetName(self):
        return self.sheet_name

    @property
    def HasTitleblock(self):
        return len(self.titleblock_ids) > 0

    @property
    def TitleblockCount(self):
        return len(self.titleblock_ids)

    @property
    def TitleblockDisplay(self):
        if not self.titleblocks:
            return u"No Titleblock"
        if self._titleblock_labels:
            unique_labels = []
            for lbl in self._titleblock_labels:
                if lbl and lbl not in unique_labels:
                    unique_labels.append(lbl)
            summary = u", ".join(unique_labels)
            if len(self.titleblocks) > 1:
                return u"{} ({})".format(summary, len(self.titleblocks))
            return summary
        if len(self.titleblocks) == 1:
            return u"1 Titleblock"
        return u"{} Titleblocks".format(len(self.titleblocks))

    def matches(self, query):
        """Return True if query matches sheet number or sheet name (case-insensitive)."""
        q = to_text(query).strip().lower()
        if not q:
            return True
        num = self.sheet_number.lower()
        name = self.sheet_name.lower()
        combined = u"{} - {}".format(num, name)
        return q in num or q in name or q in combined


def collect_sheet_titleblocks(doc, db_module=None):
    """Collect all non-placeholder sheets and map their placed titleblocks in two fast passes."""
    if doc is None:
        return []

    db = get_db(db_module)
    if db is None:
        return []

    # Pass 1: Collect all Titleblock instances once and group by OwnerViewId (Sheet Id)
    tb_collector = (
        db.FilteredElementCollector(doc)
        .OfCategory(db.BuiltInCategory.OST_TitleBlocks)
        .WhereElementIsNotElementType()
        .ToElements()
    )

    tb_by_sheet_id = {}
    for tb in tb_collector:
        owner_id = getattr(tb, "OwnerViewId", None)
        if is_invalid_element_id(owner_id, db):
            continue
        owner_val = get_id_value(owner_id)
        if owner_val not in tb_by_sheet_id:
            tb_by_sheet_id[owner_val] = []
        tb_by_sheet_id[owner_val].append(tb)

    # Pass 2: Collect all ViewSheet instances
    sheet_collector = (
        db.FilteredElementCollector(doc)
        .OfClass(db.ViewSheet)
        .WhereElementIsNotElementType()
        .ToElements()
    )

    items = []
    for sheet in sheet_collector:
        if getattr(sheet, "IsPlaceholder", False):
            continue

        sheet_id_val = get_id_value(getattr(sheet, "Id", None))
        sheet_number = to_text(getattr(sheet, "SheetNumber", u""))
        sheet_name = to_text(getattr(sheet, "Name", u""))

        tbs = tb_by_sheet_id.get(sheet_id_val, [])
        tb_labels = [_get_titleblock_display_name(doc, tb, db) for tb in tbs]

        items.append(
            SheetTitleblockItem(
                sheet=sheet,
                sheet_number=sheet_number,
                sheet_name=sheet_name,
                titleblocks=tbs,
                titleblock_labels=tb_labels,
                is_selected=False,
            )
        )

    items.sort(key=lambda x: (_natural_sort_key(x.sheet_number), x.sheet_name.lower()))
    return items


def _resolve_sheet_id_from_element(doc, elem, sheet_id_by_number, db):
    """Resolve a ViewSheet Id value from a ViewSheet, Viewport, ScheduleSheetInstance, or placed View."""
    if elem is None:
        return None

    # 1. Direct ViewSheet
    if hasattr(db, "ViewSheet"):
        try:
            if isinstance(elem, db.ViewSheet):
                return get_id_value(getattr(elem, "Id", None))
        except Exception:
            pass

    # 2. Viewport placed on a sheet
    if hasattr(db, "Viewport"):
        try:
            if isinstance(elem, db.Viewport):
                sheet_id = getattr(elem, "SheetId", None)
                if not is_invalid_element_id(sheet_id, db):
                    return get_id_value(sheet_id)
        except Exception:
            pass

    # 3. ScheduleSheetInstance placed on a sheet
    if hasattr(db, "ScheduleSheetInstance"):
        try:
            if isinstance(elem, db.ScheduleSheetInstance):
                owner_id = getattr(elem, "OwnerViewId", None)
                if not is_invalid_element_id(owner_id, db):
                    return get_id_value(owner_id)
        except Exception:
            pass

    # 4. Titleblock already selected on a sheet
    try:
        owner_id = getattr(elem, "OwnerViewId", None)
        if not is_invalid_element_id(owner_id, db):
            owner_elem = doc.GetElement(owner_id)
            if owner_elem is not None and hasattr(db, "ViewSheet"):
                if isinstance(owner_elem, db.ViewSheet):
                    return get_id_value(owner_id)
    except Exception:
        pass

    # 5. View placed on a sheet (check VIEWPORT_SHEET_NUMBER parameter)
    if sheet_id_by_number and hasattr(db, "BuiltInParameter"):
        bip = getattr(db.BuiltInParameter, "VIEWPORT_SHEET_NUMBER", None)
        if bip is not None:
            try:
                param = elem.get_Parameter(bip)
                if param is not None:
                    sheet_num = to_text(param.AsString()).strip()
                    if sheet_num and sheet_num in sheet_id_by_number:
                        return sheet_id_by_number[sheet_num]
            except Exception:
                pass

    return None


def get_selected_sheet_id_values(doc, uidoc, sheet_items=None, db_module=None):
    """Return a set of ViewSheet Id integer values resolved from Revit's selection or active view."""
    if doc is None or uidoc is None:
        return set()

    db = get_db(db_module)
    if db is None:
        return set()

    sheet_id_by_number = {}
    for item in sheet_items or []:
        if item.sheet_number:
            sheet_id_by_number[item.sheet_number.strip()] = item.sheet_id_value

    resolved_ids = set()

    try:
        selection = uidoc.Selection
        selected_ids = selection.GetElementIds() if selection is not None else []
    except Exception:
        selected_ids = []

    for eid in selected_ids:
        if is_invalid_element_id(eid, db):
            continue
        try:
            elem = doc.GetElement(eid)
        except Exception:
            elem = None
        sheet_val = _resolve_sheet_id_from_element(doc, elem, sheet_id_by_number, db)
        if sheet_val is not None and sheet_val != -1:
            resolved_ids.add(sheet_val)

    # Fallback to ActiveView if no sheet was resolved from selection
    if not resolved_ids:
        active_view = getattr(uidoc, "ActiveView", None)
        if active_view is not None:
            sheet_val = _resolve_sheet_id_from_element(
                doc, active_view, sheet_id_by_number, db
            )
            if sheet_val is not None and sheet_val != -1:
                resolved_ids.add(sheet_val)

    return resolved_ids


def filter_sheet_items(items, query):
    """Filter SheetTitleblockItem list by sheet number or sheet name."""
    if not items:
        return []
    q = to_text(query).strip()
    if not q:
        return list(items)
    return [item for item in items if item.matches(q)]


def collect_unique_titleblock_ids(items, db_module=None):
    """Extract unique valid titleblock ElementIds from a list of SheetTitleblockItem."""
    db = get_db(db_module)
    unique_ids = []
    seen_vals = set()
    for item in items or []:
        for tb_id in getattr(item, "titleblock_ids", None) or []:
            if is_invalid_element_id(tb_id, db):
                continue
            val = get_id_value(tb_id)
            if val in seen_vals:
                continue
            seen_vals.add(val)
            unique_ids.append(tb_id)
    return unique_ids


def select_titleblocks_for_sheets(uidoc, sheet_items, db_module=None):
    """Select all unique titleblocks belonging to the given SheetTitleblockItem list in Revit."""
    tb_ids = collect_unique_titleblock_ids(sheet_items, db_module=db_module)
    if not tb_ids:
        return 0
    return select_elements_in_revit(uidoc, tb_ids, db_module=db_module)
