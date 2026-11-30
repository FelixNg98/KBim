# -*- coding: utf-8 -*-
"""Service for classifying Revit Parameters by Scope (Instance/Type) and Source."""

from models.parameter_item import (
    SCOPE_INSTANCE,
    SCOPE_TYPE,
    SOURCE_BUILTIN,
    SOURCE_PROJECT,
    SOURCE_SHARED,
    SOURCE_UNKNOWN,
)
from services.revit_compat import (
    get_db,
    get_id_value,
    get_parameter_spec_type_id,
    get_spec_label,
    get_storage_type_name,
    get_unit_label,
    get_unit_type_id_for_param,
    is_yes_no_parameter,
    to_text,
)


# Built-in ElementId parameters that control Element Type, Family, Category, or Design Option
# and must not be mutated via raw ElementId parameter assignment in a batch parameter editor.
UNSAFE_SYSTEM_ELEMENTID_BUILTINS = set([
    u"ELEM_FAMILY_AND_TYPE_PARAM",
    u"ELEM_FAMILY_PARAM",
    u"ELEM_TYPE_PARAM",
    u"SYMBOL_ID_PARAM",
    u"ELEM_CATEGORY_PARAM",
    u"ELEM_CATEGORY_PARAM_MT",
    u"DESIGN_OPTION_ID",
    u"DESIGN_OPTION_PARAM",
])


class ParameterClassification(object):
    """Structured classification metadata for a single Revit Parameter."""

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


