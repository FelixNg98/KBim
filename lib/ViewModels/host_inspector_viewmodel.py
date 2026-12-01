# -*- coding: utf-8 -*-
"""MVVM ViewModel coordinating Host Inspector V3 state, filters, charts, validation, and export."""

import datetime
import io
import json
import os

try:
    from Models.host_relationship_models import (
        ANALYSIS_SCOPE_OPTIONS,
        SCOPE_ENTIRE_PROJECT,
        AnalysisSessionSnapshot,
        DashboardChartBarItem,
    )
    from Models.host_validation_models import (
        ALL_SEVERITIES,
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_SORT_RANK,
        SEVERITY_WARNING,
        HostValidationConfig,
    )
    from Service.host_consistency_service import HostConsistencyService
    from Service.host_navigation_service import HostNavigationService
    from Service.host_orphan_service import HostOrphanService
    from Service.host_relationship_service import HostRelationshipService
    from Service.host_report_exporter import HostReportExporter
    from Service.host_validation_service import HostValidationService
    from Service.revit_compat import to_text
    from Utils.host_inspector_logger import HostInspectorLogger
except ImportError:
    from lib.Models.host_relationship_models import (
        ANALYSIS_SCOPE_OPTIONS,
        SCOPE_ENTIRE_PROJECT,
        AnalysisSessionSnapshot,
        DashboardChartBarItem,
    )
    from lib.Models.host_validation_models import (
        ALL_SEVERITIES,
        SEVERITY_ERROR,
        SEVERITY_INFO,
        SEVERITY_NOT_EVALUATED,
        SEVERITY_SORT_RANK,
        SEVERITY_WARNING,
        HostValidationConfig,
    )
    from lib.Service.host_consistency_service import HostConsistencyService
    from lib.Service.host_navigation_service import HostNavigationService
    from lib.Service.host_orphan_service import HostOrphanService
    from lib.Service.host_relationship_service import HostRelationshipService
    from lib.Service.host_report_exporter import HostReportExporter
    from lib.Service.host_validation_service import HostValidationService
    from lib.Service.revit_compat import to_text
    from lib.Utils.host_inspector_logger import HostInspectorLogger


FILTER_ALL = u"All"

ISSUE_GROUP_OPTIONS = [
    u"None",
    u"Severity",
    u"RuleId",
    u"Category",
    u"HostCategory",
]

ISSUE_SORT_OPTIONS = [
    u"Severity",
    u"Rule ID",
    u"Element ID",
    u"Category",
    u"Family",
    u"Host Category",
]

SEVERITY_COLORS = {
    SEVERITY_ERROR: u"#DC2626",
    SEVERITY_WARNING: u"#D97706",
    SEVERITY_INFO: u"#2563EB",
    SEVERITY_NOT_EVALUATED: u"#64748B",
}


class CategoryFilterOption(object):
    """Bindable checkbox item in the left-panel Category Filter list."""

    def __init__(self, category_name, is_checked=True):
        self.category_name = to_text(category_name)
        self.is_checked = bool(is_checked)

    @property
    def CategoryName(self):
        return self.category_name

    @property
    def IsChecked(self):
        return self.is_checked

    @IsChecked.setter
    def IsChecked(self, val):
        self.is_checked = bool(val)


class ExpectedHostRuleRow(object):
    """Bindable row for viewing/editing expected Host Categories per Hosted Category."""

    def __init__(self, category_name, allowed_hosts):
        self.category_name = to_text(category_name)
        self.allowed_hosts_csv = u", ".join(to_text(c) for c in allowed_hosts)

    @property
    def CategoryName(self):
        return self.category_name

    @property
    def AllowedHostsText(self):
        return self.allowed_hosts_csv

    @AllowedHostsText.setter
    def AllowedHostsText(self, val):
        self.allowed_hosts_csv = to_text(val)


