# -*- coding: utf-8 -*-
"""Pure text transformation service supporting Find & Replace, Prefix, Suffix, and Formatting."""

import re
import unicodedata

try:
    from Models.text_rename_options import (
        CASE_LOWER,
        CASE_NO_CHANGE,
        CASE_SENTENCE,
        CASE_TITLE,
        CASE_UPPER,
    )
    from Service.revit_compat import to_text
except ImportError:
    from lib.Models.text_rename_options import (
        CASE_LOWER,
        CASE_NO_CHANGE,
        CASE_SENTENCE,
        CASE_TITLE,
        CASE_UPPER,
    )
    from lib.Service.revit_compat import to_text


_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_TITLE_WORD_RE = re.compile(r"(^|[\s\-_/\\(\[\.])([^\s\-_/\\(\[\.])", re.UNICODE)
_SENTENCE_START_RE = re.compile(r"(^|[.!?]\s+)(\S)", re.UNICODE)


def strip_diacritics(text):
    """Remove combining diacritical marks (including Vietnamese d-stroke) safely."""
    if not text:
        return u""
    normalized = text.replace(u"\u0111", u"d").replace(u"\u0110", u"D")
    decomposed = unicodedata.normalize("NFD", normalized)
    return u"".join(
        ch for ch in decomposed if unicodedata.category(ch) != "Mn"
    )


def apply_case_format(text, case_format):
    """Apply UPPERCASE, lowercase, Title Case, or Sentence case to unicode text."""
    if not text or not case_format or case_format == CASE_NO_CHANGE:
        return text

    if case_format == CASE_UPPER:
        return text.upper()

    if case_format == CASE_LOWER:
        return text.lower()

    if case_format == CASE_TITLE:
        lowered = text.lower()
        return _TITLE_WORD_RE.sub(
            lambda m: m.group(1) + m.group(2).upper(),
            lowered,
        )

    if case_format == CASE_SENTENCE:
        lowered = text.lower()
        return _SENTENCE_START_RE.sub(
            lambda m: m.group(1) + m.group(2).upper(),
            lowered,
        )

    return text


class TextTransformService(object):
    """Validates and executes text rename and formatting pipelines."""

    @staticmethod
    def validate_options(options):
        """Validate TextRenameOptions (checks regex pattern syntax if enabled).

        Returns:
            tuple: (is_valid, error_message)
        """
        if options is None:
            return False, u"Rename options are missing."

        if options.use_regex and options.find_text:
            flags = re.UNICODE if options.case_sensitive else (re.IGNORECASE | re.UNICODE)
            try:
                re.compile(options.find_text, flags)
            except re.error as ex:
                return False, u"Invalid regex pattern: {}".format(to_text(ex))

        return True, u""

    @classmethod
    def transform(cls, original_text, options):
        """Apply Find & Replace -> Cleanup -> Prefix/Suffix -> Case Formatting to original_text.

        Returns:
            unicode: Transformed text string.
        """
        text = to_text(original_text)
        if options is None:
            return text

        if options.skip_empty and text == u"":
            return u""

        result = text

        # 1. Find & Replace
        if options.find_text:
            if options.use_regex:
                flags = re.UNICODE if options.case_sensitive else (re.IGNORECASE | re.UNICODE)
                result = re.sub(options.find_text, options.replace_text, result, flags=flags)
            elif options.case_sensitive:
                result = result.replace(options.find_text, options.replace_text)
            else:
                # Use lambda replacement so backslashes in replace_text are treated literally
                pattern = re.compile(re.escape(options.find_text), re.IGNORECASE | re.UNICODE)
                replacement = options.replace_text
                result = pattern.sub(lambda _match: replacement, result)

        # 2. Text normalization / whitespace cleanup before attaching Prefix & Suffix
        if options.remove_diacritics:
            result = strip_diacritics(result)

        if options.collapse_spaces:
            result = _MULTI_SPACE_RE.sub(u" ", result)

        if options.trim_whitespace:
            result = result.strip()

        # 3. Prefix & Suffix
        if not (options.skip_empty and result == u""):
            if options.prefix:
                result = options.prefix + result
            if options.suffix:
                result = result + options.suffix

        # 4. Text Case Formatting
        if options.case_format and options.case_format != CASE_NO_CHANGE:
            result = apply_case_format(result, options.case_format)

        return result
