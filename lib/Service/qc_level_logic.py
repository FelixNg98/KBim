# -*- coding: utf-8 -*-
"""Core logic for QC_Level: scanning 3D views for level mismatches and updating QC views."""

try:
    from Autodesk.Revit.DB import (
        BuiltInCategory,
        BuiltInParameter,
        CategoryType,
        DisplayStyle,
        ElementId,
        FamilyInstance,
        FilteredElementCollector,
        Level,
        ScheduleFilter,
        ScheduleFilterType,
        ScheduleSortGroupField,
        ScheduleSortOrder,
        StorageType,
        Transaction,
        View3D,
        ViewDetailLevel,
        ViewFamily,
        ViewFamilyType,
        ViewSchedule,
        XYZ,
    )
    from System.Collections.Generic import List
    REVIT_AVAILABLE = True
except ImportError:
    REVIT_AVAILABLE = False


QC_NAME_KEY = "QC_ML_Check Levels"

LEVEL_PARAMS = (
    BuiltInParameter.SCHEDULE_LEVEL_PARAM,
    BuiltInParameter.LEVEL_PARAM,
    BuiltInParameter.RBS_START_LEVEL_PARAM,
) if REVIT_AVAILABLE else ()

EXCLUDED_CATEGORIES = (
    BuiltInCategory.OST_Walls,
    BuiltInCategory.OST_StackedWalls,
    BuiltInCategory.OST_Curtain_Systems,
    BuiltInCategory.OST_CurtainWallPanels,
    BuiltInCategory.OST_CurtainWallMullions,
    BuiltInCategory.OST_Columns,
    BuiltInCategory.OST_StructuralColumns,
    BuiltInCategory.OST_StructuralFraming,
    BuiltInCategory.OST_StructuralTruss,
    BuiltInCategory.OST_Floors,
    BuiltInCategory.OST_Roofs,
    BuiltInCategory.OST_Stairs,
    BuiltInCategory.OST_Ramps,
    BuiltInCategory.OST_Planting,
    BuiltInCategory.OST_Entourage,
    BuiltInCategory.OST_Mass,
    BuiltInCategory.OST_Parts,
    BuiltInCategory.OST_Site,
    BuiltInCategory.OST_GenericModel,
    BuiltInCategory.OST_RailingSupport,
    BuiltInCategory.OST_VerticalCirculation,
) if REVIT_AVAILABLE else ()


def get_id_value(element_id):
    """Return integer value of an ElementId across Revit 2022-2026+."""
    if element_id is None:
        return -1
    if hasattr(element_id, "Value"):
        try:
            return int(element_id.Value)
        except Exception:
            pass
    if hasattr(element_id, "IntegerValue"):
        try:
            return int(element_id.IntegerValue)
        except Exception:
            pass
    return -1


def get_level_id(elem):
    """Return the ElementId from the first available level parameter on elem."""
    for bip in LEVEL_PARAMS:
        p = elem.get_Parameter(bip)
        if p and p.StorageType == StorageType.ElementId:
            return p.AsElementId()
    return None


def compute_expected_level(elem_z, level_elevations, min_lvl):
    """Return the highest level whose elevation <= elem_z, or min_lvl if none."""
    valid_lvl = [(lvl, elev) for lvl, elev in level_elevations if elev <= elem_z]
    if valid_lvl:
        return max(valid_lvl, key=lambda x: x[1])[0]
    return min_lvl


def get_element_display_name(elem):
    """Return a readable 'Family: Type' or element name."""
    try:
        elem_name = elem.Name or ""
    except Exception:
        elem_name = ""

    if REVIT_AVAILABLE and isinstance(elem, FamilyInstance):
        try:
            symbol = elem.Symbol
            if symbol is not None:
                fam_name = getattr(symbol, "FamilyName", None)
                if not fam_name and getattr(symbol, "Family", None) is not None:
                    fam_name = symbol.Family.Name
                if fam_name and elem_name:
                    return u"{}: {}".format(fam_name, elem_name)
                if fam_name:
                    return fam_name
        except Exception:
            pass

    return elem_name or u"<Unnamed>"


class LevelMismatchItem(object):
    """Row model bound to the WPF DataGrid."""

    def __init__(
        self,
        element,
        element_id,
        category_name,
        element_name,
        current_level_name,
        expected_level,
        expected_level_name,
        centroid_z,
    ):
        self.Element = element
        self.ElementId = element_id
        self.ElementIdDisplay = str(get_id_value(element_id))
        self.CategoryName = category_name or u"-"
        self.ElementName = element_name or u"-"
        self.CurrentLevelName = current_level_name or u"<None>"
        self.ExpectedLevel = expected_level
        self.ExpectedLevelName = expected_level_name or u"-"
        self.CentroidZ = centroid_z
        self.CentroidZDisplay = u"{:.2f}".format(centroid_z)


