# -*- coding: utf-8 -*-
"""Visibility diagnostic checks for Why Not Here?"""

from Autodesk.Revit.DB import (
    BuiltInCategory,
    BuiltInParameter,
    CategoryType,
    ElementId,
    ElementOnPhaseStatus,
    FilteredElementCollector,
    GeometryInstance,
    Options,
    ParameterFilterElement,
    PhaseFilter,
    PhaseStatusPresentation,
    PlanViewPlane,
    SelectionFilterElement,
    View3D,
    ViewDetailLevel,
    ViewPlan,
    WorksetDefaultVisibilitySettings,
    WorksetVisibility,
)

from models import (
    ACTION_ADJUST_VIEW_RANGE,
    ACTION_EXPAND_CROP_REGION,
    ACTION_RESET_TEMP_HIDE,
    ACTION_SHOW_CATEGORY,
    ACTION_SHOW_FILTER,
    ACTION_SHOW_WORKSET,
    ACTION_UNHIDE_ELEMENT,
    CheckResult,
    ELEVATION_TOLERANCE_FEET,
    MEP_DISCIPLINE_SENSITIVE_BIC_NAMES,
    MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES,
)
from revit_utils import (
    boxes_intersect,
    format_mm,
    format_optional_mm,
    get_built_in_category_value,
    get_built_in_parameter,
    get_category_id_value,
    get_category_label,
    get_element_bounding_box_z_extents,
    get_element_class_label,
    get_element_geometry_z_extents,
    get_element_id_value,
    get_element_location_curve_z_extents,
    get_name,
    get_parameter_element_id,
    get_parameter_raw_label,
    get_parameter_value_label,
    get_scope_box_info,
    get_transformed_bounding_box,
    get_view_discipline_name,
    get_view_discipline_parameter,
    get_view_range_absolute_planes,
    get_view_range_plane_info,
    id_is_valid,
    ids_are_equal,
    is_controlled_by_view_template,
    is_far_clipping_active,
    is_plan_view_with_view_range,
)


def _apply_template_lock(revit_doc, target_view, param_names, result):
    """If the target setting is controlled by a View Template, disable auto-fix and explain why."""
    if result.group != "confirmed" or not result.action_name:
        return result
    is_locked, template_name = is_controlled_by_view_template(revit_doc, target_view, param_names)
    if is_locked:
        result.action_name = None
        result.lock_reason = "Controlled by View Template: '{0}'".format(template_name)
        result.recommendation = (
            "{0} (Locked by View Template '{1}' - edit the template or detach it from the view.)"
        ).format(result.recommendation, template_name)
    return result


# -----------------------------------------------------------------------------
# Temporary Hide / Isolate
# -----------------------------------------------------------------------------

def check_temporary_hide_isolate(target_view, element_target):
    try:
        is_active = target_view.IsTemporaryHideIsolateActive()
    except Exception:
        return CheckResult(
            "passed",
            "Temporary Hide/Isolate not applicable",
            "Target view does not report an active Temporary Hide/Isolate mode.",
            "",
            "No correction needed.",
            check_key="temp_hide_isolate"
        )

    if not is_active:
        return CheckResult(
            "passed",
            "Temporary Hide/Isolate is off",
            "Temporary Hide/Isolate mode is not active in the target view.",
            "",
            "No correction needed.",
            check_key="temp_hide_isolate"
        )

    check_el = element_target.link_instance if element_target.is_linked else element_target.element
    is_hidden_temp = None
    try:
        if hasattr(target_view, "IsElementVisibleInTemporaryViewMode"):
            from Autodesk.Revit.DB import TemporaryViewMode
            is_hidden_temp = not target_view.IsElementVisibleInTemporaryViewMode(
                TemporaryViewMode.TemporaryHideIsolate,
                check_el.Id
            )
    except Exception:
        is_hidden_temp = None

    if is_hidden_temp is True:
        return CheckResult(
            "confirmed",
            "Hidden by Temporary Hide/Isolate",
            "Temporary Hide/Isolate is active in the target view and hides this element.",
            "Target view: {0}".format(target_view.Name),
            "Reset Temporary Hide/Isolate in the target view.",
            ACTION_RESET_TEMP_HIDE,
            None,
            check_key="temp_hide_isolate",
            undoable=False
        )

    if is_hidden_temp is False:
        return CheckResult(
            "passed",
            "Visible in Temporary Hide/Isolate",
            "Temporary Hide/Isolate is active, but this element is not hidden by it.",
            "Target view: {0}".format(target_view.Name),
            "No correction needed.",
            check_key="temp_hide_isolate"
        )

    return CheckResult(
        "possible",
        "Temporary Hide/Isolate is active in target view",
        "Temporary Hide/Isolate mode is enabled on the target view and may be hiding this element.",
        "Target view: {0}".format(target_view.Name),
        "Reset Temporary Hide/Isolate in the target view.",
        ACTION_RESET_TEMP_HIDE,
        None,
        check_key="temp_hide_isolate",
        undoable=False
    )


# -----------------------------------------------------------------------------
# Linked Model Checks
# -----------------------------------------------------------------------------

def check_link_instance_visibility(host_doc, element_target, target_view):
    """Run visibility checks on the hosting RevitLinkInstance for a linked element."""
    results = []
    link_inst = element_target.link_instance
    if link_inst is None:
        return results

    link_name = getattr(link_inst, "Name", "Revit Link")

    # 1. Link instance individually hidden
    try:
        if link_inst.IsHidden(target_view):
            results.append(CheckResult(
                "confirmed",
                "Revit link instance is hidden in view",
                "The Revit link containing this element is individually hidden in the target view.",
                "Link: {0} (ID {1})".format(link_name, get_element_id_value(link_inst.Id)),
                "Unhide the Revit link instance in the target view.",
                ACTION_UNHIDE_ELEMENT,
                link_inst.Id,
                check_key="link_hidden:{0}".format(get_element_id_value(link_inst.Id))
            ))
    except Exception:
        pass

    # 2. Revit Links category hidden
    try:
        if link_inst.Category and target_view.GetCategoryHidden(link_inst.Category.Id):
            res = CheckResult(
                "confirmed",
                "Revit Links category is hidden",
                "The 'Revit Links' category is turned off in the target view.",
                "Category: {0}".format(link_inst.Category.Name),
                "Enable the 'Revit Links' category in Visibility/Graphics.",
                ACTION_SHOW_CATEGORY,
                link_inst.Category.Id,
                check_key="link_category_hidden"
            )
            results.append(_apply_template_lock(
                host_doc, target_view, ["VIS_GRAPHICS_RVT_LINKS", "VIS_GRAPHICS_MODEL"], res
            ))
    except Exception:
        pass

    # 3. Link instance workset hidden
    ws_res = check_workset(host_doc, link_inst, target_view, label_prefix="Revit link ")
    if ws_res.group != "passed":
        results.append(ws_res)

    # 4. Link instance view filters
    flt_results = check_view_filters(host_doc, link_inst, target_view)
    for item in flt_results:
        if item.group == "confirmed":
            item.title = "View filter hides the Revit link"
            results.append(item)

    if not results:
        results.append(CheckResult(
            "passed",
            "Revit link instance is visible",
            "The hosting Revit link instance is not individually hidden or blocked by link workset/category.",
            "Link: {0}".format(link_name),
            "No correction needed.",
            check_key="link_instance_visible"
        ))

    return results


