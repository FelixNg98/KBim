# -*- coding: utf-8 -*-
"""Revit API helper utilities for Why Not Here?"""

from System.Collections.Generic import List

from Autodesk.Revit.DB import (
    BoundingBoxXYZ,
    BuiltInCategory,
    BuiltInParameter,
    ElementId,
    FilteredElementCollector,
    Options,
    PlanViewPlane,
    RevitLinkInstance,
    Transaction,
    TransactionStatus,
    View,
    ViewPlan,
    XYZ,
)
from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ObjectType

from pyrevit import forms, revit

from models import (
    DISCIPLINE_ARCHITECTURAL_VALUE,
    DISCIPLINE_COORDINATION_VALUE,
    ElementTarget,
    MEP_DISCIPLINE_TARGET_VIEW_TYPES,
    SUPPORTED_TARGET_VIEW_TYPES,
    ViewChoice,
)


def get_active_uidoc(uiapp=None):
    """Always fetch the current ActiveUIDocument dynamically (safe for persistent engine)."""
    if uiapp is not None:
        try:
            return uiapp.ActiveUIDocument
        except Exception:
            pass
    try:
        return revit.uidoc
    except Exception:
        return None


def get_active_doc(uiapp=None):
    uidoc = get_active_uidoc(uiapp)
    return uidoc.Document if uidoc else None


def require_active_uidoc_and_doc():
    uidoc = get_active_uidoc()
    revit_doc = uidoc.Document if uidoc else None
    if uidoc is None or revit_doc is None:
        forms.alert(
            "No active Revit document was found. Open a project and run this tool again.",
            exitscript=True
        )
    return uidoc, revit_doc


def get_element_id_value(element_id):
    if element_id is None:
        return -1
    try:
        return element_id.Value
    except Exception:
        try:
            return element_id.IntegerValue
        except Exception:
            return int(str(element_id))


def ids_are_equal(first_id, second_id):
    if first_id is None or second_id is None:
        return False
    return get_element_id_value(first_id) == get_element_id_value(second_id)


def id_is_valid(element_id):
    if element_id is None:
        return False
    return get_element_id_value(element_id) != get_element_id_value(ElementId.InvalidElementId)


def make_id_list(element_id):
    ids = List[ElementId]()
    ids.Add(element_id)
    return ids


def make_id_list_from_ids(element_ids):
    ids = List[ElementId]()
    for element_id in element_ids:
        if id_is_valid(element_id):
            ids.Add(element_id)
    return ids


def make_empty_id_list():
    return List[ElementId]()


def clear_selection(uidoc):
    try:
        if uidoc:
            uidoc.Selection.SetElementIds(make_empty_id_list())
    except Exception:
        pass


def refresh_active_view(uidoc):
    try:
        if uidoc:
            uidoc.RefreshActiveView()
    except Exception:
        pass


def activate_target_view(uidoc, target_view):
    try:
        if uidoc and target_view and (
            uidoc.ActiveView is None or not ids_are_equal(uidoc.ActiveView.Id, target_view.Id)
        ):
            uidoc.ActiveView = target_view
    except Exception:
        pass


def open_and_zoom_target_view(uidoc, target_view, element_target):
    """Switch to target_view and zoom to the element's bounding box."""
    if uidoc is None or target_view is None:
        return False
    activate_target_view(uidoc, target_view)
    refresh_active_view(uidoc)

    box = get_transformed_bounding_box(element_target)
    if box is None:
        return True

    try:
        for ui_view in uidoc.GetOpenUIViews():
            if ids_are_equal(ui_view.ViewId, target_view.Id):
                margin = 2.0  # ~600 mm visual padding
                p1 = XYZ(box.Min.X - margin, box.Min.Y - margin, box.Min.Z - margin)
                p2 = XYZ(box.Max.X + margin, box.Max.Y + margin, box.Max.Z + margin)
                ui_view.ZoomAndCenterRectangle(p1, p2)
                return True
    except Exception:
        pass
    return True


def get_element_and_dependent_ids(element):
    element_ids = [element.Id]
    try:
        dependent_ids = list(element.GetDependentElements(None))
    except Exception:
        dependent_ids = []

    for dependent_id in dependent_ids:
        if id_is_valid(dependent_id):
            element_ids.append(dependent_id)
    return element_ids


