# -*- coding: utf-8 -*-
"""Data models and constants for Why Not Here?"""

try:
    from Autodesk.Revit.DB import ViewType
except ImportError:
    class ViewType(object):
        FloorPlan = "FloorPlan"
        CeilingPlan = "CeilingPlan"
        EngineeringPlan = "EngineeringPlan"
        AreaPlan = "AreaPlan"
        Elevation = "Elevation"
        Section = "Section"
        Detail = "Detail"
        ThreeD = "ThreeD"

try:
    from Service.revit_compat import get_category_name, get_id_value, to_text
except ImportError:
    from lib.Service.revit_compat import get_category_name, get_id_value, to_text


TOOL_NAME = "Why Not Here?"
TOOL_VERSION = "0.5.0"
TARGET_REVIT_VERSIONS = "2022–2026+ (Enhanced RVT Link checks on 2024+)"
TARGET_PYREVIT_VERSION = "5.x"

# Action identifiers
ACTION_UNHIDE_ELEMENT = "unhide_element"
ACTION_SHOW_CATEGORY = "show_category"
ACTION_SHOW_SUBCATEGORIES = "show_subcategories"
ACTION_SHOW_MASTER_CATEGORY = "show_master_category"
ACTION_SHOW_FILTER = "show_filter"
ACTION_SHOW_WORKSET = "show_workset"
ACTION_ADJUST_VIEW_RANGE = "adjust_view_range"
ACTION_EXPAND_CROP_REGION = "expand_crop_region"
ACTION_EXPAND_SECTION_BOX = "expand_section_box"
ACTION_ADJUST_FAR_CLIP = "adjust_far_clip"
ACTION_SET_DETAIL_LEVEL = "set_detail_level"
ACTION_RESET_TEMP_HIDE = "reset_temp_hide"

ACTION_LABELS = {
    ACTION_UNHIDE_ELEMENT: "Fix: Unhide Element",
    ACTION_SHOW_CATEGORY: "Fix: Show Category",
    ACTION_SHOW_SUBCATEGORIES: "Fix: Show Hidden Subcategories",
    ACTION_SHOW_MASTER_CATEGORY: "Fix: Enable Category Group",
    ACTION_SHOW_FILTER: "Fix: Show Filter",
    ACTION_SHOW_WORKSET: "Fix: Show Workset",
    ACTION_ADJUST_VIEW_RANGE: "Fix: Adjust View Range",
    ACTION_EXPAND_CROP_REGION: "Fix: Expand 2D Crop Region",
    ACTION_EXPAND_SECTION_BOX: "Fix: Expand 3D Section Box",
    ACTION_ADJUST_FAR_CLIP: "Fix: Increase Far Clip Offset",
    ACTION_SET_DETAIL_LEVEL: "Fix: Increase Detail Level",
    ACTION_RESET_TEMP_HIDE: "Fix: Reset Temporary Hide/Isolate",
}

VIEW_RANGE_CLEARANCE_FEET = 1.0 / 304.8
ELEVATION_TOLERANCE_FEET = 1.0 / 304.8
CROP_CLEARANCE_MM = 300.0
CROP_CLEARANCE_FEET = CROP_CLEARANCE_MM / 304.8
DISCIPLINE_ARCHITECTURAL_VALUE = 1
DISCIPLINE_COORDINATION_VALUE = 4095

SUPPORTED_TARGET_VIEW_TYPES = set([
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
    ViewType.AreaPlan,
    ViewType.Elevation,
    ViewType.Section,
    ViewType.Detail,
    ViewType.ThreeD,
])

PLAN_VIEW_TYPES = set([
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
    ViewType.AreaPlan,
])

SECTION_ELEVATION_VIEW_TYPES = set([
    ViewType.Section,
    ViewType.Elevation,
])

DETAIL_VIEW_TYPES = set([
    ViewType.Detail,
])

MEP_DISCIPLINE_TARGET_VIEW_TYPES = set([
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
])

# Non-MEP categories that Revit allows to display above Cut Plane (between Cut and Top) in Floor Plans
FLOOR_PLAN_ABOVE_CUT_ALLOWED_BIC_NAMES = set([
    "OST_Windows",
    "OST_Casework",
    "OST_GenericModel",
    "OST_LightingFixtures",
    "OST_ElectricalFixtures",
    "OST_ElectricalEquipment",
    "OST_MechanicalEquipment",
    "OST_DuctTerminal",
])

MEP_DISCIPLINE_SENSITIVE_BIC_NAMES = [
    "OST_DuctCurves",
    "OST_FlexDuctCurves",
    "OST_DuctFitting",
    "OST_DuctAccessory",
    "OST_DuctTerminal",
    "OST_MechanicalEquipment",
    "OST_MechanicalControlDevices",
    "OST_DuctSystem",
    "OST_DuctInsulations",
    "OST_DuctLinings",
    "OST_FabricationDuctwork",
    "OST_FabricationContainment",
    "OST_FabricationHangers",
    "OST_PipeCurves",
    "OST_FlexPipeCurves",
    "OST_PipeFitting",
    "OST_PipeAccessory",
    "OST_PlumbingFixtures",
    "OST_PlumbingEquipment",
    "OST_Sprinklers",
    "OST_PipingSystem",
    "OST_PipeInsulations",
    "OST_PlaceHolderPipes",
    "OST_FabricationPipework",
    "OST_CableTray",
    "OST_CableTrayFitting",
    "OST_Conduit",
    "OST_ConduitFitting",
    "OST_ElectricalEquipment",
    "OST_ElectricalFixtures",
    "OST_LightingFixtures",
    "OST_LightingDevices",
    "OST_FireAlarmDevices",
    "OST_DataDevices",
    "OST_CommunicationDevices",
    "OST_SecurityDevices",
    "OST_TelephoneDevices",
    "OST_NurseCallDevices",
    "OST_ElectricalCircuit",
    "OST_ElectricalInternalCircuits",
]

