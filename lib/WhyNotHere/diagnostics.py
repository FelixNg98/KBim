# -*- coding: utf-8 -*-
"""Visibility diagnostic checks for Why Not Here?"""

try:
    import Autodesk.Revit.DB as DB
    from Autodesk.Revit.DB import (
        BuiltInCategory,
        BuiltInParameter,
        CategoryType,
        ElementId,
        ElementOnPhaseStatus,
        FilteredElementCollector,
        GeometryInstance,
        ImportInstance,
        Options,
        ParameterFilterElement,
        Part,
        PartUtils,
        PartsVisibility,
        PhaseFilter,
        PhaseStatusPresentation,
        PlanViewPlane,
        PointCloudInstance,
        SelectionFilterElement,
        TemporaryViewMode,
        View3D,
        ViewDetailLevel,
        ViewPlan,
        WorksetDefaultVisibilitySettings,
        WorksetVisibility,
    )
except ImportError:
    DB = None
    BuiltInCategory = None
    BuiltInParameter = None
    CategoryType = None
    ElementId = None
    ElementOnPhaseStatus = None
    FilteredElementCollector = None
    GeometryInstance = None
    ImportInstance = None
    Options = None
    ParameterFilterElement = None
    Part = None
    PartUtils = None
    PartsVisibility = None
    PhaseFilter = None
    PhaseStatusPresentation = None
    PlanViewPlane = None
    PointCloudInstance = None
    SelectionFilterElement = None
    TemporaryViewMode = None
    View3D = None
    ViewDetailLevel = None
    ViewPlan = None
    WorksetDefaultVisibilitySettings = None
    WorksetVisibility = None

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text

try:
    from WhyNotHere.models import (
        ACTION_ADJUST_FAR_CLIP,
        ACTION_ADJUST_VIEW_RANGE,
        ACTION_EXPAND_CROP_REGION,
        ACTION_EXPAND_SECTION_BOX,
        ACTION_RESET_TEMP_HIDE,
        ACTION_SET_DETAIL_LEVEL,
        ACTION_SHOW_CATEGORY,
        ACTION_SHOW_FILTER,
        ACTION_SHOW_MASTER_CATEGORY,
        ACTION_SHOW_SUBCATEGORIES,
        ACTION_SHOW_WORKSET,
        ACTION_UNHIDE_ELEMENT,
        AnalysisReport,
        CheckResult,
        CROP_CLEARANCE_FEET,
        ELEVATION_TOLERANCE_FEET,
        FLOOR_PLAN_ABOVE_CUT_ALLOWED_BIC_NAMES,
        MEP_DISCIPLINE_SENSITIVE_BIC_NAMES,
        MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES,
    )
    from WhyNotHere.revit_utils import (
        boxes_intersect,
        check_ground_truth_visibility,
        format_length,
        format_optional_length,
        get_box_points_in_box_space,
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
        get_parameter_as_double,
        get_parameter_as_integer,
        get_parameter_element_id,
        get_parameter_raw_label,
        get_parameter_value_label,
        get_points_extents,
        get_scope_box_info,
        get_transformed_bounding_box,
        get_view_discipline_name,
        get_view_discipline_parameter,
        get_view_range_absolute_planes,
        get_view_range_plane_info,
        get_view_template,
        id_is_valid,
        ids_are_equal,
        is_ceiling_plan,
        is_controlled_by_view_template,
        is_far_clipping_active,
        is_plan_view_with_view_range,
        is_valid_object,
        is_valid_target,
    )
except ImportError:
    from lib.WhyNotHere.models import (
        ACTION_ADJUST_FAR_CLIP,
        ACTION_ADJUST_VIEW_RANGE,
        ACTION_EXPAND_CROP_REGION,
        ACTION_EXPAND_SECTION_BOX,
        ACTION_RESET_TEMP_HIDE,
        ACTION_SET_DETAIL_LEVEL,
        ACTION_SHOW_CATEGORY,
        ACTION_SHOW_FILTER,
        ACTION_SHOW_MASTER_CATEGORY,
        ACTION_SHOW_SUBCATEGORIES,
        ACTION_SHOW_WORKSET,
        ACTION_UNHIDE_ELEMENT,
        AnalysisReport,
        CheckResult,
        CROP_CLEARANCE_FEET,
        ELEVATION_TOLERANCE_FEET,
        FLOOR_PLAN_ABOVE_CUT_ALLOWED_BIC_NAMES,
        MEP_DISCIPLINE_SENSITIVE_BIC_NAMES,
        MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES,
    )
    from lib.WhyNotHere.revit_utils import (
        boxes_intersect,
        check_ground_truth_visibility,
        format_length,
        format_optional_length,
        get_box_points_in_box_space,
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
        get_parameter_as_double,
        get_parameter_as_integer,
        get_parameter_element_id,
        get_parameter_raw_label,
        get_parameter_value_label,
        get_points_extents,
        get_scope_box_info,
        get_transformed_bounding_box,
        get_view_discipline_name,
        get_view_discipline_parameter,
        get_view_range_absolute_planes,
        get_view_range_plane_info,
        get_view_template,
        id_is_valid,
        ids_are_equal,
        is_ceiling_plan,
        is_controlled_by_view_template,
        is_far_clipping_active,
        is_plan_view_with_view_range,
        is_valid_object,
        is_valid_target,
    )


def _apply_template_lock(revit_doc, target_view, param_names, result):
    """If the target setting is controlled by a View Template, disable auto-fix and explain why."""
    if not result.action_name:
        return result
    is_locked, template_name = is_controlled_by_view_template(revit_doc, target_view, param_names)
    if is_locked:
        result.action_name = None
        result.lock_reason = u"Controlled by View Template: '{0}'".format(template_name)
        result.recommendation = (
            u"{0} (Locked by View Template '{1}' - edit the template or detach it from the view.)"
        ).format(result.recommendation, template_name)
    return result


# -----------------------------------------------------------------------------
# Pure Report & History Helpers (Unit-Testable)
# -----------------------------------------------------------------------------

def merge_results_with_fixed_history(rechecked, fixed_history):
    """Preserve applied fixes (with Undo buttons) across Fix & Recheck cycles."""
    merged = []
    active_blocker_keys = set([
        item.check_key for item in rechecked if item.group == "confirmed"
    ])
    for key in list(fixed_history.keys()):
        if key in active_blocker_keys:
            del fixed_history[key]

    for fixed_item in fixed_history.values():
        merged.append(fixed_item)

    fixed_keys = set(fixed_history.keys())
    for item in rechecked:
        if item.check_key in fixed_keys and item.group == "passed":
            continue
        merged.append(item)
    return merged


def format_report_markdown(element_target, target_view_name, report):
    """Format diagnostic results into clean Markdown/text for clipboard sharing."""
    lines = [
        u"### Why Not Here? — Visibility Diagnostic Report",
        u"- **Element:** {0} ({1})".format(
            element_target.display_title if element_target else u"None",
            element_target.display_subtitle if element_target else u""
        ),
        u"- **Target View:** {0}".format(to_text(target_view_name)),
    ]
    if report.template_name:
        lines.append(u"- **View Template:** {0}".format(report.template_name))
    if report.actual_visibility is True:
        lines.append(u"- **Revit View Collector Check:** Element IS present/visible in target view")
    elif report.actual_visibility is False:
        lines.append(u"- **Revit View Collector Check:** Element is NOT present in target view")

    confirmed = [r for r in report.results if r.group == "confirmed" and not r.fixed]
    fixed = [r for r in report.results if r.fixed]
    possible = [r for r in report.results if r.group == "possible" and not r.fixed]
    passed = [r for r in report.results if r.group == "passed" and not r.fixed]

    lines.append(u"")
    lines.append(u"#### Confirmed Blockers ({0})".format(len(confirmed)))
    if not confirmed:
        lines.append(u"- None")
    for item in confirmed:
        lines.append(u"- **{0}**: {1}".format(item.title, item.explanation))
        if item.evidence:
            lines.append(u"  - *Evidence:* {0}".format(item.evidence))
        if item.lock_reason:
            lines.append(u"  - *Lock:* {0}".format(item.lock_reason))
        if item.recommendation:
            lines.append(u"  - *Recommended:* {0}".format(item.recommendation))

    if fixed:
        lines.append(u"")
        lines.append(u"#### Fixed in Session ({0})".format(len(fixed)))
        for item in fixed:
            lines.append(u"- **{0}**: {1}".format(item.title, item.fix_message or item.explanation))

    if possible:
        lines.append(u"")
        lines.append(u"#### Possible Issues ({0})".format(len(possible)))
        for item in possible:
            lines.append(u"- **{0}**: {1}".format(item.title, item.explanation))
            if item.evidence:
                lines.append(u"  - *Evidence:* {0}".format(item.evidence))
            if item.recommendation:
                lines.append(u"  - *Recommended:* {0}".format(item.recommendation))

    lines.append(u"")
    lines.append(u"#### Passed Checks ({0})".format(len(passed)))
    for item in passed:
        lines.append(u"- {0}".format(item.title))

    return u"\n".join(lines)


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
        if hasattr(target_view, "IsElementVisibleInTemporaryViewMode") and TemporaryViewMode is not None:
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
            u"Target view: {0}".format(to_text(target_view.Name)),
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
            u"Target view: {0}".format(to_text(target_view.Name)),
            "No correction needed.",
            check_key="temp_hide_isolate"
        )

    return CheckResult(
        "possible",
        "Temporary Hide/Isolate is active in target view",
        "Temporary Hide/Isolate mode is enabled on the target view and may be hiding this element.",
        u"Target view: {0}".format(to_text(target_view.Name)),
        "Reset Temporary Hide/Isolate in the target view.",
        ACTION_RESET_TEMP_HIDE,
        None,
        check_key="temp_hide_isolate",
        undoable=False
    )