# -----------------------------------------------------------------------------
# Individual Hide, Category & Subcategory
# -----------------------------------------------------------------------------

def check_element_hidden(element, target_view):
    try:
        if element.IsHidden(target_view):
            return CheckResult(
                "confirmed",
                "Element hidden in view",
                "This element is hidden individually in the target view.",
                "Element ID: {0}".format(get_element_id_value(element.Id)),
                "Unhide the element in this view.",
                ACTION_UNHIDE_ELEMENT,
                element.Id,
                check_key="element_hidden:{0}".format(get_element_id_value(element.Id))
            )
        return CheckResult(
            "passed",
            "Element is not individually hidden",
            "The target view does not individually hide this element.",
            "Checked with Element.IsHidden(target_view).",
            "No correction needed.",
            check_key="element_hidden"
        )
    except Exception as err:
        return CheckResult(
            "possible",
            "Could not check individual hide",
            "Revit could not confirm whether this element is individually hidden.",
            str(err),
            "Check Hide in View / Element Graphics manually.",
            check_key="element_hidden"
        )


def _collect_geometry_subcategory_ids(revit_doc, geometry_element, subcat_map):
    if geometry_element is None:
        return
    for geom_obj in geometry_element:
        try:
            gstyle_id = getattr(geom_obj, "GraphicsStyleId", None)
            if id_is_valid(gstyle_id):
                gstyle = revit_doc.GetElement(gstyle_id)
                if gstyle is not None and gstyle.GraphicsStyleCategory is not None:
                    cat = gstyle.GraphicsStyleCategory
                    if cat.Parent is not None:
                        subcat_map[get_element_id_value(cat.Id)] = cat
        except Exception:
            pass

        if isinstance(geom_obj, GeometryInstance):
            try:
                _collect_geometry_subcategory_ids(revit_doc, geom_obj.GetInstanceGeometry(), subcat_map)
            except Exception:
                pass


def _get_category_template_params(category):
    try:
        if category.CategoryType == CategoryType.Annotation:
            return ["VIS_GRAPHICS_ANNOTATION"]
        if category.CategoryType == CategoryType.AnalyticalModel:
            return ["VIS_GRAPHICS_ANALYTICAL_MODEL"]
    except Exception:
        pass
    return ["VIS_GRAPHICS_MODEL"]


