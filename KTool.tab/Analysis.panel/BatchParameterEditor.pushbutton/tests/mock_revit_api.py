# -*- coding: utf-8 -*-
"""Realistic Revit 2024 API mocks for standalone unit testing of Batch Parameter Editor."""

import math


class MockElementId(object):
    """Simulates Autodesk.Revit.DB.ElementId in Revit 2024+ (.Value is 64-bit int)."""

    def __init__(self, value):
        self._value = int(value)

    @property
    def Value(self):
        return self._value

    def __eq__(self, other):
        if isinstance(other, MockElementId):
            return self._value == other._value
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self._value)

    def __repr__(self):
        return "ElementId({})".format(self._value)


MockElementId.InvalidElementId = MockElementId(-1)


class MockForgeTypeId(object):
    """Simulates Autodesk.Revit.DB.ForgeTypeId in Revit 2024."""

    def __init__(self, type_id=""):
        self._type_id = str(type_id)

    @property
    def TypeId(self):
        return self._type_id

    def Empty(self):
        return not bool(self._type_id)

    def __eq__(self, other):
        if isinstance(other, MockForgeTypeId):
            return self._type_id == other._type_id
        return False

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(self._type_id)


class MockStorageType(object):
    String = "StorageType.String"
    Integer = "StorageType.Integer"
    Double = "StorageType.Double"
    ElementId = "StorageType.ElementId"


setattr(MockStorageType, "None", "StorageType.None")


class MockBuiltInParameter(object):
    INVALID = "INVALID"
    SYMBOL_NAME_PARAM = "SYMBOL_NAME_PARAM"
    ELEM_FAMILY_PARAM = "ELEM_FAMILY_PARAM"
    ELEM_FAMILY_AND_TYPE_PARAM = "ELEM_FAMILY_AND_TYPE_PARAM"
    ELEM_TYPE_PARAM = "ELEM_TYPE_PARAM"
    ALL_MODEL_INSTANCE_COMMENTS = "ALL_MODEL_INSTANCE_COMMENTS"
    ALL_MODEL_MARK = "ALL_MODEL_MARK"
    ALL_MODEL_TYPE_COMMENTS = "ALL_MODEL_TYPE_COMMENTS"
    WALL_USER_HEIGHT_PARAM = "WALL_USER_HEIGHT_PARAM"
    WALL_ATTR_WIDTH_PARAM = "WALL_ATTR_WIDTH_PARAM"
    WALL_STRUCTURAL_SIGNIFICANT = "WALL_STRUCTURAL_SIGNIFICANT"
    DOOR_FIRE_RATING = "DOOR_FIRE_RATING"
    STRUCTURAL_MATERIAL_PARAM = "STRUCTURAL_MATERIAL_PARAM"
    CURVE_ELEM_LENGTH = "CURVE_ELEM_LENGTH"


class _SpecBoolean(object):
    YesNo = MockForgeTypeId("autodesk.spec:spec.bool-1.0.0")


class _SpecString(object):
    Text = MockForgeTypeId("autodesk.spec.string:text-2.0.0")


class _SpecInt(object):
    Integer = MockForgeTypeId("autodesk.spec:spec.int64-2.0.0")


class MockSpecTypeId(object):
    Length = MockForgeTypeId("autodesk.spec.aec:length-2.0.0")
    Area = MockForgeTypeId("autodesk.spec.aec:area-2.0.0")
    Angle = MockForgeTypeId("autodesk.spec.aec:angle-2.0.0")
    Number = MockForgeTypeId("autodesk.spec.aec:number-2.0.0")
    Boolean = _SpecBoolean
    String = _SpecString
    Int = _SpecInt


class MockUnitTypeId(object):
    Millimeters = MockForgeTypeId("autodesk.unit.unit:millimeters-1.0.1")
    Meters = MockForgeTypeId("autodesk.unit.unit:meters-1.0.0")
    Feet = MockForgeTypeId("autodesk.unit.unit:feet-1.0.1")
    SquareMeters = MockForgeTypeId("autodesk.unit.unit:squareMeters-1.0.1")
    Degrees = MockForgeTypeId("autodesk.unit.unit:degrees-1.0.1")


