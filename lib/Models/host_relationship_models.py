# -*- coding: utf-8 -*-
"""Data models for Host–Hosted relationships, cached elements, and hierarchy trees."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


# Analysis Scopes
SCOPE_ENTIRE_PROJECT = u"Entire Project"
SCOPE_ACTIVE_VIEW = u"Active View"
SCOPE_SELECTION = u"Selected Elements"
ANALYSIS_SCOPE_OPTIONS = [
    SCOPE_ENTIRE_PROJECT,
    SCOPE_ACTIVE_VIEW,
    SCOPE_SELECTION,
]

# Relationship Types — explicitly separating Direct Host vs General Dependency
REL_DIRECT_HOST = u"Direct Host"
REL_FACE_HOST = u"Face-Hosted (HostFace)"
REL_LINKED_FACE_HOST = u"Linked Face-Hosted"
REL_NESTED_COMPONENT = u"Nested Family (SuperComponent)"
REL_CURTAIN_HOST = u"Curtain System / Wall Host"
REL_RAILING_HOST = u"Railing Host"
REL_OPENING_HOST = u"Opening / Insert Host"
REL_WORKPLANE_REF = u"Work-Plane Reference (Dependency)"
REL_GENERAL_DEPENDENCY = u"General Dependency"

DIRECT_HOST_RELATIONSHIP_TYPES = set(
    [
        REL_DIRECT_HOST,
        REL_FACE_HOST,
        REL_LINKED_FACE_HOST,
        REL_NESTED_COMPONENT,
        REL_CURTAIN_HOST,
        REL_RAILING_HOST,
        REL_OPENING_HOST,
    ]
)

# Family Hosting Requirement Classifications
HOSTING_REQUIRED = u"Requires Host"
HOSTING_FACE_BASED = u"Face-Based"
HOSTING_WORKPLANE_BASED = u"Work-Plane-Based"
HOSTING_LEVEL_BASED = u"Level-Based (Unhosted)"
HOSTING_UNHOSTED = u"Unhosted / Standalone"
HOSTING_ADAPTIVE_OR_CURVE = u"Curve / Adaptive"
HOSTING_INPLACE = u"In-Place Family"
HOSTING_SYSTEM_ELEMENT = u"System / Host Element"
HOSTING_UNKNOWN = u"Unknown / Not Evaluable"

# Revit BuiltInParameter.FAMILY_HOSTING_BEHAVIOR integer values
HOSTING_BEHAVIOR_LABELS = {
    0: u"None (Unhosted / Level / Work-Plane)",
    1: u"Wall-Based",
    2: u"Floor-Based",
    3: u"Ceiling-Based",
    4: u"Roof-Based",
    5: u"Face-Based",
}

HOSTING_BEHAVIOR_EXPECTED_CATEGORIES = {
    1: [u"Walls", u"Curtain Panels", u"Stacked Walls"],
    2: [u"Floors", u"Structural Foundations"],
    3: [u"Ceilings", u"Roofs"],
    4: [u"Roofs", u"Floors"],
}


class CachedElementRecord(object):
    """Read-only, session-cached snapshot of a Revit Element for fast lookup without repeat API calls."""

    def __init__(
        self,
        id_value,
        element_id=None,
        name=u"",
        category_name=u"",
        category_id_value=-1,
        family_name=u"",
        type_name=u"",
        type_id_value=-1,
        level_name=u"",
        level_id_value=-1,
        group_id_value=-1,
        group_name=u"",
        is_family_instance=False,
        is_in_place=False,
        placement_type_name=u"",
        hosting_behavior_code=0,
        hosting_behavior_label=u"",
        hosting_requirement=HOSTING_UNKNOWN,
        work_plane_name=u"",
        host_parameter_text=u"",
        raw_host_id_value=-1,
        raw_host_unresolved=False,
        has_host_face=False,
        host_face_linked=False,
        host_face_unresolved=False,
        super_component_id_value=-1,
        can_be_host=False,
        unsupported_reason=u"",
    ):
        self.id_value = int(id_value)
        self.element_id = element_id
        self.name = to_text(name)
        self.category_name = to_text(category_name) or u"<No Category>"
        self.category_id_value = int(category_id_value)
        self.family_name = to_text(family_name) or self.category_name
        self.type_name = to_text(type_name) or self.name
        self.type_id_value = int(type_id_value)
        self.level_name = to_text(level_name) or u"<No Level>"
        self.level_id_value = int(level_id_value)
        self.group_id_value = int(group_id_value)
        self.group_name = to_text(group_name)
        self.is_family_instance = bool(is_family_instance)
        self.is_in_place = bool(is_in_place)
        self.placement_type_name = to_text(placement_type_name)
        self.hosting_behavior_code = int(hosting_behavior_code)
        self.hosting_behavior_label = to_text(hosting_behavior_label) or HOSTING_BEHAVIOR_LABELS.get(
            int(hosting_behavior_code), u"Unknown"
        )
        self.hosting_requirement = to_text(hosting_requirement)
        self.work_plane_name = to_text(work_plane_name)
        self.host_parameter_text = to_text(host_parameter_text)
        self.raw_host_id_value = int(raw_host_id_value)
        self.raw_host_unresolved = bool(raw_host_unresolved)
        self.has_host_face = bool(has_host_face)
        self.host_face_linked = bool(host_face_linked)
        self.host_face_unresolved = bool(host_face_unresolved)
        self.super_component_id_value = int(super_component_id_value)
        self.can_be_host = bool(can_be_host)
        self.unsupported_reason = to_text(unsupported_reason)

    @property
    def ElementIdText(self):
        return to_text(self.id_value) if self.id_value >= 0 else u""

    @property
    def ElementIdValue(self):
        return self.id_value

    @property
    def CategoryName(self):
        return self.category_name

    @property
    def FamilyName(self):
        return self.family_name

    @property
    def TypeName(self):
        return self.type_name

    @property
    def LevelName(self):
        return self.level_name

    @property
    def DisplayTitle(self):
        if self.family_name and self.type_name and self.family_name != self.type_name:
            return u"{} — {} : {} (ID: {})".format(
                self.category_name, self.family_name, self.type_name, self.id_value
            )
        return u"{} — {} (ID: {})".format(
            self.category_name, self.type_name or self.name, self.id_value
        )


class RelationshipEdge(object):
    """Directed relationship from a Host (or dependency target) to a Hosted/Dependent element."""

    def __init__(
        self,
        host_id_value,
        hosted_id_value,
        relationship_type=REL_DIRECT_HOST,
        is_direct_host=True,
        is_resolved=True,
        host_category_override=u"",
        notes=u"",
    ):
        self.host_id_value = int(host_id_value)
        self.hosted_id_value = int(hosted_id_value)
        self.relationship_type = to_text(relationship_type)
        self.is_direct_host = bool(is_direct_host)
        self.is_resolved = bool(is_resolved)
        self.host_category_override = to_text(host_category_override)
        self.notes = to_text(notes)

    @property
    def EdgeKey(self):
        return (self.host_id_value, self.hosted_id_value, self.relationship_type)

    @property
    def PairKey(self):
        return (self.host_id_value, self.hosted_id_value)


class RelationshipRowItem(object):
    """Flat tabular representation of a relationship for DataGrid binding and Sheet 2 export."""

    def __init__(
        self,
        element_record,
        host_record=None,
        edge=None,
    ):
        self.element_record = element_record
        self.host_record = host_record
        self.edge = edge

        self.element_id_value = element_record.id_value if element_record else -1
        self.element_id_text = (
            element_record.ElementIdText if element_record else u""
        )
        self.element_category = (
            element_record.category_name if element_record else u""
        )
        self.family_name = element_record.family_name if element_record else u""
        self.type_name = element_record.type_name if element_record else u""
        self.level_name = element_record.level_name if element_record else u""

        if host_record is not None:
            self.host_id_value = host_record.id_value
            self.host_id_text = host_record.ElementIdText
            self.host_category = host_record.category_name
        elif edge is not None and edge.host_id_value >= 0:
            self.host_id_value = edge.host_id_value
            self.host_id_text = to_text(edge.host_id_value)
            self.host_category = edge.host_category_override or u"<Unresolved Host>"
        elif edge is not None and edge.host_category_override:
            self.host_id_value = -1
            self.host_id_text = u"Linked"
            self.host_category = edge.host_category_override
        else:
            self.host_id_value = -1
            self.host_id_text = u""
            self.host_category = u"<None>"

        self.relationship_type = (
            edge.relationship_type if edge is not None else u"Unhosted"
        )
        self.is_direct_host = bool(edge.is_direct_host) if edge is not None else False

    @property
    def ElementId(self):
        return self.element_id_text

    @property
    def ElementCategory(self):
        return self.element_category

    @property
    def Family(self):
        return self.family_name

    @property
    def Type(self):
        return self.type_name

    @property
    def Level(self):
        return self.level_name

    @property
    def HostId(self):
        return self.host_id_text

    @property
    def HostCategory(self):
        return self.host_category

    @property
    def RelationshipType(self):
        return self.relationship_type

    @property
    def RelationshipKindBadge(self):
        if self.edge is None:
            return u"None"
        return u"Direct Host" if self.is_direct_host else u"Dependency"


class RelationshipTreeNode(object):
    """Hierarchical node representing a Host or Hosted/Dependent element in the Relationship Tree."""

    def __init__(
        self,
        element_record,
        relationship_type=u"Root Host",
        is_direct_host=True,
        depth=0,
        parent_node=None,
        cycle_detected=False,
    ):
        self.element_record = element_record
        self.relationship_type = to_text(relationship_type)
        self.is_direct_host = bool(is_direct_host)
        self.depth = int(depth)
        self.parent_node = parent_node
        self.cycle_detected = bool(cycle_detected)
        self.children = []
        self.is_expanded = depth == 0

    def add_child(self, child_node):
        if child_node is not None:
            child_node.parent_node = self
            self.children.append(child_node)

    @property
    def ElementIdValue(self):
        return self.element_record.id_value if self.element_record else -1

    @property
    def ElementIdText(self):
        return self.element_record.ElementIdText if self.element_record else u""

    @property
    def CategoryName(self):
        return self.element_record.category_name if self.element_record else u"<Unknown>"

    @property
    def FamilyName(self):
        return self.element_record.family_name if self.element_record else u""

    @property
    def TypeName(self):
        return self.element_record.type_name if self.element_record else u""

    @property
    def LevelName(self):
        return self.element_record.level_name if self.element_record else u""

    @property
    def RelationshipType(self):
        return self.relationship_type

    @property
    def IsDirectHost(self):
        return self.is_direct_host

    @property
    def ChildCount(self):
        return len(self.children)

    @property
    def Children(self):
        return self.children

    @property
    def IsExpanded(self):
        return self.is_expanded

    @IsExpanded.setter
    def IsExpanded(self, val):
        self.is_expanded = bool(val)

    @property
    def RelationBadgeText(self):
        if self.depth == 0:
            return u"HOST ({})".format(len(self.children))
        if self.cycle_detected:
            return u"CYCLE GUARD"
        if self.is_direct_host:
            return self.relationship_type
        return u"DEP: {}".format(self.relationship_type)

    @property
    def NodeHeaderText(self):
        rec = self.element_record
        if rec is None:
            return u"Unresolved Element"
        if self.depth == 0:
            return u"{} (ID: {})  —  {} : {}".format(
                rec.category_name, rec.id_value, rec.family_name, rec.type_name
            )
        return u"{} (ID: {})  —  {} : {}".format(
            rec.category_name, rec.id_value, rec.family_name, rec.type_name
        )

    @property
    def NodeSubHeaderText(self):
        rec = self.element_record
        if rec is None:
            return u""
        parts = [u"Level: {}".format(rec.level_name)]
        if self.depth > 0:
            parts.append(u"Relation: {}".format(self.relationship_type))
        if len(self.children) > 0 and self.depth > 0:
            parts.append(u"Nested Hosted: {}".format(len(self.children)))
        return u"  |  ".join(parts)

    def matches_query(self, query_lower):
        """Return True if this node matches search text by Element ID, Category, Family, or Type."""
        if not query_lower:
            return True
        rec = self.element_record
        if rec is None:
            return False
        haystacks = (
            rec.ElementIdText.lower(),
            rec.category_name.lower(),
            rec.family_name.lower(),
            rec.type_name.lower(),
            rec.level_name.lower(),
            self.relationship_type.lower(),
        )
        return any(query_lower in h for h in haystacks)


class DashboardChartBarItem(object):
    """Lightweight chart bar item for clean WPF data visualization without external chart DLLs."""

    def __init__(self, label, count, total, accent_hex=u"#2563EB"):
        self.label = to_text(label)
        self.count = int(count)
        self.total = max(int(total), 1)
        self.percentage = round((float(self.count) * 100.0) / float(self.total), 1)
        self.bar_width = max(4.0, round((float(self.count) / float(self.total)) * 220.0, 1)) if self.count > 0 else 0.0
        self.accent_hex = to_text(accent_hex)

    @property
    def Label(self):
        return self.label

    @property
    def Count(self):
        return self.count

    @property
    def CountText(self):
        return u"{} ({:.1f}%)".format(self.count, self.percentage)

    @property
    def BarWidth(self):
        return self.bar_width

    @property
    def AccentHex(self):
        return self.accent_hex


class AnalysisSessionSnapshot(object):
    """Complete immutable-style results container for a Host Inspector V3 QA/QC session."""

    def __init__(
        self,
        document_title=u"",
        analysis_timestamp=u"",
        scope_mode=SCOPE_ENTIRE_PROJECT,
        elements_by_id=None,
        edges=None,
        duplicate_edges_detected=None,
        relationship_rows=None,
        tree_roots=None,
        issues=None,
        orphan_records=None,
        consistency_records=None,
        consistency_groups=None,
        was_cancelled=False,
        duration_ms=0.0,
    ):
        self.document_title = to_text(document_title) or u"Untitled Project"
        self.analysis_timestamp = to_text(analysis_timestamp)
        self.scope_mode = to_text(scope_mode)
        self.elements_by_id = dict(elements_by_id) if elements_by_id else {}
        self.edges = list(edges) if edges else []
        self.duplicate_edges_detected = (
            list(duplicate_edges_detected) if duplicate_edges_detected else []
        )
        self.relationship_rows = list(relationship_rows) if relationship_rows else []
        self.tree_roots = list(tree_roots) if tree_roots else []
        self.issues = list(issues) if issues else []
        self.orphan_records = list(orphan_records) if orphan_records else []
        self.consistency_records = (
            list(consistency_records) if consistency_records else []
        )
        self.consistency_groups = (
            list(consistency_groups) if consistency_groups else []
        )
        self.was_cancelled = bool(was_cancelled)
        self.duration_ms = float(duration_ms)

        self.edges_by_host = {}
        self.edges_by_hosted = {}
        for edge in self.edges:
            self.edges_by_host.setdefault(edge.host_id_value, []).append(edge)
            self.edges_by_hosted.setdefault(edge.hosted_id_value, []).append(edge)

    @property
    def TotalElementsAnalyzed(self):
        return len(self.elements_by_id)

    @property
    def TotalHostElements(self):
        direct_hosts = set(
            e.host_id_value for e in self.edges if e.is_direct_host and e.host_id_value >= 0
        )
        return len(direct_hosts)

    @property
    def TotalHostedElements(self):
        direct_hosted = set(
            e.hosted_id_value for e in self.edges if e.is_direct_host and e.hosted_id_value >= 0
        )
        return len(direct_hosted)

    @property
    def TotalRelationships(self):
        return len(self.edges)

    @property
    def TotalDirectRelationships(self):
        return sum(1 for e in self.edges if e.is_direct_host)

    @property
    def TotalDependencyRelationships(self):
        return sum(1 for e in self.edges if not e.is_direct_host)

    @property
    def TotalErrors(self):
        return sum(1 for i in self.issues if i.severity == u"Error")

    @property
    def TotalWarnings(self):
        return sum(1 for i in self.issues if i.severity == u"Warning")

    @property
    def TotalInfo(self):
        return sum(1 for i in self.issues if i.severity == u"Information")

    @property
    def TotalNotEvaluated(self):
        return sum(1 for i in self.issues if i.severity == u"Not Evaluated")