def check_category_and_subcategories(host_doc, element_target, target_view):
    element = element_target.element
    category = element.Category
    results = []

    # Map category to host_doc if linked (BuiltInCategory shares same Id)
    host_cat_id = category.Id
    template_params = _get_category_template_params(category)

    try:
        if target_view.GetCategoryHidden(host_cat_id):
            if element_target.is_linked:
                results.append(CheckResult(
                    "possible",
                    "Category hidden in host view",
                    "{0} elements are hidden in the host view. Linked views set to 'By Host View' will also hide this category.".format(category.Name),
                    "Category: {0}".format(category.Name),
                    "Show this category in the target view or check RVT Link Display Settings.",
                    ACTION_SHOW_CATEGORY,
                    host_cat_id,
                    check_key="category_hidden:{0}".format(get_element_id_value(host_cat_id))
                ))
            else:
                res = CheckResult(
                    "confirmed",
                    "Hidden category",
                    "{0} elements are hidden in this view.".format(category.Name),
                    "Category: {0}".format(category.Name),
                    "Show this category in the target view.",
                    ACTION_SHOW_CATEGORY,
                    host_cat_id,
                    check_key="category_hidden:{0}".format(get_element_id_value(host_cat_id))
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
            return results
    except Exception as err:
        return [CheckResult(
            "possible",
            "Could not check category visibility",
            "Revit could not confirm category visibility.",
            str(err),
            "Open Visibility/Graphics and confirm the category manually.",
            check_key="category_hidden"
        )]

    # Category itself is visible -> check subcategories used by host element geometry
    if not element_target.is_linked:
        try:
            opts = Options()
            opts.IncludeNonVisibleObjects = False
            geom = element.get_Geometry(opts)
            subcat_map = {}
            _collect_geometry_subcategory_ids(host_doc, geom, subcat_map)
            hidden_subcats = []
            for subcat in subcat_map.values():
                try:
                    if target_view.GetCategoryHidden(subcat.Id):
                        hidden_subcats.append(subcat)
                except Exception:
                    pass

            if hidden_subcats and len(hidden_subcats) == len(subcat_map):
                names = ", ".join([sc.Name for sc in hidden_subcats])
                first_sc = hidden_subcats[0]
                res = CheckResult(
                    "confirmed",
                    "All element subcategories are hidden",
                    "The main category '{0}' is visible, but all geometry subcategories used by this element are hidden.".format(category.Name),
                    "Hidden subcategories: {0}".format(names),
                    "Turn on the hidden subcategory(ies) under {0} in Visibility/Graphics.".format(category.Name),
                    ACTION_SHOW_CATEGORY if len(hidden_subcats) == 1 else None,
                    first_sc.Id if len(hidden_subcats) == 1 else None,
                    check_key="subcategory_hidden:{0}".format(names)
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
                return results
            elif hidden_subcats:
                names = ", ".join([sc.Name for sc in hidden_subcats])
                results.append(CheckResult(
                    "possible",
                    "Some element subcategories are hidden",
                    "The category '{0}' is visible, but one or more geometry subcategories are turned off in this view.".format(category.Name),
                    "Hidden subcategories: {0}".format(names),
                    "Check subcategories under {0} in Visibility/Graphics.".format(category.Name),
                    check_key="subcategory_partial:{0}".format(names)
                ))
                return results
        except Exception:
            pass

    results.append(CheckResult(
        "passed",
        "Category is visible",
        "The element category is visible in the target view.",
        "Category: {0}".format(category.Name),
        "No correction needed.",
        check_key="category_hidden"
    ))
    return results


# -----------------------------------------------------------------------------
# View Filters
# -----------------------------------------------------------------------------

def filter_applies_to_element(revit_doc, filter_element, element):
    """Return (matches, uncertain). Avoids false positives on API errors."""
    if isinstance(filter_element, SelectionFilterElement):
        try:
            for selected_id in filter_element.GetElementIds():
                if ids_are_equal(selected_id, element.Id):
                    return True, False
        except Exception:
            return False, True
        return False, False

    if isinstance(filter_element, ParameterFilterElement):
        try:
            category_ids = list(filter_element.GetCategories())
            category_match = False
            for category_id in category_ids:
                if ids_are_equal(category_id, element.Category.Id):
                    category_match = True
                    break
            if not category_match:
                return False, False
        except Exception:
            return False, True

        try:
            element_filter = filter_element.GetElementFilter()
            if element_filter is None:
                # Filter has no rules -> applies to all elements in matching categories
                return True, False
            return bool(element_filter.PassesFilter(revit_doc, element.Id)), False
        except Exception:
            return False, True

    return False, False


def check_view_filters(revit_doc, element, target_view):
    results = []
    try:
        filter_ids = list(target_view.GetFilters())
    except Exception as err:
        return [CheckResult(
            "possible",
            "Could not check view filters",
            "Revit could not list filters on the target view.",
            str(err),
            "Open Visibility/Graphics and review view filters manually.",
            check_key="view_filters"
        )]

    invisible_matching_filters = []
    uncertain_invisible_filters = []
    visible_matching_filters = []

    for filter_id in filter_ids:
        filter_element = revit_doc.GetElement(filter_id)
        if filter_element is None:
            continue
        try:
            is_enabled = target_view.GetIsFilterEnabled(filter_id)
            if not is_enabled:
                continue
        except Exception:
            pass

        matches, uncertain = filter_applies_to_element(revit_doc, filter_element, element)
        if not matches and not uncertain:
            continue

        try:
            is_visible = target_view.GetFilterVisibility(filter_id)
        except Exception:
            is_visible = True

        if uncertain:
            if not is_visible:
                uncertain_invisible_filters.append(filter_element)
        elif is_visible:
            visible_matching_filters.append(filter_element)
        else:
            invisible_matching_filters.append(filter_element)

    for filter_element in invisible_matching_filters:
        res = CheckResult(
            "confirmed",
            "View filter hides the element",
            "An enabled view filter applies to this element and is set to invisible.",
            "Filter: {0}".format(filter_element.Name),
            "Show this filter in the target view or adjust its rules.",
            ACTION_SHOW_FILTER,
            filter_element.Id,
            check_key="filter_hidden:{0}".format(get_element_id_value(filter_element.Id))
        )
        results.append(_apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_FILTERS"], res))

    for filter_element in uncertain_invisible_filters:
        results.append(CheckResult(
            "possible",
            "View filter could not be evaluated",
            "An invisible view filter shares this element's category, but its rules could not be evaluated via API.",
            "Filter: {0}".format(filter_element.Name),
            "Check this filter's rules in Visibility/Graphics -> Filters.",
            check_key="filter_uncertain:{0}".format(get_element_id_value(filter_element.Id))
        ))

    if results:
        return results

    if visible_matching_filters:
        names = ", ".join([item.Name for item in visible_matching_filters])
        return [CheckResult(
            "passed",
            "Matching view filters are visible",
            "Matching filters are not hiding this element.",
            names,
            "No correction needed.",
            check_key="view_filters"
        )]

    return [CheckResult(
        "passed",
        "No hiding view filter found",
        "No invisible target-view filter was found for this element.",
        "Checked {0} filter(s).".format(len(filter_ids)),
        "No correction needed.",
        check_key="view_filters"
    )]


# -----------------------------------------------------------------------------
# Worksets
# -----------------------------------------------------------------------------

def check_workset(revit_doc, element, target_view, label_prefix=""):
    if not revit_doc.IsWorkshared:
        return CheckResult(
            "passed",
            "Worksharing is not enabled",
            "This model is not workshared, so workset visibility is not blocking the element.",
            "",
            "No correction needed.",
            check_key="workset"
        )

    try:
        workset_id = element.WorksetId
        workset_table = revit_doc.GetWorksetTable()
        workset = workset_table.GetWorkset(workset_id)
    except Exception as err:
        return CheckResult(
            "possible",
            "Could not check {0}workset".format(label_prefix),
            "Revit could not read the workset.",
            str(err),
            "Check workset visibility manually.",
            check_key="workset"
        )

    ws_key = "workset:{0}".format(get_element_id_value(workset_id))

    try:
        if hasattr(workset, "IsOpen") and not workset.IsOpen:
            return CheckResult(
                "confirmed",
                "{0}Workset is closed".format(label_prefix.capitalize()),
                "The workset is closed in this session.",
                "Workset: {0}".format(workset.Name),
                "Open the workset in Collaborate -> Worksets before expecting this element to display.",
                check_key=ws_key
            )
    except Exception:
        pass

    try:
        view_visibility = target_view.GetWorksetVisibility(workset_id)
        if view_visibility == WorksetVisibility.Hidden:
            res = CheckResult(
                "confirmed",
                "{0}Workset hidden in target view".format(label_prefix.capitalize()),
                "The workset is hidden in the target view.",
                "Workset: {0}".format(workset.Name),
                "Show this workset in the target view.",
                ACTION_SHOW_WORKSET,
                workset_id,
                check_key=ws_key
            )
            return _apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_WORKSETS"], res)
    except Exception:
        view_visibility = None

    try:
        default_visibility = WorksetDefaultVisibilitySettings.GetWorksetDefaultVisibilitySettings(revit_doc)
        if view_visibility == WorksetVisibility.UseGlobalSetting:
            if not default_visibility.IsWorksetVisible(workset_id):
                res = CheckResult(
                    "confirmed",
                    "{0}Workset hidden by default visibility".format(label_prefix.capitalize()),
                    "The workset is hidden by the model's global default workset visibility.",
                    "Workset: {0}".format(workset.Name),
                    "Show this workset in the target view.",
                    ACTION_SHOW_WORKSET,
                    workset_id,
                    check_key=ws_key
                )
                return _apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_WORKSETS"], res)
    except Exception:
        pass

    return CheckResult(
        "passed",
        "{0}Workset is not hidden".format(label_prefix.capitalize()),
        "The workset does not appear to be hidden in the target view.",
        "Workset: {0}".format(workset.Name),
        "No correction needed.",
        check_key=ws_key
    )


# -----------------------------------------------------------------------------
# Phases (with PhaseFilter evaluation!)
# -----------------------------------------------------------------------------

def get_phase_order(revit_doc):
    result = {}
    try:
        phases = list(revit_doc.Phases)
        for index, phase in enumerate(phases):
            result[get_element_id_value(phase.Id)] = index
    except Exception:
        pass
    return result


def check_phase(revit_doc, element, target_view):
    view_phase_id = get_parameter_element_id(target_view, BuiltInParameter.VIEW_PHASE)
    phase_filter_id = get_parameter_element_id(target_view, BuiltInParameter.VIEW_PHASE_FILTER)
    created_phase_id = get_parameter_element_id(element, BuiltInParameter.PHASE_CREATED)
    demolished_phase_id = get_parameter_element_id(element, BuiltInParameter.PHASE_DEMOLISHED)

    if not id_is_valid(view_phase_id):
        return CheckResult(
            "possible",
            "Target view phase not available",
            "The target view phase could not be read.",
            "",
            "Open the view phase settings manually.",
            check_key="phase"
        )

    view_phase_name = get_name(revit_doc, view_phase_id)
    created_phase_name = get_name(revit_doc, created_phase_id)
    demolished_phase_name = get_name(revit_doc, demolished_phase_id)
    phase_filter_name = get_name(revit_doc, phase_filter_id)

    # Prefer Revit's native Element.GetPhaseStatus(view_phase_id) + PhaseFilter presentation
    try:
        phase_status = element.GetPhaseStatus(view_phase_id)
    except Exception:
        phase_status = None

    if phase_status == ElementOnPhaseStatus.Future:
        return CheckResult(
            "confirmed",
            "Element is created after the view phase",
            "The element belongs to a future phase relative to the target view.",
            "Created: '{0}'; View phase: '{1}'; Phase filter: '{2}'.".format(
                created_phase_name, view_phase_name, phase_filter_name
            ),
            "Use a view set to the element's phase, or change the target view's Phase.",
            check_key="phase"
        )

    if phase_status == ElementOnPhaseStatus.Past:
        return CheckResult(
            "confirmed",
            "Element was demolished before the view phase",
            "The element was demolished in an earlier phase than the target view.",
            "Created: '{0}'; Demolished: '{1}'; View phase: '{2}'.".format(
                created_phase_name, demolished_phase_name, view_phase_name
            ),
            "Use an earlier phase view or review the element's Phase Demolished parameter.",
            check_key="phase"
        )

    # Evaluate PhaseFilter for Existing / New / Demolished / Temporary
    if phase_status in (
        ElementOnPhaseStatus.Existing,
        ElementOnPhaseStatus.New,
        ElementOnPhaseStatus.Demolished,
        ElementOnPhaseStatus.Temporary,
    ):
        phase_filter = revit_doc.GetElement(phase_filter_id) if id_is_valid(phase_filter_id) else None
        if isinstance(phase_filter, PhaseFilter):
            try:
                presentation = phase_filter.GetPhaseStatusPresentation(phase_status)
                if presentation == PhaseStatusPresentation.DontShow:
                    return CheckResult(
                        "confirmed",
                        "Hidden by view Phase Filter",
                        "The element's phase status is '{0}', which is set to 'Not Displayed' by Phase Filter '{1}'.".format(
                            phase_status, phase_filter_name
                        ),
                        "Status: {0}; Created: '{1}'; Demolished: '{2}'; View phase: '{3}'; Phase filter: '{4}'.".format(
                            phase_status, created_phase_name, demolished_phase_name, view_phase_name, phase_filter_name
                        ),
                        "Change the target view's Phase Filter (e.g., to 'Show All' or 'Show Complete') or adjust the Phase Filter settings.",
                        check_key="phase"
                    )
                return CheckResult(
                    "passed",
                    "Phase and Phase Filter allow display",
                    "The element phase status ({0}) is displayed by Phase Filter '{1}'.".format(
                        phase_status, phase_filter_name
                    ),
                    "View phase: {0}; Phase filter: {1}; Presentation: {2}".format(
                        view_phase_name, phase_filter_name, presentation
                    ),
                    "No correction needed.",
                    check_key="phase"
                )
            except Exception:
                pass

    # Fallback to phase ordering when GetPhaseStatus / PhaseFilter is unavailable
    phase_order = get_phase_order(revit_doc)
    view_order = phase_order.get(get_element_id_value(view_phase_id))
    created_order = phase_order.get(get_element_id_value(created_phase_id))
    demolished_order = phase_order.get(get_element_id_value(demolished_phase_id))

    if view_order is not None and created_order is not None and created_order > view_order:
        return CheckResult(
            "confirmed",
            "Element is created after the view phase",
            "The selected element belongs to a later project phase than the view is showing.",
            "Element was created in '{0}', but the target view is set to '{1}'.".format(
                created_phase_name, view_phase_name
            ),
            "Use a view set to the element's phase, or review the target view's Phase setting.",
            check_key="phase"
        )

    if view_order is not None and demolished_order is not None and demolished_order <= view_order:
        return CheckResult(
            "possible",
            "Element may be demolished for this view phase",
            "The element demolition phase may affect visibility in this target view.",
            "Demolished: {0}; view phase: {1}; phase filter: {2}".format(
                demolished_phase_name, view_phase_name, phase_filter_name
            ),
            "Review the view phase and phase filter.",
            check_key="phase"
        )

    if id_is_valid(created_phase_id) or id_is_valid(demolished_phase_id):
        return CheckResult(
            "passed",
            "No obvious phase blocker",
            "The element phase data does not show an obvious conflict with the target view phase.",
            "View phase: {0}; Phase filter: {1}".format(view_phase_name, phase_filter_name),
            "No correction needed.",
            check_key="phase"
        )

    return CheckResult(
        "passed",
        "Element has no phase parameters",
        "This element does not use phase-created or phase-demolished parameters.",
        "",
        "No correction needed.",
        check_key="phase"
    )


# -----------------------------------------------------------------------------
# Design Options (with Primary vs Secondary check!)
# -----------------------------------------------------------------------------

def check_design_option(revit_doc, element, target_view):
    design_option_parameter = get_built_in_parameter("DESIGN_OPTION_ID")
    view_option_parameter = get_built_in_parameter("VIEWER_OPTION_VISIBILITY")

    if design_option_parameter is None:
        return CheckResult(
            "possible",
            "Could not check design option",
            "This Revit API did not expose the expected design option parameter.",
            "",
            "Review design option settings manually.",
            check_key="design_option"
        )

    element_option_id = get_parameter_element_id(element, design_option_parameter)
    if not id_is_valid(element_option_id):
        return CheckResult(
            "passed",
            "Element is in Main Model (no design option)",
            "The element does not belong to a design option.",
            "",
            "No correction needed.",
            check_key="design_option"
        )

    element_option = revit_doc.GetElement(element_option_id)
    element_option_name = get_name(revit_doc, element_option_id)
    is_primary = getattr(element_option, "IsPrimary", None) if element_option is not None else None

    try:
        view_option_id = (
            get_parameter_element_id(target_view, view_option_parameter)
            if view_option_parameter is not None
            else ElementId.InvalidElementId
        )
    except Exception:
        view_option_id = ElementId.InvalidElementId

    if id_is_valid(view_option_id):
        if not ids_are_equal(view_option_id, element_option_id):
            return CheckResult(
                "confirmed",
                "Different design option",
                "The target view is locked to a different design option than the element.",
                "Element option: '{0}'; Target view option: '{1}'.".format(
                    element_option_name, get_name(revit_doc, view_option_id)
                ),
                "Change the target view's Visibility/Graphics -> Design Options setting.",
                check_key="design_option"
            )
        return CheckResult(
            "passed",
            "Matching design option",
            "The target view is set to display this element's design option.",
            "Option: {0}".format(element_option_name),
            "No correction needed.",
            check_key="design_option"
        )

    # View is set to <Automatic>
    if is_primary is False:
        return CheckResult(
            "confirmed",
            "Secondary design option hidden by Automatic view setting",
            "The element belongs to a Secondary design option, while the target view uses <Automatic> (which only shows Primary options unless overridden per option set).",
            "Element option: '{0}' (Secondary)".format(element_option_name),
            "In Visibility/Graphics -> Design Options, set the option set to '{0}' or make this option Primary.".format(element_option_name),
            check_key="design_option"
        )

    if is_primary is True:
        return CheckResult(
            "passed",
            "Primary design option visible in Automatic view",
            "The element is in a Primary design option and the target view is not overriding it to another option.",
            "Element option: '{0}' (Primary)".format(element_option_name),
            "No correction needed.",
            check_key="design_option"
        )

    return CheckResult(
        "possible",
        "Design option may affect visibility",
        "The element belongs to a design option.",
        "Element option: {0}".format(element_option_name),
        "Confirm the target view's Visibility/Graphics -> Design Options settings.",
        check_key="design_option"
    )


# -----------------------------------------------------------------------------
# Plan View Range & Plan Regions
# -----------------------------------------------------------------------------

def _find_intersecting_plan_regions(revit_doc, target_view, element_box):
    """Return list of Plan Region elements in target_view whose XY bounding box intersects element_box."""
    regions = []
    try:
        collector = FilteredElementCollector(revit_doc, target_view.Id).OfCategory(
            BuiltInCategory.OST_PlanViewRegion
        )
        for region in collector:
            rbox = region.get_BoundingBox(target_view)
            if rbox is None:
                continue
            if (
                element_box.Max.X >= rbox.Min.X and element_box.Min.X <= rbox.Max.X and
                element_box.Max.Y >= rbox.Min.Y and element_box.Min.Y <= rbox.Max.Y
            ):
                regions.append(region)
    except Exception:
        pass
    return regions


def check_plan_view_range(revit_doc, element_target, target_view):
    if not isinstance(target_view, ViewPlan):
        return CheckResult(
            "passed",
            "View range does not apply",
            "The target view is not a plan view with a normal view range.",
            "View type: {0}".format(target_view.ViewType),
            "No correction needed.",
            check_key="view_range"
        )

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        return CheckResult(
            "possible",
            "Could not check view range",
            "Revit did not return a model bounding box for this element.",
            "",
            "Open View Range and compare it manually.",
            check_key="view_range"
        )

    try:
        view_range = target_view.GetViewRange()
        top_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.TopClipPlane)
        bottom_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.BottomClipPlane)
        depth_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.ViewDepthPlane)
        top_elevation = top_info["elevation"] if top_info else None
        bottom_elevation = bottom_info["elevation"] if bottom_info else None
        depth_elevation = depth_info["elevation"] if depth_info else None
    except Exception as err:
        return CheckResult(
            "possible",
            "Could not check view range",
            "Revit could not read the target view range.",
            str(err),
            "Open View Range and compare it manually.",
            check_key="view_range"
        )

    lower_candidates = [e for e in [bottom_elevation, depth_elevation] if e is not None]
    lower_elevation = min(lower_candidates) if lower_candidates else None

    evidence_parts = [
        "Element min: {0}".format(format_mm(element_box.Min.Z)),
        "Element max: {0}".format(format_mm(element_box.Max.Z)),
    ]
    location_z_extents = get_element_location_curve_z_extents(element_target)
    if location_z_extents:
        location_min_z, location_max_z, location_label = location_z_extents
        evidence_parts.append("{0} min: {1}".format(location_label, format_mm(location_min_z)))
        evidence_parts.append("{0} max: {1}".format(location_label, format_mm(location_max_z)))
    else:
        location_min_z = None
        location_max_z = None
        location_label = None
    if top_elevation is not None:
        evidence_parts.append("View top: {0}".format(format_mm(top_elevation)))
    if lower_elevation is not None:
        evidence_parts.append("View lower/depth: {0}".format(format_mm(lower_elevation)))

    plan_regions = _find_intersecting_plan_regions(revit_doc, target_view, element_box)
    if plan_regions:
        evidence_parts.append("Intersecting Plan Region(s): {0}".format(len(plan_regions)))

    evidence = "; ".join(evidence_parts)

    def _make_vr_blocker(explanation, direction):
        res = CheckResult(
            "confirmed",
            "Outside view range",
            explanation,
            evidence,
            "Adjust the target view range to include the element.",
            ACTION_ADJUST_VIEW_RANGE,
            {"direction": direction},
            check_key="view_range"
        )
        return _apply_template_lock(revit_doc, target_view, ["PLAN_VIEW_RANGE"], res)

    if location_label and top_elevation is not None and location_min_z > top_elevation:
        return _make_vr_blocker(
            "The element's {0} is above the target plan view's top plane.".format(location_label.lower()),
            "raise_top"
        )

    if location_label and lower_elevation is not None and location_max_z < lower_elevation:
        return _make_vr_blocker(
            "The element's {0} is below the target plan view's lower view range.".format(location_label.lower()),
            "lower_range"
        )

    if top_elevation is not None and element_box.Min.Z > top_elevation:
        return _make_vr_blocker(
            "The element is above the target plan view's top plane.",
            "raise_top"
        )

    if lower_elevation is not None and element_box.Max.Z < lower_elevation:
        return _make_vr_blocker(
            "The element is below the target plan view's lower view range.",
            "lower_range"
        )

    if plan_regions:
        return CheckResult(
            "possible",
            "Plan Region overrides view range at this location",
            "The element is inside the main view range, but {0} Plan Region(s) overlap its XY location and may override the local View Range.".format(len(plan_regions)),
            evidence,
            "Inspect the overlapping Plan Region's View Range in the target view.",
            check_key="view_range_plan_region"
        )

    if top_elevation is None or lower_elevation is None:
        return CheckResult(
            "possible",
            "View range may affect visibility",
            "The target view range could only be partially read (e.g. Unlimited top/depth).",
            evidence,
            "Open View Range and confirm the top, bottom, and view depth settings.",
            check_key="view_range"
        )

    return CheckResult(
        "passed",
        "Inside view range",
        "The element vertical extents intersect the target plan view range.",
        evidence,
        "No correction needed.",
        check_key="view_range"
    )


