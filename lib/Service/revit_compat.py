# -*- coding: utf-8 -*-
"""Revit 2024+ and dual-engine (IronPython 2.7 / CPython 3) compatibility helpers."""

import sys

try:
    import System
except ImportError:
    System = None

try:
    from pyrevit import DB as _PYREVIT_DB
except ImportError:
    _PYREVIT_DB = None


PY2 = sys.version_info[0] == 2
TEXT_TYPE = unicode if PY2 else str  # noqa: F821


def get_db(db_override=None):
    """Return the active Autodesk.Revit.DB namespace or injected mock DB module."""
    if db_override is not None:
        return db_override
    return _PYREVIT_DB


def to_text(value):
    """Convert any value safely to unicode/str across IronPython 2.7 and CPython 3."""
    if value is None:
        return u""
    if isinstance(value, TEXT_TYPE):
        return value
    try:
        if PY2 and isinstance(value, str):
            return value.decode("utf-8", "replace")
        return TEXT_TYPE(value)
    except Exception:
        try:
            return repr(value)
        except Exception:
            return u""


def get_id_value(element_id):
    """Return 64-bit integer value of an ElementId across Revit versions (Revit 2024+ .Value)."""
    if element_id is None:
        return -1
    if hasattr(element_id, "Value"):
        try:
            return int(element_id.Value)
        except Exception:
            pass
    if hasattr(element_id, "IntegerValue"):
        try:
            return int(element_id.IntegerValue)
        except Exception:
            pass
    return -1


def is_invalid_element_id(element_id, db_module=None):
    """Return True if element_id is None or InvalidElementId (-1)."""
    if element_id is None:
        return True
    db = get_db(db_module)
    if db is not None and hasattr(db, "ElementId"):
        try:
            if element_id == db.ElementId.InvalidElementId:
                return True
        except Exception:
            pass
    return get_id_value(element_id) == -1


def create_element_id(id_value, db_module=None):
    """Create an ElementId using System.Int64 for Revit 2024+ compatibility."""
    db = get_db(db_module)
    if db is None or not hasattr(db, "ElementId"):
        raise RuntimeError("Revit DB.ElementId is unavailable.")
    int_val = int(id_value)
    if int_val == -1 and hasattr(db.ElementId, "InvalidElementId"):
        return db.ElementId.InvalidElementId
    if System is not None and hasattr(System, "Int64"):
        try:
            return db.ElementId(System.Int64(int_val))
        except TypeError:
            pass
    return db.ElementId(int_val)


def get_element_name(elem, db_module=None):
    """Safely retrieve an Element or ElementType name in IronPython and CPython."""
    if elem is None:
        return u""
    db = get_db(db_module)
    if db is not None and hasattr(db, "Element"):
        try:
            name = db.Element.Name.__get__(elem)
            if name:
                return to_text(name)
        except Exception:
            pass
    if db is not None and hasattr(db, "BuiltInParameter"):
        try:
            param = elem.get_Parameter(db.BuiltInParameter.SYMBOL_NAME_PARAM)
            if param and param.AsString():
                return to_text(param.AsString())
        except Exception:
            pass
    try:
        if elem.Name:
            return to_text(elem.Name)
    except Exception:
        pass
    return u"ID {}".format(get_id_value(getattr(elem, "Id", None)))


def get_category_name(elem):
    """Safely return the category name of a Revit Element."""
    if elem is None:
        return u"<No Category>"
    try:
        cat = elem.Category
        if cat is not None and cat.Name:
            return to_text(cat.Name)
    except Exception:
        pass
    return u"<No Category>"


def get_family_name(elem, elem_type=None, db_module=None):
    """Safely resolve the Family name for an Element or ElementType."""
    db = get_db(db_module)
    target_type = elem_type
    if target_type is not None:
        try:
            fam_name = getattr(target_type, "FamilyName", None)
            if fam_name:
                return to_text(fam_name)
        except Exception:
            pass
        try:
            fam = getattr(target_type, "Family", None)
            if fam is not None:
                fname = get_element_name(fam, db)
                if fname:
                    return fname
        except Exception:
            pass

    if elem is not None:
        try:
            fam_name = getattr(elem, "FamilyName", None)
            if fam_name:
                return to_text(fam_name)
        except Exception:
            pass
        try:
            symbol = getattr(elem, "Symbol", None)
            if symbol is not None and getattr(symbol, "Family", None) is not None:
                fname = get_element_name(symbol.Family, db)
                if fname:
                    return fname
        except Exception:
            pass
        if db is not None and hasattr(db, "BuiltInParameter"):
            try:
                fam_param = elem.get_Parameter(db.BuiltInParameter.ELEM_FAMILY_PARAM)
                if fam_param:
                    val_str = fam_param.AsValueString() or fam_param.AsString()
                    if val_str:
                        return to_text(val_str)
            except Exception:
                pass

    return get_category_name(elem if elem is not None else elem_type)