MEP_DISCIPLINE_SENSITIVE_CATEGORY_NAMES = set([
    "ducts",
    "flex ducts",
    "duct fittings",
    "duct accessories",
    "air terminals",
    "mechanical equipment",
    "mechanical control devices",
    "duct systems",
    "duct insulations",
    "duct linings",
    "mep fabrication ductwork",
    "mep fabrication hangers",
    "pipes",
    "flex pipes",
    "pipe fittings",
    "pipe accessories",
    "pipe placeholders",
    "plumbing fixtures",
    "plumbing equipment",
    "sprinklers",
    "piping systems",
    "pipe insulations",
    "mep fabrication pipework",
    "cable trays",
    "cable tray fittings",
    "conduits",
    "conduit fittings",
    "electrical equipment",
    "electrical fixtures",
    "lighting fixtures",
    "lighting devices",
    "fire alarm devices",
    "data devices",
    "communication devices",
    "security devices",
    "telephone devices",
    "nurse call devices",
    "electrical circuits",
    "electrical spare/space circuits",
    "switch systems",
])

REQUIRED_RESOURCE_KEYS = [
    "Brush.WindowBackground",
    "Brush.Accent",
    "Brush.Text",
    "Brush.Subtext",
    "Brush.Success",
    "Brush.Warning",
    "Brush.Danger",
    "Brush.Border",
    "Brush.Surface",
    "Brush.BlockerSurface",
    "Brush.BlockerBorder",
    "Brush.SuccessSurface",
    "Brush.SuccessBorder",
    "Brush.PossibleSurface",
    "Brush.PossibleBorder",
    "Brush.InfoSurface",
    "Brush.InfoBorder",
    "Button.Primary",
    "Button.Secondary",
]


class CheckResult(object):
    def __init__(
        self,
        group,
        title,
        explanation,
        evidence=None,
        recommendation=None,
        action_name=None,
        action_data=None,
        check_key=None,
        undoable=True,
        lock_reason=None
    ):
        self.group = group
        self.title = to_text(title)
        self.explanation = to_text(explanation)
        self.evidence = to_text(evidence) if evidence else u""
        self.recommendation = to_text(recommendation) if recommendation else u""
        self.action_name = action_name
        self.action_data = action_data
        self.check_key = check_key or u"{0}:{1}".format(action_name or group, self.title)
        self.undoable = undoable
        self.lock_reason = to_text(lock_reason) if lock_reason else u""
        self.fixed = False
        self.fix_message = u""


class ElementTarget(object):
    """Represents either a host-model element or a linked-model element."""

    def __init__(self, host_doc, element, link_instance=None):
        self.host_doc = host_doc
        self.element = element
        self.link_instance = link_instance
        self.is_linked = link_instance is not None
        self.element_doc = getattr(element, "Document", host_doc) if element is not None else host_doc
        self.link_transform = None
        if self.is_linked:
            try:
                self.link_transform = link_instance.GetTotalTransform()
            except Exception:
                self.link_transform = None

    @property
    def id_value(self):
        if self.element is None:
            return -1
        return get_id_value(getattr(self.element, "Id", None))

    @property
    def category_name(self):
        return get_category_name(self.element)

    @property
    def display_title(self):
        return u"{0} - ID {1}".format(self.category_name, self.id_value)

    @property
    def display_subtitle(self):
        if self.is_linked:
            link_name = u"Revit Link"
            try:
                link_name = to_text(self.link_instance.Name)
            except Exception:
                pass
            return u"Linked element (in {0})".format(link_name)
        return u"Host-model element"


class ViewChoice(object):
    def __init__(self, view, is_active=False, is_open=False, sheet_number=None, has_template=False):
        self.view = view
        self.view_id_value = get_id_value(getattr(view, "Id", None))
        self.view_name = to_text(getattr(view, "Name", u""))
        self.view_type = getattr(view, "ViewType", None)
        self.is_active = bool(is_active)
        self.is_open = bool(is_open)
        self.sheet_number = to_text(sheet_number) if sheet_number else u""
        self.has_template = bool(has_template)

        tags = [to_text(self.view_type)]
        if self.is_active:
            tags.append(u"Active")
        elif self.is_open:
            tags.append(u"Open")
        if self.sheet_number:
            tags.append(u"Sheet " + self.sheet_number)
        if self.has_template:
            tags.append(u"Template")

        self.display_name = u"{0}  [{1}]".format(self.view_name, u" | ".join(tags))
        self.search_blob = self.display_name.lower()

        if self.view_type in PLAN_VIEW_TYPES:
            self.type_group = "Plans"
        elif self.view_type in SECTION_ELEVATION_VIEW_TYPES:
            self.type_group = "Sections & Elevations"
        elif self.view_type in DETAIL_VIEW_TYPES:
            self.type_group = "Details & Callouts"
        elif self.view_type == ViewType.ThreeD:
            self.type_group = "3D"
        else:
            self.type_group = "Other"

    def __str__(self):
        return self.display_name

    def ToString(self):
        return self.display_name


class AnalysisReport(object):
    """Structured diagnostic output including ground-truth visibility state."""

    def __init__(self, results, template_name="", actual_visibility=None):
        self.results = list(results or [])
        self.template_name = to_text(template_name) if template_name else u""
        # True = element IS present in target view; False = NOT present; None = unknown/linked
        self.actual_visibility = actual_visibility


class WhyNotHereRequest(object):
    def __init__(self, action, result=None, data=None, callback=None):
        self.action = action
        self.result = result
        self.data = data
        self.callback = callback
