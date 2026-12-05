# -*- coding: utf-8 -*-
"""Revit API helper utilities for Why Not Here?"""

try:
    from System.Collections.Generic import List
except ImportError:
    List = None

try:
    import Autodesk.Revit.DB as DB
    from Autodesk.Revit.DB import (
        BoundingBoxXYZ,
        BuiltInCategory,
        BuiltInParameter,
        ElementId,
        FilteredElementCollector,
        Options,
        PlanViewPlane,
        PlanViewRange,
        RevitLinkInstance,
        Transaction,
        TransactionGroup,
        TransactionStatus,
        View,
        ViewPlan,
        ViewType,
        XYZ,
    )
    from Autodesk.Revit.Exceptions import OperationCanceledException
    from Autodesk.Revit.UI.Selection import ObjectType
    HAS_REVIT_API = True
except ImportError:
    DB = None
    BoundingBoxXYZ = None
    BuiltInCategory = None
    BuiltInParameter = None
    ElementId = None
    FilteredElementCollector = None
    Options = None
    PlanViewPlane = None
    PlanViewRange = None
    RevitLinkInstance = None
    Transaction = None
    TransactionGroup = None
    TransactionStatus = None
    View = None
    ViewPlan = None
    ViewType = None
    XYZ = None
    OperationCanceledException = Exception
    ObjectType = None
    HAS_REVIT_API = False

try:
    from pyrevit import forms, revit
except ImportError:
    forms = None
    revit = None

try:
    from Service.revit_compat import (
        create_element_id,
        from_internal_length,
        get_category_name,
        get_element_name,
        get_id_value,
        get_length_unit_symbol,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        create_element_id,
        from_internal_length,
        get_category_name,
        get_element_name,
        get_id_value,
        get_length_unit_symbol,
        is_invalid_element_id,
        to_text,
    )

try:
    from WhyNotHere.models import (
        DISCIPLINE_ARCHITECTURAL_VALUE,
        DISCIPLINE_COORDINATION_VALUE,
        ElementTarget,
        MEP_DISCIPLINE_TARGET_VIEW_TYPES,
        SUPPORTED_TARGET_VIEW_TYPES,
        ViewChoice,
        ViewType as ModelViewType,
    )
except ImportError:
    from lib.WhyNotHere.models import (
        DISCIPLINE_ARCHITECTURAL_VALUE,
        DISCIPLINE_COORDINATION_VALUE,
        ElementTarget,
        MEP_DISCIPLINE_TARGET_VIEW_TYPES,
        SUPPORTED_TARGET_VIEW_TYPES,
        ViewChoice,
        ViewType as ModelViewType,
    )

if ViewType is None:
    ViewType = ModelViewType


# -----------------------------------------------------------------------------
# Document, Object Validity & ElementId Helpers
# -----------------------------------------------------------------------------

def get_active_uidoc(uiapp=None):
    """Always fetch the current ActiveUIDocument dynamically (safe for persistent engine)."""
    if uiapp is not None:
        try:
            return uiapp.ActiveUIDocument
        except Exception:
            pass
    if revit is not None:
        try:
            return revit.uidoc
        except Exception:
            pass
    return None


def get_active_doc(uiapp=None):
    uidoc = get_active_uidoc(uiapp)
    return uidoc.Document if uidoc else None


def require_active_uidoc_and_doc():
    uidoc = get_active_uidoc()
    revit_doc = uidoc.Document if uidoc else None
    if uidoc is None or revit_doc is None:
        if forms is not None:
            forms.alert(
                "No active Revit document was found. Open a project and run this tool again.",
                exitscript=True
            )
        raise RuntimeError("No active Revit document found.")
    return uidoc, revit_doc


def is_valid_object(obj):
    """Return True if a Revit API object is non-None and not deleted/disposed."""
    if obj is None:
        return False
    if hasattr(obj, "IsValidObject"):
        try:
            return bool(obj.IsValidObject)
        except Exception:
            return False
    return True


def is_valid_target(element_target):
    if element_target is None:
        return False
    if not is_valid_object(element_target.element):
        return False
    if element_target.is_linked and not is_valid_object(element_target.link_instance):
        return False
    return True


def get_element_id_value(element_id):
    return get_id_value(element_id)


def ids_are_equal(first_id, second_id):
    if first_id is None or second_id is None:
        return False
    return get_id_value(first_id) == get_id_value(second_id)


def id_is_valid(element_id):
    return not is_invalid_element_id(element_id, db_module=DB)


def make_id_list(element_id):
    if List is not None and ElementId is not None:
        ids = List[ElementId]()
        ids.Add(element_id)
        return ids
    return [element_id]


