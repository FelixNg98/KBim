# -*- coding: utf-8 -*-
"""WPF UI and ExternalEventHandler for Why Not Here?"""

import traceback
from collections import deque

import clr
clr.AddReference("System")
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

import System
from System.Windows import (
    Clipboard,
    CornerRadius,
    FontWeights,
    HorizontalAlignment,
    Thickness,
    TextWrapping,
    Visibility,
)
from System.Windows.Controls import (
    Border,
    Button,
    Dock,
    DockPanel,
    Orientation,
    StackPanel,
    TextBlock,
    TextBox,
)
from System.Windows.Input import Cursors, Key
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import Brushes

from Autodesk.Revit.UI import IExternalEventHandler
from pyrevit import forms, script

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text

try:
    from WhyNotHere.diagnostics import (
        analyze_visibility,
        format_report_markdown,
        merge_results_with_fixed_history,
    )
    from WhyNotHere.fixes import (
        UNDO_ACTIONS,
        apply_all_safe_fixes,
        apply_single_fix,
    )
    from WhyNotHere.models import (
        ACTION_LABELS,
        AnalysisReport,
        REQUIRED_RESOURCE_KEYS,
        TOOL_NAME,
        WhyNotHereRequest,
    )
    from WhyNotHere.revit_utils import (
        collect_target_views,
        get_active_uidoc,
        get_element_by_id_target,
        get_selected_single_element_target,
        ids_are_equal,
        is_valid_object,
        is_valid_target,
        open_and_zoom_target_view,
        pick_host_element_target,
        pick_linked_element_target,
        view_can_be_target,
    )
except ImportError:
    from lib.WhyNotHere.diagnostics import (
        analyze_visibility,
        format_report_markdown,
        merge_results_with_fixed_history,
    )
    from lib.WhyNotHere.fixes import (
        UNDO_ACTIONS,
        apply_all_safe_fixes,
        apply_single_fix,
    )
    from lib.WhyNotHere.models import (
        ACTION_LABELS,
        AnalysisReport,
        REQUIRED_RESOURCE_KEYS,
        TOOL_NAME,
        WhyNotHereRequest,
    )
    from lib.WhyNotHere.revit_utils import (
        collect_target_views,
        get_active_uidoc,
        get_element_by_id_target,
        get_selected_single_element_target,
        ids_are_equal,
        is_valid_object,
        is_valid_target,
        open_and_zoom_target_view,
        pick_host_element_target,
        pick_linked_element_target,
        view_can_be_target,
    )

logger = script.get_logger()


