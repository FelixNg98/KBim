# -*- coding: utf-8 -*-
"""Data models layer for KTool."""

from .element_item import ElementItem, TypeGroupInfo
from .parameter_item import (
    MULTIPLE_VALUES_TEXT,
    SCOPE_INSTANCE,
    SCOPE_TYPE,
    SOURCE_BUILTIN,
    SOURCE_PROJECT,
    SOURCE_SHARED,
    SOURCE_UNKNOWN,
    ParameterItem,
    ParameterTargetBinding,
)
from .edit_result import (
    EditPreview,
    EditPreviewItem,
    EditResult,
    ValidationResult,
)
from .text_rename_options import (
    CASE_FORMAT_OPTIONS,
    CASE_LOWER,
    CASE_NO_CHANGE,
    CASE_SENTENCE,
    CASE_TITLE,
    CASE_UPPER,
    STATUS_CHANGED,
    STATUS_READ_ONLY,
    STATUS_SKIPPED_EMPTY,
    STATUS_UNCHANGED,
    RenamePreviewRow,
    TextRenameOptions,
)

__all__ = [
    "ElementItem",
    "TypeGroupInfo",
    "ParameterItem",
    "ParameterTargetBinding",
    "SCOPE_INSTANCE",
    "SCOPE_TYPE",
    "SOURCE_SHARED",
    "SOURCE_PROJECT",
    "SOURCE_BUILTIN",
    "SOURCE_UNKNOWN",
    "MULTIPLE_VALUES_TEXT",
    "ValidationResult",
    "EditPreviewItem",
    "EditPreview",
    "EditResult",
    "TextRenameOptions",
    "RenamePreviewRow",
    "CASE_NO_CHANGE",
    "CASE_UPPER",
    "CASE_LOWER",
    "CASE_TITLE",
    "CASE_SENTENCE",
    "CASE_FORMAT_OPTIONS",
    "STATUS_CHANGED",
    "STATUS_UNCHANGED",
    "STATUS_READ_ONLY",
    "STATUS_SKIPPED_EMPTY",
]