def run_in_transaction(revit_doc, transaction_name, action_func):
    transaction = Transaction(revit_doc, transaction_name)
    try:
        start_status = transaction.Start()
        if start_status != TransactionStatus.Started:
            raise Exception("Could not start transaction: {0}".format(transaction_name))

        result = action_func()

        commit_status = transaction.Commit()
        if commit_status != TransactionStatus.Committed:
            raise Exception("Could not commit transaction: {0}".format(transaction_name))

        return result
    except Exception:
        if transaction.HasStarted() and transaction.GetStatus() == TransactionStatus.Started:
            transaction.RollBack()
        raise


def get_name(revit_doc, element_id):
    if not id_is_valid(element_id):
        return "None"
    element = revit_doc.GetElement(element_id)
    if element is None:
        return "Missing element {0}".format(get_element_id_value(element_id))
    try:
        return element.Name
    except Exception:
        return str(element)


def get_built_in_parameter(parameter_name):
    try:
        return getattr(BuiltInParameter, parameter_name)
    except Exception:
        return None


def get_parameter_element_id(element, built_in_parameter):
    if element is None or built_in_parameter is None:
        return ElementId.InvalidElementId
    try:
        parameter = element.get_Parameter(built_in_parameter)
        if parameter and parameter.HasValue:
            return parameter.AsElementId()
    except Exception:
        pass
    return ElementId.InvalidElementId


def get_parameter_as_integer(parameter):
    try:
        if parameter and parameter.HasValue:
            return parameter.AsInteger()
    except Exception:
        pass
    return None


def get_parameter_raw_label(parameter):
    value = get_parameter_as_integer(parameter)
    return "None" if value is None else str(value)


def get_parameter_value_label(parameter):
    try:
        if parameter and parameter.HasValue:
            label = parameter.AsValueString()
            if label:
                return label
    except Exception:
        pass
    value = get_parameter_as_integer(parameter)
    if value == DISCIPLINE_ARCHITECTURAL_VALUE:
        return "Architectural"
    if value == DISCIPLINE_COORDINATION_VALUE:
        return "Coordination"
    if value is None:
        return "Unknown"
    return str(value)


def get_category_label(element):
    try:
        if element and element.Category:
            return element.Category.Name
    except Exception:
        pass
    return "None"


def get_category_id_value(element):
    try:
        if element and element.Category:
            return get_element_id_value(element.Category.Id)
    except Exception:
        pass
    return None


def get_element_class_label(element):
    try:
        return element.GetType().Name
    except Exception:
        try:
            return element.__class__.__name__
        except Exception:
            return "Unknown"


def get_built_in_category_value(category_name):
    try:
        return int(getattr(BuiltInCategory, category_name))
    except Exception:
        try:
            return get_element_id_value(ElementId(getattr(BuiltInCategory, category_name)))
        except Exception:
            return None


def internal_feet_to_mm(value):
    return value * 304.8


def format_mm(value):
    return "{0:.0f} mm".format(internal_feet_to_mm(value))


def format_optional_mm(value):
    if value is None:
        return "Not available"
    return format_mm(value)


# -----------------------------------------------------------------------------
# Selection / Picking
# -----------------------------------------------------------------------------

def get_selected_single_element_target(uidoc):
    """Return ElementTarget if exactly one valid host element is currently selected."""
    if uidoc is None:
        return None
    revit_doc = uidoc.Document
    try:
        selected_ids = list(uidoc.Selection.GetElementIds())
    except Exception:
        selected_ids = []

    if len(selected_ids) == 1:
        element = revit_doc.GetElement(selected_ids[0])
        if element is not None and element.Category is not None:
            return ElementTarget(revit_doc, element, None)
    return None


def pick_host_element_target(uidoc, exit_on_cancel=False):
    revit_doc = uidoc.Document
    try:
        with forms.WarningBar(title="Pick one host element to investigate"):
            picked_ref = uidoc.Selection.PickObject(
                ObjectType.Element,
                "Pick one visible host-model element to investigate."
            )
    except OperationCanceledException:
        if exit_on_cancel:
            forms.alert("Element pick canceled. Nothing was changed.", exitscript=True)
        return None

    element = revit_doc.GetElement(picked_ref.ElementId)
    if element is None or element.Category is None:
        if exit_on_cancel:
            forms.alert(
                "The picked item could not be found or has no category.",
                exitscript=True
            )
        return None
    return ElementTarget(revit_doc, element, None)