class MockUnitUtils(object):
    _MEASURABLE = set([
        MockSpecTypeId.Length,
        MockSpecTypeId.Area,
        MockSpecTypeId.Angle,
    ])

    @classmethod
    def IsMeasurableSpec(cls, spec_id):
        return spec_id in cls._MEASURABLE

    @staticmethod
    def ConvertToInternalUnits(value, unit_id):
        v = float(value)
        if unit_id == MockUnitTypeId.Millimeters:
            return v / 304.8
        if unit_id == MockUnitTypeId.Meters:
            return v / 0.3048
        if unit_id == MockUnitTypeId.Feet:
            return v
        if unit_id == MockUnitTypeId.SquareMeters:
            return v / (0.3048 * 0.3048)
        if unit_id == MockUnitTypeId.Degrees:
            return math.radians(v)
        raise ValueError("Unsupported unit_id: {}".format(unit_id))

    @staticmethod
    def ConvertFromInternalUnits(internal_val, unit_id):
        v = float(internal_val)
        if unit_id == MockUnitTypeId.Millimeters:
            return v * 304.8
        if unit_id == MockUnitTypeId.Meters:
            return v * 0.3048
        if unit_id == MockUnitTypeId.Feet:
            return v
        if unit_id == MockUnitTypeId.SquareMeters:
            return v * (0.3048 * 0.3048)
        if unit_id == MockUnitTypeId.Degrees:
            return math.degrees(v)
        raise ValueError("Unsupported unit_id: {}".format(unit_id))


class MockUnitFormatUtils(object):
    @staticmethod
    def Format(units, spec_id, internal_val, for_editing=False):
        fmt_opts = units.GetFormatOptions(spec_id)
        uid = fmt_opts.GetUnitTypeId()
        converted = MockUnitUtils.ConvertFromInternalUnits(internal_val, uid)
        suffix_map = {
            MockUnitTypeId.Millimeters: " mm",
            MockUnitTypeId.Meters: " m",
            MockUnitTypeId.Feet: " ft",
            MockUnitTypeId.SquareMeters: " m²",
            MockUnitTypeId.Degrees: "°",
        }
        txt = "{:.2f}".format(converted).rstrip("0").rstrip(".")
        if txt == "-0" or not txt:
            txt = "0"
        return txt + suffix_map.get(uid, "")

    @staticmethod
    def TryParse(units, spec_id, text_to_parse):
        """Pythonnet / IronPython tuple-return style (bool, parsed_double)."""
        raw = str(text_to_parse).strip()
        if not raw:
            return False, 0.0
        lower = raw.lower()
        explicit_units = [
            ("mm", MockUnitTypeId.Millimeters),
            ("m²", MockUnitTypeId.SquareMeters),
            ("sqm", MockUnitTypeId.SquareMeters),
            ("m", MockUnitTypeId.Meters),
            ("ft", MockUnitTypeId.Feet),
            ("deg", MockUnitTypeId.Degrees),
            ("°", MockUnitTypeId.Degrees),
        ]
        for suffix, uid in explicit_units:
            if lower.endswith(suffix):
                num_part = lower[: -len(suffix)].strip()
                try:
                    num = float(num_part)
                    return True, MockUnitUtils.ConvertToInternalUnits(num, uid)
                except ValueError:
                    return False, 0.0
        try:
            num = float(raw)
            uid = units.GetFormatOptions(spec_id).GetUnitTypeId()
            return True, MockUnitUtils.ConvertToInternalUnits(num, uid)
        except ValueError:
            return False, 0.0


class MockLabelUtils(object):
    _SPEC_LABELS = {
        MockSpecTypeId.Length: "Length",
        MockSpecTypeId.Area: "Area",
        MockSpecTypeId.Angle: "Angle",
        MockSpecTypeId.Number: "Number",
        MockSpecTypeId.Boolean.YesNo: "Yes/No",
        MockSpecTypeId.String.Text: "Text",
        MockSpecTypeId.Int.Integer: "Integer",
    }
    _UNIT_LABELS = {
        MockUnitTypeId.Millimeters: "Millimeters",
        MockUnitTypeId.Meters: "Meters",
        MockUnitTypeId.Feet: "Feet",
        MockUnitTypeId.SquareMeters: "Square meters",
        MockUnitTypeId.Degrees: "Degrees",
    }

    @classmethod
    def GetLabelForSpec(cls, spec_id):
        if spec_id not in cls._SPEC_LABELS:
            raise ValueError("Unknown spec")
        return cls._SPEC_LABELS[spec_id]

    @classmethod
    def GetLabelForUnit(cls, unit_id):
        if unit_id not in cls._UNIT_LABELS:
            raise ValueError("Unknown unit")
        return cls._UNIT_LABELS[unit_id]


class MockParameterUtils(object):
    @staticmethod
    def IsBuiltInParameter(element_id):
        return element_id is not None and element_id.Value < -1