# -----------------------------------------------------------------------------
# MEP Above-Cut Discipline Diagnostic
# -----------------------------------------------------------------------------

def is_mep_discipline_sensitive_category(element):
    category_id = get_category_id_value(element)
    if category_id is not None:
        for bic_name in MEP_DISCIPLINE_SENSITIVE_BIC_NAMES:
            bic_value = get_built_in_category_value(bic_name)
            if bic_value is not None and category_id == bic_value:
                return {
                    "is_mep": True,
                    "confidence": "inferred / strong",
                    "source": "BuiltInCategory {0}".format(bic_name),
                }

    try:
        category_name = element.Category.Name.strip().lower() if element.Category else ""
    except Exception:
        category_name = ""

    if category_name in MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES:
        return {
            "is_mep": True,
            "confidence": "inferred / medium",
            "source": "Category name '{0}'".format(get_category_label(element)),
        }

    return {
        "is_mep": False,
        "confidence": "not matched",
        "source": "Category is not in the supported MEP category list",
    }


def get_element_z_extents_for_mep_discipline(element_target):
    box_extents = get_element_bounding_box_z_extents(element_target)
    if box_extents:
        min_z, max_z, source = box_extents
        return {
            "has_valid_extents": True,
            "min_z": min_z,
            "max_z": max_z,
            "source": source,
            "confidence": "calculated",
        }

    geometry_extents = get_element_geometry_z_extents(element_target)
    if geometry_extents:
        min_z, max_z, source, confidence = geometry_extents
        return {
            "has_valid_extents": True,
            "min_z": min_z,
            "max_z": max_z,
            "source": source,
            "confidence": confidence,
        }

    curve_extents = get_element_location_curve_z_extents(element_target)
    if curve_extents:
        min_z, max_z, source = curve_extents
        return {
            "has_valid_extents": True,
            "min_z": min_z,
            "max_z": max_z,
            "source": source,
            "confidence": "approximate",
        }

    return {
        "has_valid_extents": False,
        "min_z": None,
        "max_z": None,
        "source": "Not available",
        "confidence": "unknown",
    }