class WhyNotHereExternalHandler(IExternalEventHandler):
    __namespace__ = "KTool.WhyNotHere"

    ANALYZE = "analyze"
    FIX = "fix"
    FIX_ALL = "fix_all"
    UNDO = "undo"
    PICK_HOST = "pick_host"
    PICK_LINKED = "pick_linked"
    USE_SELECTION = "use_selection"
    FIND_BY_ID = "find_by_id"
    REFRESH_VIEWS = "refresh_views"
    OPEN_VIEW = "open_view"

    def __init__(self, state_dict):
        self._queue = deque()
        self._state = state_dict
        self.window = None
        self.ui_dispatcher = None
        self.is_closed = False

    def enqueue(self, request):
        if self.is_closed:
            return
        self._queue.append(request)

    def clear(self):
        try:
            while self._queue:
                self._queue.popleft()
        except Exception:
            pass

    def Execute(self, uiapp):
        while self._queue:
            request = self._queue.popleft()
            self._execute_request(uiapp, request)

    def _execute_request(self, uiapp, request):
        if self.window is None:
            return

        try:
            active_uidoc = get_active_uidoc(uiapp)
            if active_uidoc is not None:
                self.window.uidoc = active_uidoc

            revit_doc = self.window.revit_doc
            if not is_valid_object(revit_doc):
                self._done(
                    request,
                    u"The associated Revit document was closed. Please reopen Why Not Here? from the active document.",
                    True,
                    None
                )
                return

            if request.action == self.REFRESH_VIEWS:
                views = collect_target_views(self.window.uidoc, revit_doc)
                self._done(
                    request,
                    u"Refreshed {0} graphical view(s).".format(len(views)),
                    False,
                    {"target_views": views}
                )

            elif request.action == self.ANALYZE:
                report = analyze_visibility(
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view
                )
                self._done(
                    request,
                    u"Analysis complete. Make manual Revit changes if needed, then click Recheck (F5).",
                    False,
                    {"report": report}
                )

            elif request.action == self.FIX:
                fixed_result = apply_single_fix(
                    self.window.uidoc,
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view,
                    request.result,
                    activate=True
                )
                report = analyze_visibility(
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view
                )
                self._done(
                    request,
                    u"Fix applied. Rechecked visibility conditions.",
                    False,
                    {
                        "fixed_results": [fixed_result],
                        "report": report,
                    }
                )

            elif request.action == self.FIX_ALL:
                fixed_items = apply_all_safe_fixes(
                    self.window.uidoc,
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view,
                    request.data or []
                )
                report = analyze_visibility(
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view
                )
                self._done(
                    request,
                    u"Applied {0} safe fix(es) in one undoable group. Rechecked visibility.".format(len(fixed_items)),
                    False,
                    {
                        "fixed_results": fixed_items,
                        "report": report,
                    }
                )

            elif request.action == self.UNDO:
                undone_key = request.result.check_key if request.result else None
                if request.result is not None:
                    undo_func = UNDO_ACTIONS.get(request.result.action_name)
                    if undo_func:
                        undo_func(
                            self.window.uidoc,
                            revit_doc,
                            self.window.element_target,
                            self.window.target_view,
                            request.result
                        )
                report = analyze_visibility(
                    revit_doc,
                    self.window.element_target,
                    self.window.target_view
                )
                self._done(
                    request,
                    u"Undo applied. Rechecked visibility conditions.",
                    False,
                    {
                        "undone_key": undone_key,
                        "report": report,
                    }
                )

            elif request.action == self.PICK_HOST:
                picked = pick_host_element_target(self.window.uidoc, exit_on_cancel=False)
                views = collect_target_views(self.window.uidoc, revit_doc)
                if picked is None:
                    self._done(request, u"Element pick canceled.", False, {"picked_target": None, "target_views": views})
                else:
                    self._done(request, u"Selected host element.", False, {"picked_target": picked, "target_views": views})

            elif request.action == self.PICK_LINKED:
                picked = pick_linked_element_target(self.window.uidoc)
                views = collect_target_views(self.window.uidoc, revit_doc)
                if picked is None:
                    self._done(request, u"Linked element pick canceled.", False, {"picked_target": None, "target_views": views})
                else:
                    self._done(request, u"Selected linked element.", False, {"picked_target": picked, "target_views": views})

            elif request.action == self.USE_SELECTION:
                selected = get_selected_single_element_target(self.window.uidoc)
                views = collect_target_views(self.window.uidoc, revit_doc)
                if selected is None:
                    self._done(
                        request,
                        u"Select exactly one host element in Revit first, then click Use Selection.",
                        True,
                        {"picked_target": None, "target_views": views}
                    )
                else:
                    self._done(
                        request,
                        u"Loaded element from current Revit selection.",
                        False,
                        {"picked_target": selected, "target_views": views}
                    )

            elif request.action == self.FIND_BY_ID:
                target, err_msg = get_element_by_id_target(revit_doc, request.data)
                if target is None:
                    self._done(request, err_msg, True, {"picked_target": None})
                else:
                    views = collect_target_views(self.window.uidoc, revit_doc)
                    self._done(
                        request,
                        u"Loaded element ID {0}.".format(target.id_value),
                        False,
                        {"picked_target": target, "target_views": views}
                    )

            elif request.action == self.OPEN_VIEW:
                open_and_zoom_target_view(
                    self.window.uidoc,
                    self.window.target_view,
                    self.window.element_target,
                    select_element=True
                )
                vname = to_text(getattr(self.window.target_view, "Name", u"target view"))
                self._done(
                    request,
                    u"Opened target view '{0}' and zoomed to element.".format(vname),
                    False,
                    None
                )

        except Exception as err:
            logger.error("External event failed in {0}: {1}".format(TOOL_NAME, err))
            logger.debug(traceback.format_exc())
            self._done(request, u"Action failed: {0}".format(to_text(err)), True, None)

    def _done(self, request, msg, is_error=False, payload=None):
        if self.is_closed or not request.callback:
            return

        def call_callback():
            try:
                request.callback(request.action, msg, is_error, payload)
            except Exception as err:
                logger.error("Callback failed in {0}: {1}".format(TOOL_NAME, err))
                logger.debug(traceback.format_exc())

        try:
            if self.ui_dispatcher:
                self.ui_dispatcher.BeginInvoke(System.Action(call_callback))
            else:
                call_callback()
        except Exception:
            pass

    def GetName(self):
        return "Why Not Here External Event"