def filter_mismatch_items(items, category_filter=None, level_filter=None, search_text=None):
    """Filter LevelMismatchItem list by category, expected level, and search query."""
    cat = (category_filter or "").strip()
    lvl = (level_filter or "").strip()
    query = (search_text or "").strip().lower()

    if cat == "All Categories":
        cat = ""
    if lvl == "All Levels":
        lvl = ""

    result = []
    for item in items:
        if cat and item.CategoryName != cat:
            continue
        if lvl and item.ExpectedLevelName != lvl:
            continue
        if query:
            haystack = u"{} {} {} {} {}".format(
                item.CategoryName,
                item.ElementName,
                item.ElementIdDisplay,
                item.CurrentLevelName,
                item.ExpectedLevelName,
            ).lower()
            if query not in haystack:
                continue
        result.append(item)
    return result


def scan_view_for_level_mismatches(doc, active_view):
    """Scan active 3D view and return (all_elem, mismatch_items, error_message)."""
    collector = (
        FilteredElementCollector(doc, active_view.Id)
        .WhereElementIsNotElementType()
        .ToElements()
    )

    excluded_cat_ids = set(ElementId(cat) for cat in EXCLUDED_CATEGORIES)
    all_elem = []

    for elem in collector:
        if elem.Category is None:
            continue
        if elem.GroupId != ElementId.InvalidElementId:
            continue
        if isinstance(elem, FamilyInstance) and elem.Symbol.Family.IsInPlace:
            continue
        if elem.Category.Id in excluded_cat_ids:
            continue
        if elem.Category.CategoryType != CategoryType.Model:
            continue
        if not elem.Category.AllowsBoundParameters:
            continue
        if get_level_id(elem) is None:
            continue
        all_elem.append(elem)

    if not all_elem:
        return [], [], "No elements with level parameter found in active view."

    all_levels = (
        FilteredElementCollector(doc)
        .OfCategory(BuiltInCategory.OST_Levels)
        .WhereElementIsNotElementType()
        .ToElements()
    )
    if not all_levels:
        return all_elem, [], "No levels found in document."

    level_elevations = [(lvl, round(lvl.Elevation, 2)) for lvl in all_levels]
    min_lvl = min(level_elevations, key=lambda x: x[1])[0]
    levels_by_id = dict((lvl.Id, lvl.Name) for lvl in all_levels)

    mismatch_items = []
    for elem in all_elem:
        elem_bb = elem.get_BoundingBox(None)
        if elem_bb is None:
            continue

        centroid_z = round((elem_bb.Max.Z + elem_bb.Min.Z) / 2.0, 2)
        expected_lvl = compute_expected_level(centroid_z, level_elevations, min_lvl)
        level_param_id = get_level_id(elem)
        if level_param_id is None:
            continue

        if expected_lvl.Id != level_param_id:
            current_lvl_name = levels_by_id.get(level_param_id)
            if current_lvl_name is None and level_param_id != ElementId.InvalidElementId:
                lvl_elem = doc.GetElement(level_param_id)
                current_lvl_name = lvl_elem.Name if lvl_elem else u"<None>"
            elif current_lvl_name is None:
                current_lvl_name = u"<None>"

            cat_name = elem.Category.Name if elem.Category else u"-"
            mismatch_items.append(
                LevelMismatchItem(
                    element=elem,
                    element_id=elem.Id,
                    category_name=cat_name,
                    element_name=get_element_display_name(elem),
                    current_level_name=current_lvl_name,
                    expected_level=expected_lvl,
                    expected_level_name=expected_lvl.Name,
                    centroid_z=centroid_z,
                )
            )

    mismatch_items.sort(
        key=lambda x: (x.CategoryName.lower(), x.ExpectedLevelName.lower(), x.ElementName.lower())
    )
    return all_elem, mismatch_items, None


