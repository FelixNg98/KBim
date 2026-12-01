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
from .host_relationship_models import (
    AnalysisSessionSnapshot,
    CachedElementRecord,
    DashboardChartBarItem,
    RelationshipEdge,
    RelationshipRowItem,
    RelationshipTreeNode,
)
from .host_validation_models import (
    ConsistencyCriteriaConfig,
    ConsistencyGroupSummary,
    ConsistencyRecord,
    HostValidationConfig,
    OrphanElementRecord,
    ValidationIssue,
    ValidationRuleSetting,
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
    "CachedElementRecord",
    "RelationshipEdge",
    "RelationshipRowItem",
    "RelationshipTreeNode",
    "DashboardChartBarItem",
    "AnalysisSessionSnapshot",
    "ValidationRuleSetting",
    "ConsistencyCriteriaConfig",
    "HostValidationConfig",
    "ValidationIssue",
    "OrphanElementRecord",
    "ConsistencyRecord",
    "ConsistencyGroupSummary",
]