# -----------------------------------------------------------------------------
# Master Visibility Toggles (Show Model / Annotation / Import / Analytical / PointClouds)
# -----------------------------------------------------------------------------

def check_master_category_visibility(host_doc, element_target, target_view):
    """Check Visibility/Graphics master checkboxes (AreModelCategoriesHidden, etc.)."""
    element = element_target.element
    category = getattr(element, "Category", None)

    prop_name = None
    group_label = None
    template_params = ["VIS_GRAPHICS_MODEL"]

    if PointCloudInstance is not None and isinstance(element, PointCloudInstance):
        prop_name = "ArePointCloudsHidden"
        group_label = "Point Clouds"
        template_params = ["VIS_GRAPHICS_POINT_CLOUDS"]
    elif ImportInstance is not None and isinstance(element, ImportInstance):
        prop_name = "AreImportCategoriesHidden"
        group_label = "Imported Categories"
        template_params = ["VIS_GRAPHICS_IMPORT"]
    elif category is not None:
        cat_type = getattr(category, "CategoryType", None)
        if CategoryType is not None and cat_type == CategoryType.Annotation:
            prop_name = "AreAnnotationCategoriesHidden"
            group_label = "Annotation Categories"
            template_params = ["VIS_GRAPHICS_ANNOTATION"]
        elif CategoryType is not None and cat_type == CategoryType.AnalyticalModel:
            prop_name = "AreAnalyticalModelCategoriesHidden"
            group_label = "Analytical Model Categories"
            template_params = ["VIS_GRAPHICS_ANALYTICAL_MODEL"]
        elif CategoryType is not None and cat_type == CategoryType.Model:
            prop_name = "AreModelCategoriesHidden"
            group_label = "Model Categories"
            template_params = ["VIS_GRAPHICS_MODEL"]
        elif cat_type is not None:
            # Handle mocked string enums cleanly in unit tests
            cat_str = to_text(cat_type)
            if "Annotation" in cat_str:
                prop_name = "AreAnnotationCategoriesHidden"
                group_label = "Annotation Categories"
                template_params = ["VIS_GRAPHICS_ANNOTATION"]
            elif "Analytical" in cat_str:
                prop_name = "AreAnalyticalModelCategoriesHidden"
                group_label = "Analytical Model Categories"
                template_params = ["VIS_GRAPHICS_ANALYTICAL_MODEL"]
            elif "Model" in cat_str:
                prop_name = "AreModelCategoriesHidden"
                group_label = "Model Categories"
                template_params = ["VIS_GRAPHICS_MODEL"]

    if not prop_name or not hasattr(target_view, prop_name):
        return CheckResult(
            "passed",
            "Master category visibility toggle is on",
            "No view-wide category group toggle is hiding this element.",
            "",
            "No correction needed.",
            check_key="master_category_visibility"
        )

    try:
        is_hidden = bool(getattr(target_view, prop_name))
    except Exception:
        is_hidden = False

    if is_hidden:
        res = CheckResult(
            "confirmed",
            u"All {0} are turned off in view".format(group_label),
            u"The master checkbox 'Show {0} in this view' is unchecked in Visibility/Graphics.".format(group_label.lower()),
            u"View property: {0} = True".format(prop_name),
            u"Re-enable 'Show {0} in this view' in Visibility/Graphics.".format(group_label.lower()),
            ACTION_SHOW_MASTER_CATEGORY,
            {"property": prop_name, "label": group_label},
            check_key=u"master_category:{0}".format(prop_name)
        )
        return _apply_template_lock(host_doc, target_view, template_params, res)

    return CheckResult(
        "passed",
        u"Master {0} toggle is enabled".format(group_label),
        u"The master Visibility/Graphics toggle for {0} is turned on.".format(group_label.lower()),
        u"View property: {0} = False".format(prop_name),
        "No correction needed.",
        check_key="master_category_visibility"
    )


# -----------------------------------------------------------------------------
# Linked Model Checks (including Revit 2024+ RevitLinkGraphicsSettings)
# -----------------------------------------------------------------------------

