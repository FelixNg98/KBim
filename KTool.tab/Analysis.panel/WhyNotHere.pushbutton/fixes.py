# -*- coding: utf-8 -*-
"""Fix and Undo transaction actions for Why Not Here?"""

from Autodesk.Revit.DB import (
    PlanViewPlane,
    TemporaryViewMode,
    View3D,
    ViewPlan,
    WorksetVisibility,
    XYZ,
)

from models import (
    ACTION_ADJUST_VIEW_RANGE,
    ACTION_EXPAND_CROP_REGION,
    ACTION_RESET_TEMP_HIDE,
    ACTION_SHOW_CATEGORY,
    ACTION_SHOW_FILTER,
    ACTION_SHOW_WORKSET,
    ACTION_UNHIDE_ELEMENT,
    CROP_CLEARANCE_FEET,
    CROP_CLEARANCE_MM,
    VIEW_RANGE_CLEARANCE_FEET,
)
from revit_utils import (
    activate_target_view,
    clear_selection,
    format_mm,
    get_box_points_in_box_space,
    get_element_and_dependent_ids,
    get_lower_view_range_plane_info,
    get_points_extents,
    get_scope_box_info,
    get_transformed_bounding_box,
    get_view_range_plane_info,
    id_is_valid,
    make_id_list_from_ids,
    refresh_active_view,
    run_in_transaction,
)


def _make_view_range_action_data(direction, plane_info, previous_offset, new_offset):
    return {
        "direction": direction,
        "plane": plane_info["plane"],
        "previous_offset": previous_offset,
        "new_offset": new_offset,
        "previous_elevation": plane_info["elevation"],
        "new_elevation": plane_info["level_elevation"] + new_offset,
    }


def _resolve_unhide_element(revit_doc, element_target, action_data):
    if action_data is not None and id_is_valid(action_data):
        el = revit_doc.GetElement(action_data)
        if el is not None:
            return el
    if element_target.is_linked and element_target.link_instance is not None:
        return element_target.link_instance
    return element_target.element


def unhide_element(uidoc, revit_doc, element_target, target_view, result):
    target_el = _resolve_unhide_element(revit_doc, element_target, result.action_data)

    def action():
        element_ids = get_element_and_dependent_ids(target_el)
        target_view.UnhideElements(make_id_list_from_ids(element_ids))
        revit_doc.Regenerate()
        return True

    run_in_transaction(revit_doc, "Why Not Here - Unhide Element", action)
    clear_selection(uidoc)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return "The element is now unhidden in this view (existing graphic overrides were preserved)."


def undo_unhide_element(uidoc, revit_doc, element_target, target_view, result):
    target_el = _resolve_unhide_element(revit_doc, element_target, result.action_data)

    def action():
        target_view.HideElements(make_id_list_from_ids(get_element_and_dependent_ids(target_el)))
        revit_doc.Regenerate()
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Unhide Element", action)
    refresh_active_view(uidoc)
    return res


