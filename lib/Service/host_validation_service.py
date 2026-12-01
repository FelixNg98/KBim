# -*- coding: utf-8 -*-
"""Feature 2 — Configurable Host–Hosted Relationship Validation Engine (Checks 01–07)."""

try:
    from Models.host_relationship_models import (
        HOSTING_BEHAVIOR_EXPECTED_CATEGORIES,
        HOSTING_INPLACE,
        HOSTING_UNKNOWN,
        REL_GENERAL_DEPENDENCY,
        REL_LINKED_FACE_HOST,
        REL_NESTED_COMPONENT,
        REL_WORKPLANE_REF,
    )
    from Models.host_validation_models import (
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_WARNING,
        RULE_01_MISSING_HOST,
        RULE_02_INVALID_HOST_REF,
        RULE_03_UNEXPECTED_HOST_CAT,
        RULE_04_HOST_CONSISTENCY,
        RULE_05_HOST_DEPENDENCY,
        RULE_06_DUPLICATE_REL,
        RULE_07_UNSUPPORTED_REL,
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_WARNING,
        HostValidationConfig,
        ValidationIssue,
    )
    from Service.host_consistency_service import HostConsistencyService
    from Service.host_orphan_service import (
        ORPHAN_STATUS_DISASSOCIATED_FACE,
        ORPHAN_STATUS_LOST_REF,
        ORPHAN_STATUS_MISSING_HOST,
        ORPHAN_STATUS_UNHOSTED_FACE,
    )
except ImportError:
    from lib.Models.host_relationship_models import (
        HOSTING_BEHAVIOR_EXPECTED_CATEGORIES,
        HOSTING_INPLACE,
        HOSTING_UNKNOWN,
        REL_GENERAL_DEPENDENCY,
        REL_LINKED_FACE_HOST,
        REL_NESTED_COMPONENT,
        REL_WORKPLANE_REF,
    )
    from lib.Models.host_validation_models import (
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_WARNING,
        RULE_01_MISSING_HOST,
        RULE_02_INVALID_HOST_REF,
        RULE_03_UNEXPECTED_HOST_CAT,
        RULE_04_HOST_CONSISTENCY,
        RULE_05_HOST_DEPENDENCY,
        RULE_06_DUPLICATE_REL,
        RULE_07_UNSUPPORTED_REL,
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_WARNING,
        HostValidationConfig,
        ValidationIssue,
    )
    from lib.Service.host_consistency_service import HostConsistencyService
    from lib.Service.host_orphan_service import (
        ORPHAN_STATUS_DISASSOCIATED_FACE,
        ORPHAN_STATUS_LOST_REF,
        ORPHAN_STATUS_MISSING_HOST,
        ORPHAN_STATUS_UNHOSTED_FACE,
    )


