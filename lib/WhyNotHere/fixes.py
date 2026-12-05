# -*- coding: utf-8 -*-
"""Fix and Undo transaction actions for Why Not Here?"""

try:
    from Autodesk.Revit.DB import (
        PlanViewPlane,
        TemporaryViewMode,
        View3D,
        ViewPlan,
        WorksetVisibility,
        XYZ,
    )
except ImportError:
    PlanViewPlane = None
    TemporaryViewMode = None
    View3D = None
    ViewPlan = None
    WorksetVisibility = None
    XYZ = None

try:
    from Service.revit_compat import TEXT_TYPE, to_text
except ImportError:
    from lib.Service.revit_compat import TEXT_TYPE, to_text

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
        CROP_CLEARANCE_FEET,
        CROP_CLEARANCE_MM,
        VIEW_RANGE_CLEARANCE_FEET,
    )
    from WhyNotHere.revit_utils import (
        activate_target_view,
        clear_selection,
        format_length,
        get_box_points_in_box_space,
        get_built_in_parameter,
        get_element_and_dependent_ids,
        get_lower_view_range_plane_info,
        get_points_extents,
        get_scope_box_info,
        get_transformed_bounding_box,
        get_view_range_plane_info,
        id_is_valid,
        is_ceiling_plan,
        is_valid_object,
        is_valid_target,
        make_id_list_from_ids,
        refresh_active_view,
        run_in_transaction,
        run_in_transaction_group,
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
        CROP_CLEARANCE_FEET,
        CROP_CLEARANCE_MM,
        VIEW_RANGE_CLEARANCE_FEET,
    )
    from lib.WhyNotHere.revit_utils import (
        activate_target_view,
        clear_selection,
        format_length,
        get_box_points_in_box_space,
        get_built_in_parameter,
        get_element_and_dependent_ids,
        get_lower_view_range_plane_info,
        get_points_extents,
        get_scope_box_info,
        get_transformed_bounding_box,
        get_view_range_plane_info,
        id_is_valid,
        is_ceiling_plan,
        is_valid_object,
        is_valid_target,
        make_id_list_from_ids,
        refresh_active_view,
        run_in_transaction,
        run_in_transaction_group,
    )


def _ensure_valid_context(revit_doc, element_target, target_view):
    if not is_valid_object(revit_doc):
        raise RuntimeError("Revit document is no longer valid.")
    if not is_valid_object(target_view):
        raise RuntimeError("Target view is no longer valid (it may have been deleted).")
    if element_target is not None and not is_valid_target(element_target):
        raise RuntimeError("Selected element is no longer valid (it may have been deleted).")


def _resolve_unhide_element(revit_doc, element_target, action_data):
    if action_data is not None and id_is_valid(action_data):
        el = revit_doc.GetElement(action_data)
        if el is not None:
            return el
    if element_target.is_linked and element_target.link_instance is not None:
        return element_target.link_instance
    return element_target.element


def unhide_element(uidoc, revit_doc, element_target, target_view, result, activate=True):
    _ensure_valid_context(revit_doc, element_target, target_view)
    target_el = _resolve_unhide_element(revit_doc, element_target, result.action_data)

    def action():
        element_ids = get_element_and_dependent_ids(target_el)
        target_view.UnhideElements(make_id_list_from_ids(element_ids))
        revit_doc.Regenerate()
        return True

    run_in_transaction(revit_doc, "Why Not Here - Unhide Element", action)
    if activate:
        clear_selection(uidoc)
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"The element is now unhidden in this view (existing graphic overrides were preserved)."


def undo_unhide_element(uidoc, revit_doc, element_target, target_view, result):
    _ensure_valid_context(revit_doc, element_target, target_view)
    target_el = _resolve_unhide_element(revit_doc, element_target, result.action_data)

    def action():
        target_view.HideElements(make_id_list_from_ids(get_element_and_dependent_ids(target_el)))
        revit_doc.Regenerate()
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Unhide Element", action)
    refresh_active_view(uidoc)
    return res


