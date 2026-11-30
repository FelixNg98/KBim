# -*- coding: utf-8 -*-
"""Configuration model defining how source Parameter values are combined into a destination."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


OUTPUT_MODE_REPLACE = u"Replace Existing"
OUTPUT_MODE_APPEND = u"Append"

OUTPUT_MODE_OPTIONS = [
    OUTPUT_MODE_REPLACE,
    OUTPUT_MODE_APPEND,
]

SEP_HYPHEN_SPACED = u"Hyphen ( - )"
SEP_HYPHEN = u"Hyphen (-)"
SEP_SPACE = u"Space ( )"
SEP_UNDERSCORE = u"Underscore (_)"
SEP_SLASH = u"Slash (/)"
SEP_SLASH_SPACED = u"Slash ( / )"
SEP_COMMA = u"Comma (, )"
SEP_COMMA_TIGHT = u"Comma (,)"
SEP_NONE = u"None"
SEP_CUSTOM = u"Custom"

SEPARATOR_PRESET_MAP = [
    (SEP_HYPHEN_SPACED, u" - "),
    (SEP_HYPHEN, u"-"),
    (SEP_SPACE, u" "),
    (SEP_UNDERSCORE, u"_"),
    (SEP_SLASH, u"/"),
    (SEP_SLASH_SPACED, u" / "),
    (SEP_COMMA, u", "),
    (SEP_COMMA_TIGHT, u","),
    (SEP_NONE, u""),
    (SEP_CUSTOM, None),
]

SEPARATOR_PRESET_OPTIONS = [label for label, _ in SEPARATOR_PRESET_MAP]
_PRESET_LOOKUP = dict(SEPARATOR_PRESET_MAP)


class CombineRule(object):
    """Stores source parameter sequence, separators, affixes, empty handling, and output mode."""

    def __init__(
        self,
        source_items=None,
        destination_parameter=None,
        separator_preset=SEP_HYPHEN_SPACED,
        custom_separator=u"",
        prefix=u"",
        suffix=u"",
        skip_empty=True,
        empty_fallback=u"",
        output_mode=OUTPUT_MODE_REPLACE,
        append_separator=u" - ",
    ):
        self.source_items = list(source_items) if source_items else []
        self.destination_parameter = destination_parameter
        self.separator_preset = to_text(separator_preset) if separator_preset else SEP_HYPHEN_SPACED
        self.custom_separator = to_text(custom_separator)
        self.prefix = to_text(prefix)
        self.suffix = to_text(suffix)
        self.skip_empty = bool(skip_empty)
        self.empty_fallback = to_text(empty_fallback)
        self.output_mode = (
            OUTPUT_MODE_APPEND
            if to_text(output_mode) == OUTPUT_MODE_APPEND
            else OUTPUT_MODE_REPLACE
        )
        self.append_separator = to_text(append_separator)
        self.reindex_sources()

    def reindex_sources(self):
        """Ensure 1-based OrderIndex on all source items matches current sequence."""
        for idx, item in enumerate(self.source_items):
            item.order_index = idx + 1

    @property
    def IsCustomSeparator(self):
        return self.separator_preset == SEP_CUSTOM

    @property
    def IsAppendMode(self):
        return self.output_mode == OUTPUT_MODE_APPEND

    @property
    def IsReplaceMode(self):
        return self.output_mode == OUTPUT_MODE_REPLACE

    @property
    def EffectiveSeparator(self):
        """Resolve active separator string from preset or custom input."""
        if self.separator_preset == SEP_CUSTOM:
            return self.custom_separator
        resolved = _PRESET_LOOKUP.get(self.separator_preset)
        if resolved is None:
            return u" - "
        return resolved

    def build_formula_preview(self):
        """Build a readable template preview of the current combine rule."""
        if not self.source_items:
            return u"<Add one or more Source Parameters>"
        tokens = [item.TokenPreview for item in self.source_items]
        core = self.EffectiveSeparator.join(tokens)
        combined = u"{}{}{}".format(self.prefix, core, self.suffix)
        if self.IsAppendMode:
            dest_name = (
                self.destination_parameter.ParameterName
                if self.destination_parameter is not None
                else u"Destination"
            )
            return u"{{{}}}{}{}".format(dest_name, self.append_separator, combined)
        return combined