class MockFormatOptions(object):
    def __init__(self, unit_type_id):
        self._unit_type_id = unit_type_id

    def GetUnitTypeId(self):
        return self._unit_type_id


class MockUnits(object):
    def __init__(self, mapping=None):
        self._mapping = {
            MockSpecTypeId.Length: MockFormatOptions(MockUnitTypeId.Millimeters),
            MockSpecTypeId.Area: MockFormatOptions(MockUnitTypeId.SquareMeters),
            MockSpecTypeId.Angle: MockFormatOptions(MockUnitTypeId.Degrees),
        }
        if mapping:
            self._mapping.update(mapping)

    def GetFormatOptions(self, spec_id):
        return self._mapping.get(spec_id, MockFormatOptions(MockForgeTypeId("")))


class MockDefinition(object):
    def __init__(self, name, param_id=-1, built_in_param=MockBuiltInParameter.INVALID, spec_id=None):
        self.Name = name
        self.Id = MockElementId(param_id)
        self.BuiltInParameter = built_in_param
        self._spec_id = spec_id or MockSpecTypeId.String.Text

    def GetDataType(self):
        return self._spec_id


class MockParameter(object):
    def __init__(
        self,
        name,
        storage_type,
        value,
        param_id=-1,
        is_read_only=False,
        is_shared=False,
        guid=None,
        built_in_param=MockBuiltInParameter.INVALID,
        spec_id=None,
        unit_type_id=None,
        value_string=None,
        has_value=True,
        doc=None,
    ):
        self.Id = MockElementId(param_id)
        self.Definition = MockDefinition(
            name=name,
            param_id=param_id,
            built_in_param=built_in_param,
            spec_id=spec_id,
        )
        self.StorageType = storage_type
        self._value = value
        self.IsReadOnly = bool(is_read_only)
        self.IsShared = bool(is_shared)
        self._guid = guid
        self._unit_type_id = unit_type_id
        self._explicit_value_string = value_string
        self.HasValue = bool(has_value)
        self._doc = doc
        self.set_call_count = 0

    @property
    def GUID(self):
        if not self.IsShared:
            raise RuntimeError("Parameter is not a shared parameter.")
        return self._guid

    def GetUnitTypeId(self):
        return self._unit_type_id or MockForgeTypeId("")

    def AsString(self):
        if self.StorageType == MockStorageType.String:
            return self._value
        return None

    def AsInteger(self):
        if self.StorageType == MockStorageType.Integer:
            return int(self._value) if self._value is not None else 0
        return 0

    def AsDouble(self):
        if self.StorageType == MockStorageType.Double:
            return float(self._value) if self._value is not None else 0.0
        return 0.0

    def AsElementId(self):
        if self.StorageType == MockStorageType.ElementId:
            if isinstance(self._value, MockElementId):
                return self._value
            if self._value is None:
                return MockElementId.InvalidElementId
            return MockElementId(int(self._value))
        return MockElementId.InvalidElementId

    def AsValueString(self):
        if self._explicit_value_string is not None:
            return self._explicit_value_string
        if self.StorageType == MockStorageType.Double and self._doc is not None:
            spec_id = self.Definition.GetDataType()
            if MockUnitUtils.IsMeasurableSpec(spec_id):
                return MockUnitFormatUtils.Format(self._doc.GetUnits(), spec_id, self.AsDouble())
        return None

    def Set(self, new_val):
        if self.IsReadOnly:
            raise RuntimeError("The parameter is read-only.")
        if self._doc is not None and not self._doc.is_in_transaction:
            raise RuntimeError("Modification of the document is forbidden outside Transaction.")

        if self.StorageType == MockStorageType.String:
            if new_val is not None and not isinstance(new_val, str):
                try:
                    new_val = str(new_val)
                except Exception:
                    raise TypeError("Expected string")
            self._value = new_val
        elif self.StorageType == MockStorageType.Integer:
            if not isinstance(new_val, int) or isinstance(new_val, bool):
                raise TypeError("Expected int, got {}".format(type(new_val)))
            self._value = int(new_val)
        elif self.StorageType == MockStorageType.Double:
            if not isinstance(new_val, (int, float)) or isinstance(new_val, bool):
                raise TypeError("Expected float, got {}".format(type(new_val)))
            self._value = float(new_val)
        elif self.StorageType == MockStorageType.ElementId:
            if not isinstance(new_val, MockElementId):
                raise TypeError("Expected ElementId, got {}".format(type(new_val)))
            self._value = new_val
        else:
            return False

        self.HasValue = True
        self.set_call_count += 1
        return True


class MockCategory(object):
    def __init__(self, name):
        self.Name = name


