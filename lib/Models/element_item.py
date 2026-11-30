# -*- coding: utf-8 -*-
"""Data models representing selected Revit Elements and grouped ElementTypes."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


class TypeGroupInfo(object):
    """Represents a unique Revit ElementType shared by one or more selected Elements."""

    def __init__(
        self,
        type_id,
        type_id_value,
        element_type,
        type_name=u"",
        family_name=u"",
        category_name=u"",
    ):
        self.type_id = type_id
        self.type_id_value = int(type_id_value)
        self.element_type = element_type
        self.type_name = to_text(type_name)
        self.family_name = to_text(family_name)
        self.category_name = to_text(category_name)
        self.selected_instances = []

    def add_instance(self, element_item):
        """Associate a selected ElementItem instance with this ElementType group."""
        if element_item is not None and element_item not in self.selected_instances:
            self.selected_instances.append(element_item)

    @property
    def SelectedInstanceCount(self):
        return len(self.selected_instances)

    @property
    def DisplayLabel(self):
        if self.family_name and self.type_name and self.family_name != self.type_name:
            return u"{} : {} [Type ID: {}]".format(
                self.family_name, self.type_name, self.type_id_value
            )
        label = self.type_name or u"Type ID {}".format(self.type_id_value)
        return u"{} [Type ID: {}]".format(label, self.type_id_value)


class ElementItem(object):
    """Wraps a selected Revit Element with pre-extracted metadata and Type linkage."""

    def __init__(
        self,
        element,
        element_id,
        id_value,
        name=u"",
        category_name=u"",
        family_name=u"",
        type_id=None,
        type_id_value=-1,
        type_name=u"",
        is_element_type=False,
        type_group=None,
    ):
        self.element = element
        self.element_id = element_id
        self.id_value = int(id_value)
        self.name = to_text(name)
        self.category_name = to_text(category_name)
        self.family_name = to_text(family_name)
        self.type_id = type_id
        self.type_id_value = int(type_id_value)
        self.type_name = to_text(type_name)
        self.is_element_type = bool(is_element_type)
        self.type_group = type_group

    @property
    def ElementIdValue(self):
        return self.id_value

    @property
    def Name(self):
        return self.name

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
    def HasValidType(self):
        return self.type_group is not None and self.type_group.element_type is not None

    @property
    def DisplayLabel(self):
        cat = self.category_name or u"Element"
        nm = self.name or u"Unnamed"
        return u"{} - {} [ID: {}]".format(cat, nm, self.id_value)