def reset_temp_hide_isolate(uidoc, revit_doc, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)

    def action():
        if target_view.IsTemporaryHideIsolateActive():
            target_view.DisableTemporaryViewMode(TemporaryViewMode.TemporaryHideIsolate)
        return True

    run_in_transaction(revit_doc, "Why Not Here - Reset Temporary Hide/Isolate", action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"Temporary Hide/Isolate was reset in this view."


def show_master_category(uidoc, revit_doc, action_data, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)
    prop_name = action_data.get("property") if isinstance(action_data, dict) else None
    label = action_data.get("label", "Category Group") if isinstance(action_data, dict) else "Category Group"
    if not prop_name or not hasattr(target_view, prop_name):
        raise RuntimeError("Target view does not expose master category property '{0}'.".format(prop_name))

    def action():
        setattr(target_view, prop_name, False)
        return True

    run_in_transaction(revit_doc, "Why Not Here - Enable {0}".format(label), action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"Re-enabled '{0}' in this view.".format(label)


def undo_show_master_category(uidoc, revit_doc, action_data, target_view):
    _ensure_valid_context(revit_doc, None, target_view)
    prop_name = action_data.get("property") if isinstance(action_data, dict) else None
    label = action_data.get("label", "Category Group") if isinstance(action_data, dict) else "Category Group"
    if not prop_name or not hasattr(target_view, prop_name):
        raise RuntimeError("Target view does not expose master category property '{0}'.".format(prop_name))

    def action():
        setattr(target_view, prop_name, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Enable {0}".format(label), action)
    refresh_active_view(uidoc)
    return res


def show_category(uidoc, revit_doc, category_id, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)

    def action():
        target_view.SetCategoryHidden(category_id, False)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Category", action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return res


def undo_show_category(uidoc, revit_doc, category_id, target_view):
    _ensure_valid_context(revit_doc, None, target_view)

    def action():
        target_view.SetCategoryHidden(category_id, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Category", action)
    refresh_active_view(uidoc)
    return res


def show_subcategories(uidoc, revit_doc, category_ids, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)
    cat_list = list(category_ids) if isinstance(category_ids, (list, tuple)) else [category_ids]

    def action():
        for cid in cat_list:
            if id_is_valid(cid):
                target_view.SetCategoryHidden(cid, False)
        return True

    run_in_transaction(revit_doc, "Why Not Here - Show Hidden Subcategories", action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"Turned on {0} hidden subcategory(ies) in this view.".format(len(cat_list))


def undo_show_subcategories(uidoc, revit_doc, category_ids, target_view):
    _ensure_valid_context(revit_doc, None, target_view)
    cat_list = list(category_ids) if isinstance(category_ids, (list, tuple)) else [category_ids]

    def action():
        for cid in cat_list:
            if id_is_valid(cid):
                target_view.SetCategoryHidden(cid, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Subcategories", action)
    refresh_active_view(uidoc)
    return res


def show_filter(uidoc, revit_doc, filter_id, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)

    def action():
        target_view.SetFilterVisibility(filter_id, True)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Filter", action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return res


def undo_show_filter(uidoc, revit_doc, filter_id, target_view):
    _ensure_valid_context(revit_doc, None, target_view)

    def action():
        target_view.SetFilterVisibility(filter_id, False)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Filter", action)
    refresh_active_view(uidoc)
    return res


def show_workset(uidoc, revit_doc, action_data, target_view, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)
    if isinstance(action_data, dict):
        workset_id = action_data.get("workset_id")
    else:
        workset_id = action_data

    visible_enum = WorksetVisibility.Visible if WorksetVisibility is not None else "Visible"

    def action():
        target_view.SetWorksetVisibility(workset_id, visible_enum)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Show Workset", action)
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return res


def undo_show_workset(uidoc, revit_doc, action_data, target_view):
    _ensure_valid_context(revit_doc, None, target_view)
    hidden_enum = WorksetVisibility.Hidden if WorksetVisibility is not None else "Hidden"
    if isinstance(action_data, dict):
        workset_id = action_data.get("workset_id")
        restore_vis = action_data.get("previous_visibility", hidden_enum)
        if restore_vis is None:
            restore_vis = hidden_enum
    else:
        workset_id = action_data
        restore_vis = hidden_enum

    def action():
        target_view.SetWorksetVisibility(workset_id, restore_vis)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Show Workset", action)
    refresh_active_view(uidoc)
    return res


def adjust_view_range_to_element(uidoc, revit_doc, element_target, target_view, result, activate=True):
    _ensure_valid_context(revit_doc, element_target, target_view)
    if ViewPlan is not None and not isinstance(target_view, ViewPlan):
        raise RuntimeError("Target view is not a plan view.")

    direction = ""
    if result and isinstance(result.action_data, dict):
        direction = result.action_data.get("direction", "")

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        raise RuntimeError("Revit did not return a model bounding box for this element.")

    rcp_mode = is_ceiling_plan(target_view)
    recorded_changes = []

    def action():
        view_range = target_view.GetViewRange()
        top_plane = PlanViewPlane.TopClipPlane if PlanViewPlane is not None else "TopClipPlane"
        cut_plane = PlanViewPlane.CutPlane if PlanViewPlane is not None else "CutPlane"
        bottom_plane = PlanViewPlane.BottomClipPlane if PlanViewPlane is not None else "BottomClipPlane"
        depth_plane = PlanViewPlane.ViewDepthPlane if PlanViewPlane is not None else "ViewDepthPlane"

        if direction == "raise_top":
            required_elev = element_box.Max.Z + VIEW_RANGE_CLEARANCE_FEET
            if rcp_mode:
                # RCP invariant: ViewDepth >= Top >= Cut
                top_info = get_view_range_plane_info(revit_doc, view_range, top_plane)
                depth_info = get_view_range_plane_info(revit_doc, view_range, depth_plane)
                if depth_info and not depth_info.get("unlimited") and depth_info["elevation"] is not None:
                    if required_elev > depth_info["elevation"]:
                        new_depth_off = required_elev - depth_info["level_elevation"]
                        recorded_changes.append({"plane": depth_plane, "previous_offset": depth_info["offset"]})
                        view_range.SetOffset(depth_plane, new_depth_off)
                if top_info and not top_info.get("unlimited") and top_info["elevation"] is not None:
                    if required_elev > top_info["elevation"]:
                        new_top_off = required_elev - top_info["level_elevation"]
                        recorded_changes.append({"plane": top_plane, "previous_offset": top_info["offset"]})
                        view_range.SetOffset(top_plane, new_top_off)
                if not recorded_changes:
                    return u"RCP upper range already includes the element."
                target_view.SetViewRange(view_range)
                return u"Raised RCP view range to {0}.".format(format_length(revit_doc, required_elev))

            plane_info = get_view_range_plane_info(revit_doc, view_range, top_plane)
            if plane_info is None or plane_info.get("unlimited") or plane_info["elevation"] is None:
                raise RuntimeError("Could not read a finite top plane on the target view.")
            if required_elev <= plane_info["elevation"]:
                return u"View top already includes the element."
            new_offset = required_elev - plane_info["level_elevation"]
            recorded_changes.append({"plane": top_plane, "previous_offset": plane_info["offset"]})
            view_range.SetOffset(top_plane, new_offset)
            target_view.SetViewRange(view_range)
            return u"Raised Top Clip Plane from {0} to {1}.".format(
                format_length(revit_doc, plane_info["elevation"]),
                format_length(revit_doc, required_elev)
            )

        elif direction == "lower_rcp_cut":
            cut_info = get_view_range_plane_info(revit_doc, view_range, cut_plane)
            if cut_info is None or cut_info["elevation"] is None:
                raise RuntimeError("Could not read the RCP Cut Plane.")
            required_elev = element_box.Min.Z - VIEW_RANGE_CLEARANCE_FEET
            if required_elev >= cut_info["elevation"]:
                return u"RCP Cut Plane already includes the element."
            new_offset = required_elev - cut_info["level_elevation"]
            recorded_changes.append({"plane": cut_plane, "previous_offset": cut_info["offset"]})
            view_range.SetOffset(cut_plane, new_offset)
            target_view.SetViewRange(view_range)
            return u"Lowered RCP Cut Plane from {0} to {1}.".format(
                format_length(revit_doc, cut_info["elevation"]),
                format_length(revit_doc, required_elev)
            )

        elif direction == "lower_range":
            # FloorPlan invariant: Top >= Cut >= Bottom >= ViewDepth
            required_elev = element_box.Min.Z - VIEW_RANGE_CLEARANCE_FEET
            plane_info = get_lower_view_range_plane_info(revit_doc, view_range)
            if plane_info is None or plane_info.get("unlimited") or plane_info["elevation"] is None:
                raise RuntimeError("Could not read a finite lower/depth plane on the target view.")
            if required_elev >= plane_info["elevation"]:
                return u"View lower range already includes the element."

            # Always ensure ViewDepth <= Bottom
            depth_info = get_view_range_plane_info(revit_doc, view_range, depth_plane)
            if depth_info and not depth_info.get("unlimited") and depth_info["elevation"] is not None:
                if required_elev < depth_info["elevation"]:
                    new_depth_off = required_elev - depth_info["level_elevation"]
                    recorded_changes.append({"plane": depth_plane, "previous_offset": depth_info["offset"]})
                    view_range.SetOffset(depth_plane, new_depth_off)
            if plane_info["plane"] == bottom_plane:
                new_bot_off = required_elev - plane_info["level_elevation"]
                recorded_changes.append({"plane": bottom_plane, "previous_offset": plane_info["offset"]})
                view_range.SetOffset(bottom_plane, new_bot_off)

            target_view.SetViewRange(view_range)
            return u"Lowered view range from {0} to {1}.".format(
                format_length(revit_doc, plane_info["elevation"]),
                format_length(revit_doc, required_elev)
            )

        raise RuntimeError("Unknown view range adjustment direction: {0}".format(direction))

    message = run_in_transaction(revit_doc, "Why Not Here - Adjust View Range", action)
    if recorded_changes:
        result.action_data = {"changes": recorded_changes}
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return message


def undo_adjust_view_range(uidoc, revit_doc, target_view, action_data):
    _ensure_valid_context(revit_doc, None, target_view)
    if ViewPlan is not None and not isinstance(target_view, ViewPlan):
        raise RuntimeError("Target view is not a plan view.")
    changes = action_data.get("changes") if isinstance(action_data, dict) else None
    if not changes:
        raise RuntimeError("No previous view range values were recorded.")

    def action():
        view_range = target_view.GetViewRange()
        for entry in reversed(changes):
            view_range.SetOffset(entry["plane"], entry["previous_offset"])
        target_view.SetViewRange(view_range)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo View Range", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def expand_crop_to_element(uidoc, revit_doc, element_target, target_view, result, activate=True):
    """Expand 2D CropBox in X/Y ONLY (never alters Z / section cut plane!)."""
    _ensure_valid_context(revit_doc, element_target, target_view)
    if View3D is not None and isinstance(target_view, View3D):
        raise RuntimeError("This 2D crop fix is only for 2D target views.")
    if not hasattr(target_view, "CropBoxActive") or not target_view.CropBoxActive:
        raise RuntimeError("The target view does not have an active crop region.")

    scope_box_id, scope_box_name = get_scope_box_info(revit_doc, target_view)
    if id_is_valid(scope_box_id):
        raise RuntimeError(u"Crop region is controlled by Scope Box '{0}'.".format(scope_box_name))

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        raise RuntimeError("Revit did not return a model bounding box for this element.")

    undo_data = {}

    def action():
        crop_box = target_view.CropBox
        previous_min = XYZ(crop_box.Min.X, crop_box.Min.Y, crop_box.Min.Z)
        previous_max = XYZ(crop_box.Max.X, crop_box.Max.Y, crop_box.Max.Z)

        element_points = get_box_points_in_box_space(element_box, crop_box)
        element_min, element_max = get_points_extents(element_points)

        # IMPORTANT: Only expand X and Y; keep Min.Z / Max.Z untouched so Section/Elevation cut plane is preserved!
        new_min = XYZ(
            min(crop_box.Min.X, element_min.X - CROP_CLEARANCE_FEET),
            min(crop_box.Min.Y, element_min.Y - CROP_CLEARANCE_FEET),
            crop_box.Min.Z
        )
        new_max = XYZ(
            max(crop_box.Max.X, element_max.X + CROP_CLEARANCE_FEET),
            max(crop_box.Max.Y, element_max.Y + CROP_CLEARANCE_FEET),
            crop_box.Max.Z
        )

        if (
            new_min.X == crop_box.Min.X and
            new_min.Y == crop_box.Min.Y and
            new_max.X == crop_box.Max.X and
            new_max.Y == crop_box.Max.Y
        ):
            return u"The 2D crop already includes the selected element."

        crop_box.Min = new_min
        crop_box.Max = new_max
        target_view.CropBox = crop_box

        undo_data.update({
            "previous_min": previous_min,
            "previous_max": previous_max,
        })
        return u"Expanded the 2D crop boundary (X/Y) with a {0:.0f} mm margin.".format(CROP_CLEARANCE_MM)

    message = run_in_transaction(revit_doc, "Why Not Here - Expand Crop Region", action)
    if undo_data:
        result.action_data = undo_data
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return message


def undo_expand_crop_region(uidoc, revit_doc, target_view, action_data):
    _ensure_valid_context(revit_doc, None, target_view)
    if not action_data or "previous_min" not in action_data or "previous_max" not in action_data:
        raise RuntimeError("No previous crop boundary was recorded.")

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


def expand_section_box_to_element(uidoc, revit_doc, element_target, target_view, result, activate=True):
    """Expand a 3D view's Section Box (X, Y, Z) to include the element with a 300 mm margin."""
    _ensure_valid_context(revit_doc, element_target, target_view)
    if View3D is not None and not isinstance(target_view, View3D):
        raise RuntimeError("Target view is not a 3D view.")
    if not getattr(target_view, "IsSectionBoxActive", False):
        raise RuntimeError("The 3D view does not have an active Section Box.")

    element_box = get_transformed_bounding_box(element_target)
    if element_box is None:
        raise RuntimeError("Revit did not return a model bounding box for this element.")

    undo_data = {}

    def action():
        sec_box = target_view.GetSectionBox()
        previous_min = XYZ(sec_box.Min.X, sec_box.Min.Y, sec_box.Min.Z)
        previous_max = XYZ(sec_box.Max.X, sec_box.Max.Y, sec_box.Max.Z)

        el_points = get_box_points_in_box_space(element_box, sec_box)
        el_min, el_max = get_points_extents(el_points)

        new_min = XYZ(
            min(sec_box.Min.X, el_min.X - CROP_CLEARANCE_FEET),
            min(sec_box.Min.Y, el_min.Y - CROP_CLEARANCE_FEET),
            min(sec_box.Min.Z, el_min.Z - CROP_CLEARANCE_FEET)
        )
        new_max = XYZ(
            max(sec_box.Max.X, el_max.X + CROP_CLEARANCE_FEET),
            max(sec_box.Max.Y, el_max.Y + CROP_CLEARANCE_FEET),
            max(sec_box.Max.Z, el_max.Z + CROP_CLEARANCE_FEET)
        )

        sec_box.Min = new_min
        sec_box.Max = new_max
        target_view.SetSectionBox(sec_box)

        undo_data.update({
            "previous_min": previous_min,
            "previous_max": previous_max,
        })
        return u"Expanded the 3D Section Box with a {0:.0f} mm margin.".format(CROP_CLEARANCE_MM)

    message = run_in_transaction(revit_doc, "Why Not Here - Expand 3D Section Box", action)
    if undo_data:
        result.action_data = undo_data
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return message


def undo_expand_section_box(uidoc, revit_doc, target_view, action_data):
    _ensure_valid_context(revit_doc, None, target_view)
    if not action_data or "previous_min" not in action_data or "previous_max" not in action_data:
        raise RuntimeError("No previous 3D Section Box bounds were recorded.")

    def action():
        sec_box = target_view.GetSectionBox()
        sec_box.Min = action_data["previous_min"]
        sec_box.Max = action_data["previous_max"]
        target_view.SetSectionBox(sec_box)
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo 3D Section Box", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def adjust_far_clip_offset(uidoc, revit_doc, target_view, result, activate=True):
    """Increase VIEWER_BOUND_OFFSET_FAR on a Section/Elevation/Detail view."""
    _ensure_valid_context(revit_doc, None, target_view)
    bip_far = get_built_in_parameter("VIEWER_BOUND_OFFSET_FAR")
    if bip_far is None:
        raise RuntimeError("Far Clip Offset parameter is not available.")
    param = target_view.get_Parameter(bip_far)
    if param is None or param.IsReadOnly:
        raise RuntimeError("Far Clip Offset parameter is read-only or unavailable on this view.")

    req = result.action_data.get("required_offset") if isinstance(result.action_data, dict) else None
    if req is None:
        raise RuntimeError("Required Far Clip Offset was not calculated.")
    prev = param.AsDouble()

    def action():
        param.Set(float(req))
        return True

    run_in_transaction(revit_doc, "Why Not Here - Increase Far Clip Offset", action)
    result.action_data = {"previous_offset": prev, "required_offset": req}
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"Increased Far Clip Offset from {0} to {1}.".format(
        format_length(revit_doc, prev),
        format_length(revit_doc, req)
    )


def undo_adjust_far_clip(uidoc, revit_doc, target_view, action_data):
    _ensure_valid_context(revit_doc, None, target_view)
    if not isinstance(action_data, dict) or action_data.get("previous_offset") is None:
        raise RuntimeError("No previous Far Clip Offset was recorded.")
    bip_far = get_built_in_parameter("VIEWER_BOUND_OFFSET_FAR")
    param = target_view.get_Parameter(bip_far)
    if param is None or param.IsReadOnly:
        raise RuntimeError("Far Clip Offset parameter is read-only.")

    def action():
        param.Set(float(action_data["previous_offset"]))
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Far Clip Offset", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


def set_detail_level(uidoc, revit_doc, target_view, result, activate=True):
    _ensure_valid_context(revit_doc, None, target_view)
    if not isinstance(result.action_data, dict) or "new_level" not in result.action_data:
        raise RuntimeError("Target Detail Level was not provided.")
    new_level = result.action_data["new_level"]
    prev_level = target_view.DetailLevel

    def action():
        target_view.DetailLevel = new_level
        return True

    run_in_transaction(revit_doc, "Why Not Here - Change Detail Level", action)
    result.action_data = {"new_level": new_level, "previous_level": prev_level}
    if activate:
        activate_target_view(uidoc, target_view)
        refresh_active_view(uidoc)
    return u"Changed view Detail Level from {0} to {1}.".format(to_text(prev_level), to_text(new_level))


def undo_set_detail_level(uidoc, revit_doc, target_view, action_data):
    _ensure_valid_context(revit_doc, None, target_view)
    if not isinstance(action_data, dict) or "previous_level" not in action_data:
        raise RuntimeError("No previous Detail Level was recorded.")

    def action():
        target_view.DetailLevel = action_data["previous_level"]
        return True

    res = run_in_transaction(revit_doc, "Why Not Here - Undo Detail Level", action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return res


FIX_ACTIONS = {
    ACTION_UNHIDE_ELEMENT: (
        lambda uidoc, doc, target, view, result, activate=True: unhide_element(uidoc, doc, target, view, result, activate=activate),
        u"The element is now unhidden in this view."
    ),
    ACTION_RESET_TEMP_HIDE: (
        lambda uidoc, doc, target, view, result, activate=True: reset_temp_hide_isolate(uidoc, doc, view, activate=activate),
        u"Temporary Hide/Isolate was reset in this view."
    ),
    ACTION_SHOW_MASTER_CATEGORY: (
        lambda uidoc, doc, target, view, result, activate=True: show_master_category(uidoc, doc, result.action_data, view, activate=activate),
        u"The master category group is now enabled in this view."
    ),
    ACTION_SHOW_CATEGORY: (
        lambda uidoc, doc, target, view, result, activate=True: show_category(uidoc, doc, result.action_data, view, activate=activate),
        u"The category is now visible in this view."
    ),
    ACTION_SHOW_SUBCATEGORIES: (
        lambda uidoc, doc, target, view, result, activate=True: show_subcategories(uidoc, doc, result.action_data, view, activate=activate),
        u"Hidden subcategories are now visible in this view."
    ),
    ACTION_SHOW_FILTER: (
        lambda uidoc, doc, target, view, result, activate=True: show_filter(uidoc, doc, result.action_data, view, activate=activate),
        u"The matching view filter is now visible in this view."
    ),
    ACTION_SHOW_WORKSET: (
        lambda uidoc, doc, target, view, result, activate=True: show_workset(uidoc, doc, result.action_data, view, activate=activate),
        u"The workset is now visible in this view."
    ),
    ACTION_ADJUST_VIEW_RANGE: (
        lambda uidoc, doc, target, view, result, activate=True: adjust_view_range_to_element(uidoc, doc, target, view, result, activate=activate),
        u"The view range was adjusted to include the element."
    ),
    ACTION_EXPAND_CROP_REGION: (
        lambda uidoc, doc, target, view, result, activate=True: expand_crop_to_element(uidoc, doc, target, view, result, activate=activate),
        u"The 2D crop boundary was expanded to include the selected element."
    ),
    ACTION_EXPAND_SECTION_BOX: (
        lambda uidoc, doc, target, view, result, activate=True: expand_section_box_to_element(uidoc, doc, target, view, result, activate=activate),
        u"The 3D section box was expanded to include the selected element."
    ),
    ACTION_ADJUST_FAR_CLIP: (
        lambda uidoc, doc, target, view, result, activate=True: adjust_far_clip_offset(uidoc, doc, view, result, activate=activate),
        u"The Far Clip Offset was increased to include the element."
    ),
    ACTION_SET_DETAIL_LEVEL: (
        lambda uidoc, doc, target, view, result, activate=True: set_detail_level(uidoc, doc, view, result, activate=activate),
        u"The view Detail Level was updated."
    ),
}

UNDO_ACTIONS = {
    ACTION_UNHIDE_ELEMENT: lambda uidoc, doc, target, view, result: undo_unhide_element(uidoc, doc, target, view, result),
    ACTION_SHOW_MASTER_CATEGORY: lambda uidoc, doc, target, view, result: undo_show_master_category(uidoc, doc, result.action_data, view),
    ACTION_SHOW_CATEGORY: lambda uidoc, doc, target, view, result: undo_show_category(uidoc, doc, result.action_data, view),
    ACTION_SHOW_SUBCATEGORIES: lambda uidoc, doc, target, view, result: undo_show_subcategories(uidoc, doc, result.action_data, view),
    ACTION_SHOW_FILTER: lambda uidoc, doc, target, view, result: undo_show_filter(uidoc, doc, result.action_data, view),
    ACTION_SHOW_WORKSET: lambda uidoc, doc, target, view, result: undo_show_workset(uidoc, doc, result.action_data, view),
    ACTION_ADJUST_VIEW_RANGE: lambda uidoc, doc, target, view, result: undo_adjust_view_range(uidoc, doc, view, result.action_data),
    ACTION_EXPAND_CROP_REGION: lambda uidoc, doc, target, view, result: undo_expand_crop_region(uidoc, doc, view, result.action_data),
    ACTION_EXPAND_SECTION_BOX: lambda uidoc, doc, target, view, result: undo_expand_section_box(uidoc, doc, view, result.action_data),
    ACTION_ADJUST_FAR_CLIP: lambda uidoc, doc, target, view, result: undo_adjust_far_clip(uidoc, doc, view, result.action_data),
    ACTION_SET_DETAIL_LEVEL: lambda uidoc, doc, target, view, result: undo_set_detail_level(uidoc, doc, view, result.action_data),
}


def apply_single_fix(uidoc, revit_doc, element_target, target_view, result, activate=True):
    """Apply a single fix result and mark it fixed with a Unicode-safe message."""
    if result is None or not result.action_name:
        return result
    fix_entry = FIX_ACTIONS.get(result.action_name)
    if fix_entry:
        fix_func, default_msg = fix_entry
        fix_ret = fix_func(uidoc, revit_doc, element_target, target_view, result, activate=activate)
        result.fix_message = to_text(fix_ret) if isinstance(fix_ret, (TEXT_TYPE, str)) else default_msg
    result.fixed = True
    return result


def apply_all_safe_fixes(uidoc, revit_doc, element_target, target_view, results):
    """Apply all safe confirmed fixes inside one TransactionGroup (single Revit Undo)."""
    fixable = [
        item for item in results
        if item.group == "confirmed" and not item.fixed and item.action_name and not item.lock_reason
    ]
    if not fixable:
        return []

    fixed_items = []

    def batch_action():
        for item in fixable:
            apply_single_fix(uidoc, revit_doc, element_target, target_view, item, activate=False)
            fixed_items.append(item)
        return fixed_items

    run_in_transaction_group(revit_doc, "Why Not Here - Fix All Safe Blockers", batch_action)
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)
    return fixed_items