class HostInspectorViewModel(object):
    """Presentation state and orchestration layer for Host Inspector V3."""

    def __init__(self, doc=None, uidoc=None, db_module=None, logger=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = db_module
        self.logger = logger or HostInspectorLogger()

        self.config = HostValidationConfig()
        self.relationship_service = HostRelationshipService(
            doc=doc, uidoc=uidoc, db_module=db_module, logger=self.logger
        )
        self.orphan_service = HostOrphanService(logger=self.logger)
        self.consistency_service = HostConsistencyService(logger=self.logger)
        self.validation_service = HostValidationService(logger=self.logger)
        self.exporter = HostReportExporter(logger=self.logger)
        self.navigation_service = HostNavigationService(
            doc=doc, uidoc=uidoc, db_module=db_module, logger=self.logger
        )

        # Left-panel configuration state
        self.scope_mode = SCOPE_ENTIRE_PROJECT
        self.category_options = []
        self.is_dark_theme = False

        # Session & progress state
        self.snapshot = AnalysisSessionSnapshot(
            document_title=self.document_title,
            scope_mode=self.scope_mode,
        )
        self.is_analyzing = False
        self._cancel_requested = False
        self.progress_percent = 0
        self.status_message = u"Ready. Click 'Run QA/QC Analysis' to inspect Host relationships."
        self.error_banner_message = u""

        # Tab 1: Dashboard filters & chart series
        self.dashboard_search_text = u""
        self.dashboard_severity_filter = FILTER_ALL
        self.dashboard_rule_filter = FILTER_ALL
        self.dashboard_category_filter = FILTER_ALL
        self.dashboard_sort_by = u"Severity"
        self.dashboard_group_by = u"None"
        self.filtered_dashboard_issues = []

        self.severity_chart_items = []
        self.category_chart_items = []
        self.rule_chart_items = []
        self.host_dist_chart_items = []

        # Tab 2: Relationship Tree filters & selection
        self.tree_search_text = u""
        self.tree_category_filter = FILTER_ALL
        self.tree_direct_only = False
        self.filtered_tree_roots = []
        self.selected_tree_node = None

        # Tab 3: Host Validation rule rows
        self.expected_host_rows = []
        self.validation_search_text = u""
        self.validation_rule_filter = FILTER_ALL
        self.filtered_validation_issues = []

        # Tab 4: Orphaned Elements filters
        self.orphan_search_text = u""
        self.orphan_category_filter = FILTER_ALL
        self.orphan_severity_filter = FILTER_ALL
        self.filtered_orphan_records = []

        # Tab 5: Consistency Check filters
        self.consistency_search_text = u""
        self.consistency_status_filter = FILTER_ALL
        self.consistency_only_inconsistent = False
        self.filtered_consistency_records = []

        self._load_persisted_config_if_exists()
        self._rebuild_expected_host_rows()

    @property
    def document_title(self):
        if self.doc is None:
            return u"No Active Document"
        try:
            return to_text(getattr(self.doc, "Title", u"")) or u"Untitled Project"
        except Exception:
            return u"Untitled Project"

    @property
    def scope_options(self):
        return list(ANALYSIS_SCOPE_OPTIONS)

    def bind_document(self, doc, uidoc):
        if doc is not self.doc or uidoc is not self.uidoc:
            self.doc = doc
            self.uidoc = uidoc
            self.relationship_service = HostRelationshipService(
                doc=doc, uidoc=uidoc, db_module=self.db, logger=self.logger
            )
            self.navigation_service.bind(doc, uidoc)

    def initialize_categories(self):
        """Populate available model categories for the left-panel filter checklist."""
        cats = self.relationship_service.collect_available_model_categories()
        self.category_options = [CategoryFilterOption(c, is_checked=True) for c in cats]
        return self.category_options

    def request_cancel(self):
        self._cancel_requested = True
        self.status_message = u"Cancelling analysis..."

    def _sync_selected_categories_to_config(self):
        if not self.category_options:
            self.config.selected_categories = set()
            return
        checked = [opt.category_name for opt in self.category_options if opt.is_checked]
        if len(checked) == len(self.category_options):
            # All checked -> no filter overhead
            self.config.selected_categories = set()
        else:
            self.config.selected_categories = set(checked)

    def run_analysis(self, progress_callback=None):
        """Execute full read-only Host Inspector V3 QA/QC analysis in valid Revit context."""
        self.is_analyzing = True
        self._cancel_requested = False
        self.error_banner_message = u""
        self.progress_percent = 0
        self._sync_selected_categories_to_config()

        # If user unchecked every single category, warn cleanly
        if self.category_options and not any(o.is_checked for o in self.category_options):
            self.is_analyzing = False
            self.status_message = u"Select at least one Category filter before running analysis."
            return self.snapshot

        def _report_progress(pct, msg):
            self.progress_percent = int(pct)
            self.status_message = to_text(msg)
            if progress_callback is not None:
                progress_callback(self.progress_percent, self.status_message)

        def _is_cancelled():
            return bool(self._cancel_requested)

        try:
            self.logger.log_analysis_start(
                doc_title=self.document_title,
                scope_mode=self.scope_mode,
                category_filter_count=len(self.config.selected_categories),
            )
            _report_progress(2, u"Starting Host–Hosted relationship collection...")

            rel_data = self.relationship_service.collect_relationships(
                scope_mode=self.scope_mode,
                config=self.config,
                progress_callback=_report_progress,
                cancel_check=_is_cancelled,
            )

            if rel_data["was_cancelled"]:
                self.snapshot = AnalysisSessionSnapshot(
                    document_title=self.document_title,
                    analysis_timestamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    scope_mode=self.scope_mode,
                    was_cancelled=True,
                    duration_ms=rel_data["duration_ms"],
                )
                self.logger.log_analysis_complete(
                    0, 0, 0, rel_data["duration_ms"], cancelled=True
                )
                self._refresh_all_derived_views()
                self.progress_percent = 0
                self.status_message = u"Analysis cancelled safely. No model changes were made."
                return self.snapshot

            elements_by_id = rel_data["elements_by_id"]
            edges = rel_data["edges"]
            duplicate_edges = rel_data["duplicate_edges_detected"]
            rel_rows = rel_data["relationship_rows"]
            tree_roots = rel_data["tree_roots"]

            _report_progress(88, u"Detecting orphaned & unassociated hosted elements...")
            orphan_records = self.orphan_service.detect_orphans(elements_by_id, edges)

            _report_progress(92, u"Evaluating Host consistency across peer groups...")
            consistency_records, consistency_groups = (
                self.consistency_service.evaluate_consistency(
                    elements_by_id=elements_by_id,
                    edges=edges,
                    config=self.config,
                )
            )

            _report_progress(96, u"Running configurable QA/QC validation rules (CHK-01..07)...")
            issues = self.validation_service.validate_all(
                elements_by_id=elements_by_id,
                edges=edges,
                duplicate_edges_detected=duplicate_edges,
                orphan_records=orphan_records,
                consistency_records=consistency_records,
                config=self.config,
            )

            now_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.snapshot = AnalysisSessionSnapshot(
                document_title=self.document_title,
                analysis_timestamp=now_ts,
                scope_mode=self.scope_mode,
                elements_by_id=elements_by_id,
                edges=edges,
                duplicate_edges_detected=duplicate_edges,
                relationship_rows=rel_rows,
                tree_roots=tree_roots,
                issues=issues,
                orphan_records=orphan_records,
                consistency_records=consistency_records,
                consistency_groups=consistency_groups,
                was_cancelled=False,
                duration_ms=rel_data["duration_ms"],
            )

            self.logger.log_analysis_complete(
                total_elements=self.snapshot.TotalElementsAnalyzed,
                total_relationships=self.snapshot.TotalRelationships,
                total_issues=len(issues),
                duration_ms=rel_data["duration_ms"],
                cancelled=False,
            )

            self._refresh_all_derived_views()
            _report_progress(
                100,
                u"Analysis complete: {} elements, {} relationships, {} Errors, {} Warnings ({:.0f} ms).".format(
                    self.snapshot.TotalElementsAnalyzed,
                    self.snapshot.TotalRelationships,
                    self.snapshot.TotalErrors,
                    self.snapshot.TotalWarnings,
                    rel_data["duration_ms"],
                ),
            )
            return self.snapshot
        except Exception as ex:
            self.logger.log_exception(u"Analysis", u"QA/QC analysis failed.", ex)
            self.error_banner_message = to_text(ex)
            self.status_message = u"Analysis failed: {}".format(to_text(ex))
            return self.snapshot
        finally:
            self.is_analyzing = False

    def re_evaluate_rules_in_memory(self):
        """Re-run Orphan, Consistency, and Validation engines on cached elements without touching Revit API."""
        if not self.snapshot or not self.snapshot.elements_by_id:
            return
        self._apply_expected_host_rows_to_config()

        elements_by_id = self.snapshot.elements_by_id
        edges = self.snapshot.edges
        dup_edges = self.snapshot.duplicate_edges_detected

        tree_roots = self.relationship_service.build_relationship_tree(
            elements_by_id=elements_by_id,
            edges=edges,
            include_dependencies=self.config.include_general_dependencies,
        )
        orphan_records = self.orphan_service.detect_orphans(elements_by_id, edges)
        consistency_records, consistency_groups = (
            self.consistency_service.evaluate_consistency(
                elements_by_id=elements_by_id,
                edges=edges,
                config=self.config,
            )
        )
        issues = self.validation_service.validate_all(
            elements_by_id=elements_by_id,
            edges=edges,
            duplicate_edges_detected=dup_edges,
            orphan_records=orphan_records,
            consistency_records=consistency_records,
            config=self.config,
        )

        self.snapshot = AnalysisSessionSnapshot(
            document_title=self.snapshot.document_title,
            analysis_timestamp=self.snapshot.analysis_timestamp,
            scope_mode=self.snapshot.scope_mode,
            elements_by_id=elements_by_id,
            edges=edges,
            duplicate_edges_detected=dup_edges,
            relationship_rows=self.snapshot.relationship_rows,
            tree_roots=tree_roots,
            issues=issues,
            orphan_records=orphan_records,
            consistency_records=consistency_records,
            consistency_groups=consistency_groups,
            was_cancelled=False,
            duration_ms=self.snapshot.duration_ms,
        )
        self._refresh_all_derived_views()
        self.status_message = u"Re-evaluated rules: {} Errors, {} Warnings, {} Info, {} Not Evaluated.".format(
            self.snapshot.TotalErrors,
            self.snapshot.TotalWarnings,
            self.snapshot.TotalInfo,
            self.snapshot.TotalNotEvaluated,
        )

    def _refresh_all_derived_views(self):
        self._build_dashboard_charts()
        self.apply_dashboard_filters()
        self.apply_tree_filters()
        self.apply_validation_tab_filters()
        self.apply_orphan_filters()
        self.apply_consistency_filters()

    def _build_dashboard_charts(self):
        issues = self.snapshot.issues if self.snapshot else []
        edges = self.snapshot.edges if self.snapshot else []
        elements_by_id = self.snapshot.elements_by_id if self.snapshot else {}
        total_issues = max(len(issues), 1)

        # 1. Issues by Severity
        sev_counts = dict((s, 0) for s in ALL_SEVERITIES)
        for iss in issues:
            sev_counts[iss.severity] = sev_counts.get(iss.severity, 0) + 1
        self.severity_chart_items = [
            DashboardChartBarItem(
                label=sev,
                count=sev_counts.get(sev, 0),
                total=total_issues,
                accent_hex=SEVERITY_COLORS.get(sev, u"#64748B"),
            )
            for sev in ALL_SEVERITIES
        ]

        # 2. Issues by Category (Top 6)
        cat_counts = {}
        for iss in issues:
            cat_counts[iss.element_category] = (
                cat_counts.get(iss.element_category, 0) + 1
            )
        top_cats = sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        self.category_chart_items = [
            DashboardChartBarItem(label=k, count=v, total=total_issues, accent_hex=u"#3B82F6")
            for k, v in top_cats
        ]

        # 3. Issues by Validation Rule
        rule_counts = {}
        for r in self.config.ordered_rules:
            rule_counts[u"{} {}".format(r.rule_id, r.name)] = 0
        rule_label_by_id = dict(
            (r.rule_id, u"{} {}".format(r.rule_id, r.name))
            for r in self.config.ordered_rules
        )
        for iss in issues:
            lbl = rule_label_by_id.get(iss.rule_id, iss.rule_id)
            rule_counts[lbl] = rule_counts.get(lbl, 0) + 1
        self.rule_chart_items = [
            DashboardChartBarItem(
                label=rule_label_by_id[r.rule_id],
                count=rule_counts[rule_label_by_id[r.rule_id]],
                total=total_issues,
                accent_hex=u"#6366F1",
            )
            for r in self.config.ordered_rules
        ]

        # 4. Host Relationship Distribution (by Host Category)
        host_cat_counts = {}
        for edge in edges:
            if not edge.is_direct_host:
                key = u"[Dependency] {}".format(edge.relationship_type)
            else:
                hrec = elements_by_id.get(edge.host_id_value)
                hcat = (
                    hrec.category_name
                    if hrec is not None
                    else (edge.host_category_override or u"<Unresolved>")
                )
                key = u"Host: {}".format(hcat)
            host_cat_counts[key] = host_cat_counts.get(key, 0) + 1
        total_edges = max(len(edges), 1)
        top_hosts = sorted(host_cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
        self.host_dist_chart_items = [
            DashboardChartBarItem(label=k, count=v, total=total_edges, accent_hex=u"#0D9488")
            for k, v in top_hosts
        ]

    # ------------------------------------------------------------------
    # Filtering & Sorting across Views
    # ------------------------------------------------------------------

    def get_distinct_issue_categories(self):
        cats = sorted(set(i.element_category for i in self.snapshot.issues))
        return [FILTER_ALL] + cats

    def get_distinct_orphan_categories(self):
        cats = sorted(set(o.category_name for o in self.snapshot.orphan_records))
        return [FILTER_ALL] + cats

    def get_distinct_tree_categories(self):
        cats = sorted(set(r.category_name for r in self.snapshot.elements_by_id.values()))
        return [FILTER_ALL] + cats

    def get_rule_filter_options(self):
        return [FILTER_ALL] + [r.rule_id for r in self.config.ordered_rules]

    def apply_dashboard_filters(self):
        q = to_text(self.dashboard_search_text).strip().lower()
        sev = self.dashboard_severity_filter
        rule = self.dashboard_rule_filter
        cat = self.dashboard_category_filter

        result = []
        for iss in self.snapshot.issues:
            if sev != FILTER_ALL and iss.severity != sev:
                continue
            if rule != FILTER_ALL and iss.rule_id != rule:
                continue
            if cat != FILTER_ALL and iss.element_category != cat:
                continue
            if q:
                hay = u" ".join(
                    [
                        iss.issue_id,
                        iss.rule_id,
                        iss.element_id_text,
                        iss.element_category,
                        iss.element_family,
                        iss.element_type,
                        iss.host_id_text,
                        iss.host_category,
                        iss.description,
                    ]
                ).lower()
                if q not in hay:
                    continue
            result.append(iss)

        sort_mode = self.dashboard_sort_by
        if sort_mode == u"Rule ID":
            result.sort(key=lambda x: (x.rule_id, x.SeverityRank, x.element_id_value))
        elif sort_mode == u"Element ID":
            result.sort(key=lambda x: x.element_id_value)
        elif sort_mode == u"Category":
            result.sort(key=lambda x: (x.element_category, x.SeverityRank, x.element_id_value))
        elif sort_mode == u"Family":
            result.sort(key=lambda x: (x.element_family, x.element_type, x.element_id_value))
        elif sort_mode == u"Host Category":
            result.sort(key=lambda x: (x.host_category, x.SeverityRank, x.element_id_value))
        else:
            result.sort(key=lambda x: (x.SeverityRank, x.rule_id, x.element_id_value))

        self.filtered_dashboard_issues = result
        return result

    def apply_tree_filters(self):
        self.filtered_tree_roots = self.relationship_service.filter_tree(
            roots=self.snapshot.tree_roots,
            search_text=self.tree_search_text,
            direct_only=self.tree_direct_only,
            category_filter=self.tree_category_filter,
        )
        return self.filtered_tree_roots

    def set_all_tree_expanded(self, expanded):
        def _walk(nodes):
            for n in nodes:
                n.is_expanded = bool(expanded)
                _walk(n.children)

        _walk(self.filtered_tree_roots)

    def apply_validation_tab_filters(self):
        q = to_text(self.validation_search_text).strip().lower()
        rule = self.validation_rule_filter
        res = []
        for iss in self.snapshot.issues:
            if rule != FILTER_ALL and iss.rule_id != rule:
                continue
            if q:
                hay = u"{} {} {} {} {} {}".format(
                    iss.rule_id,
                    iss.element_id_text,
                    iss.element_category,
                    iss.element_family,
                    iss.element_type,
                    iss.description,
                ).lower()
                if q not in hay:
                    continue
            res.append(iss)
        self.filtered_validation_issues = res
        return res

    def apply_orphan_filters(self):
        q = to_text(self.orphan_search_text).strip().lower()
        cat = self.orphan_category_filter
        sev = self.orphan_severity_filter
        res = []
        for orec in self.snapshot.orphan_records:
            if cat != FILTER_ALL and orec.category_name != cat:
                continue
            if sev != FILTER_ALL and orec.severity != sev:
                continue
            if q:
                hay = u"{} {} {} {} {} {}".format(
                    orec.element_id_text,
                    orec.category_name,
                    orec.family_name,
                    orec.type_name,
                    orec.orphan_status,
                    orec.evidence,
                ).lower()
                if q not in hay:
                    continue
            res.append(orec)
        self.filtered_orphan_records = res
        return res

    def apply_consistency_filters(self):
        q = to_text(self.consistency_search_text).strip().lower()
        st = self.consistency_status_filter
        res = []
        for crec in self.snapshot.consistency_records:
            if self.consistency_only_inconsistent and crec.status == u"Normal":
                continue
            if st != FILTER_ALL and crec.status != st:
                continue
            if q:
                hay = u"{} {} {} {} {} {} {}".format(
                    crec.group_label,
                    crec.element_id_text,
                    crec.category_name,
                    crec.family_name,
                    crec.type_name,
                    crec.host_category,
                    crec.status,
                ).lower()
                if q not in hay:
                    continue
            res.append(crec)
        self.filtered_consistency_records = res
        return res

    # ------------------------------------------------------------------
    # Rule Configuration & Exceptions Persistence
    # ------------------------------------------------------------------

    def _rebuild_expected_host_rows(self):
        self.expected_host_rows = [
            ExpectedHostRuleRow(cat, self.config.expected_host_categories[cat])
            for cat in sorted(self.config.expected_host_categories.keys())
        ]

    def _apply_expected_host_rows_to_config(self):
        for row in self.expected_host_rows:
            parts = [p.strip() for p in row.AllowedHostsText.split(u",") if p.strip()]
            self.config.set_expected_hosts_for_category(row.CategoryName, parts)

    def add_or_update_expected_host_rule(self, category_name, allowed_csv):
        cat = to_text(category_name).strip()
        if not cat:
            return
        parts = [p.strip() for p in to_text(allowed_csv).split(u",") if p.strip()]
        self.config.set_expected_hosts_for_category(cat, parts)
        self._rebuild_expected_host_rows()

    def ignore_consistency_pattern(self, consistency_rec):
        if consistency_rec is None:
            return
        self.config.add_ignored_exception(consistency_rec.pattern_key)
        self.save_persisted_config()
        self.re_evaluate_rules_in_memory()

    def ignore_element_id(self, element_id_val):
        if int(element_id_val) >= 0:
            self.config.add_ignored_exception(to_text(element_id_val))
            self.save_persisted_config()
            self.re_evaluate_rules_in_memory()

    def clear_all_ignored_exceptions(self):
        self.config.clear_ignored_exceptions()
        self.save_persisted_config()
        self.re_evaluate_rules_in_memory()

    @staticmethod
    def default_config_file_path():
        appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(appdata, "KTool", "host_inspector_v3_config.json")

    def save_persisted_config(self, file_path=None):
        target = file_path or self.default_config_file_path()
        try:
            self._apply_expected_host_rows_to_config()
            folder = os.path.dirname(target)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            with io.open(target, "w", encoding="utf-8") as fp:
                fp.write(to_text(json.dumps(self.config.to_dict(), indent=2, sort_keys=True)))
            self.logger.info(u"Config", u"Saved validation rule configuration.", target)
            return True
        except Exception as ex:
            self.logger.log_exception(u"Config", u"Could not save configuration.", ex)
            return False

    def load_config_from_file(self, file_path):
        try:
            with io.open(file_path, "r", encoding="utf-8") as fp:
                data = json.load(fp)
            self.config.load_from_dict(data)
            self._rebuild_expected_host_rows()
            self.logger.info(u"Config", u"Loaded validation rule configuration.", file_path)
            return True
        except Exception as ex:
            self.logger.log_exception(u"Config", u"Could not load configuration.", ex)
            return False

    def _load_persisted_config_if_exists(self):
        default_path = self.default_config_file_path()
        if os.path.isfile(default_path):
            self.load_config_from_file(default_path)

    # ------------------------------------------------------------------
    # Export Helpers
    # ------------------------------------------------------------------

    def get_checked_dashboard_issues(self):
        return [i for i in self.snapshot.issues if i.IsSelected]

    def export_report(self, file_path, fmt=u"XLSX", selected_only=False, selected_override=None):
        if fmt.upper() == u"CSV":
            res = self.exporter.export_csv_bundle(
                base_csv_path=file_path,
                snapshot=self.snapshot,
                selected_issues_only=selected_only,
                selected_issues_override=selected_override,
            )
        else:
            res = self.exporter.export_xlsx(
                file_path=file_path,
                snapshot=self.snapshot,
                selected_issues_only=selected_only,
                selected_issues_override=selected_override,
            )
        self.status_message = res.message
        if not res.success:
            self.error_banner_message = res.message
        return res