def make_id_list_from_ids(element_ids):
    if List is not None and ElementId is not None:
        ids = List[ElementId]()
        for element_id in element_ids:
            if id_is_valid(element_id):
                ids.Add(element_id)
        return ids
    return [eid for eid in element_ids if id_is_valid(eid)]


def make_empty_id_list():
    if List is not None and ElementId is not None:
        return List[ElementId]()
    return []


# -----------------------------------------------------------------------------
# Selection, View Activation & Transactions
# -----------------------------------------------------------------------------

def clear_selection(uidoc):
    try:
        if uidoc:
            uidoc.Selection.SetElementIds(make_empty_id_list())
    except Exception:
        pass


def select_element_target(uidoc, element_target):
    """Select host element in Revit UI (no-op for linked elements)."""
    if uidoc is None or not is_valid_target(element_target):
        return
    if element_target.is_linked:
        return
    try:
        uidoc.Selection.SetElementIds(make_id_list(element_target.element.Id))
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
        if uidoc and is_valid_object(target_view) and (
            uidoc.ActiveView is None or not ids_are_equal(uidoc.ActiveView.Id, target_view.Id)
        ):
            uidoc.ActiveView = target_view
    except Exception:
        pass


def open_and_zoom_target_view(uidoc, target_view, element_target, select_element=True):
    """Switch to target_view, optionally select host element, and zoom to its bounding box."""
    if uidoc is None or not is_valid_object(target_view):
        return False
    activate_target_view(uidoc, target_view)
    if select_element and is_valid_target(element_target) and not element_target.is_linked:
        select_element_target(uidoc, element_target)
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
    """Run action_func inside a guarded Revit Transaction (prevents nested transactions)."""
    if not is_valid_object(revit_doc):
        raise RuntimeError("Revit document is no longer valid.")
    if getattr(revit_doc, "IsModifiable", False):
        raise RuntimeError(
            "Revit already has an active transaction in progress. Finish the current command first."
        )
    if getattr(revit_doc, "IsReadOnly", False):
        raise RuntimeError("Revit document is read-only and cannot be modified.")

    transaction = Transaction(revit_doc, transaction_name)
    try:
        start_status = transaction.Start()
        if start_status != TransactionStatus.Started:
            raise RuntimeError("Could not start transaction: {0}".format(transaction_name))

        result = action_func()

        commit_status = transaction.Commit()
        if commit_status != TransactionStatus.Committed:
            raise RuntimeError("Could not commit transaction: {0}".format(transaction_name))

        return result
    except Exception:
        if transaction.HasStarted() and transaction.GetStatus() == TransactionStatus.Started:
            transaction.RollBack()
        raise


def run_in_transaction_group(revit_doc, group_name, action_func):
    """Group multiple sequential transactions into a single Revit Undo entry."""
    if not is_valid_object(revit_doc):
        raise RuntimeError("Revit document is no longer valid.")
    if getattr(revit_doc, "IsModifiable", False):
        raise RuntimeError(
            "Revit already has an active transaction in progress. Finish the current command first."
        )

    tx_group = TransactionGroup(revit_doc, group_name)
    try:
        if tx_group.Start() != TransactionStatus.Started:
            raise RuntimeError("Could not start transaction group: {0}".format(group_name))
        result = action_func()
        tx_group.Assimilate()
        return result
    except Exception:
        try:
            if tx_group.HasStarted():
                tx_group.RollBack()
        except Exception:
            pass
        raise


# -----------------------------------------------------------------------------
# Parameter, Category & Unit Formatting Helpers
# -----------------------------------------------------------------------------

def get_name(revit_doc, element_id):
    if not id_is_valid(element_id):
        return u"None"
    element = revit_doc.GetElement(element_id)
    if element is None:
        return u"Missing element {0}".format(get_element_id_value(element_id))
    return get_element_name(element, db_module=DB)


def get_built_in_parameter(parameter_name):
    if BuiltInParameter is None:
        return None
    try:
        return getattr(BuiltInParameter, parameter_name)
    except Exception:
        return None


def get_parameter_element_id(element, built_in_parameter):
    invalid_id = ElementId.InvalidElementId if ElementId is not None else None
    if element is None or built_in_parameter is None:
        return invalid_id
    try:
        parameter = element.get_Parameter(built_in_parameter)
        if parameter and parameter.HasValue:
            return parameter.AsElementId()
    except Exception:
        pass
    return invalid_id


def get_parameter_as_integer(parameter):
    try:
        if parameter and parameter.HasValue:
            return parameter.AsInteger()
    except Exception:
        pass
    return None