def classify_vertical_position(min_z, max_z, cut_z, top_z, bottom_z, view_depth_z, tolerance):
    if min_z is None or max_z is None or cut_z is None or top_z is None:
        return "unknown"
    if min_z > top_z + tolerance:
        return "above_top"
    if max_z > top_z + tolerance:
        return "partially_above_top"
    if min_z > cut_z + tolerance and max_z <= top_z + tolerance:
        return "entirely_above_cut_inside_top"
    if min_z <= cut_z + tolerance and max_z >= cut_z - tolerance:
        return "intersects_cut"
    if view_depth_z is not None and max_z < view_depth_z - tolerance:
        return "below_view_depth"
    if bottom_z is not None and max_z < bottom_z - tolerance:
        return "below_bottom"
    if max_z < cut_z - tolerance:
        return "entirely_below_cut"
    return "unknown"


def make_mep_above_cut_evidence(target_view, element, discipline_parameter, mep_info, z_info, planes, vertical_case):
    discipline_label = get_parameter_value_label(discipline_parameter) if discipline_parameter else "Not available"
    discipline_raw = get_parameter_raw_label(discipline_parameter) if discipline_parameter else "None"
    category_name = get_category_label(element)
    category_id = get_category_id_value(element)
    category_id_label = "None" if category_id is None else str(category_id)
    element_class = get_element_class_label(element)

    if z_info and z_info.get("has_valid_extents"):
        element_min = format_mm(z_info.get("min_z"))
        element_max = format_mm(z_info.get("max_z"))
        elevation_source = z_info.get("source", "Unknown")
        z_confidence = z_info.get("confidence", "unknown")
    else:
        element_min = "Not available"
        element_max = "Not available"
        elevation_source = "Not available"
        z_confidence = "unknown"

    cut_info = planes.get("cut") if planes else None
    top_info = planes.get("top") if planes else None

    return "; ".join([
        "Target view type: {0}".format(target_view.ViewType),
        "View discipline: {0} (raw: {1})".format(discipline_label, discipline_raw),
        "Element category: {0} (id: {1})".format(category_name, category_id_label),
        "Element class: {0}".format(element_class),
        "MEP category match: {0}".format(mep_info.get("source", "Unknown")),
        "MEP confidence: {0}".format(mep_info.get("confidence", "unknown")),
        "Element min elevation: {0}".format(element_min),
        "Element max elevation: {0}".format(element_max),
        "Elevation source: {0} ({1})".format(elevation_source, z_confidence),
        "Cut Plane elevation: {0}".format(format_optional_mm(cut_info["elevation"]) if cut_info else "Not available"),
        "Top Plane elevation: {0}".format(format_optional_mm(top_info["elevation"]) if top_info else "Not available"),
        "Vertical case: {0}".format(vertical_case),
    ])