def pick_linked_element_target(uidoc):
    """Pick an element inside a RevitLinkInstance."""
    revit_doc = uidoc.Document
    try:
        with forms.WarningBar(title="Pick one linked-model element to investigate"):
            picked_ref = uidoc.Selection.PickObject(
                ObjectType.LinkedElement,
                "Pick one visible element inside a Revit link to investigate."
            )
    except OperationCanceledException:
        return None

    link_instance = revit_doc.GetElement(picked_ref.ElementId)
    if not isinstance(link_instance, RevitLinkInstance):
        return None
    link_doc = link_instance.GetLinkDocument()
    if link_doc is None:
        return None
    linked_element = link_doc.GetElement(picked_ref.LinkedElementId)
    if linked_element is None or linked_element.Category is None:
        return None
    return ElementTarget(revit_doc, linked_element, link_instance)


def get_initial_element_target(uidoc):
    selected = get_selected_single_element_target(uidoc)
    if selected is not None:
        return selected
    return pick_host_element_target(uidoc, exit_on_cancel=True)


# -----------------------------------------------------------------------------
# Views & View Templates
# -----------------------------------------------------------------------------

def view_can_be_target(view):
    if view is None:
        return False
    try:
        if view.IsTemplate:
            return False
        if view.ViewType not in SUPPORTED_TARGET_VIEW_TYPES:
            return False
        if view.CanBePrinted is False:
            return False
    except Exception:
        return False
    return True


def collect_target_views(uidoc, revit_doc):
    views = []
    active_view_id = uidoc.ActiveView.Id if uidoc and uidoc.ActiveView else None
    collector = FilteredElementCollector(revit_doc).OfClass(View)
    for view in collector:
        if active_view_id and ids_are_equal(view.Id, active_view_id):
            continue
        if view_can_be_target(view):
            views.append(ViewChoice(view))
    views.sort(key=lambda item: item.display_name.lower())
    return views


def get_view_template(revit_doc, target_view):
    try:
        template_id = target_view.ViewTemplateId
        if id_is_valid(template_id):
            return revit_doc.GetElement(template_id)
    except Exception:
        pass
    return None


def is_controlled_by_view_template(revit_doc, target_view, built_in_param_names):
    """Return (is_locked, template_name) if any of the given BuiltInParameter names are locked by the view template."""
    template = get_view_template(revit_doc, target_view)
    if template is None:
        return False, ""

    template_name = getattr(template, "Name", "View Template")
    try:
        non_controlled = set([
            get_element_id_value(pid)
            for pid in template.GetNonControlledTemplateParameterIds()
        ])
    except Exception:
        return True, template_name

    for param_name in built_in_param_names:
        bip = get_built_in_parameter(param_name)
        if bip is None:
            continue
        try:
            bip_id_val = int(bip)
        except Exception:
            bip_id_val = get_element_id_value(ElementId(bip))
        if bip_id_val not in non_controlled:
            return True, template_name
    return False, template_name


def get_scope_box_info(revit_doc, target_view):
    """Return (scope_box_id, scope_box_name) if a Scope Box is assigned to target_view."""
    bip = get_built_in_parameter("VIEWER_VOLUME_OF_INTEREST_CROP")
    if bip is None:
        return ElementId.InvalidElementId, ""
    sb_id = get_parameter_element_id(target_view, bip)
    if id_is_valid(sb_id):
        return sb_id, get_name(revit_doc, sb_id)
    return ElementId.InvalidElementId, ""


def is_far_clipping_active(target_view):
    """Return False if Section/Elevation explicitly has Far Clipping set to No Clip (0)."""
    bip = get_built_in_parameter("VIEWER_BOUND_FAR_CLIPPING")
    if bip is None:
        return True
    try:
        param = target_view.get_Parameter(bip)
        if param and param.HasValue:
            return param.AsInteger() != 0
    except Exception:
        pass
    return True