def get_storage_type_name(storage_type, db_module=None):
    """Convert DB.StorageType enum to standard string name."""
    if storage_type is None:
        return u"None"
    db = get_db(db_module)
    if db is not None and hasattr(db, "StorageType"):
        st = db.StorageType
        mapping = [
            (getattr(st, "String", None), u"String"),
            (getattr(st, "Integer", None), u"Integer"),
            (getattr(st, "Double", None), u"Double"),
            (getattr(st, "ElementId", None), u"ElementId"),
            (getattr(st, "None", None), u"None"),
        ]
        for enum_val, label in mapping:
            if enum_val is not None and storage_type == enum_val:
                return label
    raw = to_text(storage_type)
    if "." in raw:
        raw = raw.split(".")[-1]
    return raw or u"None"


def get_parameter_spec_type_id(definition):
    """Return ForgeTypeId data type for a Parameter Definition (Revit 2022-2024+)."""
    if definition is None:
        return None
    if hasattr(definition, "GetDataType"):
        try:
            spec_id = definition.GetDataType()
            if spec_id is not None:
                if hasattr(spec_id, "Empty") and spec_id.Empty():
                    return None
                return spec_id
        except Exception:
            pass
    return None


def is_yes_no_parameter(definition, db_module=None):
    """Return True if the parameter Definition represents a Yes/No boolean parameter."""
    if definition is None:
        return False
    db = get_db(db_module)
    spec_id = get_parameter_spec_type_id(definition)
    if spec_id is not None and db is not None:
        try:
            if hasattr(db, "SpecTypeId") and hasattr(db.SpecTypeId, "Boolean"):
                if spec_id == db.SpecTypeId.Boolean.YesNo:
                    return True
        except Exception:
            pass
        try:
            type_id_str = to_text(getattr(spec_id, "TypeId", u"")).lower()
            if "boolean.yesno" in type_id_str or "spec.bool" in type_id_str:
                return True
        except Exception:
            pass

    if hasattr(definition, "ParameterType"):
        try:
            pt_str = to_text(definition.ParameterType).lower()
            if pt_str.endswith("yesno"):
                return True
        except Exception:
            pass
    return False


def get_spec_label(spec_type_id, definition=None, db_module=None):
    """Return human-readable Parameter Type label (e.g. 'Length', 'Text', 'Yes/No')."""
    db = get_db(db_module)
    if spec_type_id is not None:
        if db is not None and hasattr(db, "LabelUtils") and hasattr(db.LabelUtils, "GetLabelForSpec"):
            try:
                label = db.LabelUtils.GetLabelForSpec(spec_type_id)
                if label:
                    return to_text(label)
            except Exception:
                pass
        try:
            type_id_str = to_text(getattr(spec_type_id, "TypeId", u""))
            if type_id_str:
                core = type_id_str.split(":")[-1].split("-")[0]
                parts = [p.capitalize() for p in core.replace(".", " ").split() if p]
                if parts:
                    return u" ".join(parts)
        except Exception:
            pass

    if definition is not None and hasattr(definition, "ParameterType"):
        try:
            return to_text(definition.ParameterType)
        except Exception:
            pass
    return u"Unspecified"


def is_measurable_spec(spec_type_id, db_module=None):
    """Return True if spec_type_id is a measurable physical unit specification."""
    if spec_type_id is None:
        return False
    db = get_db(db_module)
    if db is not None and hasattr(db, "UnitUtils") and hasattr(db.UnitUtils, "IsMeasurableSpec"):
        try:
            return bool(db.UnitUtils.IsMeasurableSpec(spec_type_id))
        except Exception:
            return False
    return False


def get_unit_type_id_for_param(doc, param, spec_type_id=None, db_module=None):
    """Resolve the active display UnitTypeId (ForgeTypeId) for a measurable Double parameter."""
    if spec_type_id is None and param is not None:
        spec_type_id = get_parameter_spec_type_id(getattr(param, "Definition", None))

    if doc is not None and spec_type_id is not None and is_measurable_spec(spec_type_id, db_module):
        try:
            units = doc.GetUnits()
            if units is not None:
                fmt_opts = units.GetFormatOptions(spec_type_id)
                if fmt_opts is not None and hasattr(fmt_opts, "GetUnitTypeId"):
                    uid = fmt_opts.GetUnitTypeId()
                    if uid is not None and not (hasattr(uid, "Empty") and uid.Empty()):
                        return uid
        except Exception:
            pass

    if param is not None and hasattr(param, "GetUnitTypeId"):
        try:
            uid = param.GetUnitTypeId()
            if uid is not None and not (hasattr(uid, "Empty") and uid.Empty()):
                return uid
        except Exception:
            pass
    return None