class HostValidationService(object):
    """Executes fault-isolated, configurable QA/QC Checks 01–07 on cached relationship data."""

    def __init__(self, logger=None):
        self.logger = logger

    def validate_all(
        self,
        elements_by_id,
        edges,
        duplicate_edges_detected,
        orphan_records,
        consistency_records,
        config=None,
    ):
        """Run enabled validation rules and return ordered list of ValidationIssue objects."""
        cfg = config if config is not None else HostValidationConfig()
        all_issues = []
        issue_seq = [0]

        def _next_issue_id():
            issue_seq[0] += 1
            return u"ISS-{:04d}".format(issue_seq[0])

        rule_runners = [
            (
                RULE_01_MISSING_HOST,
                u"Missing Host",
                lambda: self._check_01_missing_host(
                    elements_by_id, orphan_records, cfg, _next_issue_id
                ),
            ),
            (
                RULE_02_INVALID_HOST_REF,
                u"Invalid Host Reference",
                lambda: self._check_02_invalid_host_ref(
                    elements_by_id, edges, orphan_records, cfg, _next_issue_id
                ),
            ),
            (
                RULE_03_UNEXPECTED_HOST_CAT,
                u"Unexpected Host Category",
                lambda: self._check_03_unexpected_host_category(
                    elements_by_id, edges, cfg, _next_issue_id
                ),
            ),
            (
                RULE_04_HOST_CONSISTENCY,
                u"Host Consistency",
                lambda: self._check_04_host_consistency(
                    consistency_records, cfg, _next_issue_id
                ),
            ),
            (
                RULE_05_HOST_DEPENDENCY,
                u"Host Dependency",
                lambda: self._check_05_host_dependency(
                    elements_by_id, edges, cfg, _next_issue_id
                ),
            ),
            (
                RULE_06_DUPLICATE_REL,
                u"Duplicate or Repeated Relationships",
                lambda: self._check_06_duplicate_relationships(
                    elements_by_id, duplicate_edges_detected, cfg, _next_issue_id
                ),
            ),
            (
                RULE_07_UNSUPPORTED_REL,
                u"Unsupported Relationship",
                lambda: self._check_07_unsupported_relationships(
                    elements_by_id, cfg, _next_issue_id
                ),
            ),
        ]

        for rule_id, rule_name, runner_fn in rule_runners:
            if not cfg.is_rule_enabled(rule_id):
                if self.logger is not None:
                    self.logger.log_rule_execution(rule_id, rule_name, 0, skipped=True)
                continue

            try:
                rule_issues = runner_fn() or []
                all_issues.extend(rule_issues)
                if self.logger is not None:
                    self.logger.log_rule_execution(
                        rule_id, rule_name, len(rule_issues), skipped=False
                    )
            except Exception as ex:
                # Isolate rule failure so remaining checks still execute
                if self.logger is not None:
                    self.logger.log_exception(
                        u"Validation",
                        u"Validation rule {} ({}) encountered an exception.".format(
                            rule_id, rule_name
                        ),
                        ex,
                    )

        return all_issues

    def _check_01_missing_host(self, elements_by_id, orphan_records, cfg, next_id_fn):
        issues = []
        configured_sev = cfg.get_rule_severity(RULE_01_MISSING_HOST, SEVERITY_ERROR)

        for orec in orphan_records:
            if cfg.is_exception_ignored(orec.element_id_value):
                continue

            if orec.orphan_status in (
                ORPHAN_STATUS_MISSING_HOST,
                ORPHAN_STATUS_DISASSOCIATED_FACE,
            ):
                sev = configured_sev
            elif orec.orphan_status == ORPHAN_STATUS_UNHOSTED_FACE:
                sev = (
                    SEVERITY_WARNING
                    if configured_sev == SEVERITY_ERROR
                    else configured_sev
                )
            else:
                continue

            issues.append(
                ValidationIssue(
                    issue_id=next_id_fn(),
                    rule_id=RULE_01_MISSING_HOST,
                    rule_name=u"Missing Host",
                    element_id_value=orec.element_id_value,
                    element_category=orec.category_name,
                    element_family=orec.family_name,
                    element_type=orec.type_name,
                    host_id_value=-1,
                    host_category=u"<None>",
                    severity=sev,
                    description=u"{} — {}".format(orec.orphan_status, orec.evidence),
                    suggested_action=orec.suggested_action,
                    level_name=orec.level_name,
                )
            )
        return issues

    def _check_02_invalid_host_ref(
        self, elements_by_id, edges, orphan_records, cfg, next_id_fn
    ):
        issues = []
        sev = cfg.get_rule_severity(RULE_02_INVALID_HOST_REF, SEVERITY_ERROR)
        reported_eids = set()

        for orec in orphan_records:
            if orec.orphan_status != ORPHAN_STATUS_LOST_REF:
                continue
            if cfg.is_exception_ignored(orec.element_id_value):
                continue

            rec = elements_by_id.get(orec.element_id_value)
            raw_hid = rec.raw_host_id_value if rec is not None else -1
            reported_eids.add(orec.element_id_value)
            issues.append(
                ValidationIssue(
                    issue_id=next_id_fn(),
                    rule_id=RULE_02_INVALID_HOST_REF,
                    rule_name=u"Invalid Host Reference",
                    element_id_value=orec.element_id_value,
                    element_category=orec.category_name,
                    element_family=orec.family_name,
                    element_type=orec.type_name,
                    host_id_value=raw_hid,
                    host_category=u"<Unresolved>",
                    severity=sev,
                    description=orec.evidence,
                    suggested_action=orec.suggested_action,
                    level_name=orec.level_name,
                )
            )

        for edge in edges:
            if edge.is_resolved or edge.hosted_id_value in reported_eids:
                continue
            if cfg.is_exception_ignored(edge.hosted_id_value):
                continue
            rec = elements_by_id.get(edge.hosted_id_value)
            if rec is None:
                continue
            issues.append(
                ValidationIssue(
                    issue_id=next_id_fn(),
                    rule_id=RULE_02_INVALID_HOST_REF,
                    rule_name=u"Invalid Host Reference",
                    element_id_value=rec.id_value,
                    element_category=rec.category_name,
                    element_family=rec.family_name,
                    element_type=rec.type_name,
                    host_id_value=edge.host_id_value,
                    host_category=u"<Unresolved>",
                    severity=sev,
                    description=u"Host reference (ID: {}) could not be resolved to a valid Revit Element.".format(
                        edge.host_id_value
                    ),
                    suggested_action=u"Inspect element in Revit and use 'Pick New Host' to bind to an active element.",
                    level_name=rec.level_name,
                )
            )
        return issues

    def _check_03_unexpected_host_category(
        self, elements_by_id, edges, cfg, next_id_fn
    ):
        issues = []
        sev = cfg.get_rule_severity(RULE_03_UNEXPECTED_HOST_CAT, SEVERITY_WARNING)

        for edge in edges:
            if not edge.is_direct_host or not edge.is_resolved:
                continue
            if edge.relationship_type in (REL_NESTED_COMPONENT, REL_LINKED_FACE_HOST):
                continue

            rec = elements_by_id.get(edge.hosted_id_value)
            if rec is None:
                continue
            host_rec = elements_by_id.get(edge.host_id_value)
            host_cat = (
                host_rec.category_name
                if host_rec is not None
                else edge.host_category_override
            )
            if not host_cat:
                continue

            pattern_key = HostConsistencyService.build_pattern_key(rec, host_cat)
            if cfg.is_exception_ignored(rec.id_value, pattern_key):
                continue

            # 1. Check Family HostingBehavior intrinsic expectation (Wall/Floor/Ceiling/Roof)
            hb_expected = HOSTING_BEHAVIOR_EXPECTED_CATEGORIES.get(
                rec.hosting_behavior_code
            )
            # 2. Check user-configurable Category -> Host Categories map
            cat_expected = cfg.get_expected_hosts_for_category(rec.category_name)

            if cat_expected is not None:
                if host_cat not in cat_expected:
                    issues.append(
                        ValidationIssue(
                            issue_id=next_id_fn(),
                            rule_id=RULE_03_UNEXPECTED_HOST_CAT,
                            rule_name=u"Unexpected Host Category",
                            element_id_value=rec.id_value,
                            element_category=rec.category_name,
                            element_family=rec.family_name,
                            element_type=rec.type_name,
                            host_id_value=edge.host_id_value,
                            host_category=host_cat,
                            severity=sev,
                            description=u"{} is hosted on '{}' (ID: {}), which differs from expected Host categories: {}.".format(
                                rec.category_name,
                                host_cat,
                                edge.host_id_value,
                                u", ".join(cat_expected),
                            ),
                            suggested_action=u"Verify modeling intent; re-host onto {} or add as a known exception if valid.".format(
                                u" / ".join(cat_expected)
                            ),
                            level_name=rec.level_name,
                        )
                    )
            elif hb_expected is not None and host_cat not in hb_expected:
                issues.append(
                    ValidationIssue(
                        issue_id=next_id_fn(),
                        rule_id=RULE_03_UNEXPECTED_HOST_CAT,
                        rule_name=u"Unexpected Host Category",
                        element_id_value=rec.id_value,
                        element_category=rec.category_name,
                        element_family=rec.family_name,
                        element_type=rec.type_name,
                        host_id_value=edge.host_id_value,
                        host_category=host_cat,
                        severity=sev,
                        description=u"Family hosting behavior is '{}' but actual Host is '{}' (ID: {}).".format(
                            rec.hosting_behavior_label,
                            host_cat,
                            edge.host_id_value,
                        ),
                        suggested_action=u"Verify family hosting setup or re-host onto {}.".format(
                            u" / ".join(hb_expected)
                        ),
                        level_name=rec.level_name,
                    )
                )
        return issues

    def _check_04_host_consistency(self, consistency_records, cfg, next_id_fn):
        issues = []
        configured_sev = cfg.get_rule_severity(RULE_04_HOST_CONSISTENCY, SEVERITY_WARNING)

        for crec in consistency_records:
            if crec.is_ignored:
                continue
            if crec.status in (CONSISTENCY_WARNING, CONSISTENCY_MISSING_HOST):
                sev = configured_sev
            elif crec.status == CONSISTENCY_INFO:
                sev = SEVERITY_INFO
            else:
                continue

            issues.append(
                ValidationIssue(
                    issue_id=next_id_fn(),
                    rule_id=RULE_04_HOST_CONSISTENCY,
                    rule_name=u"Host Consistency",
                    element_id_value=crec.element_id_value,
                    element_category=crec.category_name,
                    element_family=crec.family_name,
                    element_type=crec.type_name,
                    host_id_value=crec.host_id_value,
                    host_id_text_override=crec.host_id_text,
                    host_category=crec.host_category,
                    severity=sev,
                    description=u"[Group: {}] {}".format(crec.group_label, crec.notes),
                    suggested_action=u"Compare with peer instances hosted on '{}' or mark pattern as an Ignored Exception.".format(
                        crec.dominant_host_category
                    ),
                    level_name=crec.level_name,
                )
            )
        return issues

    def _check_05_host_dependency(self, elements_by_id, edges, cfg, next_id_fn):
        issues = []
        sev = cfg.get_rule_severity(RULE_05_HOST_DEPENDENCY, SEVERITY_INFO)

        parent_by_nested = {}
        for edge in edges:
            if edge.relationship_type == REL_NESTED_COMPONENT:
                parent_by_nested[edge.hosted_id_value] = edge.host_id_value

        for edge in edges:
            rec = elements_by_id.get(edge.hosted_id_value)
            if rec is None or cfg.is_exception_ignored(rec.id_value):
                continue

            if edge.relationship_type == REL_LINKED_FACE_HOST:
                host_rec = elements_by_id.get(edge.host_id_value)
                link_name = (
                    host_rec.name if host_rec is not None else u"Linked Model"
                )
                issues.append(
                    ValidationIssue(
                        issue_id=next_id_fn(),
                        rule_id=RULE_05_HOST_DEPENDENCY,
                        rule_name=u"Host Dependency",
                        element_id_value=rec.id_value,
                        element_category=rec.category_name,
                        element_family=rec.family_name,
                        element_type=rec.type_name,
                        host_id_value=edge.host_id_value,
                        host_category=u"Revit Links",
                        severity=sev,
                        description=u"Element is face-hosted on linked model '{}' (ID: {}); geometry edits in the link can orphan this instance.".format(
                            link_name, edge.host_id_value
                        ),
                        suggested_action=u"Monitor via Reconcile Hosting when reloading linked RVT models.",
                        level_name=rec.level_name,
                    )
                )
            elif edge.relationship_type == REL_WORKPLANE_REF:
                expected_cats = cfg.get_expected_hosts_for_category(rec.category_name)
                if expected_cats:
                    issues.append(
                        ValidationIssue(
                            issue_id=next_id_fn(),
                            rule_id=RULE_05_HOST_DEPENDENCY,
                            rule_name=u"Host Dependency",
                            element_id_value=rec.id_value,
                            element_category=rec.category_name,
                            element_family=rec.family_name,
                            element_type=orec_or_cat(edge),
                            host_id_value=edge.host_id_value,
                            host_category=edge.host_category_override or u"Work Plane",
                            severity=sev,
                            description=u"{} ({} : {}) relies on a datum Work Plane ({}) rather than a physical 3D Host ({}).".format(
                                rec.category_name,
                                rec.family_name,
                                rec.type_name,
                                edge.notes or edge.host_category_override,
                                u", ".join(expected_cats),
                            ),
                            suggested_action=u"Confirm whether datum work-plane hosting is intentional for coordination.",
                            level_name=rec.level_name,
                        )
                    )
                    # Preserve accurate ElementType text
                    issues[-1].element_type = rec.type_name
            elif edge.relationship_type == REL_NESTED_COMPONENT:
                # Flag multi-level nested dependencies (grandchild or deeper) for QA visibility
                if edge.host_id_value in parent_by_nested:
                    host_rec = elements_by_id.get(edge.host_id_value)
                    issues.append(
                        ValidationIssue(
                            issue_id=next_id_fn(),
                            rule_id=RULE_05_HOST_DEPENDENCY,
                            rule_name=u"Host Dependency",
                            element_id_value=rec.id_value,
                            element_category=rec.category_name,
                            element_family=rec.family_name,
                            element_type=rec.type_name,
                            host_id_value=edge.host_id_value,
                            host_category=(
                                host_rec.category_name
                                if host_rec is not None
                                else u"Nested Family"
                            ),
                            severity=sev,
                            description=u"Multi-level shared nested component chain detected inside parent ID {}.".format(
                                edge.host_id_value
                            ),
                            suggested_action=u"Verify shared nested family scheduling and parameter propagation.",
                            level_name=rec.level_name,
                        )
                    )
            elif edge.relationship_type == REL_GENERAL_DEPENDENCY:
                host_rec = elements_by_id.get(edge.host_id_value)
                issues.append(
                    ValidationIssue(
                        issue_id=next_id_fn(),
                        rule_id=RULE_05_HOST_DEPENDENCY,
                        rule_name=u"Host Dependency",
                        element_id_value=rec.id_value,
                        element_category=rec.category_name,
                        element_family=rec.family_name,
                        element_type=rec.type_name,
                        host_id_value=edge.host_id_value,
                        host_category=(
                            host_rec.category_name
                            if host_rec is not None
                            else u"Dependency"
                        ),
                        severity=sev,
                        description=u"Element carries a secondary non-host dependency on Element ID {}.".format(
                            edge.host_id_value
                        ),
                        suggested_action=u"Inspect element constraints if moving or deleting target Element ID {}.".format(
                            edge.host_id_value
                        ),
                        level_name=rec.level_name,
                    )
                )
        return issues

    def _check_06_duplicate_relationships(
        self, elements_by_id, duplicate_edges_detected, cfg, next_id_fn
    ):
        issues = []
        sev = cfg.get_rule_severity(RULE_06_DUPLICATE_REL, SEVERITY_WARNING)

        seen_pairs = set()
        for dup in duplicate_edges_detected:
            pair = (dup.host_id_value, dup.hosted_id_value)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)

            rec = elements_by_id.get(dup.hosted_id_value)
            if rec is None or cfg.is_exception_ignored(rec.id_value):
                continue
            host_rec = elements_by_id.get(dup.host_id_value)
            host_cat = (
                host_rec.category_name
                if host_rec is not None
                else (dup.host_category_override or u"<Host>")
            )
            issues.append(
                ValidationIssue(
                    issue_id=next_id_fn(),
                    rule_id=RULE_06_DUPLICATE_REL,
                    rule_name=u"Duplicate or Repeated Relationships",
                    element_id_value=rec.id_value,
                    element_category=rec.category_name,
                    element_family=rec.family_name,
                    element_type=rec.type_name,
                    host_id_value=dup.host_id_value,
                    host_category=host_cat,
                    severity=sev,
                    description=u"Redundant relationship record detected between Hosted ID {} and Host ID {} (deduplicated in Tree).".format(
                        rec.id_value, dup.host_id_value
                    ),
                    suggested_action=u"Audit custom constraints or duplicate joined/hosted references on this instance.",
                    level_name=rec.level_name,
                )
            )
        return issues

    def _check_07_unsupported_relationships(
        self, elements_by_id, cfg, next_id_fn
    ):
        issues = []
        sev = cfg.get_rule_severity(
            RULE_07_UNSUPPORTED_REL, SEVERITY_NOT_EVALUATED
        )

        for eid_val in sorted(elements_by_id.keys()):
            rec = elements_by_id[eid_val]
            if cfg.is_exception_ignored(eid_val):
                continue

            if rec.hosting_requirement in (HOSTING_UNKNOWN, HOSTING_INPLACE) or rec.unsupported_reason:
                reason = (
                    rec.unsupported_reason
                    or u"Element relationship model cannot be deterministically evaluated via Revit API."
                )
                issues.append(
                    ValidationIssue(
                        issue_id=next_id_fn(),
                        rule_id=RULE_07_UNSUPPORTED_REL,
                        rule_name=u"Unsupported Relationship",
                        element_id_value=rec.id_value,
                        element_category=rec.category_name,
                        element_family=rec.family_name,
                        element_type=rec.type_name,
                        host_id_value=-1,
                        host_category=u"<Not Evaluated>",
                        severity=sev,
                        description=reason,
                        suggested_action=u"Review manually in Revit if custom or in-place hosting behavior is required.",
                        level_name=rec.level_name,
                    )
                )
        return issues


def orec_or_cat(edge):
    return edge.host_category_override or u""