def get_parameter_as_double(parameter):
    try:
        if parameter and parameter.HasValue:
            return parameter.AsDouble()
    except Exception:
        pass
    return None


def get_parameter_raw_label(parameter):
    value = get_parameter_as_integer(parameter)
    return u"None" if value is None else to_text(value)


def get_parameter_value_label(parameter):
    try:
        if parameter and parameter.HasValue:
            label = parameter.AsValueString()
            if label:
                return to_text(label)
    except Exception:
        pass
    value = get_parameter_as_integer(parameter)
    if value == DISCIPLINE_ARCHITECTURAL_VALUE:
        return u"Architectural"
    if value == DISCIPLINE_COORDINATION_VALUE:
        return u"Coordination"
    if value is None:
        return u"Unknown"
    return to_text(value)


def get_category_label(element):
    return get_category_name(element)


def get_category_id_value(element):
    try:
        if element and element.Category:
            return get_element_id_value(element.Category.Id)
    except Exception:
        pass
    return None


def get_element_class_label(element):
    try:
        return to_text(element.GetType().Name)
    except Exception:
        try:
            return to_text(element.__class__.__name__)
        except Exception:
            return u"Unknown"


def get_built_in_category_value(category_name):
    if BuiltInCategory is None:
        return None
    try:
        return int(getattr(BuiltInCategory, category_name))
    except Exception:
        try:
            return get_element_id_value(ElementId(getattr(BuiltInCategory, category_name)))
        except Exception:
            return None


def internal_feet_to_mm(value):
    return float(value) * 304.8


def format_length(revit_doc, internal_feet, db_module=None):
    """Format an internal-feet length using active project units (falls back to mm)."""
    db = db_module if db_module is not None else DB
    if revit_doc is not None and db is not None and hasattr(db, "UnitFormatUtils"):
        try:
            units = revit_doc.GetUnits()
            if units is not None:
                if hasattr(db, "SpecTypeId") and hasattr(db.SpecTypeId, "Length"):
                    return to_text(
                        db.UnitFormatUtils.Format(units, db.SpecTypeId.Length, float(internal_feet), False)
                    )
                if hasattr(db, "UnitType") and hasattr(db.UnitType, "UT_Length"):
                    return to_text(
                        db.UnitFormatUtils.Format(units, db.UnitType.UT_Length, float(internal_feet), False)
                    )
        except Exception:
            pass

    if revit_doc is not None:
        try:
            converted = from_internal_length(revit_doc, internal_feet, db_module=db)
            symbol = get_length_unit_symbol(revit_doc, db_module=db)
            if symbol == u"mm":
                return u"{0:.0f} mm".format(converted)
            return u"{0:.2f} {1}".format(converted, symbol)
        except Exception:
            pass

    return u"{0:.0f} mm".format(internal_feet_to_mm(internal_feet))


def format_mm(value, revit_doc=None):
    """Backwards-compatible length formatter using project units when doc is provided."""
    return format_length(revit_doc, value)


def format_optional_length(revit_doc, value):
    if value is None:
        return u"Not available"
    return format_length(revit_doc, value)


# -----------------------------------------------------------------------------
# Selection / Picking / Element ID Lookup
# -----------------------------------------------------------------------------

def get_selected_single_element_target(uidoc):
    """Return ElementTarget if exactly one valid host element is currently selected."""
    if uidoc is None:
        return None
    revit_doc = uidoc.Document
    if not is_valid_object(revit_doc):
        return None
    try:
        selected_ids = list(uidoc.Selection.GetElementIds())
    except Exception:
        selected_ids = []

    if len(selected_ids) == 1:
        element = revit_doc.GetElement(selected_ids[0])
        if element is not None and element.Category is not None:
            return ElementTarget(revit_doc, element, None)
    return None


def get_element_by_id_target(revit_doc, id_text):
    """Resolve a host element by integer ID string. Returns (ElementTarget, error_message)."""
    if not is_valid_object(revit_doc):
        return None, u"Active Revit document is not valid."

    cleaned = to_text(id_text).strip().replace(",", "").replace(" ", "")
    if not cleaned:
        return None, u"Enter a valid integer Element ID."
    try:
        int_val = int(cleaned)
    except ValueError:
        return None, u"'{0}' is not a valid integer Element ID.".format(cleaned)

    try:
        eid = create_element_id(int_val, db_module=DB)
        element = revit_doc.GetElement(eid)
    except Exception as err:
        return None, u"Could not look up Element ID {0}: {1}".format(int_val, to_text(err))

    if element is None:
        return None, u"No element with ID {0} exists in the active host document.".format(int_val)
    if element.Category is None:
        return None, u"Element ID {0} has no category (it may be a non-graphical system object).".format(int_val)
    return ElementTarget(revit_doc, element, None), u""


