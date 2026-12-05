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
from System.Windows import CornerRadius, FontWeights, HorizontalAlignment, Thickness, TextWrapping, Visibility
from System.Windows.Controls import Border, Button, Dock, DockPanel, Orientation, StackPanel, TextBlock
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import Brushes

from Autodesk.Revit.UI import IExternalEventHandler
from pyrevit import forms, script

from diagnostics import analyze_visibility
from fixes import FIX_ACTIONS, UNDO_ACTIONS
from models import (
    ACTION_LABELS,
    REQUIRED_RESOURCE_KEYS,
    TOOL_NAME,
    WhyNotHereRequest,
    XAML_FILE,
)
from revit_utils import (
    collect_target_views,
    get_active_uidoc,
    get_view_template,
    ids_are_equal,
    open_and_zoom_target_view,
    pick_host_element_target,
    pick_linked_element_target,
    view_can_be_target,
)

logger = script.get_logger()


class WhyNotHereExternalHandler(IExternalEventHandler):
    ANALYZE = "analyze"
    FIX = "fix"
    UNDO = "undo"
    PICK_HOST = "pick_host"
    PICK_LINKED = "pick_linked"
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

            if request.action == self.ANALYZE:
                results = analyze_visibility(
                    self.window.revit_doc,
                    self.window.element_target,
                    self.window.target_view
                )
                template = get_view_template(self.window.revit_doc, self.window.target_view)
                template_name = getattr(template, "Name", "") if template is not None else ""
                self._done(
                    request,
                    "Analysis complete. Make manual Revit changes if needed, then click Recheck.",
                    False,
                    {"results": results, "template_name": template_name}
                )

            elif request.action == self.FIX:
                fixed_result, rechecked = self._execute_fix(request.result)
                template = get_view_template(self.window.revit_doc, self.window.target_view)
                template_name = getattr(template, "Name", "") if template is not None else ""
                self._done(
                    request,
                    "Fix applied. Rechecked visibility conditions.",
                    False,
                    {
                        "fixed_result": fixed_result,
                        "results": rechecked,
                        "template_name": template_name,
                    }
                )

            elif request.action == self.UNDO:
                undone_key = request.result.check_key if request.result else None
                rechecked = self._execute_undo(request.result)
                template = get_view_template(self.window.revit_doc, self.window.target_view)
                template_name = getattr(template, "Name", "") if template is not None else ""
                self._done(
                    request,
                    "Undo applied. Rechecked visibility conditions.",
                    False,
                    {
                        "undone_key": undone_key,
                        "results": rechecked,
                        "template_name": template_name,
                    }
                )

            elif request.action == self.PICK_HOST:
                picked = pick_host_element_target(self.window.uidoc, exit_on_cancel=False)
                if picked is None:
                    self._done(request, "Element pick canceled.", False, {"picked_target": None})
                else:
                    self._done(request, "Selected new host element.", False, {"picked_target": picked})

            elif request.action == self.PICK_LINKED:
                picked = pick_linked_element_target(self.window.uidoc)
                if picked is None:
                    self._done(request, "Linked element pick canceled.", False, {"picked_target": None})
                else:
                    self._done(request, "Selected new linked element.", False, {"picked_target": picked})

            elif request.action == self.OPEN_VIEW:
                open_and_zoom_target_view(
                    self.window.uidoc,
                    self.window.target_view,
                    self.window.element_target
                )
                self._done(
                    request,
                    "Opened target view '{0}' and zoomed to element.".format(self.window.target_view.Name),
                    False,
                    None
                )

        except Exception as err:
            logger.error("External event failed in {0}: {1}".format(TOOL_NAME, err))
            logger.debug(traceback.format_exc())
            self._done(request, "Action failed: {0}".format(err), True, None)

    def _execute_fix(self, result):
        if result is None or not result.action_name:
            return result, analyze_visibility(
                self.window.revit_doc,
                self.window.element_target,
                self.window.target_view
            )

        fix_entry = FIX_ACTIONS.get(result.action_name)
        if fix_entry:
            fix_func, fix_message = fix_entry
            fix_result = fix_func(self.window, result)
            result.fix_message = fix_result if isinstance(fix_result, str) else fix_message

        result.fixed = True
        rechecked = analyze_visibility(
            self.window.revit_doc,
            self.window.element_target,
            self.window.target_view
        )
        return result, rechecked

    def _execute_undo(self, result):
        if result is None:
            return analyze_visibility(
                self.window.revit_doc,
                self.window.element_target,
                self.window.target_view
            )

        undo_func = UNDO_ACTIONS.get(result.action_name)
        if undo_func:
            undo_func(self.window, result)

        return analyze_visibility(
            self.window.revit_doc,
            self.window.element_target,
            self.window.target_view
        )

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
    def __init__(self, uidoc, revit_doc, element_target, external_event, external_handler, state_dict):
        self.uidoc = uidoc
        self.revit_doc = revit_doc
        self.element_target = element_target
        self.target_views = collect_target_views(uidoc, revit_doc)
        self.target_view = None
        self.template_name = ""
        self.results = []
        self.fixed_history = {}  # check_key -> CheckResult (preserved across Recheck)
        self.external_event = external_event
        self.external_handler = external_handler
        self._state = state_dict
        self.external_handler.window = self

        forms.WPFWindow.__init__(self, XAML_FILE)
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
        self.style_primary = self.FindResource("Button.Primary")
        self.style_secondary = self.FindResource("Button.Secondary")

    def _wire_events(self):
        self.BtnPickElement.Click += self.on_pick_element_clicked
        self.BtnPickLinked.Click += self.on_pick_linked_clicked
        self.BtnBack.Click += self.on_back_clicked
        self.BtnOpenView.Click += self.on_open_view_clicked
        self.BtnCancel.Click += self.on_close_clicked
        self.BtnAnalyze.Click += self.on_analyze_clicked
        self.BtnRecheck.Click += self.on_recheck_clicked
        self.BtnClose.Click += self.on_close_clicked
        self.Closed += self.on_window_closed
        self.TxtSearch.TextChanged += self.on_search_changed
        self.ComboViewType.SelectionChanged += self.on_view_type_changed
        self.ListViews.SelectionChanged += self.on_view_selected
        self.ListViews.MouseDoubleClick += self.on_view_double_clicked
        self.BtnPossibleToggle.Click += self.on_possible_toggle_clicked
        self.BtnPassedToggle.Click += self.on_passed_toggle_clicked

    def _load_initial_state(self):
        self._refresh_element_header()
        self.PanelHeaderTarget.Visibility = Visibility.Collapsed
        self.TxtHeaderTargetView.Text = ""

        self.ComboViewType.Items.Clear()
        for label in ["All", "Plans", "Sections & Elevations", "3D"]:
            self.ComboViewType.Items.Add(label)
        self.ComboViewType.SelectedIndex = 0

        self.filter_view_list()
        self.update_target_summary()
        self.update_analyze_enabled()
        self.set_status("Choose the view where the element is missing.")

    def _refresh_element_header(self):
        if self.element_target:
            self.TxtElementTitle.Text = self.element_target.display_title
            self.TxtElementSubtitle.Text = self.element_target.display_subtitle
        else:
            self.TxtElementTitle.Text = "No element selected"
            self.TxtElementSubtitle.Text = ""

    def set_element_target(self, new_target, auto_reanalyze=False):
        self.element_target = new_target
        self.fixed_history = {}
        self._refresh_element_header()
        self.target_views = collect_target_views(self.uidoc, self.revit_doc)
        self.filter_view_list()
        if auto_reanalyze and self.ResultsPanel.Visibility == Visibility.Visible and self.has_valid_inputs():
            self.queue_request(WhyNotHereExternalHandler.ANALYZE)
        else:
            self.set_status("Element updated. Choose a target view and click Analyze.")

    def set_status(self, message):
        self.TxtStatus.Text = message

    def set_busy(self, is_busy):
        self.BtnPickElement.IsEnabled = not is_busy
        self.BtnPickLinked.IsEnabled = not is_busy
        self.BtnAnalyze.IsEnabled = False if is_busy else self.has_valid_inputs()
        self.BtnRecheck.IsEnabled = not is_busy
        self.BtnOpenView.IsEnabled = not is_busy
        self.BtnClose.IsEnabled = not is_busy
        self.BtnCancel.IsEnabled = not is_busy
        self.BtnBack.IsEnabled = not is_busy
        self.Cursor = None

    def has_valid_inputs(self):
        return (
            self.element_target is not None
            and self.target_view is not None
            and view_can_be_target(self.target_view)
        )

    def update_analyze_enabled(self):
        self.BtnAnalyze.IsEnabled = self.has_valid_inputs()

    def update_target_summary(self):
        if self.target_view:
            self.TxtTargetSummary.Text = "Selected view: {0}".format(self.target_view.Name)
        else:
            self.TxtTargetSummary.Text = "Selected view: none"

    def filter_view_list(self):
        query = (self.TxtSearch.Text or "").strip().lower()
        type_filter = str(self.ComboViewType.SelectedItem) if self.ComboViewType.SelectedItem else "All"
        prev_view_id = self.target_view.Id if self.target_view else None

        self.ListViews.Items.Clear()
        matched_index = -1
        for choice in self.target_views:
            if type_filter != "All" and choice.type_group != type_filter:
                continue
            if query and query not in choice.display_name.lower():
                continue
            idx = self.ListViews.Items.Add(choice)
            if prev_view_id is not None and ids_are_equal(choice.view.Id, prev_view_id):
                matched_index = idx

        count = self.ListViews.Items.Count
        self.TxtViewMatchCount.Text = "{0} view{1}".format(count, "" if count == 1 else "s")

        if matched_index >= 0:
            self.ListViews.SelectedIndex = matched_index
        elif count > 0:
            self.ListViews.SelectedIndex = 0
        else:
            self.target_view = None

        selected = self.ListViews.SelectedItem
        self.target_view = selected.view if selected else None
        self.update_target_summary()
        self.update_analyze_enabled()

    def on_search_changed(self, sender, args):
        self.filter_view_list()

    def on_view_type_changed(self, sender, args):
        self.filter_view_list()

    def on_view_selected(self, sender, args):
        selected = self.ListViews.SelectedItem
        new_view = selected.view if selected else None
        if new_view is not None and self.target_view is not None and not ids_are_equal(new_view.Id, self.target_view.Id):
            self.fixed_history = {}
        self.target_view = new_view
        self.update_target_summary()
        self.update_analyze_enabled()

    def on_view_double_clicked(self, sender, args):
        if self.has_valid_inputs():
            self.fixed_history = {}
            self.queue_request(WhyNotHereExternalHandler.ANALYZE)

    def on_pick_element_clicked(self, sender, args):
        self.Topmost = False
        self.queue_request(WhyNotHereExternalHandler.PICK_HOST)

    def on_pick_linked_clicked(self, sender, args):
        self.Topmost = False
        self.queue_request(WhyNotHereExternalHandler.PICK_LINKED)

    def on_analyze_clicked(self, sender, args):
        self.fixed_history = {}
        self.queue_request(WhyNotHereExternalHandler.ANALYZE)

    def on_recheck_clicked(self, sender, args):
        self.queue_request(WhyNotHereExternalHandler.ANALYZE)

    def on_open_view_clicked(self, sender, args):
        if self.target_view is not None:
            self.queue_request(WhyNotHereExternalHandler.OPEN_VIEW)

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
        self.target_views = collect_target_views(self.uidoc, self.revit_doc)
        self.filter_view_list()
        self.set_status("Choose a different missing view, then analyze again.")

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

    def queue_request(self, request_type, result=None):
        self.set_busy(True)
        status_map = {
            WhyNotHereExternalHandler.ANALYZE: "Analyzing visibility...",
            WhyNotHereExternalHandler.FIX: "Applying fix...",
            WhyNotHereExternalHandler.UNDO: "Undoing fix...",
            WhyNotHereExternalHandler.PICK_HOST: "Pick a host element in Revit...",
            WhyNotHereExternalHandler.PICK_LINKED: "Pick a linked element in Revit...",
            WhyNotHereExternalHandler.OPEN_VIEW: "Opening target view...",
        }
        self.set_status(status_map.get(request_type, "Working..."))
        try:
            request = WhyNotHereRequest(
                request_type,
                result=result,
                callback=self.on_external_done
            )
            self.external_handler.enqueue(request)
            self.external_event.Raise()
        except Exception as err:
            self.set_busy(False)
            self.set_status("Could not queue Revit action: {0}".format(err))

    def _merge_with_fixed_history(self, rechecked):
        """Preserve applied fixes (with Undo buttons) across Fix & Recheck cycles."""
        merged = []
        active_blocker_keys = set([
            item.check_key for item in rechecked if item.group == "confirmed"
        ])
        # Drop any fixed history item whose blocker reappeared
        for key in list(self.fixed_history.keys()):
            if key in active_blocker_keys:
                del self.fixed_history[key]

        for fixed_item in self.fixed_history.values():
            merged.append(fixed_item)

        fixed_keys = set(self.fixed_history.keys())
        for item in rechecked:
            if item.check_key in fixed_keys and item.group == "passed":
                continue
            merged.append(item)
        return merged

    def on_external_done(self, action, msg, is_error, payload):
        self.set_busy(False)

        if action in (WhyNotHereExternalHandler.PICK_HOST, WhyNotHereExternalHandler.PICK_LINKED):
            self.Topmost = True
            self.activate()
            picked = payload.get("picked_target") if payload else None
            if picked is not None:
                self.set_element_target(picked, auto_reanalyze=True)
            else:
                self.set_status(msg)
            return

        if action == WhyNotHereExternalHandler.OPEN_VIEW:
            self.set_status(msg)
            return

        if payload:
            self.template_name = payload.get("template_name", "")

            if payload.get("fixed_result"):
                fixed_result = payload.get("fixed_result")
                self.fixed_history[fixed_result.check_key] = fixed_result

            if payload.get("undone_key"):
                undone_key = payload.get("undone_key")
                if undone_key in self.fixed_history:
                    del self.fixed_history[undone_key]

            if payload.get("results") is not None:
                self.results = self._merge_with_fixed_history(payload.get("results", []))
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
        if remaining > 0:
            self.TxtBlockerCount.Text = "{0} blocker{1} remaining".format(
                remaining,
                "" if remaining == 1 else "s"
            )
            self.TxtResultMarker.Text = "X"
            self.TxtResultMarker.Background = self.brush_danger
        else:
            self.TxtBlockerCount.Text = "0 blockers"
            self.TxtResultMarker.Text = u"\u2713"
            self.TxtResultMarker.Background = self.brush_success

        if possible:
            self.PanelPossibleSummary.Visibility = Visibility.Visible
            self.TxtPossibleSummary.Text = "{0} possible issue{1}".format(
                len(possible),
                "" if len(possible) == 1 else "s"
            )
            self.TxtPossibleSummaryMarker.Background = self.brush_warning
            self.TxtPossibleSummary.Foreground = self.brush_text
        else:
            self.PanelPossibleSummary.Visibility = Visibility.Collapsed

        if self.template_name:
            self.BorderTemplateBanner.Visibility = Visibility.Visible
            self.TxtTemplateBanner.Text = "View Template active: '{0}' - settings locked by this template cannot be auto-fixed directly on the view.".format(
                self.template_name
            )
        else:
            self.BorderTemplateBanner.Visibility = Visibility.Collapsed

        self.PanelHeaderTarget.Visibility = Visibility.Visible
        self.TxtHeaderTargetView.Text = self.target_view.Name
        self.TxtPossibleCount.Text = "Possible issues ({0})".format(len(possible))
        self.TxtPassedCount.Text = "Passed checks ({0})".format(len(passed))

        self.PanelConfirmed.Children.Clear()
        self.PanelPossibleItems.Children.Clear()
        self.PanelPassedItems.Children.Clear()

        if confirmed:
            for item in confirmed:
                self.PanelConfirmed.Children.Add(self.make_issue_card(item))
        else:
            self.PanelConfirmed.Children.Add(self.make_empty_card("No confirmed blockers found."))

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
            self.BorderPossibleIssues.BorderThickness = Thickness(2)
            self.BtnPossibleToggle.Background = self.brush_possible_surface
            self.BtnPossibleToggle.BorderBrush = self.brush_possible_border
            self.BtnPossibleToggle.Foreground = self.brush_warning
            self.TxtPossibleCount.Foreground = self.brush_warning
            self.TxtPossibleChevron.Foreground = self.brush_warning
            return

        self.BorderPossibleIssues.Background = self.brush_surface
        self.BorderPossibleIssues.BorderBrush = self.brush_border
        self.BorderPossibleIssues.BorderThickness = Thickness(1)
        self.BtnPossibleToggle.Background = Brushes.Transparent
        self.BtnPossibleToggle.BorderBrush = self.brush_accent
        self.BtnPossibleToggle.Foreground = self.brush_accent
        self.TxtPossibleCount.Foreground = self.brush_accent
        self.TxtPossibleChevron.Foreground = self.brush_accent

    def make_empty_card(self, message):
        border = Border()
        border.Background = self.brush_surface
        border.BorderBrush = self.brush_border
        border.BorderThickness = Thickness(1)
        border.CornerRadius = CornerRadius(5)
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
        border.CornerRadius = CornerRadius(5)
        border.Padding = Thickness(12)
        border.Margin = Thickness(0, 0, 0, 8)

        shell = DockPanel()
        shell.LastChildFill = True

        marker = TextBlock()
        marker.Text = marker_text
        marker.Width = 24
        marker.FontSize = 16
        marker.FontWeight = FontWeights.Bold
        marker.Foreground = marker_brush
        marker.TextAlignment = System.Windows.TextAlignment.Center
        marker.Margin = Thickness(0, 0, 10, 0)
        DockPanel.SetDock(marker, Dock.Left)
        shell.Children.Add(marker)

        panel = StackPanel()
        panel.Orientation = Orientation.Vertical

        title = TextBlock()
        title.Text = ("Fixed: " if result.fixed else "") + result.title
        title.FontWeight = FontWeights.SemiBold
        title.FontSize = 14
        title.Foreground = self.brush_success if result.fixed or result.group == "passed" else self.brush_text
        title.TextWrapping = TextWrapping.Wrap
        panel.Children.Add(title)

        explanation = self.make_text(
            result.fix_message if result.fixed else result.explanation,
            self.brush_text,
            2,
            True
        )
        panel.Children.Add(explanation)

        if result.lock_reason and not result.fixed:
            lock_txt = self.make_text(
                "Auto-fix unavailable: " + result.lock_reason,
                self.brush_warning,
                6,
                True
            )
            lock_txt.FontWeight = FontWeights.SemiBold
            panel.Children.Add(lock_txt)

        if result.evidence and not result.fixed:
            panel.Children.Add(self.make_label_text("Evidence: ", result.evidence))
        if result.recommendation and not result.fixed:
            panel.Children.Add(self.make_label_text("Recommended correction: ", result.recommendation))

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
        text.Text = value
        text.Foreground = brush
        text.Margin = Thickness(0, top_margin, 0, 0)
        if wrap:
            text.TextWrapping = TextWrapping.Wrap
        return text

    def make_label_text(self, label, value):
        text = TextBlock()
        text.Text = label + value
        text.Foreground = self.brush_subtext
        text.Margin = Thickness(0, 6, 0, 0)
        text.TextWrapping = TextWrapping.Wrap
        return text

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
            "Apply this fix to target view '{0}'?\n\n{1}".format(
                self.target_view.Name,
                result.recommendation
            ),
            "Confirm fix"
        )
        if not ok:
            self.set_status("Fix canceled.")
            return
        self.queue_request(WhyNotHereExternalHandler.FIX, result)

    def run_undo(self, result):
        ok = self.confirm_alert(
            "Undo this fix in target view '{0}'?".format(self.target_view.Name),
            "Confirm undo"
        )
        if not ok:
            self.set_status("Undo canceled.")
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