def is_plan_view_with_view_range(target_view):
    if not isinstance(target_view, ViewPlan):
        return False
    try:
        return target_view.ViewType in MEP_DISCIPLINE_TARGET_VIEW_TYPES
    except Exception:
        return False


# -----------------------------------------------------------------------------
# Geometry, Bounding Boxes, View Range & Discipline
# -----------------------------------------------------------------------------

def get_bbox_corners(box):
    return [
        XYZ(box.Min.X, box.Min.Y, box.Min.Z),
        XYZ(box.Min.X, box.Min.Y, box.Max.Z),
        XYZ(box.Min.X, box.Max.Y, box.Min.Z),
        XYZ(box.Min.X, box.Max.Y, box.Max.Z),
        XYZ(box.Max.X, box.Min.Y, box.Min.Z),
        XYZ(box.Max.X, box.Min.Y, box.Max.Z),
        XYZ(box.Max.X, box.Max.Y, box.Min.Z),
        XYZ(box.Max.X, box.Max.Y, box.Max.Z),
    ]


def get_transformed_bounding_box(element_target):
    """Return axis-aligned BoundingBoxXYZ in host-model coordinates (handles linked transforms)."""
    if element_target is None or element_target.element is None:
        return None
    try:
        raw_box = element_target.element.get_BoundingBox(None)
    except Exception:
        raw_box = None
    if raw_box is None:
        return None

    if not element_target.is_linked or element_target.link_transform is None:
        return raw_box

    transform = element_target.link_transform
    xs, ys, zs = [], [], []
    for corner in get_bbox_corners(raw_box):
        pt = transform.OfPoint(corner)
        xs.append(pt.X)
        ys.append(pt.Y)
        zs.append(pt.Z)
    transformed = BoundingBoxXYZ()
    transformed.Min = XYZ(min(xs), min(ys), min(zs))
    transformed.Max = XYZ(max(xs), max(ys), max(zs))
    return transformed


def get_box_points_in_box_space(model_box, target_box):
    try:
        inverse = target_box.Transform.Inverse
    except Exception:
        inverse = None

    points = []
    for corner in get_bbox_corners(model_box):
        points.append(inverse.OfPoint(corner) if inverse else corner)
    return points


def get_points_extents(points):
    xs = [point.X for point in points]
    ys = [point.Y for point in points]
    zs = [point.Z for point in points]
    return XYZ(min(xs), min(ys), min(zs)), XYZ(max(xs), max(ys), max(zs))


def boxes_intersect(model_box, view_box, check_z=True):
    points = get_box_points_in_box_space(model_box, view_box)
    model_min, model_max = get_points_extents(points)
    if model_max.X < view_box.Min.X or model_min.X > view_box.Max.X:
        return False
    if model_max.Y < view_box.Min.Y or model_min.Y > view_box.Max.Y:
        return False
    if check_z:
        if model_max.Z < view_box.Min.Z or model_min.Z > view_box.Max.Z:
            return False
    return True


def get_view_range_plane_info(revit_doc, plan_view_range, plane):
    level_id = plan_view_range.GetLevelId(plane)
    offset = plan_view_range.GetOffset(plane)
    level = revit_doc.GetElement(level_id) if id_is_valid(level_id) else None
    if level is None:
        return None
    try:
        return {
            "plane": plane,
            "level_id": level_id,
            "level_elevation": level.Elevation,
            "offset": offset,
            "elevation": level.Elevation + offset,
        }
    except Exception:
        return None


def get_lower_view_range_plane_info(revit_doc, plan_view_range):
    bottom = get_view_range_plane_info(revit_doc, plan_view_range, PlanViewPlane.BottomClipPlane)
    depth = get_view_range_plane_info(revit_doc, plan_view_range, PlanViewPlane.ViewDepthPlane)
    if bottom is None:
        return depth
    if depth is None:
        return bottom
    if depth["elevation"] <= bottom["elevation"]:
        return depth
    return bottom


def get_view_range_absolute_planes(revit_doc, target_view):
    if not is_plan_view_with_view_range(target_view):
        return None
    try:
        view_range = target_view.GetViewRange()
    except Exception:
        return None

    top_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.TopClipPlane)
    cut_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.CutPlane)
    bottom_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.BottomClipPlane)
    depth_info = get_view_range_plane_info(revit_doc, view_range, PlanViewPlane.ViewDepthPlane)
    if top_info is None or cut_info is None:
        return None
    return {
        "top": top_info,
        "cut": cut_info,
        "bottom": bottom_info,
        "depth": depth_info,
    }