def pick_host_element_target(uidoc, exit_on_cancel=False):
    revit_doc = uidoc.Document
    try:
        if forms is not None:
            with forms.WarningBar(title="Pick one host element to investigate"):
                picked_ref = uidoc.Selection.PickObject(
                    ObjectType.Element,
                    "Pick one visible host-model element to investigate."
                )
        else:
            picked_ref = uidoc.Selection.PickObject(
                ObjectType.Element,
                "Pick one visible host-model element to investigate."
            )
    except OperationCanceledException:
        if exit_on_cancel and forms is not None:
            forms.alert("Element pick canceled. Nothing was changed.", exitscript=True)
        return None

    element = revit_doc.GetElement(picked_ref.ElementId)
    if element is None or element.Category is None:
        if exit_on_cancel and forms is not None:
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
        if forms is not None:
            with forms.WarningBar(title="Pick one linked-model element to investigate"):
                picked_ref = uidoc.Selection.PickObject(
                    ObjectType.LinkedElement,
                    "Pick one visible element inside a Revit link to investigate."
                )
        else:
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


# -----------------------------------------------------------------------------
# Views, Ground-Truth Visibility & View Templates
# -----------------------------------------------------------------------------

def view_can_be_target(view):
    if not is_valid_object(view):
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


def _get_view_sheet_number(view):
    bip = get_built_in_parameter("VIEWPORT_SHEET_NUMBER")
    if bip is None:
        return u""
    try:
        param = view.get_Parameter(bip)
        if param and param.HasValue:
            val = param.AsString()
            if val:
                return to_text(val).strip()
    except Exception:
        pass
    return u""


def collect_target_views(uidoc, revit_doc):
    """Collect all supported graphical views, including ActiveView and Open UI views metadata."""
    views = []
    if not is_valid_object(revit_doc):
        return views

    active_view_id = None
    try:
        if uidoc and uidoc.ActiveView:
            active_view_id = uidoc.ActiveView.Id
    except Exception:
        active_view_id = None

    open_view_id_vals = set()
    try:
        if uidoc:
            for ui_view in uidoc.GetOpenUIViews():
                open_view_id_vals.add(get_id_value(ui_view.ViewId))
    except Exception:
        pass

    collector = FilteredElementCollector(revit_doc).OfClass(View)
    for view in collector:
        if not view_can_be_target(view):
            continue
        vid_val = get_id_value(view.Id)
        is_active = bool(active_view_id is not None and ids_are_equal(view.Id, active_view_id))
        is_open = is_active or (vid_val in open_view_id_vals)
        sheet_num = _get_view_sheet_number(view)
        has_tpl = False
        try:
            has_tpl = id_is_valid(view.ViewTemplateId)
        except Exception:
            has_tpl = False
        views.append(
            ViewChoice(
                view,
                is_active=is_active,
                is_open=is_open,
                sheet_number=sheet_num,
                has_template=has_tpl,
            )
        )

    views.sort(
        key=lambda item: (
            0 if item.is_active else 1,
            0 if item.is_open else 1,
            item.view_name.lower(),
        )
    )
    return views


def check_ground_truth_visibility(host_doc, element_target, target_view):
    """Ask Revit directly whether a host element is present in target_view via FilteredElementCollector."""
    if not is_valid_object(host_doc) or not is_valid_target(element_target) or not is_valid_object(target_view):
        return None
    if element_target.is_linked:
        return None
    try:
        el_id = element_target.element.Id
        collector = FilteredElementCollector(host_doc, target_view.Id)
        if DB is not None and hasattr(DB, "ElementIdSetFilter"):
            id_filter = DB.ElementIdSetFilter(make_id_list(el_id))
            return collector.WherePasses(id_filter).GetElementCount() > 0
        target_val = get_id_value(el_id)
        for vid in collector.ToElementIds():
            if get_id_value(vid) == target_val:
                return True
        return False
    except Exception:
        return None


def get_view_template(revit_doc, target_view):
    if not is_valid_object(revit_doc) or not is_valid_object(target_view):
        return None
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
        return False, u""

    template_name = to_text(getattr(template, "Name", u"View Template"))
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
            try:
                bip_id_val = get_element_id_value(ElementId(bip))
            except Exception:
                continue
        if bip_id_val not in non_controlled:
            return True, template_name
    return False, template_name


