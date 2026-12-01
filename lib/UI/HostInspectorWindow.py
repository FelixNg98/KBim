# -*- coding: utf-8 -*-
"""WPF Window controller binding host_inspector.xaml and reusable UserControls to HostInspectorViewModel."""

import datetime
import os

import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    Clipboard,
    MessageBox,
    MessageBoxButton,
    MessageBoxImage,
    Visibility,
)
from System.Windows.Data import CollectionViewSource, PropertyGroupDescription
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Threading import DispatcherFrame, DispatcherPriority
from Microsoft.Win32 import OpenFileDialog, SaveFileDialog

from pyrevit import forms

try:
    from Models.host_validation_models import (
        ALL_SEVERITIES,
        CONSISTENCY_IGNORED,
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_NORMAL,
        CONSISTENCY_WARNING,
    )
    from Service.revit_compat import to_text
    from UI.HostInspectorControls import (
        DistributionChartCard,
        SummaryMetricCard,
        brush_from_hex,
    )
    from ViewModels.host_inspector_viewmodel import (
        FILTER_ALL,
        ISSUE_GROUP_OPTIONS,
        ISSUE_SORT_OPTIONS,
    )
except ImportError:
    from lib.Models.host_validation_models import (
        ALL_SEVERITIES,
        CONSISTENCY_IGNORED,
        CONSISTENCY_INFO,
        CONSISTENCY_MISSING_HOST,
        CONSISTENCY_NORMAL,
        CONSISTENCY_WARNING,
    )
    from lib.Service.revit_compat import to_text
    from lib.UI.HostInspectorControls import (
        DistributionChartCard,
        SummaryMetricCard,
        brush_from_hex,
    )
    from lib.ViewModels.host_inspector_viewmodel import (
        FILTER_ALL,
        ISSUE_GROUP_OPTIONS,
        ISSUE_SORT_OPTIONS,
    )


NAV_OVERVIEW = u"overview"
NAV_TREE = u"tree"
NAV_VALIDATION = u"validation"
NAV_ORPHANS = u"orphans"
NAV_CONSISTENCY = u"consistency"
NAV_REPORTS = u"reports"


LIGHT_THEME_PALETTE = {
    "BgWindowBrush": "#F1F5F9",
    "BgSidebarBrush": "#FFFFFF",
    "BgSurfaceBrush": "#FFFFFF",
    "BgSubtleBrush": "#F8FAFC",
    "BorderMainBrush": "#CBD5E1",
    "TextPrimaryBrush": "#0F172A",
    "TextSecondaryBrush": "#334155",
    "TextMutedBrush": "#64748B",
    "NavActiveBgBrush": "#EFF6FF",
    "NavActiveFgBrush": "#1D4ED8",
}

DARK_THEME_PALETTE = {
    "BgWindowBrush": "#0F172A",
    "BgSidebarBrush": "#1E293B",
    "BgSurfaceBrush": "#1E293B",
    "BgSubtleBrush": "#0F172A",
    "BorderMainBrush": "#334155",
    "TextPrimaryBrush": "#F8FAFC",
    "TextSecondaryBrush": "#CBD5E1",
    "TextMutedBrush": "#94A3B8",
    "NavActiveBgBrush": "#1E3A8A",
    "NavActiveFgBrush": "#93C5FD",
}