class WhyNotHereWindow(forms.WPFWindow):
    def __init__(self, uidoc, revit_doc, element_target, initial_views, xaml_file, external_event, external_handler, state_dict):
        self.uidoc = uidoc
        self.revit_doc = revit_doc
        self.element_target = element_target
        self.target_views = list(initial_views or [])
        self.target_view = None
        self.target_view_name = u""
        self.template_name = u""
        self.actual_visibility = None
        self.results = []
        self.fixed_history = {}
        self.external_event = external_event
        self.external_handler = external_handler
        self._state = state_dict
        self.external_handler.window = self

        forms.WPFWindow.__init__(self, xaml_file)
        self._use_revit_default_window_icon()
        self.external_handler.ui_dispatcher = self.Dispatcher
        self._validate_theme_resources()
        self._cache_resources()
        self._wire_events()
        self._load_initial_state()

    def _use_revit_default_window_icon(self):
        try:
            self.Icon = None
        except Exception:
            pass

    def _validate_theme_resources(self):
        missing = []
        for key in REQUIRED_RESOURCE_KEYS:
            try:
                self.FindResource(key)
            except Exception:
                missing.append(key)
        if missing:
            forms.alert(
                "Missing WPF theme resource(s):\n\n{0}".format(", ".join(missing)),
                exitscript=True
            )

    def _cache_resources(self):
        self.brush_text = self.FindResource("Brush.Text")
        self.brush_subtext = self.FindResource("Brush.Subtext")
        self.brush_border = self.FindResource("Brush.Border")
        self.brush_surface = self.FindResource("Brush.Surface")
        self.brush_accent = self.FindResource("Brush.Accent")
        self.brush_success = self.FindResource("Brush.Success")
        self.brush_warning = self.FindResource("Brush.Warning")
        self.brush_danger = self.FindResource("Brush.Danger")
        self.brush_blocker_surface = self.FindResource("Brush.BlockerSurface")
        self.brush_blocker_border = self.FindResource("Brush.BlockerBorder")
        self.brush_success_surface = self.FindResource("Brush.SuccessSurface")
        self.brush_success_border = self.FindResource("Brush.SuccessBorder")
        self.brush_possible_surface = self.FindResource("Brush.PossibleSurface")
        self.brush_possible_border = self.FindResource("Brush.PossibleBorder")
        self.brush_info_surface = self.FindResource("Brush.InfoSurface")
        self.brush_info_border = self.FindResource("Brush.InfoBorder")
        self.style_primary = self.FindResource("Button.Primary")
        self.style_secondary = self.FindResource("Button.Secondary")

    def _wire_events(self):
        self.BtnPickElement.Click += self.on_pick_element_clicked
        self.BtnPickLinked.Click += self.on_pick_linked_clicked
        self.BtnUseSelection.Click += self.on_use_selection_clicked
        self.BtnFindId.Click += self.on_find_id_clicked
        self.TxtElementId.KeyDown += self.on_element_id_keydown
        self.BtnRefreshViews.Click += self.on_refresh_views_clicked
        self.BtnClearSearch.Click += self.on_clear_search_clicked
        self.ChkOpenViewsOnly.Checked += self.on_filter_changed
        self.ChkOpenViewsOnly.Unchecked += self.on_filter_changed
        self.BtnFixAll.Click += self.on_fix_all_clicked
        self.BtnCopyReport.Click += self.on_copy_report_clicked
        self.BtnBack.Click += self.on_back_clicked
        self.BtnOpenView.Click += self.on_open_view_clicked
        self.BtnCancel.Click += self.on_close_clicked
        self.BtnAnalyze.Click += self.on_analyze_clicked
        self.BtnRecheck.Click += self.on_recheck_clicked
        self.BtnClose.Click += self.on_close_clicked
        self.Closed += self.on_window_closed
        self.PreviewKeyDown += self.on_window_preview_keydown
        self.TxtSearch.TextChanged += self.on_filter_changed
        self.TxtSearch.KeyDown += self.on_view_picker_keydown
        self.ComboViewType.SelectionChanged += self.on_filter_changed
        self.ListViews.SelectionChanged += self.on_view_selected
        self.ListViews.MouseDoubleClick += self.on_view_double_clicked
        self.ListViews.KeyDown += self.on_view_picker_keydown
        self.BtnPossibleToggle.Click += self.on_possible_toggle_clicked
        self.BtnPassedToggle.Click += self.on_passed_toggle_clicked

    def _load_initial_state(self):
        self._refresh_element_header()
        self.PanelHeaderTarget.Visibility = Visibility.Collapsed
        self.TxtHeaderTargetView.Text = ""

        self.ComboViewType.Items.Clear()
        for label in ["All", "Plans", "Sections & Elevations", "Details & Callouts", "3D"]:
            self.ComboViewType.Items.Add(label)
        self.ComboViewType.SelectedIndex = 0

        self.filter_view_list()
        self.update_target_summary()
        self.update_analyze_enabled()

        if self.element_target is None:
            self.set_status(u"Click 'Pick Element', 'Pick Linked', 'Use Selection', or enter an Element ID to begin.")
        else:
            self.set_status(u"Element loaded from selection. Choose a target view and click Analyze.")

    def _refresh_element_header(self):
        if self.element_target is not None:
            self.TxtElementTitle.Text = self.element_target.display_title
            self.TxtElementSubtitle.Text = self.element_target.display_subtitle
            self.TxtElementId.Text = to_text(self.element_target.id_value)
        else:
            self.TxtElementTitle.Text = u"No element selected"
            self.TxtElementSubtitle.Text = u"Click 'Pick Element', 'Pick Linked', 'Use Selection', or enter an Element ID below."

    def set_element_target(self, new_target, auto_reanalyze=False, refreshed_views=None):
        self.element_target = new_target
        self.fixed_history = {}
        self._refresh_element_header()
        if refreshed_views is not None:
            self.target_views = list(refreshed_views)
            self.filter_view_list()
        self.update_analyze_enabled()

        if auto_reanalyze and self.ResultsPanel.Visibility == Visibility.Visible and self.has_valid_inputs():
            self.queue_request(WhyNotHereExternalHandler.ANALYZE)
        elif self.element_target is not None:
            self.set_status(u"Element loaded ({0}). Choose a target view and click Analyze.".format(self.element_target.display_title))

    def set_status(self, message):
        self.TxtStatus.Text = to_text(message)

    def set_busy(self, is_busy):
        self.BtnPickElement.IsEnabled = not is_busy
        self.BtnPickLinked.IsEnabled = not is_busy
        self.BtnUseSelection.IsEnabled = not is_busy
        self.BtnFindId.IsEnabled = not is_busy
        self.TxtElementId.IsEnabled = not is_busy
        self.BtnRefreshViews.IsEnabled = not is_busy
        self.BtnAnalyze.IsEnabled = False if is_busy else self.has_valid_inputs()
        self.BtnRecheck.IsEnabled = not is_busy
        self.BtnOpenView.IsEnabled = not is_busy
        self.BtnFixAll.IsEnabled = not is_busy
        self.BtnCopyReport.IsEnabled = not is_busy
        self.BtnClose.IsEnabled = not is_busy
        self.BtnCancel.IsEnabled = not is_busy
        self.BtnBack.IsEnabled = not is_busy
        self.PanelConfirmed.IsEnabled = not is_busy
        self.PanelPossibleItems.IsEnabled = not is_busy
        self.Cursor = Cursors.Wait if is_busy else None

    def has_valid_inputs(self):
        return (
            is_valid_target(self.element_target)
            and self.target_view is not None
            and view_can_be_target(self.target_view)
        )

    def update_analyze_enabled(self):
        self.BtnAnalyze.IsEnabled = self.has_valid_inputs()

    def update_target_summary(self):
        if self.target_view is not None:
            self.TxtTargetSummary.Text = u"Selected view: {0}".format(self.target_view_name)
        else:
            self.TxtTargetSummary.Text = u"Selected view: none"

    def filter_view_list(self):
        query = to_text(self.TxtSearch.Text).strip().lower()
        type_filter = to_text(self.ComboViewType.SelectedItem) if self.ComboViewType.SelectedItem else u"All"
        open_only = bool(self.ChkOpenViewsOnly.IsChecked)
        prev_view_id_val = None
        if self.ListViews.SelectedItem is not None:
            prev_view_id_val = getattr(self.ListViews.SelectedItem, "view_id_value", None)

        self.ListViews.Items.Clear()
        matched_index = -1
        for choice in self.target_views:
            if open_only and not choice.is_open:
                continue
            if type_filter != u"All" and choice.type_group != type_filter:
                continue
            if query and query not in choice.search_blob:
                continue
            idx = self.ListViews.Items.Add(choice)
            if prev_view_id_val is not None and choice.view_id_value == prev_view_id_val:
                matched_index = idx

        count = self.ListViews.Items.Count
        self.TxtViewMatchCount.Text = u"{0} view{1}".format(count, u"" if count == 1 else u"s")

        if matched_index >= 0:
            self.ListViews.SelectedIndex = matched_index
        elif count > 0:
            self.ListViews.SelectedIndex = 0
        else:
            self.target_view = None
            self.target_view_name = u""

        selected = self.ListViews.SelectedItem
        if selected is not None:
            self.target_view = selected.view
            self.target_view_name = selected.view_name
        else:
            self.target_view = None
            self.target_view_name = u""
        self.update_target_summary()
        self.update_analyze_enabled()

    def on_filter_changed(self, sender, args):
        self.filter_view_list()

    def on_clear_search_clicked(self, sender, args):
        self.TxtSearch.Text = ""
        self.TxtSearch.Focus()

    def on_refresh_views_clicked(self, sender, args):
        self.queue_request(WhyNotHereExternalHandler.REFRESH_VIEWS)

    def on_view_selected(self, sender, args):
        selected = self.ListViews.SelectedItem
        new_view = selected.view if selected is not None else None
        new_name = selected.view_name if selected is not None else u""
        if new_view is not None and self.target_view is not None and not ids_are_equal(new_view.Id, self.target_view.Id):
            self.fixed_history = {}
        self.target_view = new_view
        self.target_view_name = new_name
        self.update_target_summary()
        self.update_analyze_enabled()

    def on_view_double_clicked(self, sender, args):
        if self.has_valid_inputs():
            self.fixed_history = {}
            self.queue_request(WhyNotHereExternalHandler.ANALYZE)
        elif self.element_target is None:
            self.set_status(u"Pick an element (or enter its ID) first before analyzing.")

    def on_view_picker_keydown(self, sender, args):
        if args.Key == Key.Enter and self.has_valid_inputs():
            self.fixed_history = {}
            self.queue_request(WhyNotHereExternalHandler.ANALYZE)
            args.Handled = True

    def on_element_id_keydown(self, sender, args):
        if args.Key == Key.Enter:
            self.on_find_id_clicked(sender, args)
            args.Handled = True

    def on_window_preview_keydown(self, sender, args):
        if args.Key == Key.Escape:
            self.Close()
            args.Handled = True
        elif args.Key == Key.F5:
            if self.ResultsPanel.Visibility == Visibility.Visible and self.has_valid_inputs():
                self.queue_request(WhyNotHereExternalHandler.ANALYZE)
            else:
                self.queue_request(WhyNotHereExternalHandler.REFRESH_VIEWS)
            args.Handled = True

    def on_pick_element_clicked(self, sender, args):
        self.Topmost = False
        self.queue_request(WhyNotHereExternalHandler.PICK_HOST)

    def on_pick_linked_clicked(self, sender, args):
        self.Topmost = False
        self.queue_request(WhyNotHereExternalHandler.PICK_LINKED)

    def on_use_selection_clicked(self, sender, args):
        self.queue_request(WhyNotHereExternalHandler.USE_SELECTION)

    def on_find_id_clicked(self, sender, args):
        id_text = to_text(self.TxtElementId.Text).strip()
        if not id_text:
            self.set_status(u"Enter an Element ID to load.")
            return
        self.queue_request(WhyNotHereExternalHandler.FIND_BY_ID, data=id_text)

    def on_analyze_clicked(self, sender, args):
        if not self.has_valid_inputs():
            self.set_status(u"Select both a valid element and a target view first.")
            return
        self.fixed_history = {}
        self.queue_request(WhyNotHereExternalHandler.ANALYZE)

    def on_recheck_clicked(self, sender, args):
        if not self.has_valid_inputs():
            self.set_status(u"Element or target view is no longer valid.")
            return
        self.queue_request(WhyNotHereExternalHandler.ANALYZE)

    def on_open_view_clicked(self, sender, args):
        if self.target_view is not None:
            self.queue_request(WhyNotHereExternalHandler.OPEN_VIEW)

    def on_fix_all_clicked(self, sender, args):
        fixable = [
            item for item in self.results
            if item.group == "confirmed" and not item.fixed and item.action_name and not item.lock_reason
        ]
        if not fixable:
            self.set_status(u"No unlocked safe blockers available to auto-fix.")
            return
        titles = u"\n".join([u"- {0}".format(item.title) for item in fixable])
        ok = self.confirm_alert(
            u"Apply {0} safe fix(es) to target view '{1}' in a single undoable Revit group?\n\n{2}".format(
                len(fixable), self.target_view_name, titles
            ),
            "Confirm Fix All Safe"
        )
        if not ok:
            self.set_status(u"Fix All canceled.")
            return
        self.queue_request(WhyNotHereExternalHandler.FIX_ALL, data=fixable)

    def on_copy_report_clicked(self, sender, args):
        try:
            report = AnalysisReport(
                self.results,
                template_name=self.template_name,
                actual_visibility=self.actual_visibility,
            )
            md = format_report_markdown(self.element_target, self.target_view_name, report)
            Clipboard.SetText(md)
            self.set_status(u"Diagnostic report copied to clipboard (Markdown).")
        except Exception as err:
            self.set_status(u"Could not copy report: {0}".format(to_text(err)))

    def on_back_clicked(self, sender, args):
        self.fixed_history = {}
        self.ResultsPanel.Visibility = Visibility.Collapsed
        self.InputPanel.Visibility = Visibility.Visible
        self.PanelHeaderTarget.Visibility = Visibility.Collapsed
        self.TxtHeaderTargetView.Text = ""
        self.BtnBack.Visibility = Visibility.Collapsed
        self.BtnOpenView.Visibility = Visibility.Collapsed
        self.BtnRecheck.Visibility = Visibility.Collapsed
        self.BtnClose.Visibility = Visibility.Collapsed
        self.BtnCancel.Visibility = Visibility.Visible
        self.BtnAnalyze.Visibility = Visibility.Visible
        self.queue_request(WhyNotHereExternalHandler.REFRESH_VIEWS)

    def on_close_clicked(self, sender, args):
        self.Close()

    def on_window_closed(self, sender, args):
        self.cleanup_modeless_refs()

    def cleanup_modeless_refs(self):
        if self.external_handler is None:
            return
        self.external_handler.is_closed = True
        self.external_handler.clear()
        self.external_handler.window = None
        try:
            self.external_event.Dispose()
        except Exception:
            pass
        self.external_handler = None
        self.external_event = None
        try:
            self._state["ui"] = None
            self._state["handler"] = None
            self._state["ext_event"] = None
        except Exception:
            pass

    def on_possible_toggle_clicked(self, sender, args):
        self.PanelPossibleItems.Visibility = (
            Visibility.Collapsed
            if self.PanelPossibleItems.Visibility == Visibility.Visible
            else Visibility.Visible
        )
        self.TxtPossibleChevron.Text = "v" if self.PanelPossibleItems.Visibility == Visibility.Collapsed else "^"

    def on_passed_toggle_clicked(self, sender, args):
        self.PanelPassedItems.Visibility = (
            Visibility.Collapsed
            if self.PanelPassedItems.Visibility == Visibility.Visible
            else Visibility.Visible
        )
        self.TxtPassedChevron.Text = "v" if self.PanelPassedItems.Visibility == Visibility.Collapsed else "^"

    def confirm_alert(self, message, title):
        was_topmost = False
        try:
            was_topmost = bool(self.Topmost)
            self.Topmost = False
        except Exception:
            pass

        try:
            return forms.alert(
                message,
                title=title,
                yes=True,
                no=True,
                exitscript=False
            )
        finally:
            try:
                self.Topmost = was_topmost
                self.Activate()
            except Exception:
                pass

    def queue_request(self, request_type, result=None, data=None):
        self.set_busy(True)
        status_map = {
            WhyNotHereExternalHandler.ANALYZE: u"Analyzing visibility...",
            WhyNotHereExternalHandler.FIX: u"Applying fix...",
            WhyNotHereExternalHandler.FIX_ALL: u"Applying all safe fixes...",
            WhyNotHereExternalHandler.UNDO: u"Undoing fix...",
            WhyNotHereExternalHandler.PICK_HOST: u"Pick a host element in Revit...",
            WhyNotHereExternalHandler.PICK_LINKED: u"Pick a linked element in Revit...",
            WhyNotHereExternalHandler.USE_SELECTION: u"Reading current Revit selection...",
            WhyNotHereExternalHandler.FIND_BY_ID: u"Looking up Element ID...",
            WhyNotHereExternalHandler.REFRESH_VIEWS: u"Refreshing view list...",
            WhyNotHereExternalHandler.OPEN_VIEW: u"Opening target view...",
        }
        self.set_status(status_map.get(request_type, u"Working..."))
        try:
            request = WhyNotHereRequest(
                request_type,
                result=result,
                data=data,
                callback=self.on_external_done
            )
            self.external_handler.enqueue(request)
            self.external_event.Raise()
        except Exception as err:
            self.set_busy(False)
            self.set_status(u"Could not queue Revit action: {0}".format(to_text(err)))

    def on_external_done(self, action, msg, is_error, payload):
        self.set_busy(False)

        if action == WhyNotHereExternalHandler.REFRESH_VIEWS:
            if payload and payload.get("target_views") is not None:
                self.target_views = list(payload.get("target_views"))
                self.filter_view_list()
            self.set_status(msg)
            return

        if action in (
            WhyNotHereExternalHandler.PICK_HOST,
            WhyNotHereExternalHandler.PICK_LINKED,
            WhyNotHereExternalHandler.USE_SELECTION,
            WhyNotHereExternalHandler.FIND_BY_ID,
        ):
            if action in (WhyNotHereExternalHandler.PICK_HOST, WhyNotHereExternalHandler.PICK_LINKED):
                self.Topmost = True
                self.activate()
            picked = payload.get("picked_target") if payload else None
            refreshed_views = payload.get("target_views") if payload else None
            if picked is not None:
                self.set_element_target(picked, auto_reanalyze=True, refreshed_views=refreshed_views)
            else:
                if refreshed_views is not None:
                    self.target_views = list(refreshed_views)
                    self.filter_view_list()
                self.set_status(msg)
            return

        if action == WhyNotHereExternalHandler.OPEN_VIEW:
            self.set_status(msg)
            return

        if payload:
            fixed_results = payload.get("fixed_results") or []
            for fixed_result in fixed_results:
                if fixed_result is not None:
                    self.fixed_history[fixed_result.check_key] = fixed_result

            if payload.get("undone_key"):
                undone_key = payload.get("undone_key")
                if undone_key in self.fixed_history:
                    del self.fixed_history[undone_key]

            report = payload.get("report")
            if report is not None:
                self.template_name = report.template_name
                self.actual_visibility = report.actual_visibility
                self.results = merge_results_with_fixed_history(report.results, self.fixed_history)
                self.render_results()
                self.InputPanel.Visibility = Visibility.Collapsed
                self.ResultsPanel.Visibility = Visibility.Visible
                self.BtnBack.Visibility = Visibility.Visible
                self.BtnOpenView.Visibility = Visibility.Visible
                self.BtnCancel.Visibility = Visibility.Collapsed
                self.BtnAnalyze.Visibility = Visibility.Collapsed
                self.BtnRecheck.Visibility = Visibility.Visible
                self.BtnClose.Visibility = Visibility.Visible

        self.set_status(msg)

    def render_results(self):
        confirmed = [item for item in self.results if item.group == "confirmed" or item.fixed]
        possible = [item for item in self.results if item.group == "possible" and not item.fixed]
        passed = [item for item in self.results if item.group == "passed" and not item.fixed]

        remaining = len([item for item in confirmed if not item.fixed])
        fixable_count = len([
            item for item in confirmed
            if not item.fixed and item.action_name and not item.lock_reason
        ])

        if remaining > 0:
            self.TxtBlockerCount.Text = u"{0} blocker{1} remaining".format(
                remaining,
                u"" if remaining == 1 else u"s"
            )
            self.TxtResultMarker.Text = "X"
            self.BadgeResultMarker.Background = self.brush_danger
        else:
            self.TxtBlockerCount.Text = u"0 blockers"
            self.TxtResultMarker.Text = u"\u2713"
            self.BadgeResultMarker.Background = self.brush_success

        if fixable_count > 0:
            self.BtnFixAll.Content = u"Fix All Safe ({0})".format(fixable_count)
            self.BtnFixAll.Visibility = Visibility.Visible
        else:
            self.BtnFixAll.Visibility = Visibility.Collapsed

        if possible:
            self.PanelPossibleSummary.Visibility = Visibility.Visible
            self.TxtPossibleSummary.Text = u"{0} possible issue{1}".format(
                len(possible),
                u"" if len(possible) == 1 else u"s"
            )
            self.BadgePossibleMarker.Background = self.brush_warning
            self.TxtPossibleSummary.Foreground = self.brush_text
        else:
            self.PanelPossibleSummary.Visibility = Visibility.Collapsed

        # Ground-truth visibility banner
        if self.actual_visibility is True:
            self.BorderActualVisBanner.Visibility = Visibility.Visible
            self.BorderActualVisBanner.Background = self.brush_info_surface
            self.BorderActualVisBanner.BorderBrush = self.brush_info_border
            self.TxtActualVisBanner.Text = (
                u"Revit View Check: This element IS present/visible in '{0}'. "
                u"If you cannot spot it, it may be off-screen, occluded, masked by a Filled/Masking Region, "
                u"or styled transparently — click 'Open & Zoom' to locate and select it."
            ).format(self.target_view_name)
        elif self.actual_visibility is False and remaining == 0:
            self.BorderActualVisBanner.Visibility = Visibility.Visible
            self.BorderActualVisBanner.Background = self.brush_possible_surface
            self.BorderActualVisBanner.BorderBrush = self.brush_possible_border
            self.TxtActualVisBanner.Text = (
                u"Revit View Check: This element is NOT visible in '{0}', even though 0 confirmed blockers were matched. "
                u"Review 'Possible issues' below or inspect advanced causes (void cuts, host element visibility, "
                u"family orientation overrides, or nested groups/links)."
            ).format(self.target_view_name)
        else:
            self.BorderActualVisBanner.Visibility = Visibility.Collapsed

        if self.template_name:
            self.BorderTemplateBanner.Visibility = Visibility.Visible
            self.TxtTemplateBanner.Text = (
                u"View Template active: '{0}' — settings controlled by this template cannot be auto-fixed directly on the view."
            ).format(self.template_name)
        else:
            self.BorderTemplateBanner.Visibility = Visibility.Collapsed

        self.PanelHeaderTarget.Visibility = Visibility.Visible
        self.TxtHeaderTargetView.Text = self.target_view_name
        self.TxtPossibleCount.Text = u"Possible issues ({0})".format(len(possible))
        self.TxtPassedCount.Text = u"Passed checks ({0})".format(len(passed))

        self.PanelConfirmed.Children.Clear()
        self.PanelPossibleItems.Children.Clear()
        self.PanelPassedItems.Children.Clear()

        if confirmed:
            for item in confirmed:
                self.PanelConfirmed.Children.Add(self.make_issue_card(item))
        else:
            self.PanelConfirmed.Children.Add(self.make_empty_card(u"No confirmed blockers found."))

        for item in possible:
            self.PanelPossibleItems.Children.Add(self.make_issue_card(item))
        for item in passed:
            self.PanelPassedItems.Children.Add(self.make_issue_card(item))

        self.PanelPossibleItems.Visibility = Visibility.Visible if possible else Visibility.Collapsed
        self.PanelPassedItems.Visibility = Visibility.Collapsed
        self.TxtPossibleChevron.Text = "^" if possible else "v"
        self.TxtPassedChevron.Text = "v"
        self.update_possible_section_visuals(len(possible))

    def update_possible_section_visuals(self, possible_count):
        if possible_count > 0:
            self.BorderPossibleIssues.Background = self.brush_possible_surface
            self.BorderPossibleIssues.BorderBrush = self.brush_possible_border
            self.BorderPossibleIssues.BorderThickness = Thickness(1.5)
            self.BtnPossibleToggle.Background = Brushes.White
            self.BtnPossibleToggle.BorderBrush = self.brush_possible_border
            self.BtnPossibleToggle.Foreground = self.brush_warning
            self.TxtPossibleCount.Foreground = self.brush_warning
            self.TxtPossibleChevron.Foreground = self.brush_warning
            return

        self.BorderPossibleIssues.Background = self.brush_surface
        self.BorderPossibleIssues.BorderBrush = self.brush_border
        self.BorderPossibleIssues.BorderThickness = Thickness(1)
        self.BtnPossibleToggle.Background = Brushes.White
        self.BtnPossibleToggle.BorderBrush = self.brush_accent
        self.BtnPossibleToggle.Foreground = self.brush_accent
        self.TxtPossibleCount.Foreground = self.brush_accent
        self.TxtPossibleChevron.Foreground = self.brush_accent

    def make_empty_card(self, message):
        border = Border()
        border.Background = self.brush_surface
        border.BorderBrush = self.brush_border
        border.BorderThickness = Thickness(1)
        border.CornerRadius = CornerRadius(6)
        border.Padding = Thickness(12)
        border.Margin = Thickness(0, 0, 0, 8)

        text = TextBlock()
        text.Text = message
        text.Foreground = self.brush_subtext
        text.TextWrapping = TextWrapping.Wrap
        border.Child = text
        return border

    def get_result_visuals(self, result):
        if result.fixed or result.group == "passed":
            return (
                u"\u2713",
                self.brush_success,
                self.brush_success_surface,
                self.brush_success_border
            )
        if result.group == "confirmed":
            return (
                "X",
                self.brush_danger,
                self.brush_blocker_surface,
                self.brush_blocker_border
            )
        if result.group == "possible":
            return (
                "?",
                self.brush_warning,
                self.brush_possible_surface,
                self.brush_possible_border
            )
        return (
            "",
            self.brush_subtext,
            self.brush_surface,
            self.brush_border
        )

    def make_issue_card(self, result):
        marker_text, marker_brush, surface_brush, border_brush = self.get_result_visuals(result)

        border = Border()
        border.Background = surface_brush
        border.BorderBrush = border_brush
        border.BorderThickness = Thickness(1)
        border.CornerRadius = CornerRadius(6)
        border.Padding = Thickness(12)
        border.Margin = Thickness(0, 0, 0, 8)

        shell = DockPanel()
        shell.LastChildFill = True

        marker = TextBlock()
        marker.Text = marker_text
        marker.Width = 24
        marker.FontSize = 15
        marker.FontWeight = FontWeights.Bold
        marker.Foreground = marker_brush
        marker.TextAlignment = System.Windows.TextAlignment.Center
        marker.Margin = Thickness(0, 0, 10, 0)
        DockPanel.SetDock(marker, Dock.Left)
        shell.Children.Add(marker)

        panel = StackPanel()
        panel.Orientation = Orientation.Vertical

        title = TextBlock()
        title.Text = (u"Fixed: " if result.fixed else u"") + result.title
        title.FontWeight = FontWeights.SemiBold
        title.FontSize = 13.5
        title.Foreground = self.brush_success if result.fixed or result.group == "passed" else self.brush_text
        title.TextWrapping = TextWrapping.Wrap
        panel.Children.Add(title)

        explanation = self.make_text(
            result.fix_message if result.fixed else result.explanation,
            self.brush_text,
            3,
            True
        )
        panel.Children.Add(explanation)

        if result.lock_reason and not result.fixed:
            lock_txt = self.make_text(
                u"Auto-fix unavailable: " + result.lock_reason,
                self.brush_warning,
                6,
                True
            )
            lock_txt.FontWeight = FontWeights.SemiBold
            panel.Children.Add(lock_txt)

        if result.evidence and not result.fixed:
            panel.Children.Add(self.make_copyable_label_text(u"Evidence: ", result.evidence))
        if result.recommendation and not result.fixed:
            panel.Children.Add(self.make_text(u"Recommended: " + result.recommendation, self.brush_subtext, 4, True))

        actions = StackPanel()
        actions.Orientation = Orientation.Horizontal
        actions.HorizontalAlignment = HorizontalAlignment.Right
        actions.Margin = Thickness(0, 8, 0, 0)

        if result.fixed:
            if result.undoable and result.action_name in UNDO_ACTIONS:
                undo_button = Button()
                undo_button.Content = "Undo"
                undo_button.Style = self.style_secondary
                undo_button.Margin = Thickness(0, 0, 8, 0)
                undo_button.Click += self.make_undo_handler(result)
                actions.Children.Add(undo_button)
        else:
            if result.action_name:
                fix_button = Button()
                fix_button.Content = ACTION_LABELS.get(result.action_name, "Fix")
                fix_button.Style = self.style_primary
                fix_button.Click += self.make_fix_handler(result)
                actions.Children.Add(fix_button)

        if actions.Children.Count > 0:
            panel.Children.Add(actions)

        shell.Children.Add(panel)
        border.Child = shell
        return border

    def make_text(self, value, brush, top_margin, wrap):
        text = TextBlock()
        text.Text = to_text(value)
        text.Foreground = brush
        text.Margin = Thickness(0, top_margin, 0, 0)
        if wrap:
            text.TextWrapping = TextWrapping.Wrap
        return text

    def make_copyable_label_text(self, label, value):
        """Read-only borderless TextBox so users can highlight & copy IDs/names."""
        box = TextBox()
        box.Text = to_text(label) + to_text(value)
        box.IsReadOnly = True
        box.Background = Brushes.Transparent
        box.BorderThickness = Thickness(0)
        box.Padding = Thickness(0)
        box.Foreground = self.brush_subtext
        box.Margin = Thickness(0, 6, 0, 0)
        box.TextWrapping = TextWrapping.Wrap
        box.FontSize = 12
        return box

    def make_fix_handler(self, result):
        def handler(sender, args):
            self.run_fix(result)
        return handler

    def make_undo_handler(self, result):
        def handler(sender, args):
            self.run_undo(result)
        return handler

    def run_fix(self, result):
        if not result.action_name:
            return
        ok = self.confirm_alert(
            u"Apply this fix to target view '{0}'?\n\n{1}".format(
                self.target_view_name,
                result.recommendation
            ),
            "Confirm fix"
        )
        if not ok:
            self.set_status(u"Fix canceled.")
            return
        self.queue_request(WhyNotHereExternalHandler.FIX, result)

    def run_undo(self, result):
        ok = self.confirm_alert(
            u"Undo this fix in target view '{0}'?".format(self.target_view_name),
            "Confirm undo"
        )
        if not ok:
            self.set_status(u"Undo canceled.")
            return
        self.queue_request(WhyNotHereExternalHandler.UNDO, result)

    def is_open(self):
        try:
            return self.IsVisible
        except Exception:
            return False

    def activate(self):
        try:
            self.Activate()
        except Exception:
            pass

    def show(self):
        try:
            helper = WindowInteropHelper(self)
            helper.Owner = (
                System.Diagnostics.Process
                .GetCurrentProcess()
                .MainWindowHandle
            )
        except Exception:
            pass
        self.Topmost = True
        self.Show()
