# -*- coding: utf-8 -*-
"""Data model representing a single ordered source entry in Parameter Value Combiner."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


ITEM_KIND_PARAMETER = u"Parameter"
ITEM_KIND_STATIC_TEXT = u"StaticText"


class CombineSourceItem(object):
    """Represents either a bound Source ParameterItem or a fixed custom text segment."""

    def __init__(
        self,
        kind=ITEM_KIND_PARAMETER,
        parameter_item=None,
        static_text=u"",
        item_prefix=u"",
        item_suffix=u"",
        order_index=1,
        has_name_collision=False,
    ):
        self.kind = to_text(kind)
        self.parameter_item = parameter_item
        self.static_text = to_text(static_text)
        self.item_prefix = to_text(item_prefix)
        self.item_suffix = to_text(item_suffix)
        self.order_index = int(order_index)
        self.has_name_collision = bool(has_name_collision)

    @classmethod
    def from_parameter(cls, parameter_item, item_prefix=u"", item_suffix=u"", order_index=1, has_name_collision=False):
        """Create a source item referencing an aggregated ParameterItem."""
        return cls(
            kind=ITEM_KIND_PARAMETER,
            parameter_item=parameter_item,
            item_prefix=item_prefix,
            item_suffix=item_suffix,
            order_index=order_index,
            has_name_collision=has_name_collision,
        )

    @classmethod
    def from_static_text(cls, static_text, order_index=1):
        """Create a fixed custom text segment inserted between source parameters."""
        return cls(
            kind=ITEM_KIND_STATIC_TEXT,
            parameter_item=None,
            static_text=static_text,
            order_index=order_index,
        )

    @property
    def IsParameter(self):
        return self.kind == ITEM_KIND_PARAMETER and self.parameter_item is not None

    @property
    def IsStaticText(self):
        return self.kind == ITEM_KIND_STATIC_TEXT

    @property
    def IdentityKey(self):
        if self.IsParameter:
            return self.parameter_item.identity_key
        return None

    @property
    def OrderIndex(self):
        return self.order_index

    @property
    def DisplayName(self):
        if self.IsStaticText:
            return u'Text: "{}"'.format(self.static_text)
        if self.parameter_item is None:
            return u"<Missing Parameter>"
        base = self.parameter_item.ParameterName
        if self.has_name_collision:
            return u"{} [{} | {}]".format(
                base,
                self.parameter_item.Scope,
                self.parameter_item.StorageType,
            )
        return base

    @property
    def ScopeDisplay(self):
        if self.IsStaticText:
            return u"Fixed Text"
        if self.parameter_item is None:
            return u"-"
        return self.parameter_item.Scope

    @property
    def OriginDisplay(self):
        if self.IsStaticText:
            return u"Custom"
        if self.parameter_item is None:
            return u"-"
        return self.parameter_item.OriginDisplay

    @property
    def StorageTypeDisplay(self):
        if self.IsStaticText:
            return u"String"
        if self.parameter_item is None:
            return u"-"
        return self.parameter_item.StorageType

    @property
    def ItemPrefix(self):
        return self.item_prefix

    @ItemPrefix.setter
    def ItemPrefix(self, value):
        self.item_prefix = to_text(value)

    @property
    def ItemSuffix(self):
        return self.item_suffix

    @ItemSuffix.setter
    def ItemSuffix(self, value):
        self.item_suffix = to_text(value)

    @property
    def TokenPreview(self):
        """Return a human-readable token representation for formula preview."""
        if self.IsStaticText:
            return self.static_text
        if self.parameter_item is None:
            return u"{?}"
        return u"{}{{{}}}{}".format(
            self.item_prefix,
            self.parameter_item.ParameterName,
            self.item_suffix,
        )