class HostInspectorWindow(forms.WPFWindow):
    """Modeless/modal WPF QA/QC interface for Host Inspector V3."""

    def __init__(self, viewmodel, ext_handler=None, ext_event=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "host_inspector.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.vm = viewmodel
        self.ext_handler = ext_handler
        self.ext_event = ext_event
        self._suppress_events = False
        self._active_nav = NAV_OVERVIEW

        try:
            self.Icon = None
        except Exception:
            pass

        # Observable collections for WPF controls
        self._cat_filter_col = ObservableCollection[object]()
        self._dash_issues_col = ObservableCollection[object]()
        self._tree_roots_col = ObservableCollection[object]()
        self._rules_cfg_col = ObservableCollection[object]()
        self._expected_hosts_col = ObservableCollection[object]()
        self._val_findings_col = ObservableCollection[object]()
        self._orphan_col = ObservableCollection[object]()
        self._cons_groups_col = ObservableCollection[object]()
        self._cons_details_col = ObservableCollection[object]()
        self._log_col = ObservableCollection[object]()

        self._init_reusable_user_controls()
        self._bind_collections()
        self._init_static_dropdowns()
        self._wire_events()

        self.vm.initialize_categories()
        self._sync_category_checklist()
        self._sync_rules_config_grids()
        self._set_active_navigation(NAV_OVERVIEW)
        self._sync_all_views()

    def _init_reusable_user_controls(self):
        """Instantiate reusable SummaryMetricCard and DistributionChartCard UserControls."""
        self.card_total_elems = SummaryMetricCard(
            u"ELEMENTS ANALYZED", u"#2563EB", u"Cached model elements"
        )
        self.card_total_hosts = SummaryMetricCard(
            u"HOST ELEMENTS", u"#0D9488", u"Active parent Hosts"
        )
        self.card_total_hosted = SummaryMetricCard(
            u"HOSTED ELEMENTS", u"#4F46E5", u"With direct Host"
        )
        self.card_total_rels = SummaryMetricCard(
            u"RELATIONSHIPS", u"#0284C7", u"Direct & dependencies"
        )
        self.card_errors = SummaryMetricCard(
            u"ERRORS", u"#DC2626", u"Missing / invalid Host"
        )
        self.card_warnings = SummaryMetricCard(
            u"WARNINGS", u"#D97706", u"Unexpected / outlier"
        )
        self.card_not_eval = SummaryMetricCard(
            u"NOT EVALUATED", u"#64748B", u"In-place / unsupported"
        )

        for card in (
            self.card_total_elems,
            self.card_total_hosts,
            self.card_total_hosted,
            self.card_total_rels,
            self.card_errors,
            self.card_warnings,
            self.card_not_eval,
        ):
            self.SummaryCardsHostGrid.Children.Add(card.control)

        self.chart_severity = DistributionChartCard(u"Issues by Severity")
        self.chart_rules = DistributionChartCard(u"Issues by Validation Rule")
        self.chart_categories = DistributionChartCard(u"Issues by Category (Top)")
        self.chart_hosts = DistributionChartCard(u"Host Relationship Distribution")

        for chart in (
            self.chart_severity,
            self.chart_rules,
            self.chart_categories,
            self.chart_hosts,
        ):
            self.DashboardChartsHostGrid.Children.Add(chart.control)

    def _bind_collections(self):
        self.CategoryFilterItemsControl.ItemsSource = self._cat_filter_col
        self.DashboardIssuesGrid.ItemsSource = self._dash_issues_col
        self.RelationshipTreeControl.ItemsSource = self._tree_roots_col
        self.ValidationRulesConfigGrid.ItemsSource = self._rules_cfg_col
        self.ExpectedHostsGrid.ItemsSource = self._expected_hosts_col
        self.ValidationFindingsGrid.ItemsSource = self._val_findings_col
        self.OrphanDataGrid.ItemsSource = self._orphan_col
        self.ConsistencyGroupsGrid.ItemsSource = self._cons_groups_col
        self.ConsistencyDetailsGrid.ItemsSource = self._cons_details_col
        self.SessionLogGrid.ItemsSource = self._log_col

    def _init_static_dropdowns(self):
        self._suppress_events = True
        try:
            self.ScopeComboBox.ItemsSource = self.vm.scope_options
            self.ScopeComboBox.SelectedIndex = 0

            sev_opts = [FILTER_ALL] + list(ALL_SEVERITIES)
            self.DashSeverityCombo.ItemsSource = sev_opts
            self.DashSeverityCombo.SelectedIndex = 0

            rule_opts = self.vm.get_rule_filter_options()
            self.DashRuleCombo.ItemsSource = rule_opts
            self.DashRuleCombo.SelectedIndex = 0

            self.DashCategoryCombo.ItemsSource = [FILTER_ALL]
            self.DashCategoryCombo.SelectedIndex = 0

            self.DashSortCombo.ItemsSource = list(ISSUE_SORT_OPTIONS)
            self.DashSortCombo.SelectedIndex = 0

            self.DashGroupCombo.ItemsSource = list(ISSUE_GROUP_OPTIONS)
            self.DashGroupCombo.SelectedIndex = 0

            self.TreeCategoryCombo.ItemsSource = [FILTER_ALL]
            self.TreeCategoryCombo.SelectedIndex = 0

            self.ValRuleFilterCombo.ItemsSource = rule_opts
            self.ValRuleFilterCombo.SelectedIndex = 0

            self.OrphanCategoryCombo.ItemsSource = [FILTER_ALL]
            self.OrphanCategoryCombo.SelectedIndex = 0
            self.OrphanSeverityCombo.ItemsSource = sev_opts
            self.OrphanSeverityCombo.SelectedIndex = 0

            cons_statuses = [
                FILTER_ALL,
                CONSISTENCY_WARNING,
                CONSISTENCY_MISSING_HOST,
                CONSISTENCY_NORMAL,
                CONSISTENCY_INFO,
                CONSISTENCY_IGNORED,
            ]
            self.ConsStatusCombo.ItemsSource = cons_statuses
            self.ConsStatusCombo.SelectedIndex = 0
        finally:
            self._suppress_events = False

    def _wire_events(self):
        # Sidebar Navigation & Theme
        self.ThemeToggleButton.Click += self._on_theme_toggle_clicked
        self.NavOverviewButton.Click += lambda s, e: self._set_active_navigation(NAV_OVERVIEW)
        self.NavTreeButton.Click += lambda s, e: self._set_active_navigation(NAV_TREE)
        self.NavValidationButton.Click += lambda s, e: self._set_active_navigation(NAV_VALIDATION)
        self.NavOrphanButton.Click += lambda s, e: self._set_active_navigation(NAV_ORPHANS)
        self.NavConsistencyButton.Click += lambda s, e: self._set_active_navigation(NAV_CONSISTENCY)
        self.NavReportsButton.Click += lambda s, e: self._set_active_navigation(NAV_REPORTS)

        # Analysis Config & Category Filter Buttons
        self.ScopeComboBox.SelectionChanged += self._on_scope_changed
        self.IncludeDepsCheckBox.Checked += self._on_include_deps_changed
        self.IncludeDepsCheckBox.Unchecked += self._on_include_deps_changed
        self.RunAnalysisButton.Click += self._on_run_analysis_clicked
        self.CancelAnalysisButton.Click += self._on_cancel_analysis_clicked
        self.QuickSelectHostButton.Click += self._on_quick_select_host_clicked
        self.CatSelectAllButton.Click += lambda s, e: self._set_all_categories_checked(True)
        self.CatSelectNoneButton.Click += lambda s, e: self._set_all_categories_checked(False)
        self.CatRefreshButton.Click += self._on_reload_categories_clicked

        # Tab 1: Overview Dashboard
        self.DashSearchBox.TextChanged += self._on_dashboard_filter_changed
        self.DashSeverityCombo.SelectionChanged += self._on_dashboard_filter_changed
        self.DashRuleCombo.SelectionChanged += self._on_dashboard_filter_changed
        self.DashCategoryCombo.SelectionChanged += self._on_dashboard_filter_changed
        self.DashSortCombo.SelectionChanged += self._on_dashboard_filter_changed
        self.DashGroupCombo.SelectionChanged += self._on_dashboard_group_changed
        self.DashCheckAllButton.Click += lambda s, e: self._set_shown_issues_checked(True)
        self.DashUncheckAllButton.Click += lambda s, e: self._set_shown_issues_checked(False)
        self.DashSelectRevitButton.Click += self._on_dash_select_revit_clicked
        self.DashZoomRevitButton.Click += self._on_dash_zoom_revit_clicked
        self.DashCopyIdButton.Click += self._on_dash_copy_id_clicked
        self.DashExportSelectedXlsxButton.Click += lambda s, e: self._prompt_and_export(u"XLSX", selected_only=True)
        self.DashExportSelectedCsvButton.Click += lambda s, e: self._prompt_and_export(u"CSV", selected_only=True)

        # Tab 2: Relationship Tree
        self.TreeSearchBox.TextChanged += self._on_tree_filter_changed
        self.TreeCategoryCombo.SelectionChanged += self._on_tree_filter_changed
        self.TreeDirectOnlyCheckBox.Checked += self._on_tree_filter_changed
        self.TreeDirectOnlyCheckBox.Unchecked += self._on_tree_filter_changed
        self.TreeExpandAllButton.Click += lambda s, e: self._expand_collapse_tree(True)
        self.TreeCollapseAllButton.Click += lambda s, e: self._expand_collapse_tree(False)
        self.RelationshipTreeControl.SelectedItemChanged += self._on_tree_selected_item_changed
        self.TreeSelectInRevitButton.Click += self._on_tree_select_node_clicked
        self.TreeZoomInRevitButton.Click += self._on_tree_zoom_node_clicked
        self.TreeSelectParentButton.Click += self._on_tree_select_parent_clicked
        self.TreeSelectChildrenButton.Click += self._on_tree_select_children_clicked
        self.TreeCopyIdButton.Click += self._on_tree_copy_id_clicked

        # Tab 3: Host Validation
        self.RevalidateRulesButton.Click += self._on_revalidate_clicked
        self.SaveRulesConfigButton.Click += self._on_save_rules_config_clicked
        self.AddExpectedHostRuleButton.Click += self._on_add_expected_host_rule_clicked
        self.ValSearchBox.TextChanged += self._on_val_filter_changed
        self.ValRuleFilterCombo.SelectionChanged += self._on_val_filter_changed
        self.ValSelectRevitButton.Click += lambda s, e: self._navigate_from_grid(self.ValidationFindingsGrid, zoom=False)
        self.ValZoomRevitButton.Click += lambda s, e: self._navigate_from_grid(self.ValidationFindingsGrid, zoom=True)
        self.ValIgnoreElementButton.Click += self._on_val_ignore_element_clicked

        # Tab 4: Orphaned Elements
        self.OrphanSearchBox.TextChanged += self._on_orphan_filter_changed
        self.OrphanCategoryCombo.SelectionChanged += self._on_orphan_filter_changed
        self.OrphanSeverityCombo.SelectionChanged += self._on_orphan_filter_changed
        self.OrphanSelectRevitButton.Click += lambda s, e: self._navigate_from_grid(self.OrphanDataGrid, zoom=False)
        self.OrphanZoomRevitButton.Click += lambda s, e: self._navigate_from_grid(self.OrphanDataGrid, zoom=True)
        self.OrphanCopyIdButton.Click += lambda s, e: self._copy_ids_from_grid(self.OrphanDataGrid)

        # Tab 5: Consistency Check
        self.ConsApplyCriteriaButton.Click += self._on_cons_apply_criteria_clicked
        self.ConsResetExceptionsButton.Click += self._on_cons_reset_exceptions_clicked
        self.ConsistencyGroupsGrid.SelectionChanged += self._on_cons_group_selected
        self.ConsSearchBox.TextChanged += self._on_cons_filter_changed
        self.ConsStatusCombo.SelectionChanged += self._on_cons_filter_changed
        self.ConsOnlyOutliersCheck.Checked += self._on_cons_filter_changed
        self.ConsOnlyOutliersCheck.Unchecked += self._on_cons_filter_changed
        self.ConsIgnorePatternButton.Click += self._on_cons_ignore_pattern_clicked
        self.ConsSelectRevitButton.Click += lambda s, e: self._navigate_from_grid(self.ConsistencyDetailsGrid, zoom=False)
        self.ConsZoomRevitButton.Click += lambda s, e: self._navigate_from_grid(self.ConsistencyDetailsGrid, zoom=True)

        # Tab 6: Reports & Logs
        self.ExportFullXlsxButton.Click += lambda s, e: self._prompt_and_export(
            u"XLSX", selected_only=bool(self.ReportSelectedOnlyCheckBox.IsChecked)
        )
        self.ExportFullCsvButton.Click += lambda s, e: self._prompt_and_export(
            u"CSV", selected_only=bool(self.ReportSelectedOnlyCheckBox.IsChecked)
        )
        self.ExportConfigJsonButton.Click += self._on_export_config_json_clicked
        self.ImportConfigJsonButton.Click += self._on_import_config_json_clicked
        self.CopyLogButton.Click += self._on_copy_log_clicked
        self.ClearLogButton.Click += self._on_clear_log_clicked

    # ------------------------------------------------------------------
    # Window Lifecycle, Theme, and Safe Revit API Execution
    # ------------------------------------------------------------------

    def is_open(self):
        try:
            return bool(self.IsLoaded and self.IsVisible)
        except Exception:
            return False

    def show_modeless(self):
        """Show modelessly owned by the main Revit window."""
        try:
            helper = WindowInteropHelper(self)
            helper.Owner = (
                System.Diagnostics.Process.GetCurrentProcess().MainWindowHandle
            )
        except Exception:
            pass
        self.Show()

    def _pump_ui_events(self):
        """Pump WPF Dispatcher queue so ProgressBar and Cancel clicks stay responsive during Revit API calls."""
        try:
            frame = DispatcherFrame()

            def _exit_frame(f):
                f.Continue = False
                return None

            self.Dispatcher.BeginInvoke(
                DispatcherPriority.Background,
                System.Windows.Threading.DispatcherOperationCallback(_exit_frame),
                frame,
            )
            System.Windows.Threading.Dispatcher.PushFrame(frame)
        except Exception:
            pass

    def _run_revit_action(self, callback):
        """Execute callback inside Revit's valid ExternalEvent API context when modeless."""
        if self.ext_event is not None and self.ext_handler is not None:

            def _wrapped(uiapp):
                uidoc = getattr(uiapp, "ActiveUIDocument", None)
                doc = uidoc.Document if uidoc is not None else None
                if doc is not None and uidoc is not None:
                    self.vm.bind_document(doc, uidoc)
                callback()

            def _on_err(err_msg):
                self.vm.error_banner_message = to_text(err_msg)
                self.vm.status_message = u"Revit API error: {}".format(err_msg)
                self._sync_bottom_bar()

            self.ext_handler.queue(_wrapped, on_error=_on_err)
            self.ext_event.Raise()
        else:
            callback()

    def _on_theme_toggle_clicked(self, sender, args):
        self.vm.is_dark_theme = not self.vm.is_dark_theme
        palette = (
            DARK_THEME_PALETTE if self.vm.is_dark_theme else LIGHT_THEME_PALETTE
        )
        for res_key, hex_val in palette.items():
            self.Resources[res_key] = brush_from_hex(hex_val)
        self.ThemeToggleButton.Content = (
            u"Light" if self.vm.is_dark_theme else u"Dark"
        )
        self._set_active_navigation(self._active_nav)

    def _set_active_navigation(self, nav_key):
        self._active_nav = nav_key
        panel_map = [
            (NAV_OVERVIEW, self.OverviewViewPanel, self.NavOverviewButton),
            (NAV_TREE, self.RelationshipTreeViewPanel, self.NavTreeButton),
            (NAV_VALIDATION, self.ValidationViewPanel, self.NavValidationButton),
            (NAV_ORPHANS, self.OrphanViewPanel, self.NavOrphanButton),
            (NAV_CONSISTENCY, self.ConsistencyViewPanel, self.NavConsistencyButton),
            (NAV_REPORTS, self.ReportsViewPanel, self.NavReportsButton),
        ]

        active_bg = self.Resources["NavActiveBgBrush"]
        active_fg = self.Resources["NavActiveFgBrush"]
        idle_bg = self.Resources["BgSidebarBrush"]
        idle_fg = self.Resources["TextSecondaryBrush"]
        border_brush = self.Resources["BorderMainBrush"]

        for key, panel, btn in panel_map:
            is_curr = key == nav_key
            panel.Visibility = Visibility.Visible if is_curr else Visibility.Collapsed
            btn.Background = active_bg if is_curr else idle_bg
            btn.Foreground = active_fg if is_curr else idle_fg
            btn.BorderBrush = active_fg if is_curr else border_brush

        if nav_key == NAV_REPORTS:
            self._sync_log_grid()

    # ------------------------------------------------------------------
    # Synchronization of UI Panels
    # ------------------------------------------------------------------

    def _sync_category_checklist(self):
        self._cat_filter_col.Clear()
        for opt in self.vm.category_options:
            self._cat_filter_col.Add(opt)

    def _sync_rules_config_grids(self):
        self._rules_cfg_col.Clear()
        for r in self.vm.config.ordered_rules:
            self._rules_cfg_col.Add(r)

        self._expected_hosts_col.Clear()
        for row in self.vm.expected_host_rows:
            self._expected_hosts_col.Add(row)

    def _sync_dynamic_category_dropdowns(self):
        self._suppress_events = True
        try:
            self.DashCategoryCombo.ItemsSource = self.vm.get_distinct_issue_categories()
            self.DashCategoryCombo.SelectedIndex = 0
            self.vm.dashboard_category_filter = FILTER_ALL

            self.TreeCategoryCombo.ItemsSource = self.vm.get_distinct_tree_categories()
            self.TreeCategoryCombo.SelectedIndex = 0
            self.vm.tree_category_filter = FILTER_ALL

            self.OrphanCategoryCombo.ItemsSource = self.vm.get_distinct_orphan_categories()
            self.OrphanCategoryCombo.SelectedIndex = 0
            self.vm.orphan_category_filter = FILTER_ALL
        finally:
            self._suppress_events = False

    def _sync_all_views(self):
        snap = self.vm.snapshot

        # 1. Summary Metric UserControls
        self.card_total_elems.update(
            snap.TotalElementsAnalyzed, u"Scope: {}".format(snap.scope_mode)
        )
        self.card_total_hosts.update(snap.TotalHostElements, u"Parent Host elements")
        self.card_total_hosted.update(snap.TotalHostedElements, u"Direct Hosted children")
        self.card_total_rels.update(
            snap.TotalRelationships,
            u"{} Direct | {} Dep".format(
                snap.TotalDirectRelationships, snap.TotalDependencyRelationships
            ),
        )
        self.card_errors.update(snap.TotalErrors, u"Critical QA/QC issues")
        self.card_warnings.update(snap.TotalWarnings, u"Review recommended")
        self.card_not_eval.update(snap.TotalNotEvaluated, u"In-place / unsupported")

        # 2. Distribution Chart UserControls
        self.chart_severity.set_items(
            self.vm.severity_chart_items,
            u"{} total issues".format(len(snap.issues)),
        )
        self.chart_rules.set_items(self.vm.rule_chart_items, u"Checks 01–07")
        self.chart_categories.set_items(self.vm.category_chart_items, u"By element category")
        self.chart_hosts.set_items(
            self.vm.host_dist_chart_items,
            u"{} edges".format(snap.TotalRelationships),
        )

        # 3. Grids & Trees
        self._sync_dashboard_grid()
        self._sync_tree_view()
        self._sync_validation_findings_grid()
        self._sync_orphan_grid()
        self._sync_consistency_grids()
        self._sync_log_grid()
        self._sync_bottom_bar()

    def _sync_dashboard_grid(self):
        self._dash_issues_col.Clear()
        for iss in self.vm.filtered_dashboard_issues:
            self._dash_issues_col.Add(iss)
        self._apply_dashboard_grouping()
        self.DashIssueCountText.Text = u"Showing {} of {} Issue(s)".format(
            len(self.vm.filtered_dashboard_issues), len(self.vm.snapshot.issues)
        )

    def _apply_dashboard_grouping(self):
        try:
            view = CollectionViewSource.GetDefaultView(self._dash_issues_col)
            if view is not None:
                view.GroupDescriptions.Clear()
                grp = self.vm.dashboard_group_by
                if grp and grp != u"None":
                    view.GroupDescriptions.Add(PropertyGroupDescription(grp))
        except Exception:
            pass

    def _sync_tree_view(self):
        self._tree_roots_col.Clear()
        for node in self.vm.filtered_tree_roots:
            self._tree_roots_col.Add(node)
        self._sync_selected_tree_node_details(None)

    def _sync_selected_tree_node_details(self, node):
        self.vm.selected_tree_node = node
        if node is None or node.element_record is None:
            self.NodeDetailTitleText.Text = u"Select a Host or Hosted node in the tree"
            self.NodeIdText.Text = u"-"
            self.NodeCategoryText.Text = u"-"
            self.NodeFamilyText.Text = u"-"
            self.NodeTypeText.Text = u"-"
            self.NodeLevelText.Text = u"-"
            self.NodeRelationText.Text = u"-"
            self.NodeHostingReqText.Text = u"-"
            self.NodeChildrenCountText.Text = u"-"
            return

        rec = node.element_record
        self.NodeDetailTitleText.Text = rec.DisplayTitle
        self.NodeIdText.Text = rec.ElementIdText
        self.NodeCategoryText.Text = rec.category_name
        self.NodeFamilyText.Text = rec.family_name
        self.NodeTypeText.Text = rec.type_name
        self.NodeLevelText.Text = rec.level_name
        self.NodeRelationText.Text = u"{} ({})".format(
            node.relationship_type,
            u"Direct Host" if node.is_direct_host else u"General Dependency",
        )
        self.NodeHostingReqText.Text = rec.hosting_requirement
        self.NodeChildrenCountText.Text = to_text(node.ChildCount)

    def _sync_validation_findings_grid(self):
        self._val_findings_col.Clear()
        for iss in self.vm.filtered_validation_issues:
            self._val_findings_col.Add(iss)

    def _sync_orphan_grid(self):
        self._orphan_col.Clear()
        for orec in self.vm.filtered_orphan_records:
            self._orphan_col.Add(orec)

    def _sync_consistency_grids(self):
        self._cons_groups_col.Clear()
        for grp in self.vm.snapshot.consistency_groups:
            self._cons_groups_col.Add(grp)

        self._cons_details_col.Clear()
        for crec in self.vm.filtered_consistency_records:
            self._cons_details_col.Add(crec)

    def _sync_log_grid(self):
        self._log_col.Clear()
        for entry in reversed(self.vm.logger.entries):
            self._log_col.Add(entry)

    def _sync_bottom_bar(self):
        self.AnalysisProgressBar.Value = float(self.vm.progress_percent)
        self.DocStatusText.Text = u"Document: {}".format(self.vm.document_title)
        self.StatusMessageText.Text = self.vm.status_message
        err = self.vm.error_banner_message or self.vm.logger.latest_error_message
        self.ErrorStatusText.Text = u"Error: {}".format(err) if err else u""

    # ------------------------------------------------------------------
    # Event Handlers — Analysis & Sidebar
    # ------------------------------------------------------------------

    def _on_scope_changed(self, sender, args):
        if self._suppress_events:
            return
        sel = self.ScopeComboBox.SelectedItem
        if sel:
            self.vm.scope_mode = to_text(sel)

    def _on_include_deps_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.config.include_general_dependencies = bool(
            self.IncludeDepsCheckBox.IsChecked
        )
        if self.vm.snapshot.elements_by_id:
            self.vm.re_evaluate_rules_in_memory()
            self._sync_all_views()

    def _set_all_categories_checked(self, checked):
        for opt in self.vm.category_options:
            opt.IsChecked = bool(checked)
        self._sync_category_checklist()

    def _on_reload_categories_clicked(self, sender, args):
        def _act():
            self.vm.initialize_categories()
            self._sync_category_checklist()
            self.vm.status_message = u"Reloaded {} model categories.".format(
                len(self.vm.category_options)
            )
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_run_analysis_clicked(self, sender, args):
        if self.vm.is_analyzing:
            return

        def _execute_analysis():
            self.RunAnalysisButton.IsEnabled = False
            self.CancelAnalysisButton.IsEnabled = True
            try:
                def _on_progress(pct, msg):
                    self.AnalysisProgressBar.Value = float(pct)
                    self.StatusMessageText.Text = msg
                    self._pump_ui_events()

                self.vm.run_analysis(progress_callback=_on_progress)
                self._sync_dynamic_category_dropdowns()
                self._sync_all_views()
            finally:
                self.RunAnalysisButton.IsEnabled = True
                self.CancelAnalysisButton.IsEnabled = False
                self._sync_bottom_bar()

        self._run_revit_action(_execute_analysis)

    def _on_cancel_analysis_clicked(self, sender, args):
        self.vm.request_cancel()
        self._sync_bottom_bar()

    def _on_quick_select_host_clicked(self, sender, args):
        def _act():
            lines, msg = self.vm.navigation_service.select_hosts_of_current_selection()
            self.vm.status_message = msg
            if lines:
                self.vm.logger.info(u"QuickSelectHost", msg, u" | ".join(lines[:10]))
            self._sync_log_grid()
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    # ------------------------------------------------------------------
    # Event Handlers — Overview Dashboard
    # ------------------------------------------------------------------

    def _on_dashboard_filter_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.dashboard_search_text = to_text(self.DashSearchBox.Text)
        self.vm.dashboard_severity_filter = to_text(
            self.DashSeverityCombo.SelectedItem or FILTER_ALL
        )
        self.vm.dashboard_rule_filter = to_text(
            self.DashRuleCombo.SelectedItem or FILTER_ALL
        )
        self.vm.dashboard_category_filter = to_text(
            self.DashCategoryCombo.SelectedItem or FILTER_ALL
        )
        self.vm.dashboard_sort_by = to_text(
            self.DashSortCombo.SelectedItem or u"Severity"
        )
        self.vm.apply_dashboard_filters()
        self._sync_dashboard_grid()

    def _on_dashboard_group_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.dashboard_group_by = to_text(
            self.DashGroupCombo.SelectedItem or u"None"
        )
        self._apply_dashboard_grouping()

    def _set_shown_issues_checked(self, checked):
        for iss in self.vm.filtered_dashboard_issues:
            iss.IsSelected = bool(checked)
        self._sync_dashboard_grid()

    def _get_target_dashboard_issues(self):
        checked = [i for i in self.vm.filtered_dashboard_issues if i.IsSelected]
        if checked:
            return checked
        selected_rows = list(self.DashboardIssuesGrid.SelectedItems or [])
        return [r for r in selected_rows if hasattr(r, "element_id_value")]

    def _on_dash_select_revit_clicked(self, sender, args):
        targets = self._get_target_dashboard_issues()
        id_vals = [t.element_id_value for t in targets if t.element_id_value >= 0]
        if not id_vals:
            self.vm.status_message = u"Select or check at least one issue row first."
            self._sync_bottom_bar()
            return

        def _act():
            cnt = self.vm.navigation_service.select_elements(id_vals)
            self.vm.status_message = u"Selected {} element(s) in Revit.".format(cnt)
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_dash_zoom_revit_clicked(self, sender, args):
        targets = self._get_target_dashboard_issues()
        id_vals = [t.element_id_value for t in targets if t.element_id_value >= 0]
        if not id_vals:
            self.vm.status_message = u"Select or check at least one issue row first."
            self._sync_bottom_bar()
            return

        def _act():
            cnt = self.vm.navigation_service.zoom_to_elements(id_vals)
            self.vm.status_message = u"Zoomed to {} element(s) in Revit.".format(cnt)
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_dash_copy_id_clicked(self, sender, args):
        targets = self._get_target_dashboard_issues()
        id_strs = [t.ElementId for t in targets if t.ElementId]
        self._copy_text_to_clipboard(u", ".join(id_strs))

    # ------------------------------------------------------------------
    # Event Handlers — Relationship Tree
    # ------------------------------------------------------------------

    def _on_tree_filter_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.tree_search_text = to_text(self.TreeSearchBox.Text)
        self.vm.tree_category_filter = to_text(
            self.TreeCategoryCombo.SelectedItem or FILTER_ALL
        )
        self.vm.tree_direct_only = bool(self.TreeDirectOnlyCheckBox.IsChecked)
        self.vm.apply_tree_filters()
        self._sync_tree_view()

    def _expand_collapse_tree(self, expanded):
        self.vm.set_all_tree_expanded(expanded)
        # Rebind collection so TreeViewItem containers refresh IsExpanded state
        roots = list(self.vm.filtered_tree_roots)
        self._tree_roots_col.Clear()
        for r in roots:
            self._tree_roots_col.Add(r)

    def _on_tree_selected_item_changed(self, sender, args):
        node = self.RelationshipTreeControl.SelectedItem
        self._sync_selected_tree_node_details(node)

    def _on_tree_select_node_clicked(self, sender, args):
        node = self.vm.selected_tree_node
        if node is None or node.ElementIdValue < 0:
            return

        def _act():
            cnt = self.vm.navigation_service.select_elements([node.ElementIdValue])
            self.vm.status_message = u"Highlighted Element ID {} in Revit ({} matched).".format(
                node.ElementIdValue, cnt
            )
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_tree_zoom_node_clicked(self, sender, args):
        node = self.vm.selected_tree_node
        if node is None or node.ElementIdValue < 0:
            return

        def _act():
            self.vm.navigation_service.zoom_to_elements([node.ElementIdValue])
            self.vm.status_message = u"Zoomed to Element ID {} in Revit.".format(
                node.ElementIdValue
            )
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_tree_select_parent_clicked(self, sender, args):
        node = self.vm.selected_tree_node
        if node is None or node.parent_node is None:
            self.vm.status_message = u"Selected node is already a top-level Root Host."
            self._sync_bottom_bar()
            return

        parent = node.parent_node
        self._sync_selected_tree_node_details(parent)

        def _act():
            self.vm.navigation_service.zoom_to_elements([parent.ElementIdValue])
            self.vm.status_message = u"Navigated to Parent Host ID {} ({}).".format(
                parent.ElementIdValue, parent.CategoryName
            )
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_tree_select_children_clicked(self, sender, args):
        node = self.vm.selected_tree_node
        if node is None or not node.children:
            self.vm.status_message = u"Selected node has no Hosted child elements."
            self._sync_bottom_bar()
            return

        child_ids = [c.ElementIdValue for c in node.children if c.ElementIdValue >= 0]

        def _act():
            cnt = self.vm.navigation_service.select_elements(child_ids)
            self.vm.status_message = u"Selected {} Hosted child element(s) of Host ID {}.".format(
                cnt, node.ElementIdValue
            )
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _on_tree_copy_id_clicked(self, sender, args):
        node = self.vm.selected_tree_node
        if node is not None and node.ElementIdText:
            self._copy_text_to_clipboard(node.ElementIdText)

    # ------------------------------------------------------------------
    # Event Handlers — Validation, Orphans, Consistency, Reports
    # ------------------------------------------------------------------

    def _on_revalidate_clicked(self, sender, args):
        self.vm.re_evaluate_rules_in_memory()
        self._sync_all_views()

    def _on_save_rules_config_clicked(self, sender, args):
        ok = self.vm.save_persisted_config()
        self.vm.status_message = (
            u"Saved validation rule configuration."
            if ok
            else u"Failed to save configuration."
        )
        self._sync_bottom_bar()

    def _on_add_expected_host_rule_clicked(self, sender, args):
        cat = to_text(self.NewRuleCatTextBox.Text).strip()
        hosts = to_text(self.NewRuleHostsTextBox.Text).strip()
        if not cat:
            return
        self.vm.add_or_update_expected_host_rule(cat, hosts)
        self._sync_rules_config_grids()
        self.vm.re_evaluate_rules_in_memory()
        self._sync_all_views()

    def _on_val_filter_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.validation_search_text = to_text(self.ValSearchBox.Text)
        self.vm.validation_rule_filter = to_text(
            self.ValRuleFilterCombo.SelectedItem or FILTER_ALL
        )
        self.vm.apply_validation_tab_filters()
        self._sync_validation_findings_grid()

    def _on_val_ignore_element_clicked(self, sender, args):
        sel = self.ValidationFindingsGrid.SelectedItem
        if sel is not None and hasattr(sel, "element_id_value"):
            self.vm.ignore_element_id(sel.element_id_value)
            self._sync_all_views()

    def _on_orphan_filter_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.orphan_search_text = to_text(self.OrphanSearchBox.Text)
        self.vm.orphan_category_filter = to_text(
            self.OrphanCategoryCombo.SelectedItem or FILTER_ALL
        )
        self.vm.orphan_severity_filter = to_text(
            self.OrphanSeverityCombo.SelectedItem or FILTER_ALL
        )
        self.vm.apply_orphan_filters()
        self._sync_orphan_grid()

    def _on_cons_apply_criteria_clicked(self, sender, args):
        cc = self.vm.config.consistency_criteria
        cc.group_by_category = bool(self.ConsByCatCheck.IsChecked)
        cc.group_by_family = bool(self.ConsByFamilyCheck.IsChecked)
        cc.group_by_type = bool(self.ConsByTypeCheck.IsChecked)
        cc.group_by_level = bool(self.ConsByLevelCheck.IsChecked)
        cc.group_by_model_group = bool(self.ConsByGroupCheck.IsChecked)
        cc.flag_missing_host_in_hosted_group = bool(self.ConsFlagMissingCheck.IsChecked)
        self.vm.re_evaluate_rules_in_memory()
        self._sync_all_views()

    def _on_cons_reset_exceptions_clicked(self, sender, args):
        self.vm.clear_all_ignored_exceptions()
        self._sync_all_views()

    def _on_cons_group_selected(self, sender, args):
        grp = self.ConsistencyGroupsGrid.SelectedItem
        if grp is not None and hasattr(grp, "GroupLabel"):
            self.ConsSearchBox.Text = grp.GroupLabel

    def _on_cons_filter_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.consistency_search_text = to_text(self.ConsSearchBox.Text)
        self.vm.consistency_status_filter = to_text(
            self.ConsStatusCombo.SelectedItem or FILTER_ALL
        )
        self.vm.consistency_only_inconsistent = bool(
            self.ConsOnlyOutliersCheck.IsChecked
        )
        self.vm.apply_consistency_filters()
        self._cons_details_col.Clear()
        for crec in self.vm.filtered_consistency_records:
            self._cons_details_col.Add(crec)

    def _on_cons_ignore_pattern_clicked(self, sender, args):
        sel = self.ConsistencyDetailsGrid.SelectedItem
        if sel is not None:
            self.vm.ignore_consistency_pattern(sel)
            self._sync_all_views()

    def _navigate_from_grid(self, grid, zoom=False):
        items = list(grid.SelectedItems or [])
        id_vals = [
            it.element_id_value
            for it in items
            if hasattr(it, "element_id_value") and it.element_id_value >= 0
        ]
        if not id_vals:
            self.vm.status_message = u"Select one or more rows in the table first."
            self._sync_bottom_bar()
            return

        def _act():
            if zoom:
                cnt = self.vm.navigation_service.zoom_to_elements(id_vals)
                self.vm.status_message = u"Zoomed to {} element(s) in Revit.".format(cnt)
            else:
                cnt = self.vm.navigation_service.select_elements(id_vals)
                self.vm.status_message = u"Selected {} element(s) in Revit.".format(cnt)
            self._sync_bottom_bar()

        self._run_revit_action(_act)

    def _copy_ids_from_grid(self, grid):
        items = list(grid.SelectedItems or [])
        ids = [it.ElementId for it in items if hasattr(it, "ElementId") and it.ElementId]
        self._copy_text_to_clipboard(u", ".join(ids))

    def _copy_text_to_clipboard(self, txt):
        if not txt:
            return
        try:
            Clipboard.SetText(to_text(txt))
            self.vm.status_message = u"Copied to clipboard: {}".format(txt[:80])
            self._sync_bottom_bar()
        except Exception:
            pass

    def _prompt_and_export(self, fmt, selected_only=False):
        selected_override = None
        if selected_only:
            checked = self.vm.get_checked_dashboard_issues()
            if not checked:
                checked = self._get_target_dashboard_issues()
            if not checked:
                MessageBox.Show(
                    u"No issues are checked or selected. Check one or more rows in the Dashboard Issue Table, or export all results.",
                    u"Host Inspector V3 — Export",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information,
                )
                return
            selected_override = checked

        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        dlg = SaveFileDialog()
        if fmt.upper() == u"CSV":
            dlg.Filter = u"CSV UTF-8 Report (*.csv)|*.csv"
            dlg.DefaultExt = u".csv"
            dlg.FileName = u"HostInspectorV3_QAQC_{}.csv".format(ts)
        else:
            dlg.Filter = u"Excel Workbook (*.xlsx)|*.xlsx"
            dlg.DefaultExt = u".xlsx"
            dlg.FileName = u"HostInspectorV3_QAQC_{}.xlsx".format(ts)

        if dlg.ShowDialog():
            res = self.vm.export_report(
                file_path=dlg.FileName,
                fmt=fmt,
                selected_only=selected_only,
                selected_override=selected_override,
            )
            self._sync_log_grid()
            self._sync_bottom_bar()
            if res.success:
                MessageBox.Show(
                    res.message,
                    u"Host Inspector V3 — Export Complete",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information,
                )
            else:
                MessageBox.Show(
                    res.message,
                    u"Host Inspector V3 — Export Error",
                    MessageBoxButton.OK,
                    MessageBoxImage.Error,
                )

    def _on_export_config_json_clicked(self, sender, args):
        dlg = SaveFileDialog()
        dlg.Filter = u"JSON Configuration (*.json)|*.json"
        dlg.DefaultExt = u".json"
        dlg.FileName = u"host_inspector_v3_rules.json"
        if dlg.ShowDialog():
            self.vm.save_persisted_config(dlg.FileName)
            self._sync_log_grid()
            self._sync_bottom_bar()

    def _on_import_config_json_clicked(self, sender, args):
        dlg = OpenFileDialog()
        dlg.Filter = u"JSON Configuration (*.json)|*.json"
        if dlg.ShowDialog():
            if self.vm.load_config_from_file(dlg.FileName):
                self._sync_rules_config_grids()
                self.vm.re_evaluate_rules_in_memory()
                self._sync_all_views()

    def _on_copy_log_clicked(self, sender, args):
        self._copy_text_to_clipboard(self.vm.logger.format_all_text())

    def _on_clear_log_clicked(self, sender, args):
        self.vm.logger.clear()
        self.vm.error_banner_message = u""
        self._sync_log_grid()
        self._sync_bottom_bar()