def check_mep_above_cut_plane_discipline_issue(revit_doc, element_target, target_view):
    element = element_target.element
    discipline_parameter = get_view_discipline_parameter(target_view)

    if not is_plan_view_with_view_range(target_view):
        return CheckResult(
            "passed",
            "MEP above-cut discipline check does not apply",
            "The target view is not a plan view where Plan View Range is relevant.",
            "View type: {0}".format(target_view.ViewType),
            "No correction needed.",
            check_key="mep_above_cut"
        )

    mep_info = is_mep_discipline_sensitive_category(element)
    if not mep_info.get("is_mep"):
        return CheckResult(
            "passed",
            "MEP above-cut discipline check does not apply",
            "The selected element is not in a supported MEP discipline-sensitive category.",
            "Element category: {0}".format(get_category_label(element)),
            "No correction needed.",
            check_key="mep_above_cut"
        )

    planes = get_view_range_absolute_planes(revit_doc, target_view)
    if planes is None:
        return CheckResult(
            "possible",
            "Could not check MEP above-cut condition",
            "Revit did not return a usable Plan View Range with Cut Plane and Top Plane elevations.",
            "Element category: {0}".format(get_category_label(element)),
            "Review View Range and View Discipline manually.",
            check_key="mep_above_cut"
        )

    z_info = get_element_z_extents_for_mep_discipline(element_target)
    if not z_info.get("has_valid_extents"):
        return CheckResult(
            "possible",
            "Could not check MEP above-cut condition",
            "Revit did not return usable element vertical extents.",
            make_mep_above_cut_evidence(target_view, element, discipline_parameter, mep_info, z_info, planes, "unknown"),
            "Review View Range, View Discipline, and the element elevation manually.",
            check_key="mep_above_cut"
        )

    bottom_info = planes.get("bottom")
    depth_info = planes.get("depth")
    bottom_z = bottom_info["elevation"] if bottom_info else None
    depth_z = depth_info["elevation"] if depth_info else None
    vertical_case = classify_vertical_position(
        z_info.get("min_z"),
        z_info.get("max_z"),
        planes["cut"]["elevation"],
        planes["top"]["elevation"],
        bottom_z,
        depth_z,
        ELEVATION_TOLERANCE_FEET
    )
    evidence = make_mep_above_cut_evidence(target_view, element, discipline_parameter, mep_info, z_info, planes, vertical_case)

    if vertical_case == "above_top":
        return CheckResult(
            "passed",
            "MEP above-cut discipline check does not apply",
            "The element is above the Top Plane, so the ordinary View Range check explains this condition.",
            evidence,
            "No correction needed.",
            check_key="mep_above_cut"
        )

    if vertical_case != "entirely_above_cut_inside_top":
        return CheckResult(
            "passed",
            "MEP element is not entirely above the Cut Plane",
            "The element does not sit entirely above the Cut Plane while remaining below the Top Plane.",
            evidence,
            "No correction needed.",
            check_key="mep_above_cut"
        )

    discipline_name = get_view_discipline_name(discipline_parameter)

    if discipline_name in ["Architectural", "Structural"]:
        return CheckResult(
            "possible",
            "Above Cut Plane in {0} View".format(discipline_name),
            "Likely discipline-dependent visibility condition. The element lies above the view's Cut Plane but below its Top Plane. At this position, visibility of MEP elements can depend on the view discipline.",
            evidence,
            "Review View Discipline and View Range. Use an appropriate MEP or Coordination view, or consider a Plan Region.",
            check_key="mep_above_cut"
        )

    if discipline_name in ["Mechanical", "Electrical", "Plumbing", "Coordination"]:
        return CheckResult(
            "passed",
            "Above Cut Plane - Discipline Usually Allows MEP Display",
            "The element is above the Cut Plane, but this position alone does not normally explain invisibility in a {0} view.".format(discipline_name),
            evidence,
            "No correction needed.",
            check_key="mep_above_cut"
        )

    return CheckResult(
        "possible",
        "Above Cut Plane with Unknown View Discipline",
        "The element is above the Cut Plane and below the Top Plane, but the target view Discipline could not be classified safely.",
        evidence,
        "Review the target view Discipline manually.",
        check_key="mep_above_cut"
    )