def reset_temp_hide_isolate(uidoc, revit_doc, target_view):
    def action():
        if target_view.IsTemporaryHideIsolateActive():
            target_view.DisableTemporaryViewMode(TemporaryViewMode.TemporaryHideIsolate)
        return True

    run_in_transaction(revit_doc, "Why Not Here - Reset Temporary Hide/Isolate", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return "Temporary Hide/Isolate was reset in this view."


def show_category(uidoc, revit_doc, category_id, target_view):
    def action():
        target_view.SetCategoryHidden(category_id, False)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Category", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def undo_show_category(uidoc, revit_doc, category_id, target_view):
    def action():
        target_view.SetCategoryHidden(category_id, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Category", action)
    refresh_active_view(uidoc)
    return res


def show_filter(uidoc, revit_doc, filter_id, target_view):
    def action():
        target_view.SetFilterVisibility(filter_id, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Filter", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def undo_show_filter(uidoc, revit_doc, filter_id, target_view):
    def action():
        target_view.SetFilterVisibility(filter_id, False)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Filter", action)
    refresh_active_view(uidoc)
    return res


def show_workset(uidoc, revit_doc, workset_id, target_view):
    def action():
        target_view.SetWorksetVisibility(workset_id, WorksetVisibility.Visible)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Workset", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def undo_show_workset(uidoc, revit_doc, workset_id, target_view):
    def action():
        target_view.SetWorksetVisibility(workset_id, WorksetVisibility.Hidden)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Workset", action)
    refresh_active_view(uidoc)
    return res


def adjust_view_range_to_element(uidoc, revit_doc, element_target, target_view, result):
    if not isinstance(target_view, ViewPlan):
        raise Exception("Target view is not a plan view.")

    direction = ""
    if result and isinstance(result.action_data, dict):
        direction = result.action_data.get("direction", "")

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        raise Exception("Revit did not return a model bounding box for this element.")

    undo_data = {}

    def action():
        view_range = target_view.GetViewRange()

        if direction == "raise_top":
            plane_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.TopClipPlane)
            if plane_info is None:
                raise Exception("Could not read the target view top plane.")
            required_elevation = element_box.Max.Z + VIEW_RANGE_CLEARANCE_FEET
            if required_elevation <= plane_info["elevation"]:
                return "View top already includes the element."

        elif direction == "lower_range":
            plane_info = get_lower_view_range_plane_info(revit_doc, view_range)
            if plane_info is None:
                raise Exception("Could not read the target view lower or depth plane.")
            required_elevation = element_box.Min.Z - VIEW_RANGE_CLEARANCE_FEET
            if required_elevation >= plane_info["elevation"]:
                return "View lower range already includes the element."

        else:
            raise Exception("Unknown view range adjustment direction.")

        previous_offset = plane_info["offset"]
        new_offset = required_elevation - plane_info["level_elevation"]
        view_range.SetOffset(plane_info["plane"], new_offset)
        target_view.SetViewRange(view_range)

        undo_data.update(_make_view_range_action_data(
            direction,
            plane_info,
            previous_offset,
            new_offset
        ))
        return "Changed view range from {0} to {1}.".format(
            format_mm(plane_info["elevation"]),
            format_mm(required_elevation)
        )

    message = run_in_transaction(revit_doc, "Why Not Here - Adjust View Range", action)
    if undo_data:
        result.action_data = undo_data
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return message


def undo_adjust_view_range(uidoc, revit_doc, target_view, action_data):
    if not isinstance(target_view, ViewPlan):
        raise Exception("Target view is not a plan view.")
    if not action_data or "plane" not in action_data:
        raise Exception("No previous view range value was recorded.")

    def action():
        view_range = target_view.GetViewRange()
        view_range.SetOffset(action_data["plane"], action_data["previous_offset"])
        target_view.SetViewRange(view_range)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo View Range", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def expand_crop_to_element(uidoc, revit_doc, element_target, target_view, result):
    if isinstance(target_view, View3D):
        raise Exception("This crop fix is only for 2D target views.")
    if not hasattr(target_view, "CropBoxActive") or not target_view.CropBoxActive:
        raise Exception("The target view does not have an active crop region.")

    scope_box_id, scope_box_name = get_scope_box_info(revit_doc, target_view)
    if id_is_valid(scope_box_id):
        raise Exception("Crop region is controlled by Scope Box '{0}'.".format(scope_box_name))

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        raise Exception("Revit did not return a model bounding box for this element.")

    undo_data = {}

    def action():
        crop_box = target_view.CropBox
        previous_min = XYZ(crop_box.Min.X, crop_box.Min.Y, crop_box.Min.Z)
        previous_max = XYZ(crop_box.Max.X, crop_box.Max.Y, crop_box.Max.Z)

        element_points = get_box_points_in_box_space(element_box, crop_box)
        element_min, element_max = get_points_extents(element_points)

        new_min = XYZ(
            min(crop_box.Min.X, element_min.X - CROP_CLEARANCE_FEET),
            min(crop_box.Min.Y, element_min.Y - CROP_CLEARANCE_FEET),
            min(crop_box.Min.Z, element_min.Z - CROP_CLEARANCE_FEET)
        )
        new_max = XYZ(
            max(crop_box.Max.X, element_max.X + CROP_CLEARANCE_FEET),
            max(crop_box.Max.Y, element_max.Y + CROP_CLEARANCE_FEET),
            max(crop_box.Max.Z, element_max.Z + CROP_CLEARANCE_FEET)
        )

        if (
            new_min.X == crop_box.Min.X and
            new_min.Y == crop_box.Min.Y and
            new_min.Z == crop_box.Min.Z and
            new_max.X == crop_box.Max.X and
            new_max.Y == crop_box.Max.Y and
            new_max.Z == crop_box.Max.Z
        ):
            return "The crop already includes the selected element."

        crop_box.Min = new_min
        crop_box.Max = new_max
        target_view.CropBox = crop_box

        undo_data.update({
            "previous_min": previous_min,
            "previous_max": previous_max,
        })
        return "Expanded the crop boundary to include the selected element with a {0:.0f} mm margin.".format(CROP_CLEARANCE_MM)

    message = run_in_transaction(revit_doc, "Why Not Here - Expand Crop Region", action)
    if undo_data:
        result.action_data = undo_data
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return message


def undo_expand_crop_region(uidoc, revit_doc, target_view, action_data):
    if not action_data or "previous_min" not in action_data or "previous_max" not in action_data:
        raise Exception("No previous crop boundary was recorded.")

    def action():
        crop_box = target_view.CropBox
        crop_box.Min = action_data["previous_min"]
        crop_box.Max = action_data["previous_max"]
        target_view.CropBox = crop_box
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Crop Region", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


FIX_ACTIONS = {
    ACTION_UNHIDE_ELEMENT: (
        lambda window, result: unhide_element(window.uidoc, window.revit_doc, window.element_target, window.target_view, result),
        "The element is now unhidden in this view."
    ),
    ACTION_RESET_TEMP_HIDE: (
        lambda window, result: reset_temp_hide_isolate(window.uidoc, window.revit_doc, window.target_view),
        "Temporary Hide/Isolate was reset in this view."
    ),
    ACTION_SHOW_CATEGORY: (
        lambda window, result: show_category(window.uidoc, window.revit_doc, result.action_data, window.target_view),
        "The category is now visible in this view."
    ),
    ACTION_SHOW_FILTER: (
        lambda window, result: show_filter(window.uidoc, window.revit_doc, result.action_data, window.target_view),
        "The matching view filter is now visible in this view."
    ),
    ACTION_SHOW_WORKSET: (
        lambda window, result: show_workset(window.uidoc, window.revit_doc, result.action_data, window.target_view),
        "The workset is now visible in this view."
    ),
    ACTION_ADJUST_VIEW_RANGE: (
        lambda window, result: adjust_view_range_to_element(window.uidoc, window.revit_doc, window.element_target, window.target_view, result),
        "The view range was adjusted by the smallest required offset to include the element."
    ),
    ACTION_EXPAND_CROP_REGION: (
        lambda window, result: expand_crop_to_element(window.uidoc, window.revit_doc, window.element_target, window.target_view, result),
        "The crop boundary was expanded to include the selected element."
    ),
}

UNDO_ACTIONS = {
    ACTION_UNHIDE_ELEMENT: lambda window, result: undo_unhide_element(window.uidoc, window.revit_doc, window.element_target, window.target_view, result),
    ACTION_SHOW_CATEGORY: lambda window, result: undo_show_category(window.uidoc, window.revit_doc, result.action_data, window.target_view),
    ACTION_SHOW_FILTER: lambda window, result: undo_show_filter(window.uidoc, window.revit_doc, result.action_data, window.target_view),
    ACTION_SHOW_WORKSET: lambda window, result: undo_show_workset(window.uidoc, window.revit_doc, result.action_data, window.target_view),
    ACTION_ADJUST_VIEW_RANGE: lambda window, result: undo_adjust_view_range(window.uidoc, window.revit_doc, window.target_view, result.action_data),
    ACTION_EXPAND_CROP_REGION: lambda window, result: undo_expand_crop_region(window.uidoc, window.revit_doc, window.target_view, result.action_data),
}