def get_scope_box_info(revit_doc, target_view):
    """Return (scope_box_id, scope_box_name) if a Scope Box is assigned to target_view."""
    invalid_id = ElementId.InvalidElementId if ElementId is not None else None
    bip = get_built_in_parameter("VIEWER_VOLUME_OF_INTEREST_CROP")
    if bip is None:
        return invalid_id, u""
    sb_id = get_parameter_element_id(target_view, bip)
    if id_is_valid(sb_id):
        return sb_id, get_name(revit_doc, sb_id)
    return invalid_id, u""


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
    if target_view is None:
        return False
    if ViewPlan is not None and not isinstance(target_view, ViewPlan):
        return False
    try:
        return target_view.ViewType in MEP_DISCIPLINE_TARGET_VIEW_TYPES
    except Exception:
        return False


def is_ceiling_plan(target_view):
    try:
        return target_view is not None and target_view.ViewType == ViewType.CeilingPlan
    except Exception:
        return False


# -----------------------------------------------------------------------------
# Geometry, Bounding Boxes, View Range & Discipline
# -----------------------------------------------------------------------------

def _make_xyz(x, y, z):
    if XYZ is not None:
        return XYZ(x, y, z)
    return _SimplePoint(x, y, z)


class _SimplePoint(object):
    def __init__(self, x, y, z):
        self.X = float(x)
        self.Y = float(y)
        self.Z = float(z)


def get_bbox_corners(box):
    return [
        _make_xyz(box.Min.X, box.Min.Y, box.Min.Z),
        _make_xyz(box.Min.X, box.Min.Y, box.Max.Z),
        _make_xyz(box.Min.X, box.Max.Y, box.Min.Z),
        _make_xyz(box.Min.X, box.Max.Y, box.Max.Z),
        _make_xyz(box.Max.X, box.Min.Y, box.Min.Z),
        _make_xyz(box.Max.X, box.Min.Y, box.Max.Z),
        _make_xyz(box.Max.X, box.Max.Y, box.Min.Z),
        _make_xyz(box.Max.X, box.Max.Y, box.Max.Z),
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
    transformed = BoundingBoxXYZ() if BoundingBoxXYZ is not None else type("Box", (object,), {})()
    transformed.Min = _make_xyz(min(xs), min(ys), min(zs))
    transformed.Max = _make_xyz(max(xs), max(ys), max(zs))
    return transformed


def get_box_points_in_box_space(model_box, target_box):
    try:
        tf = getattr(target_box, "Transform", None)
        inverse = tf.Inverse if tf is not None else None
    except Exception:
        inverse = None

    points = []
    for corner in get_bbox_corners(model_box):
        points.append(inverse.OfPoint(corner) if inverse is not None else corner)
    return points


def get_points_extents(points):
    xs = [point.X for point in points]
    ys = [point.Y for point in points]
    zs = [point.Z for point in points]
    return _make_xyz(min(xs), min(ys), min(zs)), _make_xyz(max(xs), max(ys), max(zs))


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


def is_unlimited_plan_plane(plan_view_range, plane):
    """Return True if the PlanViewRange plane is set to Unlimited."""
    try:
        level_id = plan_view_range.GetLevelId(plane)
    except Exception:
        return False
    if level_id is None:
        return False
    unlimited_id = getattr(PlanViewRange, "Unlimited", None) if PlanViewRange is not None else None
    if unlimited_id is not None:
        try:
            if ids_are_equal(level_id, unlimited_id):
                return True
        except Exception:
            pass
    # Revit's PlanViewRange.Unlimited constant has ElementId value -3
    return get_id_value(level_id) == -3


def get_view_range_plane_info(revit_doc, plan_view_range, plane):
    try:
        level_id = plan_view_range.GetLevelId(plane)
        offset = plan_view_range.GetOffset(plane)
    except Exception:
        return None

    if is_unlimited_plan_plane(plan_view_range, plane):
        return {
            "plane": plane,
            "level_id": level_id,
            "level_elevation": None,
            "offset": offset,
            "elevation": None,
            "unlimited": True,
        }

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
            "unlimited": False,
        }
    except Exception:
        return None


def get_lower_view_range_plane_info(revit_doc, plan_view_range):
    bottom = get_view_range_plane_info(revit_doc, plan_view_range, PlanViewPlane.BottomClipPlane)
    depth = get_view_range_plane_info(revit_doc, plan_view_range, PlanViewPlane.ViewDepthPlane)
    if depth is not None and depth.get("unlimited"):
        return depth
    if bottom is None or bottom.get("elevation") is None:
        return depth
    if depth is None or depth.get("elevation") is None:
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
    if cut_info is None or cut_info.get("elevation") is None:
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
    if Options is None:
        return None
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
    if DB is None:
        return None
    try:
        view_discipline = getattr(DB, "ViewDiscipline", None)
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