# -----------------------------------------------------------------------------
# Crop Region, Scope Box, Far Clipping & 3D Section Box
# -----------------------------------------------------------------------------

def check_crop_or_section_box(revit_doc, element_target, target_view):
    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        return CheckResult(
            "possible",
            "Element bounding box not available",
            "Revit did not return a model bounding box for this element.",
            "",
            "Try opening the target view and using Zoom to Selection.",
            check_key="crop_section_box"
        )

    if isinstance(target_view, View3D):
        try:
            if target_view.IsSectionBoxActive:
                section_box = target_view.GetSectionBox()
                if not boxes_intersect(element_box, section_box, check_z=True):
                    return CheckResult(
                        "confirmed",
                        "Outside the 3D section box",
                        "The element bounding box is outside the target view section box.",
                        "Target view: {0}".format(target_view.Name),
                        "Adjust the 3D section box.",
                        check_key="crop_section_box"
                    )
                return CheckResult(
                    "passed",
                    "Inside the 3D section box",
                    "The element bounding box intersects the target view section box.",
                    "Target view: {0}".format(target_view.Name),
                    "No correction needed.",
                    check_key="crop_section_box"
                )
        except Exception as err:
            return CheckResult(
                "possible",
                "Could not check 3D section box",
                "Revit could not compare the element with the section box.",
                str(err),
                "Review the section box manually.",
                check_key="crop_section_box"
            )

    try:
        if hasattr(target_view, "CropBoxActive") and target_view.CropBoxActive:
            crop_box = target_view.CropBox
            # For Section/Elevation with Far Clipping disabled, do not clip on Z depth
            check_z = True
            far_clip_note = ""
            if not isinstance(target_view, ViewPlan):
                if not is_far_clipping_active(target_view):
                    check_z = False
                    far_clip_note = " (Far Clipping is off - checked 2D crop extents only)"

            scope_box_id, scope_box_name = get_scope_box_info(revit_doc, target_view)
            has_scope_box = id_is_valid(scope_box_id)

            is_non_rectangular = False
            try:
                shape_mgr = target_view.GetCropRegionShapeManager()
                if shape_mgr and (shape_mgr.Split or shape_mgr.ShapeHasBeenModified):
                    is_non_rectangular = True
            except Exception:
                pass

            if not boxes_intersect(element_box, crop_box, check_z=check_z):
                evidence = "Target view: {0}{1}".format(target_view.Name, far_clip_note)
                if has_scope_box:
                    return CheckResult(
                        "confirmed",
                        "Outside the crop region (controlled by Scope Box)",
                        "The element bounding box is outside the target view crop region, which is controlled by Scope Box '{0}'.".format(scope_box_name),
                        "{0}; Scope Box: {1}".format(evidence, scope_box_name),
                        "Expand Scope Box '{0}' or set Scope Box to None on this view.".format(scope_box_name),
                        check_key="crop_section_box",
                        lock_reason="Controlled by Scope Box: '{0}'".format(scope_box_name)
                    )

                if is_non_rectangular:
                    return CheckResult(
                        "confirmed",
                        "Outside the custom crop region",
                        "The element bounding box is outside the target view's non-rectangular/split crop region.",
                        evidence,
                        "Edit the crop boundary manually in the target view (custom crop shapes cannot be auto-expanded safely).",
                        check_key="crop_section_box"
                    )

                return CheckResult(
                    "confirmed",
                    "Outside the crop region",
                    "The element bounding box is outside the target view crop region.",
                    evidence,
                    "Expand the target view crop boundary so it includes the selected element with a 300 mm margin. This may reveal more of the model in this view.",
                    ACTION_EXPAND_CROP_REGION,
                    check_key="crop_section_box"
                )

            if is_non_rectangular:
                return CheckResult(
                    "possible",
                    "Custom / split crop region may still exclude element",
                    "The element intersects the outer bounding box of the crop region, but the view uses a non-rectangular or split crop shape.",
                    "Target view: {0}".format(target_view.Name),
                    "Verify the custom crop boundary in the target view.",
                    check_key="crop_section_box"
                )

            return CheckResult(
                "passed",
                "Inside the crop region",
                "The element bounding box intersects the target view crop region{0}.".format(far_clip_note),
                "Target view: {0}".format(target_view.Name),
                "No correction needed.",
                check_key="crop_section_box"
            )
    except Exception as err:
        return CheckResult(
            "possible",
            "Could not check crop region",
            "Revit could not compare the element with the crop region.",
            str(err),
            "Review the crop region manually.",
            check_key="crop_section_box"
        )

    return CheckResult(
        "passed",
        "No active crop or section blocker found",
        "The target view has no active crop or section condition that obviously excludes the element.",
        "",
        "No correction needed.",
        check_key="crop_section_box"
    )