def get_unit_label(unit_type_id, db_module=None):
    """Return human-readable label for a ForgeTypeId unit (e.g. 'Millimeters')."""
    if unit_type_id is None:
        return u""
    db = get_db(db_module)
    if db is not None and hasattr(db, "LabelUtils") and hasattr(db.LabelUtils, "GetLabelForUnit"):
        try:
            label = db.LabelUtils.GetLabelForUnit(unit_type_id)
            if label:
                return to_text(label)
        except Exception:
            pass
    try:
        type_id_str = to_text(getattr(unit_type_id, "TypeId", u""))
        if type_id_str:
            core = type_id_str.split(":")[-1].split("-")[0]
            return core.replace(".", " ").title()
    except Exception:
        pass
    return u""


def get_project_length_unit_id(doc, db_module=None):
    """Return active project length UnitTypeId (Revit 2022+) or DisplayUnitType (Revit 2021)."""
    db = get_db(db_module)
    if doc is not None and hasattr(doc, "GetUnits"):
        try:
            units = doc.GetUnits()
            if units is not None:
                if db is not None and hasattr(db, "SpecTypeId") and hasattr(db.SpecTypeId, "Length"):
                    fmt_opts = units.GetFormatOptions(db.SpecTypeId.Length)
                    if fmt_opts is not None and hasattr(fmt_opts, "GetUnitTypeId"):
                        return fmt_opts.GetUnitTypeId()
                if db is not None and hasattr(db, "UnitType") and hasattr(db.UnitType, "UT_Length"):
                    fmt_opts = units.GetFormatOptions(db.UnitType.UT_Length)
                    if fmt_opts is not None and hasattr(fmt_opts, "DisplayUnits"):
                        return fmt_opts.DisplayUnits
        except Exception:
            pass

    if db is not None and hasattr(db, "UnitTypeId") and hasattr(db.UnitTypeId, "Millimeters"):
        return db.UnitTypeId.Millimeters
    if db is not None and hasattr(db, "DisplayUnitType") and hasattr(db.DisplayUnitType, "DUT_MILLIMETERS"):
        return db.DisplayUnitType.DUT_MILLIMETERS
    return None


def get_length_unit_symbol(doc, db_module=None):
    """Return short human-readable symbol for the project's active length unit (e.g. 'mm', 'm', 'ft')."""
    db = get_db(db_module)
    try:
        unit_id = get_project_length_unit_id(doc, db_module=db)
        if unit_id is None:
            return u"mm"
        if db is not None and hasattr(db, "UnitTypeId"):
            mapping = (
                ("Millimeters", u"mm"),
                ("Centimeters", u"cm"),
                ("Decimeters", u"dm"),
                ("Meters", u"m"),
                ("Feet", u"ft"),
                ("Inches", u"in"),
                ("FractionalInches", u"in"),
                ("FeetFractionalInches", u"ft"),
            )
            for attr_name, short_label in mapping:
                if hasattr(db.UnitTypeId, attr_name) and unit_id == getattr(db.UnitTypeId, attr_name):
                    return short_label
        if db is not None and hasattr(db, "DisplayUnitType"):
            legacy_mapping = (
                ("DUT_MILLIMETERS", u"mm"),
                ("DUT_CENTIMETERS", u"cm"),
                ("DUT_DECIMETERS", u"dm"),
                ("DUT_METERS", u"m"),
                ("DUT_DECIMAL_FEET", u"ft"),
                ("DUT_FEET_FRACTIONAL_INCHES", u"ft"),
                ("DUT_DECIMAL_INCHES", u"in"),
                ("DUT_FRACTIONAL_INCHES", u"in"),
            )
            for attr_name, short_label in legacy_mapping:
                if hasattr(db.DisplayUnitType, attr_name) and unit_id == getattr(db.DisplayUnitType, attr_name):
                    return short_label
        label = get_unit_label(unit_id, db_module=db)
        if label:
            return label
        return to_text(unit_id)
    except Exception:
        return u"mm"


def to_internal_length(doc, user_value, db_module=None):
    """Convert a length value from active project units to Revit internal feet."""
    val = float(user_value)
    db = get_db(db_module)
    unit_id = get_project_length_unit_id(doc, db_module=db)
    if db is not None and hasattr(db, "UnitUtils") and unit_id is not None:
        return float(db.UnitUtils.ConvertToInternalUnits(val, unit_id))
    return val / 304.8


def from_internal_length(doc, internal_feet, db_module=None):
    """Convert a length value from Revit internal feet to active project units."""
    val = float(internal_feet)
    db = get_db(db_module)
    unit_id = get_project_length_unit_id(doc, db_module=db)
    if db is not None and hasattr(db, "UnitUtils") and unit_id is not None:
        return float(db.UnitUtils.ConvertFromInternalUnits(val, unit_id))
    return val * 304.8