class ParameterClassifier(object):
    """Classifies Revit Parameters accurately across Revit 2024+ API conventions."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)
        self._project_param_ids = set()
        self._project_param_scoped_names = set()
        self.refresh_project_bindings()

    def refresh_project_bindings(self):
        """Cache bound Project Parameter IDs from Document.ParameterBindings."""
        self._project_param_ids = set()
        self._project_param_scoped_names = set()
        if self.doc is None:
            return

        bindings = getattr(self.doc, "ParameterBindings", None)
        if bindings is None:
            return

        try:
            iterator = bindings.ForwardIterator()
            iterator.Reset()
            while iterator.MoveNext():
                defn = iterator.Key
                binding = iterator.Current
                if defn is None:
                    continue

                defn_id_val = get_id_value(getattr(defn, "Id", None))
                if defn_id_val != -1:
                    self._project_param_ids.add(defn_id_val)

                # Record (scope, name) only when Definition.Id is unavailable
                defn_name = to_text(getattr(defn, "Name", u""))
                if defn_name and defn_id_val == -1:
                    scope_tag = self._resolve_binding_scope(binding)
                    if scope_tag:
                        self._project_param_scoped_names.add((scope_tag, defn_name))
        except Exception:
            pass

    def _resolve_binding_scope(self, binding):
        """Determine whether a Revit ElementBinding is InstanceBinding or TypeBinding."""
        if binding is None:
            return None
        if self.db is not None:
            try:
                if hasattr(self.db, "InstanceBinding") and isinstance(binding, self.db.InstanceBinding):
                    return SCOPE_INSTANCE
                if hasattr(self.db, "TypeBinding") and isinstance(binding, self.db.TypeBinding):
                    return SCOPE_TYPE
            except Exception:
                pass
        cls_name = to_text(binding.__class__.__name__).lower()
        if "instance" in cls_name:
            return SCOPE_INSTANCE
        if "type" in cls_name:
            return SCOPE_TYPE
        return None

    def _is_valid_builtin_parameter(self, param, defn):
        """Check InternalDefinition.BuiltInParameter and ParameterUtils.IsBuiltInParameter."""
        # 1. Check ParameterUtils.IsBuiltInParameter(ElementId) (Revit 2022+)
        param_id = getattr(param, "Id", None)
        if (
            param_id is not None
            and self.db is not None
            and hasattr(self.db, "ParameterUtils")
            and hasattr(self.db.ParameterUtils, "IsBuiltInParameter")
        ):
            try:
                if self.db.ParameterUtils.IsBuiltInParameter(param_id):
                    bip = getattr(defn, "BuiltInParameter", None)
                    bip_text = to_text(bip) if bip is not None else u""
                    if bip_text and not bip_text.endswith("INVALID"):
                        return True, bip_text
                    return True, u"BuiltInId({})".format(get_id_value(param_id))
            except Exception:
                pass

        # 2. Check InternalDefinition.BuiltInParameter != BuiltInParameter.INVALID
        if defn is not None and hasattr(defn, "BuiltInParameter"):
            try:
                bip = defn.BuiltInParameter
                if bip is not None:
                    invalid_enum = None
                    if self.db is not None and hasattr(self.db, "BuiltInParameter"):
                        invalid_enum = getattr(self.db.BuiltInParameter, "INVALID", None)
                    if invalid_enum is not None and bip == invalid_enum:
                        return False, u""

                    bip_name = to_text(bip)
                    if "." in bip_name:
                        bip_name = bip_name.split(".")[-1]
                    if bip_name and bip_name != u"INVALID" and bip_name != u"-1":
                        return True, bip_name
            except Exception:
                pass

        return False, u""

    def classify(self, param, scope):
        """Classify a Revit Parameter into Scope, Source, StorageType, DataType, and ReadOnly rules.

        Returns None only if param is None. Parameters with missing/unsupported definitions
        are classified safely with source=SOURCE_UNKNOWN rather than guessed.
        """
        if param is None:
            return None

        normalized_scope = SCOPE_TYPE if scope == SCOPE_TYPE else SCOPE_INSTANCE
        defn = getattr(param, "Definition", None)
        param_id_val = get_id_value(getattr(param, "Id", None))
        if param_id_val == -1 and defn is not None:
            param_id_val = get_id_value(getattr(defn, "Id", None))

        param_name = to_text(getattr(defn, "Name", u"")) if defn is not None else u""
        if not param_name:
            param_name = u"<Unnamed Parameter {}>".format(
                param_id_val if param_id_val != -1 else u"Unknown"
            )

        storage_enum = getattr(param, "StorageType", None)
        storage_name = get_storage_type_name(storage_enum, self.db)

        spec_id = get_parameter_spec_type_id(defn)
        spec_label = get_spec_label(spec_id, defn, self.db)
        yes_no = is_yes_no_parameter(defn, self.db)
        unit_type_id = None
        unit_label = u""
        if storage_name == u"Double":
            unit_type_id = get_unit_type_id_for_param(self.doc, param, spec_id, self.db)
            unit_label = get_unit_label(unit_type_id, self.db)

        source = SOURCE_UNKNOWN
        guid_str = u""
        builtin_name = u""
        source_note = u""

        if defn is None:
            source = SOURCE_UNKNOWN
            source_note = u"Parameter has no accessible Definition."
            identity_key = (normalized_scope, SOURCE_UNKNOWN, param_id_val, storage_name)
        else:
            # 1. Shared Parameter: Parameter.IsShared + Parameter.GUID
            is_shared = False
            try:
                is_shared = bool(param.IsShared)
            except Exception:
                is_shared = False

            if is_shared:
                source = SOURCE_SHARED
                try:
                    guid_obj = param.GUID
                    guid_str = to_text(guid_obj) if guid_obj is not None else u""
                except Exception:
                    guid_str = u""
                identity_key = (
                    normalized_scope,
                    SOURCE_SHARED,
                    guid_str.lower() if guid_str else param_name,
                    storage_name,
                )
            else:
                # 2. Built-in Parameter: InternalDefinition.BuiltInParameter / ParameterUtils
                is_builtin, bip_name = self._is_valid_builtin_parameter(param, defn)
                if is_builtin:
                    source = SOURCE_BUILTIN
                    builtin_name = bip_name
                    identity_key = (
                        normalized_scope,
                        SOURCE_BUILTIN,
                        builtin_name,
                        storage_name,
                    )
                else:
                    # 3. Project Parameter: Verified against Document.ParameterBindings
                    is_project_bound = False
                    if param_id_val != -1 and param_id_val in self._project_param_ids:
                        is_project_bound = True
                    elif (
                        param_id_val == -1
                        and (normalized_scope, param_name) in self._project_param_scoped_names
                    ):
                        is_project_bound = True

                    if is_project_bound:
                        source = SOURCE_PROJECT
                        identity_key = (
                            normalized_scope,
                            SOURCE_PROJECT,
                            param_id_val if param_id_val != -1 else param_name,
                            storage_name,
                        )
                    else:
                        # 4. Unknown (e.g., unbound local Family parameter or custom internal param)
                        source = SOURCE_UNKNOWN
                        if param_id_val > 0:
                            source_note = (
                                u"Non-shared, non-built-in parameter not bound as a Project Parameter "
                                u"(e.g., local Family parameter)."
                            )
                        else:
                            source_note = u"Unrecognized parameter source."
                        identity_key = (
                            normalized_scope,
                            SOURCE_UNKNOWN,
                            param_id_val if param_id_val != -1 else param_name,
                            param_name,
                            storage_name,
                        )

        # Tool-level Read-only safeguards for unsupported StorageTypes or unsafe system ElementIds
        tool_ro = False
        tool_ro_reason = u""
        if storage_name == u"None":
            tool_ro = True
            tool_ro_reason = (
                u"Parameters with StorageType 'None' cannot be edited via batch text input."
            )
        elif storage_name == u"ElementId" and builtin_name in UNSAFE_SYSTEM_ELEMENTID_BUILTINS:
            tool_ro = True
            tool_ro_reason = (
                u"System Type/Family/Category ElementId parameter ({}) is protected from raw ID "
                u"replacement in Batch Parameter Editor.".format(builtin_name)
            )

        return ParameterClassification(
            identity_key=identity_key,
            name=param_name,
            scope=normalized_scope,
            source=source,
            storage_type_enum=storage_enum,
            storage_type_name=storage_name,
            parameter_id_value=param_id_val,
            parameter_type_label=spec_label,
            spec_type_id=spec_id,
            unit_type_id=unit_type_id,
            unit_label=unit_label,
            guid=guid_str,
            builtin_name=builtin_name,
            is_yes_no=yes_no,
            tool_is_read_only=tool_ro,
            tool_read_only_reason=tool_ro_reason,
            source_note=source_note,
        )
