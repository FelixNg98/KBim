# -*- coding: utf-8 -*-
"""Data model for an aggregated Revit Parameter (Instance or Type scope)."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


SCOPE_INSTANCE = u"Instance"
SCOPE_TYPE = u"Type"

SOURCE_SHARED = u"Shared Parameter"
SOURCE_PROJECT = u"Project Parameter"
SOURCE_BUILTIN = u"Built-in Parameter"
SOURCE_UNKNOWN = u"Unknown"

MULTIPLE_VALUES_TEXT = u"Multiple Values"


class ParameterTargetBinding(object):
    """Links a Revit Parameter handle to its owning ElementItem or TypeGroupInfo."""

    def __init__(self, owner, parameter, raw_key, display_value):
        self.owner = owner
        self.parameter = parameter
        self.raw_key = raw_key
        self.display_value = to_text(display_value)


class ParameterItem(object):
    """Aggregated Parameter record across one or more selected Elements."""

    def __init__(
        self,
        identity_key,
        name,
        scope,
        source,
        storage_type_enum,
        storage_type_name,
        parameter_id_value=-1,
        parameter_type_label=u"Unspecified",
        spec_type_id=None,
        unit_type_id=None,
        unit_label=u"",
        guid=u"",
        builtin_name=u"",
        is_yes_no=False,
        tool_is_read_only=False,
        tool_read_only_reason=u"",
        source_note=u"",
    ):
        self.identity_key = identity_key
        self.name = to_text(name)
        self.scope = to_text(scope)
        self.source = to_text(source)
        self.storage_type_enum = storage_type_enum
        self.storage_type_name = to_text(storage_type_name)
        self.parameter_id_value = int(parameter_id_value)
        self.parameter_type_label = to_text(parameter_type_label)
        self.spec_type_id = spec_type_id
        self.unit_type_id = unit_type_id
        self.unit_label = to_text(unit_label)
        self.guid = to_text(guid)
        self.builtin_name = to_text(builtin_name)
        self.is_yes_no = bool(is_yes_no)
        self.tool_is_read_only = bool(tool_is_read_only)
        self.tool_read_only_reason = to_text(tool_read_only_reason)
        self.source_note = to_text(source_note)

        self.associated_elements = []
        self._associated_element_ids = set()
        self.associated_type_groups = []
        self._associated_type_ids = set()
        self.target_bindings = []

        self._api_all_read_only = True
        self._api_any_read_only = False
        self._distinct_raw_keys = []
        self._distinct_raw_set = set()
        self._distinct_display_values = []
        self._has_any_binding = False

    def add_instance_binding(self, element_item, parameter, raw_key, display_value):
        """Record an Instance parameter occurrence on a selected ElementItem."""
        if element_item is not None and element_item.id_value not in self._associated_element_ids:
            self._associated_element_ids.add(element_item.id_value)
            self.associated_elements.append(element_item)

        self._record_binding(
            owner=element_item,
            parameter=parameter,
            raw_key=raw_key,
            display_value=display_value,
        )

    def add_type_binding(self, type_group, parameter, raw_key, display_value):
        """Record a Type parameter occurrence once for a unique TypeGroupInfo."""
        if type_group is not None and type_group.type_id_value not in self._associated_type_ids:
            self._associated_type_ids.add(type_group.type_id_value)
            self.associated_type_groups.append(type_group)
            for inst_item in type_group.selected_instances:
                if inst_item.id_value not in self._associated_element_ids:
                    self._associated_element_ids.add(inst_item.id_value)
                    self.associated_elements.append(inst_item)

        self._record_binding(
            owner=type_group,
            parameter=parameter,
            raw_key=raw_key,
            display_value=display_value,
        )

    def _record_binding(self, owner, parameter, raw_key, display_value):
        is_ro = bool(getattr(parameter, "IsReadOnly", True))
        if not self._has_any_binding:
            self._api_all_read_only = is_ro
            self._api_any_read_only = is_ro
            self._has_any_binding = True
        else:
            self._api_all_read_only = self._api_all_read_only and is_ro
            self._api_any_read_only = self._api_any_read_only or is_ro

        disp_text = to_text(display_value)
        if raw_key not in self._distinct_raw_set:
            self._distinct_raw_set.add(raw_key)
            self._distinct_raw_keys.append(raw_key)
            if disp_text not in self._distinct_display_values:
                self._distinct_display_values.append(disp_text)

        self.target_bindings.append(
            ParameterTargetBinding(
                owner=owner,
                parameter=parameter,
                raw_key=raw_key,
                display_value=disp_text,
            )
        )

    def refresh_cached_values(self, value_extractor):
        """Re-evaluate current values from live Revit Parameter handles after an edit."""
        self._distinct_raw_keys = []
        self._distinct_raw_set = set()
        self._distinct_display_values = []
        for binding in self.target_bindings:
            raw_key, disp_val = value_extractor(binding.parameter)
            binding.raw_key = raw_key
            binding.display_value = to_text(disp_val)
            if raw_key not in self._distinct_raw_set:
                self._distinct_raw_set.add(raw_key)
                self._distinct_raw_keys.append(raw_key)
                if binding.display_value not in self._distinct_display_values:
                    self._distinct_display_values.append(binding.display_value)

    @property
    def ParameterName(self):
        return self.name

    @property
    def Scope(self):
        return self.scope

    @property
    def Source(self):
        return self.source

    @property
    def SourceDisplay(self):
        if self.source == SOURCE_SHARED:
            return u"Shared"
        if self.source == SOURCE_PROJECT:
            return u"Project"
        if self.source == SOURCE_BUILTIN:
            return u"Built-in"
        return u"Unknown"

    @property
    def IsFamilyOrigin(self):
        """Return True when parameter is a non-shared, non-project, non-built-in family parameter."""
        return self.source == SOURCE_UNKNOWN and self.parameter_id_value > 0

    @property
    def OriginDisplay(self):
        """Short label distinguishing Shared, Project, Family, Built-in, and Unknown origins."""
        if self.source == SOURCE_SHARED:
            return u"Shared"
        if self.source == SOURCE_PROJECT:
            return u"Project"
        if self.source == SOURCE_BUILTIN:
            return u"Built-in"
        if self.IsFamilyOrigin:
            return u"Family"
        return u"Unknown"

    @property
    def OriginFullLabel(self):
        """Descriptive origin label including Family Parameter identification."""
        if self.IsFamilyOrigin:
            return u"Family Parameter"
        return self.source

    @property
    def StorageType(self):
        return self.storage_type_name

    @property
    def IsReadOnly(self):
        if self.tool_is_read_only:
            return True
        if not self._has_any_binding:
            return True
        return self._api_all_read_only

    @property
    def IsPartiallyReadOnly(self):
        return (not self.IsReadOnly) and self._api_any_read_only

    @property
    def IsEditable(self):
        return not self.IsReadOnly

    @property
    def ReadOnlyText(self):
        return u"Yes" if self.IsReadOnly else u"No"

    @property
    def ReadOnlyExplanation(self):
        if self.tool_is_read_only and self.tool_read_only_reason:
            return self.tool_read_only_reason
        if self._api_all_read_only:
            return (
                u"This parameter is marked Read-only by Revit (system-computed, "
                u"formula-driven, or controlled by host/family constraints)."
            )
        if self._api_any_read_only:
            return (
                u"Editable on some selected elements, but Read-only on others "
                u"(read-only occurrences will be skipped automatically)."
            )
        return u"Editable parameter."

    @property
    def ElementCount(self):
        return len(self.associated_elements)

    @property
    def UniqueTypeCount(self):
        return len(self.associated_type_groups)

    @property
    def TargetWriteCount(self):
        return len(self.target_bindings)

    @property
    def HasMultipleValues(self):
        return len(self._distinct_raw_keys) > 1

    @property
    def CurrentValue(self):
        if not self.target_bindings:
            return u""
        if self.HasMultipleValues:
            return MULTIPLE_VALUES_TEXT
        return self.target_bindings[0].display_value

    @property
    def DistinctValuesPreview(self):
        if not self._distinct_display_values:
            return u"<Empty>"
        if len(self._distinct_display_values) == 1:
            return self._distinct_display_values[0] or u"<Empty>"
        shown = [v if v else u"<Empty>" for v in self._distinct_display_values[:5]]
        suffix = u""
        if len(self._distinct_display_values) > 5:
            suffix = u" (+{} more)".format(len(self._distinct_display_values) - 5)
        return u" | ".join(shown) + suffix

    @property
    def GuidText(self):
        return self.guid if self.guid else u"N/A"

    @property
    def BuiltInIdText(self):
        return self.builtin_name if self.builtin_name else u"N/A"

    @property
    def ParameterIdText(self):
        if self.parameter_id_value == -1:
            return u"N/A"
        return to_text(self.parameter_id_value)

    @property
    def ParameterTypeDisplay(self):
        if self.unit_label:
            return u"{} ({})".format(self.parameter_type_label, self.unit_label)
        return self.parameter_type_label

    @property
    def IsInstanceScope(self):
        return self.scope == SCOPE_INSTANCE

    @property
    def IsTypeScope(self):
        return self.scope == SCOPE_TYPE

    @property
    def IsSharedSource(self):
        return self.source == SOURCE_SHARED

    @property
    def IsProjectSource(self):
        return self.source == SOURCE_PROJECT

    @property
    def IsBuiltInSource(self):
        return self.source == SOURCE_BUILTIN

    @property
    def IsUnknownSource(self):
        return self.source == SOURCE_UNKNOWN