class MockElement(object):
    def __init__(self, elem_id, name, category_name, type_id=-1, parameters=None, family_name=""):
        self.Id = MockElementId(elem_id)
        self.Name = name
        self.Category = MockCategory(category_name) if category_name else None
        self._type_id = MockElementId(type_id)
        self._parameters = list(parameters) if parameters else []
        self.FamilyName = family_name
        self.param_iter_count = 0

    @property
    def Parameters(self):
        self.param_iter_count += 1
        return list(self._parameters)

    def add_parameter(self, param):
        self._parameters.append(param)

    def GetTypeId(self):
        return self._type_id

    def get_Parameter(self, bip):
        for p in self._parameters:
            if p.Definition and p.Definition.BuiltInParameter == bip:
                return p
        return None


class MockElementType(MockElement):
    def __init__(self, elem_id, name, category_name, family_name="", parameters=None):
        super(MockElementType, self).__init__(
            elem_id=elem_id,
            name=name,
            category_name=category_name,
            type_id=-1,
            parameters=parameters,
            family_name=family_name,
        )
        self.IsElementType = True


class MockInstanceBinding(object):
    pass


class MockTypeBinding(object):
    pass


class _MockBindingIterator(object):
    def __init__(self, entries):
        self._entries = list(entries)
        self._idx = -1

    def Reset(self):
        self._idx = -1

    def MoveNext(self):
        self._idx += 1
        return self._idx < len(self._entries)

    @property
    def Key(self):
        return self._entries[self._idx][0]

    @property
    def Current(self):
        return self._entries[self._idx][1]


class MockBindingMap(object):
    def __init__(self, entries=None):
        self._entries = list(entries) if entries else []

    def add(self, definition, binding):
        self._entries.append((definition, binding))

    def ForwardIterator(self):
        return _MockBindingIterator(self._entries)


class MockTransaction(object):
    def __init__(self, doc, name):
        self._doc = doc
        self.Name = name
        self._started = False
        self.committed = False
        self.rolled_back = False

    def Start(self):
        if self._doc.is_in_transaction:
            raise RuntimeError("Nested transaction not allowed.")
        self._started = True
        self._doc.is_in_transaction = True
        self._doc.transactions.append(self)

    def HasStarted(self):
        return self._started

    def Commit(self):
        if not self._started:
            raise RuntimeError("Transaction has not started.")
        self._started = False
        self.committed = True
        self._doc.is_in_transaction = False

    def RollBack(self):
        if self._started:
            self._started = False
            self.rolled_back = True
            self._doc.is_in_transaction = False


class MockDocument(object):
    def __init__(self, units=None):
        self._elements = {}
        self._units = units or MockUnits()
        self.ParameterBindings = MockBindingMap()
        self.get_element_counts = {}
        self.is_in_transaction = False
        self.transactions = []
        self.IsFamilyDocument = False

    def register(self, elem):
        self._elements[elem.Id.Value] = elem
        return elem

    def GetElement(self, eid):
        if eid is None:
            return None
        val = eid.Value if isinstance(eid, MockElementId) else int(eid)
        self.get_element_counts[val] = self.get_element_counts.get(val, 0) + 1
        return self._elements.get(val)

    def GetUnits(self):
        return self._units


class MockSelection(object):
    def __init__(self, element_ids=None):
        self._ids = [
            eid if isinstance(eid, MockElementId) else MockElementId(eid)
            for eid in (element_ids or [])
        ]

    def GetElementIds(self):
        return list(self._ids)

    def set_ids(self, element_ids):
        self._ids = [
            eid if isinstance(eid, MockElementId) else MockElementId(eid)
            for eid in element_ids
        ]


class MockUIDocument(object):
    def __init__(self, doc, selected_ids=None):
        self.Document = doc
        self.Selection = MockSelection(selected_ids)


class MockDB(object):
    """Drop-in mock for Autodesk.Revit.DB namespace."""

    Element = MockElement
    ElementType = MockElementType
    ElementId = MockElementId
    ForgeTypeId = MockForgeTypeId
    StorageType = MockStorageType
    BuiltInParameter = MockBuiltInParameter
    SpecTypeId = MockSpecTypeId
    UnitTypeId = MockUnitTypeId
    UnitUtils = MockUnitUtils
    UnitFormatUtils = MockUnitFormatUtils
    LabelUtils = MockLabelUtils
    ParameterUtils = MockParameterUtils
    InstanceBinding = MockInstanceBinding
    TypeBinding = MockTypeBinding
    Transaction = MockTransaction
