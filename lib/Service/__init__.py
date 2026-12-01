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
from .host_relationship_service import (
    HostRelationshipService,
    get_host_element_v1_compat,
)
from .host_orphan_service import HostOrphanService
from .host_consistency_service import HostConsistencyService
from .host_validation_service import HostValidationService
from .host_report_exporter import ExportResult, HostReportExporter
from .host_navigation_service import HostNavigationService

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
    "HostRelationshipService",
    "get_host_element_v1_compat",
    "HostOrphanService",
    "HostConsistencyService",
    "HostValidationService",
    "HostReportExporter",
    "ExportResult",
    "HostNavigationService",
]