def apply_qc_views_and_comments(doc, all_elem, mismatch_items, qc_name_key=QC_NAME_KEY):
    """Write expected levels to Comments and create/update QC schedule and 3D view.

    Returns (schedule_existed, view_updated_or_created, error_message).
    """
    existing_sch = None
    for v in FilteredElementCollector(doc).OfClass(ViewSchedule).ToElements():
        if v.Name == qc_name_key:
            existing_sch = v
            break

    report_elems = [item.Element for item in mismatch_items]
    mismatch_by_id = dict((item.ElementId, item.ExpectedLevelName) for item in mismatch_items)

    t = Transaction(doc, "AUBIMAT: Check levels")
    t.Start()
    view_updated = False

    try:
        for elem in all_elem:
            p_comments = elem.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if p_comments and p_comments.AsString():
                p_comments.Set("")

        for elem in report_elems:
            expected_name = mismatch_by_id.get(elem.Id)
            if not expected_name:
                continue
            p_comments = elem.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
            if p_comments:
                p_comments.Set(expected_name)

        if not existing_sch:
            multi_schedule = ViewSchedule.CreateSchedule(doc, ElementId.InvalidElementId)
            multi_schedule.Name = qc_name_key

            phase_filter_param = multi_schedule.get_Parameter(BuiltInParameter.VIEW_PHASE_FILTER)
            if phase_filter_param:
                phase_filter_param.Set(ElementId.InvalidElementId)

            sched_def = multi_schedule.Definition
            schedulable = sched_def.GetSchedulableFields()

            field_bip_map = [
                (BuiltInParameter.ELEM_CATEGORY_PARAM, "Category"),
                (BuiltInParameter.ELEM_FAMILY_PARAM, "Family"),
                (BuiltInParameter.ELEM_TYPE_PARAM, "Type"),
                (BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS, "Comments"),
            ]

            field_category = None
            field_comments = None

            for bip, _ in field_bip_map:
                bip_id = ElementId(bip)
                for f in schedulable:
                    if f.ParameterId == bip_id:
                        added = sched_def.AddField(f)
                        if bip == BuiltInParameter.ELEM_CATEGORY_PARAM:
                            field_category = added
                        elif bip == BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS:
                            field_comments = added
                        break

            if field_category is None or field_comments is None:
                raise Exception("Could not find required schedule fields.")

            filter_comments = ScheduleFilter(
                field_comments.FieldId, ScheduleFilterType.GreaterThan, ""
            )
            sched_def.AddFilter(filter_comments)
            sched_def.ClearSortGroupFields()

            cat_sort = ScheduleSortGroupField(field_category.FieldId)
            cat_sort.SortOrder = ScheduleSortOrder.Ascending
            cat_sort.ShowHeader = False
            cat_sort.ShowBlankLine = True
            cat_sort.ShowFooter = True
            cat_sort.ShowFooterTitle = True
            cat_sort.ShowFooterCount = True
            sched_def.AddSortGroupField(cat_sort)

            comments_sort = ScheduleSortGroupField(field_comments.FieldId)
            comments_sort.SortOrder = ScheduleSortOrder.Ascending
            comments_sort.ShowHeader = False
            comments_sort.ShowBlankLine = True
            comments_sort.ShowFooter = False
            sched_def.AddSortGroupField(comments_sort)

            sched_def.ShowGrandTotal = True
            sched_def.ShowGrandTotalTitle = True
            sched_def.ShowGrandTotalCount = True

        view_3d_type = None
        for vft in FilteredElementCollector(doc).OfClass(ViewFamilyType).ToElements():
            if vft.ViewFamily == ViewFamily.ThreeDimensional:
                view_3d_type = vft
                break

        if view_3d_type and report_elems:
            qc_view = None
            for v in FilteredElementCollector(doc).OfClass(View3D).ToElements():
                if not v.IsTemplate and v.Name == qc_name_key:
                    qc_view = v
                    break

            if qc_view is None:
                qc_view = View3D.CreateIsometric(doc, view_3d_type.Id)
                qc_view.Name = qc_name_key
                qc_view.DetailLevel = ViewDetailLevel.Fine
                qc_view.DisplayStyle = DisplayStyle.FlatColors

            qc_view.ViewTemplateId = ElementId.InvalidElementId
            phase_filter_param = qc_view.get_Parameter(BuiltInParameter.VIEW_PHASE_FILTER)
            if phase_filter_param:
                phase_filter_param.Set(ElementId.InvalidElementId)

            all_categories = doc.Settings.Categories
            for cat in all_categories:
                if qc_view.CanCategoryBeHidden(cat.Id):
                    try:
                        qc_view.SetCategoryHidden(cat.Id, True)
                    except Exception:
                        pass
                for subcat in cat.SubCategories:
                    if qc_view.CanCategoryBeHidden(subcat.Id):
                        try:
                            qc_view.SetCategoryHidden(subcat.Id, True)
                        except Exception:
                            pass

            incorrect_cat_ids = set(elem.Category.Id for elem in report_elems if elem.Category)
            for cat in all_categories:
                if cat.Id in incorrect_cat_ids:
                    try:
                        qc_view.SetCategoryHidden(cat.Id, False)
                    except Exception:
                        pass
                    for subcat in cat.SubCategories:
                        if qc_view.CanCategoryBeHidden(subcat.Id):
                            try:
                                qc_view.SetCategoryHidden(subcat.Id, False)
                            except Exception:
                                pass

            levels_cat_id = ElementId(BuiltInCategory.OST_Levels)
            try:
                qc_view.SetCategoryHidden(levels_cat_id, False)
            except Exception:
                pass

            level_collector = FilteredElementCollector(doc).OfClass(Level).ToElementIds()
            all_ids_to_isolate = List[ElementId]([elem.Id for elem in report_elems])
            for level_id in level_collector:
                all_ids_to_isolate.Add(level_id)

            qc_view.IsolateElementsTemporary(all_ids_to_isolate)
            view_updated = True

        t.Commit()
        return existing_sch is not None, view_updated, None

    except Exception as exc:
        if t.HasStarted():
            t.RollBack()
        return False, False, str(exc)
