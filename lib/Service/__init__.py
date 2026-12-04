# -*- coding: utf-8 -*-
"""Service layer for Revit API operations."""

try:
    from .RoomServices import RoomServices
except ImportError:
    RoomServices = None

from .selection_service import SelectionService, SelectionSnapshot
from .parameter_classifier import ParameterClassification, ParameterClassifier
from .parameter_collector import ParameterCollectorService, extract_parameter_value
from .parameter_editor import ParameterEditorService, ParameterValidator
from .text_transform_service import TextTransformService, apply_case_format, strip_diacritics

__all__ = [
    "RoomServices",
    "SelectionService",
    "SelectionSnapshot",
    "ParameterClassification",
    "ParameterClassifier",
    "ParameterCollectorService",
    "extract_parameter_value",
    "ParameterValidator",
    "ParameterEditorService",
    "TextTransformService",
    "apply_case_format",
    "strip_diacritics",
]
