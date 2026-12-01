# -*- coding: utf-8 -*-
"""Data models and rule configuration for Host Validation, Orphan Detection, and Consistency QA/QC."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


# Severity Levels (exact names per specification)
SEVERITY_ERROR = u"Error"
SEVERITY_WARNING = u"Warning"
SEVERITY_INFO = u"Information"
SEVERITY_NOT_EVALUATED = u"Not Evaluated"

ALL_SEVERITIES = [
    SEVERITY_ERROR,
    SEVERITY_WARNING,
    SEVERITY_INFO,
    SEVERITY_NOT_EVALUATED,
]

SEVERITY_SORT_RANK = {
    SEVERITY_ERROR: 0,
    SEVERITY_WARNING: 1,
    SEVERITY_INFO: 2,
    SEVERITY_NOT_EVALUATED: 3,
}

# Validation Rule Identifiers (Checks 01–07)
RULE_01_MISSING_HOST = u"CHK-01"
RULE_02_INVALID_HOST_REF = u"CHK-02"
RULE_03_UNEXPECTED_HOST_CAT = u"CHK-03"
RULE_04_HOST_CONSISTENCY = u"CHK-04"
RULE_05_HOST_DEPENDENCY = u"CHK-05"
RULE_06_DUPLICATE_REL = u"CHK-06"
RULE_07_UNSUPPORTED_REL = u"CHK-07"

RULE_DEFINITIONS = [
    (
        RULE_01_MISSING_HOST,
        u"Missing Host",
        u"Detect hosted-family instances expected to have a Host that currently have no valid Host.",
        SEVERITY_ERROR,
    ),
    (
        RULE_02_INVALID_HOST_REF,
        u"Invalid Host Reference",
        u"Detect cases where a Host or HostFace reference cannot be resolved to a valid Revit element.",
        SEVERITY_ERROR,
    ),
    (
        RULE_03_UNEXPECTED_HOST_CAT,
        u"Unexpected Host Category",
        u"Identify hosted elements whose Host category differs from configured category expectations.",
        SEVERITY_WARNING,
    ),
    (
        RULE_04_HOST_CONSISTENCY,
        u"Host Consistency",
        u"Identify similar elements in the same group or context that use inconsistent Host categories or patterns.",
        SEVERITY_WARNING,
    ),
    (
        RULE_05_HOST_DEPENDENCY,
        u"Host Dependency",
        u"Identify elements with nested, linked-face, or secondary dependency relationships requiring inspection.",
        SEVERITY_INFO,
    ),
    (
        RULE_06_DUPLICATE_REL,
        u"Duplicate or Repeated Relationships",
        u"Identify duplicated relationship records between the same Host and Hosted element without flagging valid multi-dependencies.",
        SEVERITY_WARNING,
    ),
    (
        RULE_07_UNSUPPORTED_REL,
        u"Unsupported Relationship",
        u"Identify elements whose hosting relationship cannot be reliably evaluated by the validation engine.",
        SEVERITY_NOT_EVALUATED,
    ),
]

# Default Expected Host Categories per Hosted Element Category (user-configurable)
DEFAULT_EXPECTED_HOST_CATEGORIES = {
    u"Doors": [u"Walls", u"Curtain Panels", u"Stacked Walls"],
    u"Windows": [u"Walls", u"Roofs", u"Curtain Panels", u"Stacked Walls"],
    u"Lighting Fixtures": [
        u"Ceilings",
        u"Walls",
        u"Floors",
        u"Roofs",
        u"Generic Models",
        u"Structural Framing",
    ],
    u"Air Terminals": [
        u"Ceilings",
        u"Ducts",
        u"Walls",
        u"Floors",
    ],
    u"Sprinklers": [
        u"Ceilings",
        u"Pipes",
        u"Walls",
        u"Roofs",
        u"Floors",
    ],
    u"Electrical Fixtures": [
        u"Walls",
        u"Floors",
        u"Ceilings",
        u"Casework",
        u"Furniture",
        u"Generic Models",
    ],
    u"Communication Devices": [u"Walls", u"Ceilings", u"Floors"],
    u"Data Devices": [u"Walls", u"Floors", u"Ceilings", u"Casework", u"Furniture"],
    u"Fire Alarm Devices": [u"Walls", u"Ceilings"],
    u"Lighting Devices": [u"Walls", u"Ceilings"],
    u"Nurse Call Devices": [u"Walls", u"Ceilings"],
    u"Security Devices": [u"Walls", u"Ceilings", u"Doors"],
    u"Telephone Devices": [u"Walls", u"Floors", u"Casework"],
    u"Plumbing Fixtures": [
        u"Walls",
        u"Floors",
        u"Casework",
        u"Generic Models",
    ],
    u"Curtain Panels": [u"Walls", u"Curtain Systems", u"Roofs"],
    u"Curtain Wall Mullions": [u"Walls", u"Curtain Systems", u"Roofs"],
    u"Railings": [u"Stairs", u"Ramps", u"Floors", u"Walls", u"Roofs"],
}


# Consistency Status Constants
CONSISTENCY_NORMAL = u"Normal"
CONSISTENCY_WARNING = u"Warning"
CONSISTENCY_MISSING_HOST = u"Missing Host"
CONSISTENCY_IGNORED = u"Ignored Exception"
CONSISTENCY_INFO = u"Information"


class ValidationRuleSetting(object):
    """Single rule configuration item supporting UI toggle and severity customization."""

    def __init__(self, rule_id, name, description, default_severity, enabled=True):
        self.rule_id = to_text(rule_id)
        self.name = to_text(name)
        self.description = to_text(description)
        self.severity = to_text(default_severity)
        self.enabled = bool(enabled)

    @property
    def RuleId(self):
        return self.rule_id

    @property
    def Name(self):
        return self.name

    @property
    def Description(self):
        return self.description

    @property
    def Severity(self):
        return self.severity

    @Severity.setter
    def Severity(self, val):
        self.severity = to_text(val)

    @property
    def IsEnabled(self):
        return self.enabled

    @IsEnabled.setter
    def IsEnabled(self, val):
        self.enabled = bool(val)


class ConsistencyCriteriaConfig(object):
    """Configurable comparison criteria for Feature 4 — Host Consistency Check."""

    def __init__(
        self,
        group_by_category=True,
        group_by_family=True,
        group_by_type=True,
        group_by_level=False,
        group_by_model_group=False,
        flag_missing_host_in_hosted_group=True,
        min_group_size=2,
    ):
        self.group_by_category = bool(group_by_category)
        self.group_by_family = bool(group_by_family)
        self.group_by_type = bool(group_by_type)
        self.group_by_level = bool(group_by_level)
        self.group_by_model_group = bool(group_by_model_group)
        self.flag_missing_host_in_hosted_group = bool(flag_missing_host_in_hosted_group)
        self.min_group_size = max(2, int(min_group_size))


class HostValidationConfig(object):
    """Master configuration for Host Inspector V3 analysis, validation rules, and exceptions."""

    def __init__(self):
        self.rules = {}
        self.ordered_rules = []
        for rule_id, name, desc, sev in RULE_DEFINITIONS:
            setting = ValidationRuleSetting(rule_id, name, desc, sev, enabled=True)
            self.rules[rule_id] = setting
            self.ordered_rules.append(setting)

        self.expected_host_categories = {}
        for cat, allowed in DEFAULT_EXPECTED_HOST_CATEGORIES.items():
            self.expected_host_categories[to_text(cat)] = [to_text(a) for a in allowed]

        self.consistency_criteria = ConsistencyCriteriaConfig()
        self.include_general_dependencies = True
        self.selected_categories = set()  # Empty set means All Categories
        self.ignored_exception_keys = set()  # Element ID strings or signature keys

    def is_rule_enabled(self, rule_id):
        setting = self.rules.get(rule_id)
        return bool(setting.enabled) if setting is not None else False

    def get_rule_severity(self, rule_id, fallback=SEVERITY_WARNING):
        setting = self.rules.get(rule_id)
        return setting.severity if setting is not None else fallback

    def get_expected_hosts_for_category(self, category_name):
        return self.expected_host_categories.get(to_text(category_name), None)

    def set_expected_hosts_for_category(self, category_name, host_categories_list):
        cleaned = [to_text(c).strip() for c in host_categories_list if to_text(c).strip()]
        if cleaned:
            self.expected_host_categories[to_text(category_name)] = cleaned
        else:
            self.expected_host_categories.pop(to_text(category_name), None)

    def add_ignored_exception(self, key):
        if key:
            self.ignored_exception_keys.add(to_text(key))

    def remove_ignored_exception(self, key):
        if key:
            self.ignored_exception_keys.discard(to_text(key))

    def clear_ignored_exceptions(self):
        self.ignored_exception_keys.clear()

    def is_exception_ignored(self, element_id_val, pattern_key=u""):
        eid_str = to_text(element_id_val)
        if eid_str in self.ignored_exception_keys:
            return True
        if pattern_key and to_text(pattern_key) in self.ignored_exception_keys:
            return True
        return False

    def to_dict(self):
        return {
            "rules": dict(
                (r.rule_id, {"enabled": r.enabled, "severity": r.severity})
                for r in self.ordered_rules
            ),
            "expected_host_categories": dict(self.expected_host_categories),
            "consistency_criteria": {
                "group_by_category": self.consistency_criteria.group_by_category,
                "group_by_family": self.consistency_criteria.group_by_family,
                "group_by_type": self.consistency_criteria.group_by_type,
                "group_by_level": self.consistency_criteria.group_by_level,
                "group_by_model_group": self.consistency_criteria.group_by_model_group,
                "flag_missing_host_in_hosted_group": self.consistency_criteria.flag_missing_host_in_hosted_group,
                "min_group_size": self.consistency_criteria.min_group_size,
            },
            "include_general_dependencies": self.include_general_dependencies,
            "ignored_exception_keys": sorted(list(self.ignored_exception_keys)),
        }

    def load_from_dict(self, data):
        if not isinstance(data, dict):
            return
        rules_data = data.get("rules", {})
        for rule_id, cfg in rules_data.items():
            if rule_id in self.rules and isinstance(cfg, dict):
                if "enabled" in cfg:
                    self.rules[rule_id].enabled = bool(cfg["enabled"])
                if "severity" in cfg and cfg["severity"] in ALL_SEVERITIES:
                    self.rules[rule_id].severity = to_text(cfg["severity"])

        exp_cats = data.get("expected_host_categories")
        if isinstance(exp_cats, dict):
            self.expected_host_categories = {}
            for k, vals in exp_cats.items():
                if isinstance(vals, (list, tuple)):
                    self.expected_host_categories[to_text(k)] = [
                        to_text(v) for v in vals if to_text(v).strip()
                    ]

        crit = data.get("consistency_criteria")
        if isinstance(crit, dict):
            cc = self.consistency_criteria
            cc.group_by_category = bool(crit.get("group_by_category", cc.group_by_category))
            cc.group_by_family = bool(crit.get("group_by_family", cc.group_by_family))
            cc.group_by_type = bool(crit.get("group_by_type", cc.group_by_type))
            cc.group_by_level = bool(crit.get("group_by_level", cc.group_by_level))
            cc.group_by_model_group = bool(
                crit.get("group_by_model_group", cc.group_by_model_group)
            )
            cc.flag_missing_host_in_hosted_group = bool(
                crit.get(
                    "flag_missing_host_in_hosted_group",
                    cc.flag_missing_host_in_hosted_group,
                )
            )
            cc.min_group_size = max(2, int(crit.get("min_group_size", cc.min_group_size)))

        if "include_general_dependencies" in data:
            self.include_general_dependencies = bool(data["include_general_dependencies"])

        ignored = data.get("ignored_exception_keys")
        if isinstance(ignored, (list, tuple, set)):
            self.ignored_exception_keys = set(to_text(x) for x in ignored if x)


class ValidationIssue(object):
    """Represents a single QA/QC validation finding across Checks 01–07."""

    def __init__(
        self,
        issue_id,
        rule_id,
        rule_name,
        element_id_value,
        element_category,
        element_family,
        element_type,
        host_id_value=-1,
        host_id_text_override=u"",
        host_category=u"",
        severity=SEVERITY_WARNING,
        description=u"",
        suggested_action=u"",
        level_name=u"",
    ):
        self.is_selected = False
        self.issue_id = to_text(issue_id)
        self.rule_id = to_text(rule_id)
        self.rule_name = to_text(rule_name)
        self.element_id_value = int(element_id_value)
        self.element_id_text = (
            to_text(element_id_value) if int(element_id_value) >= 0 else u""
        )
        self.element_category = to_text(element_category) or u"<No Category>"
        self.element_family = to_text(element_family)
        self.element_type = to_text(element_type)
        self.host_id_value = int(host_id_value)
        if host_id_text_override:
            self.host_id_text = to_text(host_id_text_override)
        else:
            self.host_id_text = (
                to_text(host_id_value) if int(host_id_value) >= 0 else u""
            )
        self.host_category = to_text(host_category) or u"<None>"
        self.severity = to_text(severity)
        self.description = to_text(description)
        self.suggested_action = to_text(suggested_action)
        self.level_name = to_text(level_name)

    @property
    def IsSelected(self):
        return self.is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        self.is_selected = bool(val)

    @property
    def IssueId(self):
        return self.issue_id

    @property
    def RuleId(self):
        return self.rule_id

    @property
    def RuleName(self):
        return self.rule_name

    @property
    def Severity(self):
        return self.severity

    @property
    def SeverityRank(self):
        return SEVERITY_SORT_RANK.get(self.severity, 99)

    @property
    def ElementId(self):
        return self.element_id_text

    @property
    def Category(self):
        return self.element_category

    @property
    def Family(self):
        return self.element_family

    @property
    def Type(self):
        return self.element_type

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
    def Description(self):
        return self.description

    @property
    def SuggestedAction(self):
        return self.suggested_action


class OrphanElementRecord(object):
    """Specialized diagnostic record for Feature 3 — Orphaned Hosted Element Detection."""

    def __init__(
        self,
        element_id_value,
        category_name,
        family_name,
        type_name,
        level_name,
        placement_type,
        hosting_behavior,
        hosting_requirement,
        orphan_status,
        severity,
        evidence,
        suggested_action,
    ):
        self.is_selected = False
        self.element_id_value = int(element_id_value)
        self.element_id_text = (
            to_text(element_id_value) if int(element_id_value) >= 0 else u""
        )
        self.category_name = to_text(category_name)
        self.family_name = to_text(family_name)
        self.type_name = to_text(type_name)
        self.level_name = to_text(level_name)
        self.placement_type = to_text(placement_type)
        self.hosting_behavior = to_text(hosting_behavior)
        self.hosting_requirement = to_text(hosting_requirement)
        self.orphan_status = to_text(orphan_status)
        self.severity = to_text(severity)
        self.evidence = to_text(evidence)
        self.suggested_action = to_text(suggested_action)

    @property
    def IsSelected(self):
        return self.is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        self.is_selected = bool(val)

    @property
    def ElementId(self):
        return self.element_id_text

    @property
    def Category(self):
        return self.category_name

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
    def PlacementType(self):
        return self.placement_type

    @property
    def HostingBehavior(self):
        return self.hosting_behavior

    @property
    def HostingRequirement(self):
        return self.hosting_requirement

    @property
    def OrphanStatus(self):
        return self.orphan_status

    @property
    def Severity(self):
        return self.severity

    @property
    def Evidence(self):
        return self.evidence

    @property
    def SuggestedAction(self):
        return self.suggested_action


class ConsistencyRecord(object):
    """Per-element comparison row for Feature 4 — Host Consistency Check and Export Sheet 4."""

    def __init__(
        self,
        group_label,
        pattern_key,
        element_id_value,
        category_name,
        family_name,
        type_name,
        level_name,
        model_group_name,
        host_id_value,
        host_id_text,
        host_category,
        dominant_host_category,
        status,
        notes=u"",
        is_ignored=False,
    ):
        self.is_selected = False
        self.group_label = to_text(group_label)
        self.pattern_key = to_text(pattern_key)
        self.element_id_value = int(element_id_value)
        self.element_id_text = (
            to_text(element_id_value) if int(element_id_value) >= 0 else u""
        )
        self.category_name = to_text(category_name)
        self.family_name = to_text(family_name)
        self.type_name = to_text(type_name)
        self.level_name = to_text(level_name)
        self.model_group_name = to_text(model_group_name)
        self.host_id_value = int(host_id_value)
        self.host_id_text = to_text(host_id_text)
        self.host_category = to_text(host_category) or u"<None>"
        self.dominant_host_category = to_text(dominant_host_category) or u"<None>"
        self.status = to_text(status)
        self.notes = to_text(notes)
        self.is_ignored = bool(is_ignored)

    @property
    def IsSelected(self):
        return self.is_selected

    @IsSelected.setter
    def IsSelected(self, val):
        self.is_selected = bool(val)

    @property
    def Group(self):
        return self.group_label

    @property
    def ElementId(self):
        return self.element_id_text

    @property
    def Category(self):
        return self.category_name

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
    def DominantHostCategory(self):
        return self.dominant_host_category

    @property
    def Status(self):
        return self.status

    @property
    def Notes(self):
        return self.notes


class ConsistencyGroupSummary(object):
    """Summary row for a Family/Type/Category peer group in Host Consistency Check."""

    def __init__(
        self,
        group_label,
        category_name,
        family_name,
        type_name,
        total_count,
        dominant_host_category,
        host_distribution_text,
        inconsistent_count,
    ):
        self.group_label = to_text(group_label)
        self.category_name = to_text(category_name)
        self.family_name = to_text(family_name)
        self.type_name = to_text(type_name)
        self.total_count = int(total_count)
        self.dominant_host_category = to_text(dominant_host_category)
        self.host_distribution_text = to_text(host_distribution_text)
        self.inconsistent_count = int(inconsistent_count)

    @property
    def GroupLabel(self):
        return self.group_label

    @property
    def Category(self):
        return self.category_name

    @property
    def Family(self):
        return self.family_name

    @property
    def Type(self):
        return self.type_name

    @property
    def TotalCount(self):
        return self.total_count

    @property
    def DominantHostCategory(self):
        return self.dominant_host_category

    @property
    def HostDistribution(self):
        return self.host_distribution_text

    @property
    def InconsistentCount(self):
        return self.inconsistent_count