# -----------------------------------------------------------------------------
# Detail Level Check
# -----------------------------------------------------------------------------

def _has_any_geometry(element, detail_level):
    try:
        opts = Options()
        opts.DetailLevel = detail_level
        opts.IncludeNonVisibleObjects = False
        geom = element.get_Geometry(opts)
        if geom is None:
            return False
        for _ in geom:
            return True
    except Exception:
        return None
    return False


def check_detail_level(element_target, target_view):
    try:
        view_detail = target_view.DetailLevel
    except Exception:
        return CheckResult(
            "passed",
            "Detail level not applicable",
            "The target view does not expose a Detail Level.",
            "",
            "No correction needed.",
            check_key="detail_level"
        )

    if view_detail == ViewDetailLevel.Fine:
        return CheckResult(
            "passed",
            "Detail level is Fine",
            "The target view Detail Level is set to Fine.",
            "Detail Level: Fine",
            "No correction needed.",
            check_key="detail_level"
        )

    has_at_view = _has_any_geometry(element_target.element, view_detail)
    has_at_fine = _has_any_geometry(element_target.element, ViewDetailLevel.Fine)

    if has_at_view is False and has_at_fine is True:
        return CheckResult(
            "possible",
            "Element has no geometry at view Detail Level ({0})".format(view_detail),
            "The element returned no visible geometry at Detail Level '{0}', but does have geometry at 'Fine'.".format(view_detail),
            "Target view Detail Level: {0}".format(view_detail),
            "Change the target view Detail Level (or the category's Detail Level override) to Medium or Fine.",
            check_key="detail_level"
        )

    return CheckResult(
        "passed",
        "Detail level appears compatible",
        "Element geometry is present at the target view's Detail Level ({0}).".format(view_detail),
        "Detail Level: {0}".format(view_detail),
        "No correction needed.",
        check_key="detail_level"
    )


# -----------------------------------------------------------------------------
# View-specific check
# -----------------------------------------------------------------------------

def check_view_specific(revit_doc, element, target_view):
    try:
        owner_view_id = element.OwnerViewId
    except Exception:
        owner_view_id = ElementId.InvalidElementId

    if not id_is_valid(owner_view_id):
        return CheckResult(
            "passed",
            "Element can appear in other views",
            "This is a model element, not a view-only annotation or detail item.",
            "",
            "No correction needed.",
            check_key="view_specific"
        )

    if ids_are_equal(owner_view_id, target_view.Id):
        return CheckResult(
            "passed",
            "Element belongs to the target view",
            "This view-only annotation or detail item belongs to the target view.",
            "Owner view: {0}".format(target_view.Name),
            "No correction needed.",
            check_key="view_specific"
        )

    return CheckResult(
        "confirmed",
        "Element belongs to another view",
        "This view-only annotation or detail item belongs to another view.",
        "Owner view: {0}".format(get_name(revit_doc, owner_view_id)),
        "Use the owner view or recreate the annotation/detail item in the target view.",
        check_key="view_specific"
    )


# -----------------------------------------------------------------------------
# Main Analyzer
# -----------------------------------------------------------------------------

def analyze_visibility(host_doc, element_target, target_view):
    results = []
    element = element_target.element

    if element_target.is_linked:
        results.extend(check_link_instance_visibility(host_doc, element_target, target_view))
        results.append(check_temporary_hide_isolate(target_view, element_target))
        results.extend(check_category_and_subcategories(host_doc, element_target, target_view))
        results.append(check_plan_view_range(host_doc, element_target, target_view))
        results.append(check_mep_above_cut_plane_discipline_issue(host_doc, element_target, target_view))
        results.append(check_crop_or_section_box(host_doc, element_target, target_view))
        results.append(check_detail_level(element_target, target_view))
        return results

    results.append(check_view_specific(host_doc, element, target_view))
    results.append(check_temporary_hide_isolate(target_view, element_target))
    results.append(check_element_hidden(element, target_view))
    results.extend(check_category_and_subcategories(host_doc, element_target, target_view))
    results.extend(check_view_filters(host_doc, element, target_view))
    results.append(check_workset(host_doc, element, target_view))
    results.append(check_phase(host_doc, element, target_view))
    results.append(check_design_option(host_doc, element, target_view))
    results.append(check_plan_view_range(host_doc, element_target, target_view))
    results.append(check_mep_above_cut_plane_discipline_issue(host_doc, element_target, target_view))
    results.append(check_crop_or_section_box(host_doc, element_target, target_view))
    results.append(check_detail_level(element_target, target_view))
    return results