def check_link_instance_visibility(host_doc, element_target, target_view):
    """Run visibility checks on the hosting RevitLinkInstance and its link overrides."""
    results = []
    link_inst = element_target.link_instance
    if link_inst is None:
        return results, "by_host"

    link_name = to_text(getattr(link_inst, "Name", u"Revit Link"))
    link_doc = element_target.element_doc
    link_mode = "by_host"

    # 0. Check RevitLinkType loaded status
    try:
        link_type = host_doc.GetElement(link_inst.GetTypeId())
        if link_type is not None and hasattr(link_type, "GetLinkedFileStatus"):
            status = link_type.GetLinkedFileStatus()
            status_str = to_text(status)
            if "Loaded" not in status_str:
                results.append(CheckResult(
                    "confirmed",
                    "Revit link is not loaded",
                    u"The linked model '{0}' is currently '{1}'.".format(link_name, status_str),
                    u"Link status: {0}".format(status_str),
                    "Reload the Revit link in Manage Links.",
                    check_key=u"link_status:{0}".format(get_element_id_value(link_inst.Id))
                ))
    except Exception:
        link_type = None

    # 1. Link instance individually hidden
    try:
        if link_inst.IsHidden(target_view):
            results.append(CheckResult(
                "confirmed",
                "Revit link instance is hidden in view",
                "The Revit link containing this element is individually hidden in the target view.",
                u"Link: {0} (ID {1})".format(link_name, get_element_id_value(link_inst.Id)),
                "Unhide the Revit link instance in the target view.",
                ACTION_UNHIDE_ELEMENT,
                link_inst.Id,
                check_key=u"link_hidden:{0}".format(get_element_id_value(link_inst.Id))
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
                u"Category: {0}".format(to_text(link_inst.Category.Name)),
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

    # 3. Link instance workset hidden in host view
    ws_res = check_workset(host_doc, link_inst, target_view, label_prefix="Revit link ")
    if ws_res.group != "passed":
        results.append(ws_res)

    # 4. Linked element's own workset closed inside the linked document
    if link_doc is not None and getattr(link_doc, "IsWorkshared", False):
        try:
            el_ws_id = element_target.element.WorksetId
            el_ws = link_doc.GetWorksetTable().GetWorkset(el_ws_id)
            if el_ws is not None and hasattr(el_ws, "IsOpen") and not el_ws.IsOpen:
                results.append(CheckResult(
                    "confirmed",
                    "Linked element workset is closed in link",
                    u"Inside the linked model, workset '{0}' is closed.".format(to_text(el_ws.Name)),
                    u"Link: {0}; Linked workset: {1}".format(link_name, to_text(el_ws.Name)),
                    "Open Manage Links -> Manage Worksets and open this workset for the link.",
                    check_key=u"link_inner_workset:{0}".format(get_element_id_value(el_ws_id))
                ))
        except Exception:
            pass

    # 5. Link instance view filters in host view
    flt_results = check_view_filters(host_doc, link_inst, target_view)
    for item in flt_results:
        if item.group == "confirmed":
            item.title = u"View filter hides the Revit link"
            results.append(item)

    # 6. Revit 2024+ RVT Link Display Settings (GetLinkOverrides)
    if hasattr(target_view, "GetLinkOverrides"):
        try:
            link_settings = target_view.GetLinkOverrides(link_inst.Id)
            if link_settings is not None:
                vis_type_str = to_text(getattr(link_settings, "LinkVisibilityType", u"ByHostView"))
                if "ByLinkedView" in vis_type_str:
                    link_mode = "by_linked_view"
                    linked_view_id = getattr(link_settings, "LinkedViewId", None)
                    linked_view = link_doc.GetElement(linked_view_id) if (link_doc and id_is_valid(linked_view_id)) else None
                    if linked_view is not None:
                        lv_name = to_text(getattr(linked_view, "Name", u"Linked View"))
                        # Check linked element visibility inside that linked view
                        lv_hidden = check_element_hidden(element_target.element, linked_view)
                        if lv_hidden.group == "confirmed":
                            lv_hidden.title = u"Element hidden in referenced linked view"
                            lv_hidden.action_name = None
                            lv_hidden.evidence = u"Linked view: '{0}'; {1}".format(lv_name, lv_hidden.evidence)
                            lv_hidden.recommendation = u"Unhide the element in linked view '{0}' or change RVT Link Display Settings.".format(lv_name)
                            results.append(lv_hidden)
                        try:
                            if linked_view.GetCategoryHidden(element_target.element.Category.Id):
                                results.append(CheckResult(
                                    "confirmed",
                                    "Category hidden in referenced linked view",
                                    u"This link uses 'By Linked View' ('{0}'), where category '{1}' is turned off.".format(
                                        lv_name, get_category_label(element_target.element)
                                    ),
                                    u"Link mode: By Linked View ({0})".format(lv_name),
                                    u"Enable the category in linked view '{0}' or switch RVT Link Display Settings to By Host View / Custom.".format(lv_name),
                                    check_key="link_by_linked_view_cat"
                                ))
                        except Exception:
                            pass
                        lv_filters = check_view_filters(link_doc, element_target.element, linked_view)
                        for flt in lv_filters:
                            if flt.group == "confirmed":
                                flt.title = u"Linked view filter hides the element"
                                flt.action_name = None
                                flt.evidence = u"Linked view: '{0}'; {1}".format(lv_name, flt.evidence)
                                flt.recommendation = u"Adjust the filter in linked view '{0}' or switch RVT Link Display Settings.".format(lv_name)
                                results.append(flt)
                    else:
                        results.append(CheckResult(
                            "possible",
                            "Revit link uses 'By Linked View' display mode",
                            "This view overrides the Revit link with 'By Linked View', which controls category, filter, and detail visibility inside the link.",
                            u"Link: {0}; Mode: {1}".format(link_name, vis_type_str),
                            "Inspect Visibility/Graphics -> Revit Links -> Display Settings for this link.",
                            check_key="link_display_mode"
                        ))
                elif "Custom" in vis_type_str:
                    link_mode = "custom"
                    results.append(CheckResult(
                        "possible",
                        "Revit link uses 'Custom' display overrides",
                        "This target view defines Custom RVT Link Display Settings that can override categories, filters, worksets, or phases independently of the host view.",
                        u"Link: {0}; Mode: Custom".format(link_name),
                        "Open Visibility/Graphics -> Revit Links -> Display Settings (Custom) and verify the element's category, workset, and filters.",
                        check_key="link_display_mode"
                    ))
        except Exception:
            pass

    # 7. Host-to-Link Phase Mapping check
    try:
        if link_type is not None and hasattr(link_type, "GetPhaseMap") and link_doc is not None:
            view_phase_id = get_parameter_element_id(target_view, BuiltInParameter.VIEW_PHASE)
            phase_map = link_type.GetPhaseMap()
            if id_is_valid(view_phase_id) and phase_map is not None:
                mapped_link_phase_id = None
                for host_pid in phase_map.Keys:
                    if ids_are_equal(host_pid, view_phase_id):
                        mapped_link_phase_id = phase_map[host_pid]
                        break
                if id_is_valid(mapped_link_phase_id):
                    phase_res = check_phase(
                        link_doc,
                        element_target.element,
                        target_view,
                        override_view_phase_id=mapped_link_phase_id,
                        host_doc_for_filter=host_doc,
                    )
                    if phase_res.group != "passed":
                        phase_res.title = u"Linked element: " + phase_res.title
                        results.append(phase_res)
                else:
                    results.append(CheckResult(
                        "possible",
                        "Host view phase is not mapped in Revit link",
                        u"The host view's phase has no mapped phase in Revit link '{0}' Phase Mapping.".format(link_name),
                        u"Host view phase: {0}".format(get_name(host_doc, view_phase_id)),
                        "Select the Revit Link -> Edit Type -> Phase Mapping and map the host phase to a linked phase.",
                        check_key="link_phase_mapping"
                    ))
    except Exception:
        pass

    if not results:
        results.append(CheckResult(
            "passed",
            "Revit link instance is visible",
            "The hosting Revit link instance is loaded and not blocked by link hide/category/workset/filter.",
            u"Link: {0}; Mode: {1}".format(link_name, link_mode),
            "No correction needed.",
            check_key="link_instance_visible"
        ))

    return results, link_mode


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
                u"Element ID: {0}".format(get_element_id_value(element.Id)),
                "Unhide the element in this view.",
                ACTION_UNHIDE_ELEMENT,
                element.Id,
                check_key=u"element_hidden:{0}".format(get_element_id_value(element.Id))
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
            to_text(err),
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

        if GeometryInstance is not None and isinstance(geom_obj, GeometryInstance):
            try:
                _collect_geometry_subcategory_ids(revit_doc, geom_obj.GetInstanceGeometry(), subcat_map)
            except Exception:
                pass


def _get_category_template_params(category):
    try:
        if CategoryType is not None:
            if category.CategoryType == CategoryType.Annotation:
                return ["VIS_GRAPHICS_ANNOTATION"]
            if category.CategoryType == CategoryType.AnalyticalModel:
                return ["VIS_GRAPHICS_ANALYTICAL_MODEL"]
    except Exception:
        pass
    return ["VIS_GRAPHICS_MODEL"]


def check_category_and_subcategories(host_doc, element_target, target_view, link_mode="by_host"):
    element = element_target.element
    category = element.Category
    results = []

    host_cat_id = category.Id
    template_params = _get_category_template_params(category)

    try:
        if target_view.GetCategoryHidden(host_cat_id):
            if element_target.is_linked:
                group = "confirmed" if link_mode == "by_host" else "possible"
                explanation = (
                    u"{0} elements are hidden in the host view (and the Revit link uses 'By Host View').".format(to_text(category.Name))
                    if link_mode == "by_host"
                    else u"{0} elements are hidden in the host view. Linked views set to 'By Host View' will also hide this category.".format(to_text(category.Name))
                )
                res = CheckResult(
                    group,
                    "Category hidden in host view",
                    explanation,
                    u"Category: {0}".format(to_text(category.Name)),
                    "Show this category in the target view or check RVT Link Display Settings.",
                    ACTION_SHOW_CATEGORY,
                    host_cat_id,
                    check_key=u"category_hidden:{0}".format(get_element_id_value(host_cat_id))
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
            else:
                res = CheckResult(
                    "confirmed",
                    "Hidden category",
                    u"{0} elements are hidden in this view.".format(to_text(category.Name)),
                    u"Category: {0}".format(to_text(category.Name)),
                    "Show this category in the target view.",
                    ACTION_SHOW_CATEGORY,
                    host_cat_id,
                    check_key=u"category_hidden:{0}".format(get_element_id_value(host_cat_id))
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
            return results
    except Exception as err:
        return [CheckResult(
            "possible",
            "Could not check category visibility",
            "Revit could not confirm category visibility.",
            to_text(err),
            "Open Visibility/Graphics and confirm the category manually.",
            check_key="category_hidden"
        )]

    # Category itself is visible -> check subcategories used by host element geometry at target view context
    if not element_target.is_linked and Options is not None:
        try:
            geom = None
            try:
                opts_view = Options()
                opts_view.View = target_view
                opts_view.IncludeNonVisibleObjects = False
                geom = element.get_Geometry(opts_view)
            except Exception:
                geom = None
            if geom is None:
                opts = Options()
                opts.IncludeNonVisibleObjects = False
                try:
                    opts.DetailLevel = target_view.DetailLevel
                except Exception:
                    pass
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
                names = u", ".join([to_text(sc.Name) for sc in hidden_subcats])
                subcat_ids = [sc.Id for sc in hidden_subcats]
                res = CheckResult(
                    "confirmed",
                    "All element subcategories are hidden",
                    u"The main category '{0}' is visible, but all geometry subcategories used by this element are hidden.".format(to_text(category.Name)),
                    u"Hidden subcategories: {0}".format(names),
                    u"Turn on the hidden subcategory(ies) under {0} in Visibility/Graphics.".format(to_text(category.Name)),
                    ACTION_SHOW_SUBCATEGORIES,
                    subcat_ids,
                    check_key=u"subcategory_hidden:{0}".format(names)
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
                return results
            elif hidden_subcats:
                names = u", ".join([to_text(sc.Name) for sc in hidden_subcats])
                subcat_ids = [sc.Id for sc in hidden_subcats]
                res = CheckResult(
                    "possible",
                    "Some element subcategories are hidden",
                    u"The category '{0}' is visible, but one or more geometry subcategories are turned off in this view.".format(to_text(category.Name)),
                    u"Hidden subcategories: {0}".format(names),
                    u"Turn on hidden subcategories under {0} in Visibility/Graphics.".format(to_text(category.Name)),
                    ACTION_SHOW_SUBCATEGORIES,
                    subcat_ids,
                    check_key=u"subcategory_partial:{0}".format(names)
                )
                results.append(_apply_template_lock(host_doc, target_view, template_params, res))
                return results
        except Exception:
            pass

    results.append(CheckResult(
        "passed",
        "Category is visible",
        "The element category is visible in the target view.",
        u"Category: {0}".format(to_text(category.Name)),
        "No correction needed.",
        check_key="category_hidden"
    ))
    return results


# -----------------------------------------------------------------------------
# View Filters
# -----------------------------------------------------------------------------

def filter_applies_to_element(filter_doc, filter_element, element, element_doc=None):
    """Return (matches, uncertain). Supports host or linked element evaluation safely."""
    eval_doc = element_doc if element_doc is not None else filter_doc

    if SelectionFilterElement is not None and isinstance(filter_element, SelectionFilterElement):
        if element_doc is not None and element_doc is not filter_doc:
            return False, False
        try:
            for selected_id in filter_element.GetElementIds():
                if ids_are_equal(selected_id, element.Id):
                    return True, False
        except Exception:
            return False, True
        return False, False

    if ParameterFilterElement is not None and isinstance(filter_element, ParameterFilterElement):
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
                return True, False
            return bool(element_filter.PassesFilter(eval_doc, element.Id)), False
        except Exception:
            return False, True

    return False, False


def check_view_filters(revit_doc, element, target_view, element_doc=None):
    results = []
    try:
        filter_ids = list(target_view.GetFilters())
    except Exception as err:
        return [CheckResult(
            "possible",
            "Could not check view filters",
            "Revit could not list filters on the target view.",
            to_text(err),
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

        matches, uncertain = filter_applies_to_element(revit_doc, filter_element, element, element_doc=element_doc)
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
            u"Filter: {0}".format(to_text(filter_element.Name)),
            "Show this filter in the target view or adjust its rules.",
            ACTION_SHOW_FILTER,
            filter_element.Id,
            check_key=u"filter_hidden:{0}".format(get_element_id_value(filter_element.Id))
        )
        results.append(_apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_FILTERS"], res))

    for filter_element in uncertain_invisible_filters:
        results.append(CheckResult(
            "possible",
            "View filter could not be evaluated",
            "An invisible view filter shares this element's category, but its rules could not be evaluated via API.",
            u"Filter: {0}".format(to_text(filter_element.Name)),
            "Check this filter's rules in Visibility/Graphics -> Filters.",
            check_key=u"filter_uncertain:{0}".format(get_element_id_value(filter_element.Id))
        ))

    if results:
        return results

    if visible_matching_filters:
        names = u", ".join([to_text(item.Name) for item in visible_matching_filters])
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
        u"Checked {0} filter(s).".format(len(filter_ids)),
        "No correction needed.",
        check_key="view_filters"
    )]


# -----------------------------------------------------------------------------
# Worksets (preserves previous_visibility for accurate Undo)
# -----------------------------------------------------------------------------

def check_workset(revit_doc, element, target_view, label_prefix=""):
    if not getattr(revit_doc, "IsWorkshared", False):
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
            u"Could not check {0}workset".format(label_prefix),
            "Revit could not read the workset.",
            to_text(err),
            "Check workset visibility manually.",
            check_key="workset"
        )

    ws_key = u"workset:{0}".format(get_element_id_value(workset_id))
    ws_name = to_text(workset.Name)

    try:
        if hasattr(workset, "IsOpen") and not workset.IsOpen:
            return CheckResult(
                "confirmed",
                u"{0}Workset is closed".format(label_prefix.capitalize()),
                "The workset is closed in this session.",
                u"Workset: {0}".format(ws_name),
                "Open the workset in Collaborate -> Worksets before expecting this element to display.",
                check_key=ws_key
            )
    except Exception:
        pass

    view_visibility = None
    try:
        view_visibility = target_view.GetWorksetVisibility(workset_id)
        hidden_enum = WorksetVisibility.Hidden if WorksetVisibility is not None else "Hidden"
        if view_visibility == hidden_enum:
            res = CheckResult(
                "confirmed",
                u"{0}Workset hidden in target view".format(label_prefix.capitalize()),
                "The workset is hidden in the target view.",
                u"Workset: {0}".format(ws_name),
                "Show this workset in the target view.",
                ACTION_SHOW_WORKSET,
                {"workset_id": workset_id, "previous_visibility": view_visibility},
                check_key=ws_key
            )
            return _apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_WORKSETS"], res)
    except Exception:
        view_visibility = None

    try:
        global_enum = WorksetVisibility.UseGlobalSetting if WorksetVisibility is not None else "UseGlobalSetting"
        if view_visibility == global_enum:
            default_visibility = (
                WorksetDefaultVisibilitySettings.GetWorksetDefaultVisibilitySettings(revit_doc)
                if WorksetDefaultVisibilitySettings is not None
                else revit_doc.GetWorksetDefaultVisibilitySettings()
            )
            if not default_visibility.IsWorksetVisible(workset_id):
                res = CheckResult(
                    "confirmed",
                    u"{0}Workset hidden by default visibility".format(label_prefix.capitalize()),
                    "The workset is set to 'Use Global Setting' and is hidden by the model's global default workset visibility.",
                    u"Workset: {0}".format(ws_name),
                    "Show this workset in the target view.",
                    ACTION_SHOW_WORKSET,
                    {"workset_id": workset_id, "previous_visibility": view_visibility},
                    check_key=ws_key
                )
                return _apply_template_lock(revit_doc, target_view, ["VIS_GRAPHICS_WORKSETS"], res)
    except Exception:
        pass

    return CheckResult(
        "passed",
        u"{0}Workset is not hidden".format(label_prefix.capitalize()),
        "The workset does not appear to be hidden in the target view.",
        u"Workset: {0}".format(ws_name),
        "No correction needed.",
        check_key=ws_key
    )


# -----------------------------------------------------------------------------
# Phases (with PhaseFilter evaluation)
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


def check_phase(revit_doc, element, target_view, override_view_phase_id=None, host_doc_for_filter=None):
    filter_doc = host_doc_for_filter if host_doc_for_filter is not None else revit_doc
    bip_view_phase = get_built_in_parameter("VIEW_PHASE")
    bip_phase_filter = get_built_in_parameter("VIEW_PHASE_FILTER")
    bip_created = get_built_in_parameter("PHASE_CREATED")
    bip_demolished = get_built_in_parameter("PHASE_DEMOLISHED")

    view_phase_id = override_view_phase_id if override_view_phase_id is not None else get_parameter_element_id(target_view, bip_view_phase)
    phase_filter_id = get_parameter_element_id(target_view, bip_phase_filter)
    created_phase_id = get_parameter_element_id(element, bip_created)
    demolished_phase_id = get_parameter_element_id(element, bip_demolished)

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
    phase_filter_name = get_name(filter_doc, phase_filter_id)

    try:
        phase_status = element.GetPhaseStatus(view_phase_id)
    except Exception:
        phase_status = None

    future_val = ElementOnPhaseStatus.Future if ElementOnPhaseStatus is not None else "Future"
    past_val = ElementOnPhaseStatus.Past if ElementOnPhaseStatus is not None else "Past"
    active_statuses = (
        (
            ElementOnPhaseStatus.Existing,
            ElementOnPhaseStatus.New,
            ElementOnPhaseStatus.Demolished,
            ElementOnPhaseStatus.Temporary,
        )
        if ElementOnPhaseStatus is not None
        else ("Existing", "New", "Demolished", "Temporary")
    )
    dont_show_val = PhaseStatusPresentation.DontShow if PhaseStatusPresentation is not None else "DontShow"

    if phase_status == future_val:
        return CheckResult(
            "confirmed",
            "Element is created after the view phase",
            "The element belongs to a future phase relative to the target view.",
            u"Created: '{0}'; View phase: '{1}'; Phase filter: '{2}'.".format(
                created_phase_name, view_phase_name, phase_filter_name
            ),
            "Use a view set to the element's phase, or change the target view's Phase.",
            check_key="phase"
        )

    if phase_status == past_val:
        return CheckResult(
            "confirmed",
            "Element was demolished before the view phase",
            "The element was demolished in an earlier phase than the target view.",
            u"Created: '{0}'; Demolished: '{1}'; View phase: '{2}'.".format(
                created_phase_name, demolished_phase_name, view_phase_name
            ),
            "Use an earlier phase view or review the element's Phase Demolished parameter.",
            check_key="phase"
        )

    if phase_status in active_statuses:
        phase_filter = filter_doc.GetElement(phase_filter_id) if id_is_valid(phase_filter_id) else None
        if phase_filter is not None and (PhaseFilter is None or isinstance(phase_filter, PhaseFilter)):
            try:
                presentation = phase_filter.GetPhaseStatusPresentation(phase_status)
                if presentation == dont_show_val:
                    return CheckResult(
                        "confirmed",
                        "Hidden by view Phase Filter",
                        u"The element's phase status is '{0}', which is set to 'Not Displayed' by Phase Filter '{1}'.".format(
                            phase_status, phase_filter_name
                        ),
                        u"Status: {0}; Created: '{1}'; Demolished: '{2}'; View phase: '{3}'; Phase filter: '{4}'.".format(
                            phase_status, created_phase_name, demolished_phase_name, view_phase_name, phase_filter_name
                        ),
                        "Change the target view's Phase Filter (e.g., to 'Show All' or 'Show Complete') or adjust the Phase Filter settings.",
                        check_key="phase"
                    )
                return CheckResult(
                    "passed",
                    "Phase and Phase Filter allow display",
                    u"The element phase status ({0}) is displayed by Phase Filter '{1}'.".format(
                        phase_status, phase_filter_name
                    ),
                    u"View phase: {0}; Phase filter: {1}; Presentation: {2}".format(
                        view_phase_name, phase_filter_name, presentation
                    ),
                    "No correction needed.",
                    check_key="phase"
                )
            except Exception:
                pass

    phase_order = get_phase_order(revit_doc)
    view_order = phase_order.get(get_element_id_value(view_phase_id))
    created_order = phase_order.get(get_element_id_value(created_phase_id))
    demolished_order = phase_order.get(get_element_id_value(demolished_phase_id))

    if view_order is not None and created_order is not None and created_order > view_order:
        return CheckResult(
            "confirmed",
            "Element is created after the view phase",
            "The selected element belongs to a later project phase than the view is showing.",
            u"Element was created in '{0}', but the target view is set to '{1}'.".format(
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
            u"Demolished: {0}; view phase: {1}; phase filter: {2}".format(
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
            u"View phase: {0}; Phase filter: {1}".format(view_phase_name, phase_filter_name),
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
# Design Options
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
            else None
        )
    except Exception:
        view_option_id = None

    if id_is_valid(view_option_id):
        if not ids_are_equal(view_option_id, element_option_id):
            return CheckResult(
                "confirmed",
                "Different design option",
                "The target view is locked to a different design option than the element.",
                u"Element option: '{0}'; Target view option: '{1}'.".format(
                    element_option_name, get_name(revit_doc, view_option_id)
                ),
                "Change the target view's Visibility/Graphics -> Design Options setting.",
                check_key="design_option"
            )
        return CheckResult(
            "passed",
            "Matching design option",
            "The target view is set to display this element's design option.",
            u"Option: {0}".format(element_option_name),
            "No correction needed.",
            check_key="design_option"
        )

    # View parameter is <Automatic> (or overridden per Option Set when multiple Option Sets exist)
    if is_primary is False:
        return CheckResult(
            "confirmed",
            "Secondary design option likely hidden by Automatic view setting",
            "The element belongs to a Secondary design option, while the target view's Design Option is <Automatic> (which only displays Primary options unless overridden per Option Set).",
            u"Element option: '{0}' (Secondary)".format(element_option_name),
            u"In Visibility/Graphics -> Design Options, set this Option Set to '{0}' or make the option Primary.".format(element_option_name),
            check_key="design_option"
        )

    if is_primary is True:
        return CheckResult(
            "passed",
            "Primary design option (Automatic view)",
            "The element is in a Primary design option and the target view does not report a single-option override.",
            u"Element option: '{0}' (Primary)".format(element_option_name),
            "If multiple Option Sets exist, verify VG -> Design Options does not override this Option Set to a Secondary option.",
            check_key="design_option"
        )

    return CheckResult(
        "possible",
        "Design option may affect visibility",
        "The element belongs to a design option.",
        u"Element option: {0}".format(element_option_name),
        "Confirm the target view's Visibility/Graphics -> Design Options settings.",
        check_key="design_option"
    )


# -----------------------------------------------------------------------------
# Structural Discipline Non-Bearing Wall Check (NEW)
# -----------------------------------------------------------------------------

def check_structural_wall_discipline(element_target, target_view):
    """In Structural discipline views, Revit automatically hides non-structural walls."""
    element = element_target.element
    discipline_param = get_view_discipline_parameter(target_view)
    discipline_name = get_view_discipline_name(discipline_param)

    if discipline_name != "Structural":
        return CheckResult(
            "passed",
            "Structural wall discipline filter does not apply",
            u"Target view discipline is '{0}', not Structural.".format(discipline_name),
            "",
            "No correction needed.",
            check_key="structural_wall_discipline"
        )

    wall_bic = get_built_in_category_value("OST_Walls")
    el_cat_id = get_category_id_value(element)
    is_wall = (wall_bic is not None and el_cat_id == wall_bic) or (get_category_label(element).lower() == "walls")
    if not is_wall:
        return CheckResult(
            "passed",
            "Element is not a wall",
            "Structural discipline non-bearing wall filtering applies only to walls.",
            "",
            "No correction needed.",
            check_key="structural_wall_discipline"
        )

    bip_struct = get_built_in_parameter("WALL_STRUCTURAL_SIGNIFICANT")
    struct_val = None
    if bip_struct is not None:
        try:
            struct_val = get_parameter_as_integer(element.get_Parameter(bip_struct))
        except Exception:
            struct_val = None

    if struct_val == 0:
        return CheckResult(
            "confirmed",
            "Non-structural wall hidden by Structural view discipline",
            "Revit automatically hides non-bearing walls (Structural = No) in views whose Discipline is set to 'Structural'.",
            u"View Discipline: Structural; Wall 'Structural' parameter: No (0)",
            "Check the 'Structural' checkbox on the wall (if load-bearing), or change the target view's Discipline to Architectural or Coordination.",
            check_key="structural_wall_discipline"
        )

    return CheckResult(
        "passed",
        "Wall is structural (compatible with Structural view)",
        "The wall has Structural enabled and is not hidden by Structural view discipline.",
        "View Discipline: Structural; Wall Structural: Yes",
        "No correction needed.",
        check_key="structural_wall_discipline"
    )


# -----------------------------------------------------------------------------
# Parts Visibility Check (NEW)
# -----------------------------------------------------------------------------

def check_parts_visibility(element_target, target_view):
    """Check whether PartsVisibility (ShowOriginalOnly / ShowPartsOnly) hides the element."""
    if not hasattr(target_view, "PartsVisibility"):
        return CheckResult(
            "passed",
            "Parts visibility does not apply",
            "Target view does not expose Parts Visibility.",
            "",
            "No correction needed.",
            check_key="parts_visibility"
        )

    try:
        pv = target_view.PartsVisibility
        pv_str = to_text(pv)
    except Exception:
        return CheckResult(
            "passed",
            "Parts visibility not readable",
            "Could not read Parts Visibility on target view.",
            "",
            "No correction needed.",
            check_key="parts_visibility"
        )

    element = element_target.element
    el_doc = element_target.element_doc

    is_part = False
    if Part is not None:
        try:
            is_part = isinstance(element, Part)
        except Exception:
            is_part = False
    if not is_part:
        is_part = get_category_label(element).lower() == "parts"

    if is_part:
        show_orig_only = (
            (PartsVisibility is not None and pv == PartsVisibility.ShowOriginalOnly)
            or ("ShowOriginalOnly" in pv_str)
        )
        if show_orig_only:
            return CheckResult(
                "confirmed",
                "Part hidden by view Parts Visibility",
                "This element is a Part, but the target view's Parts Visibility is set to 'Show Original'.",
                u"Target view Parts Visibility: {0}".format(pv_str),
                "Change target view Parts Visibility to 'Show Parts' or 'Show Both'.",
                check_key="parts_visibility"
            )
    else:
        has_parts = False
        if PartUtils is not None:
            try:
                has_parts = bool(PartUtils.HasAssociatedParts(el_doc, element.Id))
            except Exception:
                has_parts = False
        elif hasattr(element, "HasAssociatedParts"):
            has_parts = bool(element.HasAssociatedParts)

        show_parts_only = (
            (PartsVisibility is not None and pv == PartsVisibility.ShowPartsOnly)
            or ("ShowPartsOnly" in pv_str)
        )
        if has_parts and show_parts_only:
            return CheckResult(
                "confirmed",
                "Original element hidden because view shows Parts only",
                "This element has been divided into Parts, and the target view's Parts Visibility is set to 'Show Parts'.",
                u"Target view Parts Visibility: {0}".format(pv_str),
                "Change target view Parts Visibility to 'Show Original' or 'Show Both'.",
                check_key="parts_visibility"
            )

    return CheckResult(
        "passed",
        "Parts visibility is compatible",
        u"Target view Parts Visibility ({0}) does not hide this element.".format(pv_str),
        u"Parts Visibility: {0}".format(pv_str),
        "No correction needed.",
        check_key="parts_visibility"
    )


# -----------------------------------------------------------------------------
# View Scale ("Hide at scales coarser than") Check (NEW)
# -----------------------------------------------------------------------------

def check_view_scale(element_target, target_view):
    """Check 'Hide at scales coarser than' (Sections, Elevations, Callout markers)."""
    element = element_target.element
    try:
        view_scale = int(target_view.Scale)
    except Exception:
        return CheckResult(
            "passed",
            "View scale check not applicable",
            "Target view does not expose a numeric view scale.",
            "",
            "No correction needed.",
            check_key="view_scale"
        )

    bip_coarser = get_built_in_parameter("SECTION_COARSER_SCALE_PULLDOWN_METRIC")
    coarser_val = None
    if bip_coarser is not None:
        try:
            coarser_val = get_parameter_as_integer(element.get_Parameter(bip_coarser))
        except Exception:
            coarser_val = None

    if coarser_val is not None and coarser_val > 0 and view_scale > coarser_val:
        return CheckResult(
            "confirmed",
            u"Hidden at scales coarser than 1:{0}".format(coarser_val),
            u"This element is configured to hide in views coarser than 1:{0}, and the target view scale is 1:{1}.".format(
                coarser_val, view_scale
            ),
            u"Target view scale: 1:{0}; Hide at scales coarser than: 1:{1}".format(view_scale, coarser_val),
            u"Increase the element's 'Hide at scales coarser than' parameter or use a finer view scale (<= 1:{0}).".format(coarser_val),
            check_key="view_scale"
        )

    return CheckResult(
        "passed",
        "View scale allows display",
        u"Element is not hidden by target view scale (1:{0}).".format(view_scale),
        u"Target view scale: 1:{0}".format(view_scale),
        "No correction needed.",
        check_key="view_scale"
    )


# -----------------------------------------------------------------------------
# Plan View Range & Plan Regions (Unlimited + RCP + Non-MEP above cut)
# -----------------------------------------------------------------------------

def _find_intersecting_plan_regions(revit_doc, target_view, element_box):
    """Return list of Plan Region elements in target_view whose XY bounding box intersects element_box."""
    regions = []
    if FilteredElementCollector is None or BuiltInCategory is None:
        return regions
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


def _is_floor_plan_above_cut_allowed(element):
    cat_id = get_category_id_value(element)
    if cat_id is not None:
        for bic_name in FLOOR_PLAN_ABOVE_CUT_ALLOWED_BIC_NAMES:
            bic_val = get_built_in_category_value(bic_name)
            if bic_val is not None and cat_id == bic_val:
                return True
    mep_info = is_mep_discipline_sensitive_category(element)
    if mep_info.get("is_mep"):
        return True
    cat_lower = get_category_label(element).lower()
    if cat_lower in ("windows", "casework", "generic models", "lighting fixtures"):
        return True
    return False


def check_plan_view_range(revit_doc, element_target, target_view):
    is_plan = (ViewPlan is not None and isinstance(target_view, ViewPlan)) or is_plan_view_with_view_range(target_view)
    if not is_plan:
        return CheckResult(
            "passed",
            "View range does not apply",
            "The target view is not a plan view with a normal view range.",
            u"View type: {0}".format(to_text(getattr(target_view, "ViewType", u""))),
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
        top_plane = PlanViewPlane.TopClipPlane if PlanViewPlane is not None else "TopClipPlane"
        cut_plane = PlanViewPlane.CutPlane if PlanViewPlane is not None else "CutPlane"
        bottom_plane = PlanViewPlane.BottomClipPlane if PlanViewPlane is not None else "BottomClipPlane"
        depth_plane = PlanViewPlane.ViewDepthPlane if PlanViewPlane is not None else "ViewDepthPlane"

        top_info = get_view_range_plane_info(revit_doc, view_range, top_plane)
        cut_info = get_view_range_plane_info(revit_doc, view_range, cut_plane)
        bottom_info = get_view_range_plane_info(revit_doc, view_range, bottom_plane)
        depth_info = get_view_range_plane_info(revit_doc, view_range, depth_plane)

        top_unlimited = bool(top_info and top_info.get("unlimited"))
        depth_unlimited = bool(depth_info and depth_info.get("unlimited"))

        top_elevation = top_info["elevation"] if (top_info and not top_unlimited) else None
        cut_elevation = cut_info["elevation"] if (cut_info and not cut_info.get("unlimited")) else None
        bottom_elevation = bottom_info["elevation"] if (bottom_info and not bottom_info.get("unlimited")) else None
        depth_elevation = depth_info["elevation"] if (depth_info and not depth_unlimited) else None
    except Exception as err:
        return CheckResult(
            "possible",
            "Could not check view range",
            "Revit could not read the target view range.",
            to_text(err),
            "Open View Range and compare it manually.",
            check_key="view_range"
        )

    rcp_mode = is_ceiling_plan(target_view)

    evidence_parts = [
        u"Element min: {0}".format(format_length(revit_doc, element_box.Min.Z)),
        u"Element max: {0}".format(format_length(revit_doc, element_box.Max.Z)),
    ]
    location_z_extents = get_element_location_curve_z_extents(element_target)
    if location_z_extents:
        location_min_z, location_max_z, location_label = location_z_extents
        evidence_parts.append(u"{0} min: {1}".format(location_label, format_length(revit_doc, location_min_z)))
        evidence_parts.append(u"{0} max: {1}".format(location_label, format_length(revit_doc, location_max_z)))
    else:
        location_min_z = None
        location_max_z = None
        location_label = None

    if top_unlimited:
        evidence_parts.append(u"View top: Unlimited")
    elif top_elevation is not None:
        evidence_parts.append(u"View top: {0}".format(format_length(revit_doc, top_elevation)))
    if cut_elevation is not None:
        evidence_parts.append(u"Cut plane: {0}".format(format_length(revit_doc, cut_elevation)))

    plan_regions = _find_intersecting_plan_regions(revit_doc, target_view, element_box)
    if plan_regions:
        evidence_parts.append(u"Intersecting Plan Region(s): {0}".format(len(plan_regions)))

    def _make_vr_blocker(explanation, direction, offer_fix=True):
        res = CheckResult(
            "confirmed",
            "Outside view range",
            explanation,
            u"; ".join(evidence_parts),
            "Adjust the target view range to include the element.",
            ACTION_ADJUST_VIEW_RANGE if offer_fix else None,
            {"direction": direction, "is_rcp": rcp_mode} if offer_fix else None,
            check_key="view_range"
        )
        return _apply_template_lock(revit_doc, target_view, ["PLAN_VIEW_RANGE"], res)

    # ---- Reflected Ceiling Plan (looks UP from Cut Plane to Top/ViewDepth) ----
    if rcp_mode:
        if depth_unlimited or top_unlimited:
            upper_unlimited = True
            upper_elevation = None
            evidence_parts.append(u"RCP upper/depth: Unlimited")
        else:
            upper_unlimited = False
            upper_candidates = [e for e in [top_elevation, depth_elevation] if e is not None]
            upper_elevation = max(upper_candidates) if upper_candidates else None
            if upper_elevation is not None:
                evidence_parts.append(u"RCP upper/depth: {0}".format(format_length(revit_doc, upper_elevation)))

        if not upper_unlimited and upper_elevation is not None:
            if location_label and location_min_z > upper_elevation:
                return _make_vr_blocker(
                    u"The element's {0} is above the Reflected Ceiling Plan's upper/depth plane.".format(location_label.lower()),
                    "raise_top"
                )
            if element_box.Min.Z > upper_elevation:
                return _make_vr_blocker(
                    "The element is above the Reflected Ceiling Plan's upper/depth plane.",
                    "raise_top"
                )

        if cut_elevation is not None:
            if location_label and location_max_z < cut_elevation:
                return _make_vr_blocker(
                    u"The element's {0} is below the Reflected Ceiling Plan's Cut Plane (RCP views look upward from the Cut Plane).".format(location_label.lower()),
                    "lower_rcp_cut",
                    offer_fix=True
                )
            if element_box.Max.Z < cut_elevation:
                return _make_vr_blocker(
                    "The element is below the Reflected Ceiling Plan's Cut Plane (RCP views look upward from the Cut Plane).",
                    "lower_rcp_cut",
                    offer_fix=True
                )

        if plan_regions:
            return CheckResult(
                "possible",
                "Plan Region overrides view range at this location",
                u"The element is inside the main RCP view range, but {0} Plan Region(s) overlap its XY location.".format(len(plan_regions)),
                u"; ".join(evidence_parts),
                "Inspect the overlapping Plan Region's View Range in the target view.",
                check_key="view_range_plan_region"
            )

        return CheckResult(
            "passed",
            "Inside RCP view range",
            "The element vertical extents intersect the Reflected Ceiling Plan view range.",
            u"; ".join(evidence_parts),
            "No correction needed.",
            check_key="view_range"
        )

    # ---- Standard Plan View (FloorPlan / EngineeringPlan / AreaPlan) ----
    if depth_unlimited:
        lower_elevation = None
        evidence_parts.append(u"View depth: Unlimited")
    else:
        lower_candidates = [e for e in [bottom_elevation, depth_elevation] if e is not None]
        lower_elevation = min(lower_candidates) if lower_candidates else None
        if lower_elevation is not None:
            evidence_parts.append(u"View lower/depth: {0}".format(format_length(revit_doc, lower_elevation)))

    if not top_unlimited and top_elevation is not None:
        if location_label and location_min_z > top_elevation:
            return _make_vr_blocker(
                u"The element's {0} is above the target plan view's top plane.".format(location_label.lower()),
                "raise_top"
            )
        if element_box.Min.Z > top_elevation:
            return _make_vr_blocker(
                "The element is above the target plan view's top plane.",
                "raise_top"
            )

    if not depth_unlimited and lower_elevation is not None:
        if location_label and location_max_z < lower_elevation:
            return _make_vr_blocker(
                u"The element's {0} is below the target plan view's lower view range.".format(location_label.lower()),
                "lower_range"
            )
        if element_box.Max.Z < lower_elevation:
            return _make_vr_blocker(
                "The element is below the target plan view's lower view range.",
                "lower_range"
            )

    # Non-MEP element sitting entirely between Cut Plane and Top Plane
    if (
        cut_elevation is not None
        and element_box.Min.Z > cut_elevation + ELEVATION_TOLERANCE_FEET
        and not _is_floor_plan_above_cut_allowed(element_target.element)
    ):
        return CheckResult(
            "possible",
            "Element sits entirely above the Cut Plane",
            u"The element's entire vertical extent is above the Cut Plane (between Cut Plane and Top). In Floor Plans, most non-MEP categories (such as {0}) only display if they are cut by or below the Cut Plane.".format(
                get_category_label(element_target.element)
            ),
            u"; ".join(evidence_parts),
            "Raise the Cut Plane (or use a Plan Region / Ceiling Plan) to intersect or include this element.",
            check_key="view_range_above_cut"
        )

    if plan_regions:
        return CheckResult(
            "possible",
            "Plan Region overrides view range at this location",
            u"The element is inside the main view range, but {0} Plan Region(s) overlap its XY location and may override the local View Range.".format(len(plan_regions)),
            u"; ".join(evidence_parts),
            "Inspect the overlapping Plan Region's View Range in the target view.",
            check_key="view_range_plan_region"
        )

    if (not top_unlimited and top_elevation is None) or (not depth_unlimited and lower_elevation is None):
        return CheckResult(
            "possible",
            "View range may affect visibility",
            "The target view range could only be partially read.",
            u"; ".join(evidence_parts),
            "Open View Range and confirm the top, bottom, and view depth settings.",
            check_key="view_range"
        )

    return CheckResult(
        "passed",
        "Inside view range",
        "The element vertical extents intersect the target plan view range.",
        u"; ".join(evidence_parts),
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
                    "source": u"BuiltInCategory {0}".format(bic_name),
                }

    try:
        category_name = to_text(element.Category.Name).strip().lower() if element.Category else u""
    except Exception:
        category_name = u""

    if category_name in MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES:
        return {
            "is_mep": True,
            "confidence": "inferred / medium",
            "source": u"Category name '{0}'".format(get_category_label(element)),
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
    if min_z is None or max_z is None or cut_z is None:
        return "unknown"
    if top_z is not None:
        if min_z > top_z + tolerance:
            return "above_top"
        if max_z > top_z + tolerance:
            return "partially_above_top"
        if min_z > cut_z + tolerance and max_z <= top_z + tolerance:
            return "entirely_above_cut_inside_top"
    else:
        # Top is Unlimited
        if min_z > cut_z + tolerance:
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


def make_mep_above_cut_evidence(revit_doc, target_view, element, discipline_parameter, mep_info, z_info, planes, vertical_case):
    discipline_label = get_parameter_value_label(discipline_parameter) if discipline_parameter else u"Not available"
    discipline_raw = get_parameter_raw_label(discipline_parameter) if discipline_parameter else u"None"
    category_name = get_category_label(element)
    category_id = get_category_id_value(element)
    category_id_label = u"None" if category_id is None else to_text(category_id)
    element_class = get_element_class_label(element)

    if z_info and z_info.get("has_valid_extents"):
        element_min = format_length(revit_doc, z_info.get("min_z"))
        element_max = format_length(revit_doc, z_info.get("max_z"))
        elevation_source = z_info.get("source", "Unknown")
        z_confidence = z_info.get("confidence", "unknown")
    else:
        element_min = u"Not available"
        element_max = u"Not available"
        elevation_source = u"Not available"
        z_confidence = u"unknown"

    cut_info = planes.get("cut") if planes else None
    top_info = planes.get("top") if planes else None
    top_label = u"Unlimited" if (top_info and top_info.get("unlimited")) else (
        format_optional_length(revit_doc, top_info["elevation"]) if top_info else u"Not available"
    )

    return u"; ".join([
        u"Target view type: {0}".format(to_text(target_view.ViewType)),
        u"View discipline: {0} (raw: {1})".format(discipline_label, discipline_raw),
        u"Element category: {0} (id: {1})".format(category_name, category_id_label),
        u"Element class: {0}".format(element_class),
        u"MEP category match: {0}".format(mep_info.get("source", "Unknown")),
        u"Element min: {0}".format(element_min),
        u"Element max: {0}".format(element_max),
        u"Elevation source: {0} ({1})".format(elevation_source, z_confidence),
        u"Cut Plane: {0}".format(format_optional_length(revit_doc, cut_info["elevation"]) if cut_info else u"Not available"),
        u"Top Plane: {0}".format(top_label),
        u"Vertical case: {0}".format(vertical_case),
    ])


def check_mep_above_cut_plane_discipline_issue(revit_doc, element_target, target_view):
    element = element_target.element
    discipline_parameter = get_view_discipline_parameter(target_view)

    if not is_plan_view_with_view_range(target_view) or is_ceiling_plan(target_view):
        return CheckResult(
            "passed",
            "MEP above-cut discipline check does not apply",
            "The target view is not a Floor/Structural Plan view where above-cut MEP filtering applies.",
            u"View type: {0}".format(to_text(getattr(target_view, "ViewType", u""))),
            "No correction needed.",
            check_key="mep_above_cut"
        )

    mep_info = is_mep_discipline_sensitive_category(element)
    if not mep_info.get("is_mep"):
        return CheckResult(
            "passed",
            "MEP above-cut discipline check does not apply",
            "The selected element is not in a supported MEP discipline-sensitive category.",
            u"Element category: {0}".format(get_category_label(element)),
            "No correction needed.",
            check_key="mep_above_cut"
        )

    planes = get_view_range_absolute_planes(revit_doc, target_view)
    if planes is None:
        return CheckResult(
            "possible",
            "Could not check MEP above-cut condition",
            "Revit did not return a usable Plan View Range with Cut Plane elevations.",
            u"Element category: {0}".format(get_category_label(element)),
            "Review View Range and View Discipline manually.",
            check_key="mep_above_cut"
        )

    z_info = get_element_z_extents_for_mep_discipline(element_target)
    if not z_info.get("has_valid_extents"):
        return CheckResult(
            "possible",
            "Could not check MEP above-cut condition",
            "Revit did not return usable element vertical extents.",
            make_mep_above_cut_evidence(revit_doc, target_view, element, discipline_parameter, mep_info, z_info, planes, "unknown"),
            "Review View Range, View Discipline, and the element elevation manually.",
            check_key="mep_above_cut"
        )

    top_info = planes.get("top")
    bottom_info = planes.get("bottom")
    depth_info = planes.get("depth")
    top_z = top_info["elevation"] if (top_info and not top_info.get("unlimited")) else None
    bottom_z = bottom_info["elevation"] if (bottom_info and not bottom_info.get("unlimited")) else None
    depth_z = depth_info["elevation"] if (depth_info and not depth_info.get("unlimited")) else None

    vertical_case = classify_vertical_position(
        z_info.get("min_z"),
        z_info.get("max_z"),
        planes["cut"]["elevation"],
        top_z,
        bottom_z,
        depth_z,
        ELEVATION_TOLERANCE_FEET
    )
    evidence = make_mep_above_cut_evidence(revit_doc, target_view, element, discipline_parameter, mep_info, z_info, planes, vertical_case)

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
            u"Above Cut Plane in {0} View".format(discipline_name),
            "Likely discipline-dependent visibility condition. The element lies above the view's Cut Plane but below its Top Plane. At this position, visibility of MEP elements depends on the view discipline.",
            evidence,
            "Review View Discipline and View Range. Use an appropriate MEP or Coordination view, or consider a Plan Region.",
            check_key="mep_above_cut"
        )

    if discipline_name in ["Mechanical", "Electrical", "Plumbing", "Coordination"]:
        return CheckResult(
            "passed",
            "Above Cut Plane - Discipline Usually Allows MEP Display",
            u"The element is above the Cut Plane, but this position alone does not normally explain invisibility in a {0} view.".format(discipline_name),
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
# Crop Region, Scope Box, Far Clipping, Behind-Cut & 3D Section Box
# -----------------------------------------------------------------------------

def check_crop_or_section_box(revit_doc, element_target, target_view):
    """Returns a list of CheckResult items covering 3D Section Box, 2D Crop, Behind-Cut, and Far Clip."""
    results = []
    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        return [CheckResult(
            "possible",
            "Element bounding box not available",
            "Revit did not return a model bounding box for this element.",
            "",
            "Try opening the target view and using Zoom to Selection.",
            check_key="crop_section_box"
        )]

    is_3d = (View3D is not None and isinstance(target_view, View3D)) or (
        to_text(getattr(target_view, "ViewType", u"")) == "ThreeD"
    )
    is_plan = (ViewPlan is not None and isinstance(target_view, ViewPlan)) or is_plan_view_with_view_range(target_view)

    # 1. 3D Section Box (do NOT early-return before checking CropBoxActive!)
    if is_3d:
        try:
            if getattr(target_view, "IsSectionBoxActive", False):
                section_box = target_view.GetSectionBox()
                if not boxes_intersect(element_box, section_box, check_z=True):
                    results.append(CheckResult(
                        "confirmed",
                        "Outside the 3D section box",
                        "The element bounding box is outside the target 3D view's active Section Box.",
                        u"Target view: {0}".format(to_text(target_view.Name)),
                        "Expand the 3D Section Box to include the element (with a 300 mm margin).",
                        ACTION_EXPAND_SECTION_BOX,
                        None,
                        check_key="section_box_3d"
                    ))
                else:
                    results.append(CheckResult(
                        "passed",
                        "Inside the 3D section box",
                        "The element bounding box intersects the target view section box.",
                        u"Target view: {0}".format(to_text(target_view.Name)),
                        "No correction needed.",
                        check_key="section_box_3d"
                    ))
        except Exception as err:
            results.append(CheckResult(
                "possible",
                "Could not check 3D section box",
                "Revit could not compare the element with the section box.",
                to_text(err),
                "Review the section box manually.",
                check_key="section_box_3d"
            ))

    # 2. Crop Region, Behind-Cut & Far Clipping
    try:
        if hasattr(target_view, "CropBoxActive") and target_view.CropBoxActive:
            crop_box = target_view.CropBox
            el_points = get_box_points_in_box_space(element_box, crop_box)
            el_min, el_max = get_points_extents(el_points)

            outside_xy = (
                el_max.X < crop_box.Min.X or el_min.X > crop_box.Max.X or
                el_max.Y < crop_box.Min.Y or el_min.Y > crop_box.Max.Y
            )

            scope_box_id, scope_box_name = get_scope_box_info(revit_doc, target_view)
            has_scope_box = id_is_valid(scope_box_id)

            is_non_rectangular = False
            try:
                shape_mgr = target_view.GetCropRegionShapeManager()
                if shape_mgr and (shape_mgr.Split or shape_mgr.ShapeHasBeenModified):
                    is_non_rectangular = True
            except Exception:
                pass

            # 2a. For Section / Elevation / Detail views: separately diagnose Behind Cut Plane vs Beyond Far Clip
            if not is_plan and not is_3d:
                behind_cut = el_min.Z > crop_box.Max.Z
                far_clip_active = is_far_clipping_active(target_view)
                beyond_far_clip = far_clip_active and (el_max.Z < crop_box.Min.Z)

                if behind_cut:
                    gap = el_min.Z - crop_box.Max.Z
                    results.append(CheckResult(
                        "confirmed",
                        "Element is behind the Section/Elevation cut plane",
                        "The element lies on the viewer's side (behind the cut line) of this Section/Elevation view and cannot be seen regardless of crop or far clip.",
                        u"Target view: {0}; Distance behind cut plane: {1}".format(
                            to_text(target_view.Name), format_length(revit_doc, gap)
                        ),
                        "Move the Section/Elevation cut line backward in a plan view (or flip the view direction) so the element is in front of the cut plane.",
                        check_key="section_behind_cut"
                    ))
                elif beyond_far_clip:
                    gap = crop_box.Min.Z - el_max.Z
                    bip_far = get_built_in_parameter("VIEWER_BOUND_OFFSET_FAR")
                    cur_far = get_parameter_as_double(target_view.get_Parameter(bip_far)) if bip_far is not None else None
                    required_far = (crop_box.Max.Z - el_min.Z) + CROP_CLEARANCE_FEET
                    if cur_far is not None:
                        required_far = max(required_far, cur_far + (crop_box.Min.Z - el_min.Z) + CROP_CLEARANCE_FEET)
                    res = CheckResult(
                        "confirmed",
                        "Element is beyond Far Clip Offset",
                        "Far Clipping is active on this Section/Elevation view and cuts off the view depth before reaching this element.",
                        u"Target view: {0}; Beyond far clip by: {1}".format(
                            to_text(target_view.Name), format_length(revit_doc, gap)
                        ),
                        u"Increase Far Clip Offset to at least {0} (or set Far Clipping to No Clip).".format(
                            format_length(revit_doc, required_far)
                        ),
                        ACTION_ADJUST_FAR_CLIP if bip_far is not None else None,
                        {"required_offset": required_far, "previous_offset": cur_far},
                        check_key="section_far_clip"
                    )
                    results.append(_apply_template_lock(
                        revit_doc, target_view, ["VIEWER_BOUND_FAR_CLIPPING", "VIEWER_BOUND_OFFSET_FAR"], res
                    ))

            # 2b. 2D Crop Boundary (X/Y in view space — for Plan, Section, Elevation, Detail, 3D)
            if outside_xy:
                evidence = u"Target view: {0}".format(to_text(target_view.Name))
                if has_scope_box:
                    results.append(CheckResult(
                        "confirmed",
                        "Outside the 2D crop region (controlled by Scope Box)",
                        u"The element bounding box is outside the target view crop region, which is controlled by Scope Box '{0}'.".format(scope_box_name),
                        u"{0}; Scope Box: {1}".format(evidence, scope_box_name),
                        u"Expand Scope Box '{0}' or set Scope Box to None on this view.".format(scope_box_name),
                        check_key="crop_region_2d",
                        lock_reason=u"Controlled by Scope Box: '{0}'".format(scope_box_name)
                    ))
                elif is_non_rectangular:
                    results.append(CheckResult(
                        "confirmed",
                        "Outside the custom crop region",
                        "The element bounding box is outside the target view's non-rectangular/split crop region.",
                        evidence,
                        "Edit the crop boundary manually in the target view (custom crop shapes cannot be auto-expanded safely).",
                        check_key="crop_region_2d"
                    ))
                elif is_3d:
                    results.append(CheckResult(
                        "confirmed",
                        "Outside the 3D view crop region",
                        "The element projects outside the target 3D view's active 2D Crop Region.",
                        evidence,
                        "Disable Crop View or expand the 3D view crop boundary manually.",
                        check_key="crop_region_2d"
                    ))
                else:
                    res = CheckResult(
                        "confirmed",
                        "Outside the 2D crop region",
                        "The element bounding box is outside the target view's 2D crop boundary.",
                        evidence,
                        "Expand the target view 2D crop boundary (X/Y only) so it includes the selected element with a 300 mm margin.",
                        ACTION_EXPAND_CROP_REGION,
                        None,
                        check_key="crop_region_2d"
                    )
                    results.append(_apply_template_lock(
                        revit_doc, target_view, ["VIEWER_CROP_REGION", "VIEWER_VOLUME_OF_INTEREST_CROP"], res
                    ))
            else:
                if is_non_rectangular:
                    results.append(CheckResult(
                        "possible",
                        "Custom / split crop region may still exclude element",
                        "The element intersects the outer bounding box of the crop region, but the view uses a non-rectangular or split crop shape.",
                        u"Target view: {0}".format(to_text(target_view.Name)),
                        "Verify the custom crop boundary in the target view.",
                        check_key="crop_region_2d"
                    ))
                else:
                    # Annotation crop check for annotation elements
                    is_annot = False
                    try:
                        cat = element_target.element.Category
                        if cat is not None and CategoryType is not None and cat.CategoryType == CategoryType.Annotation:
                            is_annot = True
                    except Exception:
                        pass
                    if is_annot and getattr(target_view, "AnnotationCropActive", False):
                        results.append(CheckResult(
                            "possible",
                            "Annotation Crop is active in target view",
                            "This annotation element is within the model crop box, but Annotation Crop is enabled and may clip annotations near the boundary.",
                            u"Target view: {0}; AnnotationCropActive = True".format(to_text(target_view.Name)),
                            "Check the Annotation Crop boundary in the target view.",
                            check_key="annotation_crop"
                        ))
                    else:
                        results.append(CheckResult(
                            "passed",
                            "Inside the 2D crop region",
                            "The element bounding box intersects the target view's 2D crop region.",
                            u"Target view: {0}".format(to_text(target_view.Name)),
                            "No correction needed.",
                            check_key="crop_region_2d"
                        ))
    except Exception as err:
        results.append(CheckResult(
            "possible",
            "Could not check crop region",
            "Revit could not compare the element with the crop region.",
            to_text(err),
            "Review the crop region manually.",
            check_key="crop_region_2d"
        ))

    if not results:
        results.append(CheckResult(
            "passed",
            "No active crop or section blocker found",
            "The target view has no active crop or section condition that obviously excludes the element.",
            "",
            "No correction needed.",
            check_key="crop_section_box"
        ))
    return results


# -----------------------------------------------------------------------------
# Detail Level & Family View-Orientation Visibility Check
# -----------------------------------------------------------------------------

def _has_any_geometry(element, detail_level):
    if Options is None:
        return None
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


def _has_any_geometry_in_view(element, target_view):
    if Options is None:
        return None
    try:
        opts = Options()
        opts.View = target_view
        opts.IncludeNonVisibleObjects = False
        geom = element.get_Geometry(opts)
        if geom is None:
            return False
        for _ in geom:
            return True
    except Exception:
        return None
    return False


def check_detail_level(revit_doc, element_target, target_view):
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

    fine_val = ViewDetailLevel.Fine if ViewDetailLevel is not None else "Fine"
    med_val = ViewDetailLevel.Medium if ViewDetailLevel is not None else "Medium"

    has_at_view = _has_any_geometry(element_target.element, view_detail)
    has_at_fine = _has_any_geometry(element_target.element, fine_val) if view_detail != fine_val else has_at_view

    if view_detail != fine_val and has_at_view is False and has_at_fine is True:
        # Pick the lowest detail level that yields geometry (Medium if it works, else Fine)
        recommended_level = fine_val
        if view_detail != med_val and _has_any_geometry(element_target.element, med_val) is True:
            recommended_level = med_val

        res = CheckResult(
            "confirmed",
            u"No geometry at view Detail Level ({0})".format(to_text(view_detail)),
            u"The element has no visible geometry at Detail Level '{0}', but does have geometry at '{1}'.".format(
                to_text(view_detail), to_text(recommended_level)
            ),
            u"Target view Detail Level: {0}; Recommended: {1}".format(to_text(view_detail), to_text(recommended_level)),
            u"Change the target view Detail Level to {0} (or override this category's Detail Level in VG).".format(to_text(recommended_level)),
            ACTION_SET_DETAIL_LEVEL,
            {"new_level": recommended_level, "previous_level": view_detail},
            check_key="detail_level"
        )
        return _apply_template_lock(revit_doc, target_view, ["VIEW_DETAIL_LEVEL"], res)

    # Family visibility by view orientation (Plan/RCP vs Front/Back vs Left/Right)
    if not element_target.is_linked and has_at_view is True:
        has_in_target_view = _has_any_geometry_in_view(element_target.element, target_view)
        if has_in_target_view is False:
            return CheckResult(
                "possible",
                "Family geometry may be turned off for this view type",
                u"The element has model geometry at Detail Level '{0}', but returned no geometry for view '{1}'. Its Family Visibility/Graphics Overrides (Plan/RCP, Front/Back, Left/Right) may hide it in this view orientation.".format(
                    to_text(view_detail), to_text(target_view.Name)
                ),
                u"View type: {0}; Detail Level: {1}".format(to_text(target_view.ViewType), to_text(view_detail)),
                "Edit the Family and check Visibility/Graphics Overrides on its geometry/symbolic lines.",
                check_key="detail_level_family_vis"
            )

    return CheckResult(
        "passed",
        "Detail level appears compatible",
        u"Element geometry is present at the target view's Detail Level ({0}).".format(to_text(view_detail)),
        u"Detail Level: {0}".format(to_text(view_detail)),
        "No correction needed.",
        check_key="detail_level"
    )


# -----------------------------------------------------------------------------
# View-Specific Check
# -----------------------------------------------------------------------------

def check_view_specific(revit_doc, element, target_view):
    try:
        owner_view_id = element.OwnerViewId
    except Exception:
        owner_view_id = None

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
            u"Owner view: {0}".format(to_text(target_view.Name)),
            "No correction needed.",
            check_key="view_specific"
        )

    return CheckResult(
        "confirmed",
        "Element belongs to another view",
        "This view-only annotation or detail item belongs to another view.",
        u"Owner view: {0}".format(get_name(revit_doc, owner_view_id)),
        "Use the owner view or recreate the annotation/detail item in the target view.",
        check_key="view_specific"
    )


# -----------------------------------------------------------------------------
# Main Analyzer
# -----------------------------------------------------------------------------

def analyze_visibility(host_doc, element_target, target_view):
    """Run all visibility diagnostics and return an AnalysisReport."""
    if not is_valid_object(host_doc):
        raise RuntimeError("Active Revit document is no longer valid.")
    if not is_valid_target(element_target):
        raise RuntimeError("Selected element is no longer valid (it may have been deleted).")
    if not is_valid_object(target_view):
        raise RuntimeError("Selected target view is no longer valid (it may have been deleted).")

    results = []
    element = element_target.element

    template = get_view_template(host_doc, target_view)
    template_name = to_text(getattr(template, "Name", u"")) if template is not None else u""
    actual_visibility = check_ground_truth_visibility(host_doc, element_target, target_view)

    if element_target.is_linked:
        link_results, link_mode = check_link_instance_visibility(host_doc, element_target, target_view)
        results.extend(link_results)
        results.append(check_temporary_hide_isolate(target_view, element_target))
        results.append(check_master_category_visibility(host_doc, element_target, target_view))
        results.extend(check_category_and_subcategories(host_doc, element_target, target_view, link_mode=link_mode))
        if link_mode == "by_host":
            results.extend(check_view_filters(host_doc, element, target_view, element_doc=element_target.element_doc))
        results.append(check_structural_wall_discipline(element_target, target_view))
        results.append(check_parts_visibility(element_target, target_view))
        results.append(check_view_scale(element_target, target_view))
        results.append(check_plan_view_range(host_doc, element_target, target_view))
        results.append(check_mep_above_cut_plane_discipline_issue(host_doc, element_target, target_view))
        results.extend(check_crop_or_section_box(host_doc, element_target, target_view))
        results.append(check_detail_level(host_doc, element_target, target_view))
        return AnalysisReport(results, template_name=template_name, actual_visibility=actual_visibility)

    results.append(check_view_specific(host_doc, element, target_view))
    results.append(check_temporary_hide_isolate(target_view, element_target))
    results.append(check_element_hidden(element, target_view))
    results.append(check_master_category_visibility(host_doc, element_target, target_view))
    results.extend(check_category_and_subcategories(host_doc, element_target, target_view))
    results.extend(check_view_filters(host_doc, element, target_view))
    results.append(check_workset(host_doc, element, target_view))
    results.append(check_phase(host_doc, element, target_view))
    results.append(check_design_option(host_doc, element, target_view))
    results.append(check_structural_wall_discipline(element_target, target_view))
    results.append(check_parts_visibility(element_target, target_view))
    results.append(check_view_scale(element_target, target_view))
    results.append(check_plan_view_range(host_doc, element_target, target_view))
    results.append(check_mep_above_cut_plane_discipline_issue(host_doc, element_target, target_view))
    results.extend(check_crop_or_section_box(host_doc, element_target, target_view))
    results.append(check_detail_level(host_doc, element_target, target_view))
    return AnalysisReport(results, template_name=template_name, actual_visibility=actual_visibility)
