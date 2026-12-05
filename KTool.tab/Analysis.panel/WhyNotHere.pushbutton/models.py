# -*- coding: utf-8 -*-
"""Data models and constants for Why Not Here?"""

import os
from Autodesk.Revit.DB import ViewType

TOOL_NAME = "Why Not Here?"
TOOL_VERSION = "0.4.0"
TARGET_REVIT_VERSIONS = "2024+"
TARGET_PYREVIT_VERSION = "5.x"
XAML_FILE = os.path.join(os.path.dirname(__file__), "WhyNotHere.xaml")

ACTION_UNHIDE_ELEMENT = "unhide_element"
ACTION_SHOW_CATEGORY = "show_category"
ACTION_SHOW_FILTER = "show_filter"
ACTION_SHOW_WORKSET = "show_workset"
ACTION_ADJUST_VIEW_RANGE = "adjust_view_range"
ACTION_EXPAND_CROP_REGION = "expand_crop_region"
ACTION_RESET_TEMP_HIDE = "reset_temp_hide"

ACTION_LABELS = {
    ACTION_UNHIDE_ELEMENT: "Fix: Unhide Element",
    ACTION_SHOW_CATEGORY: "Fix: Show Category",
    ACTION_SHOW_FILTER: "Fix: Show Filter",
    ACTION_SHOW_WORKSET: "Fix: Show Workset",
    ACTION_ADJUST_VIEW_RANGE: "Adjust View Range Automatically",
    ACTION_EXPAND_CROP_REGION: "Expand Crop to Include Element",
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

MEP_DISCIPLINE_TARGET_VIEW_TYPES = set([
    ViewType.FloorPlan,
    ViewType.CeilingPlan,
    ViewType.EngineeringPlan,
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
        self.title = title
        self.explanation = explanation
        self.evidence = evidence or ""
        self.recommendation = recommendation or ""
        self.action_name = action_name
        self.action_data = action_data
        self.check_key = check_key or "{0}:{1}".format(action_name or group, title)
        self.undoable = undoable
        self.lock_reason = lock_reason or ""
        self.fixed = False
        self.fix_message = ""


class ElementTarget(object):
    """Represents either a host-model element or a linked-model element."""

    def __init__(self, host_doc, element, link_instance=None):
        self.host_doc = host_doc
        self.element = element
        self.link_instance = link_instance
        self.is_linked = link_instance is not None
        self.element_doc = element.Document if element is not None else host_doc
        self.link_transform = None
        if self.is_linked:
            try:
                self.link_transform = link_instance.GetTotalTransform()
            except Exception:
                self.link_transform = None

    @property
    def id_value(self):
        try:
            return self.element.Id.Value
        except Exception:
            try:
                return self.element.Id.IntegerValue
            except Exception:
                return int(str(self.element.Id))

    @property
    def category_name(self):
        try:
            if self.element and self.element.Category:
                return self.element.Category.Name
        except Exception:
            pass
        return "No category"

    @property
    def display_title(self):
        return "{0} - ID {1}".format(self.category_name, self.id_value)

    @property
    def display_subtitle(self):
        if self.is_linked:
            link_name = "Revit Link"
            try:
                link_name = self.link_instance.Name
            except Exception:
                pass
            return "Linked element (in {0})".format(link_name)
        return "Host-model element"


class ViewChoice(object):
    def __init__(self, view):
        self.view = view
        self.view_type = view.ViewType
        self.display_name = "{0}  [{1}]".format(view.Name, view.ViewType)
        if view.ViewType in PLAN_VIEW_TYPES:
            self.type_group = "Plans"
        elif view.ViewType in SECTION_ELEVATION_VIEW_TYPES:
            self.type_group = "Sections & Elevations"
        elif view.ViewType == ViewType.ThreeD:
            self.type_group = "3D"
        else:
            self.type_group = "Other"

    def __str__(self):
        return self.display_name

    def ToString(self):
        return self.display_name


class WhyNotHereRequest(object):
    def __init__(self, action, result=None, data=None, callback=None):
        self.action = action
        self.result = result
        self.data = data
        self.callback = callback