def get_element_location_curve_z_extents(element_target):
    """Return Z extents from a linear element's placement curve in host coordinates."""
    element = element_target.element
    try:
        location = element.Location
    except Exception:
        location = None
    if location is None:
        return None

    try:
        curve = location.Curve
    except Exception:
        curve = None
    if curve is None:
        return None

    try:
        start = curve.GetEndPoint(0)
        end = curve.GetEndPoint(1)
        if element_target.is_linked and element_target.link_transform is not None:
            start = element_target.link_transform.OfPoint(start)
            end = element_target.link_transform.OfPoint(end)
        return min(start.Z, end.Z), max(start.Z, end.Z), "Location line"
    except Exception:
        return None


def get_element_bounding_box_z_extents(element_target):
    box = get_transformed_bounding_box(element_target)
    if box is None:
        return None
    try:
        return box.Min.Z, box.Max.Z, "Bounding box"
    except Exception:
        return None


def _get_box_z_extents_with_transform(box, extra_transform=None):
    try:
        transform = box.Transform
    except Exception:
        transform = None

    z_values = []
    for corner in get_bbox_corners(box):
        try:
            point = transform.OfPoint(corner) if transform else corner
            if extra_transform is not None:
                point = extra_transform.OfPoint(point)
            z_values.append(point.Z)
        except Exception:
            pass
    if not z_values:
        return None
    return min(z_values), max(z_values)


def _collect_geometry_z_values(geometry_element, z_values, extra_transform=None):
    if geometry_element is None:
        return
    for geometry_object in geometry_element:
        try:
            box = geometry_object.GetBoundingBox()
        except Exception:
            box = None
        if box is not None:
            extents = _get_box_z_extents_with_transform(box, extra_transform)
            if extents:
                z_values.append(extents[0])
                z_values.append(extents[1])

        try:
            instance_geometry = geometry_object.GetInstanceGeometry()
        except Exception:
            instance_geometry = None
        if instance_geometry is not None:
            _collect_geometry_z_values(instance_geometry, z_values, extra_transform)


def get_element_geometry_z_extents(element_target):
    try:
        options = Options()
        options.IncludeNonVisibleObjects = False
        geometry = element_target.element.get_Geometry(options)
    except Exception:
        geometry = None

    z_values = []
    extra_tf = element_target.link_transform if element_target.is_linked else None
    try:
        _collect_geometry_z_values(geometry, z_values, extra_tf)
    except Exception:
        return None

    if z_values:
        return min(z_values), max(z_values), "Geometry", "calculated"
    return None


def get_view_discipline_enum_value(member_name):
    try:
        import Autodesk.Revit.DB as RevitDB
        view_discipline = getattr(RevitDB, "ViewDiscipline", None)
        if view_discipline is None:
            return None
        enum_value = getattr(view_discipline, member_name)
        return int(enum_value)
    except Exception:
        return None


def get_view_discipline_parameter(target_view):
    discipline_parameter = get_built_in_parameter("VIEW_DISCIPLINE")
    if discipline_parameter is not None:
        try:
            parameter = target_view.get_Parameter(discipline_parameter)
            if parameter is not None:
                return parameter
        except Exception:
            pass
    try:
        return target_view.LookupParameter("Discipline")
    except Exception:
        return None


def get_view_discipline_name(parameter):
    label = get_parameter_value_label(parameter)
    label_lower = label.lower()
    for name in ["Architectural", "Structural", "Mechanical", "Electrical", "Plumbing", "Coordination"]:
        if name.lower() in label_lower:
            return name

    value = get_parameter_as_integer(parameter)
    for discipline_name in ["Architectural", "Structural", "Mechanical", "Electrical", "Plumbing", "Coordination"]:
        enum_value = get_view_discipline_enum_value(discipline_name)
        if enum_value is not None and value == enum_value:
            return discipline_name

    if value == DISCIPLINE_ARCHITECTURAL_VALUE:
        return "Architectural"
    if value == DISCIPLINE_COORDINATION_VALUE:
        return "Coordination"
    return "Unknown"
