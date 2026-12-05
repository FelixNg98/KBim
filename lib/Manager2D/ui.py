# -*- coding: utf-8 -*-
"""Modeless WPF UI and ExternalEventHandler for 2D Element Manager."""

from collections import deque
import datetime
import re
import traceback

import clr
clr.AddReference("System")
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    MessageBox,
    MessageBoxButton,
    MessageBoxImage,
    MessageBoxResult,
    RoutedEventHandler,
    Visibility,
)
from System.Windows.Controls import CheckBox, TextBox
from System.Windows.Controls.Primitives import ButtonBase
from System.Windows.Data import ListCollectionView
from System.Windows.Input import Cursors, Key, Keyboard, ModifierKeys
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Threading import DispatcherTimer

try:
    from System.ComponentModel import GroupDescription
    HAS_GROUP_DESCRIPTION = True
except ImportError:
    GroupDescription = object
    HAS_GROUP_DESCRIPTION = False

try:
    from Microsoft.Win32 import SaveFileDialog
except ImportError:
    SaveFileDialog = None

from Autodesk.Revit.UI import IExternalEventHandler
from pyrevit import forms, script

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text

try:
    from Manager2D.models import (
        GROUP_ANNOTATIONS,
        GROUP_BY_CATEGORY,
        GROUP_BY_VIEW,
        GROUP_CAD_FILES,
        GROUP_DETAIL_GROUPS,
        GROUP_DETAIL_ITEMS,
        Manager2DRequest,
        SHEET_FILTER_ALL,
        SHEET_FILTER_MODEL_SPACE,
        SHEET_FILTER_NOT_ON_SHEET,
        SHEET_FILTER_ON_SHEET,
        TOOL_NAME,
        VIEW_MODE_GRID,
        VIEW_MODE_TREE,
    )
    from Manager2D.revit_actions import (
        delete_elements,
        is_valid_object,
        navigate_and_zoom,
        select_elements,
    )
    from Manager2D.scanner import (
        build_tree_nodes,
        compute_group_counts,
        export_items_to_csv,
        filter_2d_items,
        scan_2d_elements,
        sort_items_for_grouping,
    )
except ImportError:
    from lib.Manager2D.models import (
        GROUP_ANNOTATIONS,
        GROUP_BY_CATEGORY,
        GROUP_BY_VIEW,
        GROUP_CAD_FILES,
        GROUP_DETAIL_GROUPS,
        GROUP_DETAIL_ITEMS,
        Manager2DRequest,
        SHEET_FILTER_ALL,
        SHEET_FILTER_MODEL_SPACE,
        SHEET_FILTER_NOT_ON_SHEET,
        SHEET_FILTER_ON_SHEET,
        TOOL_NAME,
        VIEW_MODE_GRID,
        VIEW_MODE_TREE,
    )
    from lib.Manager2D.revit_actions import (
        delete_elements,
        is_valid_object,
        navigate_and_zoom,
        select_elements,
    )
    from lib.Manager2D.scanner import (
        build_tree_nodes,
        compute_group_counts,
        export_items_to_csv,
        filter_2d_items,
        scan_2d_elements,
        sort_items_for_grouping,
    )


logger = script.get_logger()


if HAS_GROUP_DESCRIPTION:
    class _CallableGroupDescription(GroupDescription):
        """Custom WPF GroupDescription compatible with IronPython & CPython Python objects."""

        def __init__(self, key_func):
            self._key_func = key_func

        def GroupNameFromItem(self, item, level, culture):
            try:
                return self._key_func(item)
            except Exception:
                return u""
else:
    _CallableGroupDescription = None


class Manager2DExternalHandler(IExternalEventHandler):
    """Executes Revit API actions for Manager2DWindow safely on Revit's main thread."""

    __namespace__ = "KTool.Manager2D"

    REFRESH = "refresh"
    SELECT = "select"
    NAVIGATE = "navigate"
    DELETE = "delete"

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
            req = self._queue.popleft()
            self._execute_request(uiapp, req)

    def _execute_request(self, uiapp, req):
        if self.window is None:
            return

        try:
            active_uidoc = getattr(uiapp, "ActiveUIDocument", None)
            if active_uidoc is not None:
                self.window.uidoc = active_uidoc

            doc = self.window.doc
            if not is_valid_object(doc):
                self._done(
                    req,
                    u"The associated Revit document was closed. Please reopen 2D Element Manager.",
                    True,
                    None,
                )
                return

            if req.action == self.REFRESH:
                items = scan_2d_elements(doc)
                self._done(
                    req,
                    u"Scanned {} 2D element(s).".format(len(items)),
                    False,
                    {"items": items},
                )

            elif req.action == self.SELECT:
                id_values = req.payload or []
                sel_count, missing_count = select_elements(doc, self.window.uidoc, id_values)
                msg = u"Selected {} element(s) in Revit.".format(sel_count)
                if missing_count:
                    msg += u" ({} no longer in model)".format(missing_count)
                self._done(req, msg, False, None)

            elif req.action == self.NAVIGATE:
                id_values = req.payload or []
                ok, msg = navigate_and_zoom(doc, self.window.uidoc, id_values)
                self._done(req, msg, not ok, None)

            elif req.action == self.DELETE:
                id_values = req.payload or []
                del_res = delete_elements(doc, id_values)
                refreshed_items = scan_2d_elements(doc)
                self._done(
                    req,
                    del_res.summary_text,
                    False,
                    {"items": refreshed_items, "delete_result": del_res},
                )

        except Exception as ex:
            logger.error("2D Element Manager error: {0}".format(ex))
            logger.debug(traceback.format_exc())
            self._done(req, u"Error: {}".format(to_text(ex)), True, None)

    def _done(self, req, message, is_error, payload):
        window = self.window
        dispatcher = self.ui_dispatcher
        if window is None or self.is_closed:
            return

        def _apply():
            if not self.is_closed and window is not None:
                window._on_external_action_finished(req.action, message, is_error, payload)

        if dispatcher is not None:
            try:
                dispatcher.BeginInvoke(System.Action(_apply))
                return
            except Exception:
                pass
        _apply()

    def GetName(self):
        return "KTool 2D Element Manager External Handler"


class Manager2DWindow(forms.WPFWindow):
    """Modeless WPF window for inspecting, grouping, zooming, exporting, and deleting 2D elements."""

    def __init__(self, doc, uidoc, initial_items, xaml_path, ext_event, ext_handler, state_dict):
        forms.WPFWindow.__init__(self, xaml_path)
        self.doc = doc
        self.uidoc = uidoc
        self.ext_event = ext_event
        self.ext_handler = ext_handler
        self._state = state_dict

        self.ext_handler.window = self
        self.ext_handler.ui_dispatcher = self.Dispatcher

        self._all_items = list(initial_items or [])
        self._filtered_items = []
        self._tree_roots = ObservableCollection[object]()
        self._grid_items = ObservableCollection[object]()
        self._suppress_events = False
        self._is_busy = False

        self._search_timer = DispatcherTimer()
        self._search_timer.Interval = System.TimeSpan.FromMilliseconds(150)
        self._search_timer.Tick += self._on_search_timer_tick

        try:
            self.Icon = None
        except Exception:
            pass

        self._init_controls()
        self._wire_events()
        self._update_doc_header()
        self._refresh_group_checkbox_counts()
        self._apply_filters_and_rebuild()
        self._set_status(u"Loaded {} 2D element(s).".format(len(self._all_items)))

    def is_open(self):
        try:
            return bool(self.IsLoaded and self.IsVisible)
        except Exception:
            return False

    def show_modeless(self):
        try:
            helper = WindowInteropHelper(self)
            helper.Owner = System.Diagnostics.Process.GetCurrentProcess().MainWindowHandle
        except Exception:
            pass
        self.Show()

    def activate(self):
        try:
            if self.WindowState == System.Windows.WindowState.Minimized:
                self.WindowState = System.Windows.WindowState.Normal
            self.Activate()
        except Exception:
            pass

    def _init_controls(self):
        self._suppress_events = True
        try:
            self.SheetFilterCombo.Items.Clear()
            for opt in (
                SHEET_FILTER_ALL,
                SHEET_FILTER_ON_SHEET,
                SHEET_FILTER_NOT_ON_SHEET,
                SHEET_FILTER_MODEL_SPACE,
            ):
                self.SheetFilterCombo.Items.Add(opt)
            self.SheetFilterCombo.SelectedIndex = 0

            self.ElementTreeView.ItemsSource = self._tree_roots
            self.ElementDataGrid.ItemsSource = self._grid_items
        finally:
            self._suppress_events = False

    def _wire_events(self):
        self.RefreshButton.Click += self._on_refresh_clicked
        self.ClearFiltersButton.Click += self._on_clear_filters_clicked
        self.SearchBox.TextChanged += self._on_search_text_changed
        self.SheetFilterCombo.SelectionChanged += self._on_filter_control_changed

        for chk in (
            self.ChkDetailItems,
            self.ChkDetailGroups,
            self.ChkCadFiles,
            self.ChkAnnotations,
        ):
            chk.Checked += self._on_filter_control_changed
            chk.Unchecked += self._on_filter_control_changed

        self.RadioTreeView.Checked += self._on_display_mode_changed
        self.RadioDataGrid.Checked += self._on_display_mode_changed
        self.RadioGroupCategory.Checked += self._on_group_by_changed
        self.RadioGroupView.Checked += self._on_group_by_changed

        self.ExpandAllButton.Click += self._on_expand_all_clicked
        self.CollapseAllButton.Click += self._on_collapse_all_clicked
        self.UncheckAllButton.Click += self._on_uncheck_all_clicked

        self.ElementTreeView.AddHandler(
            ButtonBase.ClickEvent,
            RoutedEventHandler(self._on_tree_checkbox_clicked),
        )
        self.ElementTreeView.SelectedItemChanged += self._on_tree_selection_changed
        self.ElementTreeView.MouseDoubleClick += self._on_tree_double_clicked
        self.ElementDataGrid.SelectionChanged += self._on_grid_selection_changed
        self.ElementDataGrid.MouseDoubleClick += self._on_grid_double_clicked

        self.NavigateButton.Click += self._on_navigate_clicked
        self.SelectButton.Click += self._on_select_clicked
        self.DeleteButton.Click += self._on_delete_clicked
        self.ExportCsvButton.Click += self._on_export_csv_clicked
        self.CloseButton.Click += self._on_close_clicked

        self.PreviewKeyDown += self._on_preview_key_down
        self.Closed += self._on_window_closed

    def _update_doc_header(self):
        title = u"-"
        try:
            if is_valid_object(self.doc) and getattr(self.doc, "Title", None):
                title = to_text(self.doc.Title)
        except Exception:
            pass
        self.SubtitleText.Text = u"Document: {}".format(title)

    def _current_display_mode(self):
        if bool(self.RadioDataGrid.IsChecked):
            return VIEW_MODE_GRID
        return VIEW_MODE_TREE

    def _current_group_by(self):
        if bool(self.RadioGroupView.IsChecked):
            return GROUP_BY_VIEW
        return GROUP_BY_CATEGORY

    def _get_enabled_groups(self):
        groups = set()
        if bool(self.ChkDetailItems.IsChecked):
            groups.add(GROUP_DETAIL_ITEMS)
        if bool(self.ChkDetailGroups.IsChecked):
            groups.add(GROUP_DETAIL_GROUPS)
        if bool(self.ChkCadFiles.IsChecked):
            groups.add(GROUP_CAD_FILES)
        if bool(self.ChkAnnotations.IsChecked):
            groups.add(GROUP_ANNOTATIONS)
        return groups

    def _refresh_group_checkbox_counts(self):
        counts = compute_group_counts(self._all_items)
        self.ChkDetailItems.Content = u"Detail Items ({})".format(counts[GROUP_DETAIL_ITEMS])
        self.ChkDetailGroups.Content = u"Detail Groups ({})".format(counts[GROUP_DETAIL_GROUPS])
        self.ChkCadFiles.Content = u"CAD Files ({})".format(counts[GROUP_CAD_FILES])
        self.ChkAnnotations.Content = u"Annotations ({})".format(counts[GROUP_ANNOTATIONS])

        self.TotalBadgeText.Text = u"Total: {}".format(counts["total"])
        self.OnSheetBadgeText.Text = u"On Sheet: {}".format(counts["on_sheet"])
        not_on_sheet_total = counts["not_on_sheet"] + counts["model_space"]
        self.NotOnSheetBadgeText.Text = u"Not on Sheet: {}".format(not_on_sheet_total)

    def _apply_filters_and_rebuild(self):
        sheet_filter = to_text(self.SheetFilterCombo.SelectedItem or SHEET_FILTER_ALL)
        search_text = to_text(self.SearchBox.Text or u"")
        self.SearchPlaceholder.Visibility = (
            Visibility.Collapsed if search_text else Visibility.Visible
        )

        self._filtered_items = filter_2d_items(
            self._all_items,
            enabled_groups=self._get_enabled_groups(),
            search_text=search_text,
            sheet_filter=sheet_filter,
        )

        self._rebuild_active_view()

    def _rebuild_active_view(self):
        mode = self._current_display_mode()
        group_by = self._current_group_by()

        if mode == VIEW_MODE_TREE:
            self.ElementTreeView.Visibility = Visibility.Visible
            self.ElementDataGrid.Visibility = Visibility.Collapsed
            self.TreeToolbarPanel.Visibility = Visibility.Visible
            self._rebuild_tree(group_by)
        else:
            self.ElementTreeView.Visibility = Visibility.Collapsed
            self.ElementDataGrid.Visibility = Visibility.Visible
            self.TreeToolbarPanel.Visibility = Visibility.Collapsed
            self._rebuild_grid(group_by)

        has_rows = len(self._filtered_items) > 0
        self.EmptyStateText.Visibility = Visibility.Collapsed if has_rows else Visibility.Visible
        self._update_selection_summary()

    def _rebuild_tree(self, group_by):
        self._tree_roots.Clear()
        roots = build_tree_nodes(self._filtered_items, group_by=group_by)
        for root in roots:
            self._tree_roots.Add(root)

    def _rebuild_grid(self, group_by):
        sorted_items = sort_items_for_grouping(self._filtered_items, group_by=group_by)
        self._grid_items.Clear()
        for item in sorted_items:
            self._grid_items.Add(item)

        if HAS_GROUP_DESCRIPTION and _CallableGroupDescription is not None:
            try:
                view = ListCollectionView(self._grid_items)
                view.GroupDescriptions.Clear()
                if group_by == GROUP_BY_VIEW:
                    view.GroupDescriptions.Add(
                        _CallableGroupDescription(lambda it: it.ViewGroupKey)
                    )
                else:
                    view.GroupDescriptions.Add(
                        _CallableGroupDescription(lambda it: it.CategoryGroupKey)
                    )
                self.ElementDataGrid.ItemsSource = view
                return
            except Exception:
                pass
        self.ElementDataGrid.ItemsSource = self._grid_items

    def _get_checked_tree_items(self):
        checked = []
        for root in self._tree_roots:
            checked.extend(root.collect_checked_items())
        return checked

    def _get_selected_items(self):
        if self._current_display_mode() == VIEW_MODE_GRID:
            return list(self.ElementDataGrid.SelectedItems)

        checked = self._get_checked_tree_items()
        if checked:
            return checked

        selected_node = self.ElementTreeView.SelectedItem
        if selected_node is not None and hasattr(selected_node, "collect_leaf_items"):
            return selected_node.collect_leaf_items()
        return []

    def _update_selection_summary(self):
        selected_count = len(self._get_selected_items())
        self.SelectionSummaryText.Text = u"Showing {} / {}  |  Selected: {}".format(
            len(self._filtered_items),
            len(self._all_items),
            selected_count,
        )
        has_selection = selected_count > 0
        self.NavigateButton.IsEnabled = has_selection and not self._is_busy
        self.SelectButton.IsEnabled = has_selection and not self._is_busy
        self.DeleteButton.IsEnabled = has_selection and not self._is_busy
        self.ExportCsvButton.IsEnabled = (len(self._filtered_items) > 0) and not self._is_busy

    def _set_status(self, text, is_error=False):
        self.StatusText.Text = to_text(text)
        self.StatusText.ToolTip = to_text(text)

    def _set_busy(self, busy):
        self._is_busy = bool(busy)
        self.Cursor = Cursors.Wait if busy else None
        self.RefreshButton.IsEnabled = not busy
        self._update_selection_summary()

    def _dispatch_action(self, action, payload=None):
        if self._is_busy:
            return
        if self.ext_event is None or self.ext_handler is None:
            self._set_status(u"ExternalEvent bridge is unavailable.", is_error=True)
            return
        self._set_busy(True)
        self.ext_handler.enqueue(Manager2DRequest(action, payload))
        self.ext_event.Raise()

    def _on_external_action_finished(self, action, message, is_error, payload):
        if payload and "items" in payload:
            self._all_items = list(payload["items"] or [])
            self._update_doc_header()
            self._refresh_group_checkbox_counts()
            self._apply_filters_and_rebuild()

        if payload and "delete_result" in payload:
            del_res = payload["delete_result"]
            if del_res.failed_items:
                preview_lines = []
                for eid_val, reason in del_res.failed_items[:8]:
                    preview_lines.append(u"- ID {}: {}".format(eid_val, reason))
                if len(del_res.failed_items) > 8:
                    preview_lines.append(
                        u"... and {} more.".format(len(del_res.failed_items) - 8)
                    )
                MessageBox.Show(
                    self,
                    u"{}\n\nCould not delete:\n{}".format(
                        del_res.summary_text, u"\n".join(preview_lines)
                    ),
                    TOOL_NAME,
                    MessageBoxButton.OK,
                    MessageBoxImage.Warning,
                )

        self._set_busy(False)
        self._set_status(message, is_error=is_error)

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------

    def _on_refresh_clicked(self, sender, args):
        self._set_status(u"Refreshing 2D elements from model...")
        self._dispatch_action(Manager2DExternalHandler.REFRESH)

    def _on_search_text_changed(self, sender, args):
        if self._suppress_events:
            return
        self.SearchPlaceholder.Visibility = (
            Visibility.Collapsed if self.SearchBox.Text else Visibility.Visible
        )
        self._search_timer.Stop()
        self._search_timer.Start()

    def _on_search_timer_tick(self, sender, args):
        self._search_timer.Stop()
        self._apply_filters_and_rebuild()

    def _on_filter_control_changed(self, sender, args):
        if self._suppress_events:
            return
        self._apply_filters_and_rebuild()

    def _on_clear_filters_clicked(self, sender, args):
        self._suppress_events = True
        try:
            self.SearchBox.Text = u""
            self.SearchPlaceholder.Visibility = Visibility.Visible
            self.SheetFilterCombo.SelectedIndex = 0
            self.ChkDetailItems.IsChecked = True
            self.ChkDetailGroups.IsChecked = True
            self.ChkCadFiles.IsChecked = True
            self.ChkAnnotations.IsChecked = True
        finally:
            self._suppress_events = False
        self._apply_filters_and_rebuild()

    def _on_display_mode_changed(self, sender, args):
        if self._suppress_events:
            return
        self._rebuild_active_view()

    def _on_group_by_changed(self, sender, args):
        if self._suppress_events:
            return
        self._rebuild_active_view()

    def _on_expand_all_clicked(self, sender, args):
        for root in self._tree_roots:
            root.set_expanded_recursive(True)

    def _on_collapse_all_clicked(self, sender, args):
        for root in self._tree_roots:
            root.set_expanded_recursive(False)

    def _on_uncheck_all_clicked(self, sender, args):
        for root in self._tree_roots:
            root.set_checked(False, propagate_children=True, update_parent=False)
        self._update_selection_summary()

    def _on_tree_checkbox_clicked(self, sender, args):
        source = getattr(args, "OriginalSource", None)
        if isinstance(source, CheckBox):
            node = getattr(source, "Tag", None)
            if node is not None and hasattr(node, "set_checked"):
                node.set_checked(bool(source.IsChecked), propagate_children=True, update_parent=True)
            self._update_selection_summary()

    def _on_tree_selection_changed(self, sender, args):
        self._update_selection_summary()

    def _on_grid_selection_changed(self, sender, args):
        self._update_selection_summary()

    def _on_tree_double_clicked(self, sender, args):
        node = self.ElementTreeView.SelectedItem
        if node is not None and getattr(node, "IsLeaf", False) and node.Item is not None:
            self._dispatch_action(
                Manager2DExternalHandler.NAVIGATE,
                [node.Item.ElementIdValue],
            )

    def _on_grid_double_clicked(self, sender, args):
        item = self.ElementDataGrid.SelectedItem
        if item is not None:
            self._dispatch_action(
                Manager2DExternalHandler.NAVIGATE,
                [item.ElementIdValue],
            )

    def _on_navigate_clicked(self, sender, args):
        items = self._get_selected_items()
        if not items:
            self._set_status(u"Select or check at least one element first.")
            return
        self._dispatch_action(
            Manager2DExternalHandler.NAVIGATE,
            [it.ElementIdValue for it in items],
        )

    def _on_select_clicked(self, sender, args):
        items = self._get_selected_items()
        if not items:
            self._set_status(u"Select or check at least one element first.")
            return
        self._dispatch_action(
            Manager2DExternalHandler.SELECT,
            [it.ElementIdValue for it in items],
        )

    def _on_delete_clicked(self, sender, args):
        items = self._get_selected_items()
        if not items:
            self._set_status(u"Select or check at least one element to delete.")
            return

        unique_ids = []
        seen = set()
        pinned_count = 0
        grouped_count = 0
        cad_count = 0
        for it in items:
            if it.ElementIdValue in seen:
                continue
            seen.add(it.ElementIdValue)
            unique_ids.append(it.ElementIdValue)
            if it.IsPinned:
                pinned_count += 1
            if it.InGroupName:
                grouped_count += 1
            if it.Group == GROUP_CAD_FILES:
                cad_count += 1

        warnings = []
        if pinned_count:
            warnings.append(u"- {} pinned element(s) may fail unless unpinned.".format(pinned_count))
        if grouped_count:
            warnings.append(u"- {} element(s) belong to a Group.".format(grouped_count))
        if cad_count:
            warnings.append(u"- {} CAD Link/Import instance(s) included.".format(cad_count))

        msg = u"Are you sure you want to permanently delete {} selected 2D element(s)?".format(
            len(unique_ids)
        )
        if warnings:
            msg += u"\n\nNotes:\n" + u"\n".join(warnings)

        res = MessageBox.Show(
            self,
            msg,
            u"Confirm Delete \u2014 {}".format(TOOL_NAME),
            MessageBoxButton.YesNo,
            MessageBoxImage.Warning,
        )
        if res != MessageBoxResult.Yes:
            return

        self._dispatch_action(Manager2DExternalHandler.DELETE, unique_ids)

    def _on_export_csv_clicked(self, sender, args):
        if not self._filtered_items:
            self._set_status(u"No rows to export.")
            return

        if SaveFileDialog is None:
            self._set_status(u"SaveFileDialog is unavailable.", is_error=True)
            return

        raw_title = u"RevitModel"
        try:
            if is_valid_object(self.doc) and getattr(self.doc, "Title", None):
                raw_title = to_text(self.doc.Title)
        except Exception:
            pass
        safe_title = re.sub(r'[\\/:*?"<>|]+', u"_", raw_title).strip() or u"RevitModel"
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")

        dlg = SaveFileDialog()
        dlg.Title = u"Export 2D Elements to CSV"
        dlg.Filter = u"CSV files (*.csv)|*.csv|All files (*.*)|*.*"
        dlg.DefaultExt = u".csv"
        dlg.FileName = u"2D_Elements_{}_{}.csv".format(safe_title, stamp)

        if dlg.ShowDialog(self):
            try:
                count = export_items_to_csv(self._filtered_items, dlg.FileName)
                self._set_status(
                    u"Exported {} row(s) to {}".format(count, to_text(dlg.FileName))
                )
            except Exception as ex:
                MessageBox.Show(
                    self,
                    u"Failed to export CSV:\n{}".format(to_text(ex)),
                    TOOL_NAME,
                    MessageBoxButton.OK,
                    MessageBoxImage.Error,
                )
                self._set_status(u"CSV export failed: {}".format(to_text(ex)), is_error=True)

    def _on_close_clicked(self, sender, args):
        self.Close()

    def _on_preview_key_down(self, sender, args):
        if args.Key == Key.F5:
            args.Handled = True
            self._on_refresh_clicked(sender, args)
        elif args.Key == Key.F and (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control:
            args.Handled = True
            self.SearchBox.Focus()
            self.SearchBox.SelectAll()
        elif args.Key == Key.Delete:
            focused = Keyboard.FocusedElement
            if not isinstance(focused, TextBox):
                args.Handled = True
                self._on_delete_clicked(sender, args)

    def _on_window_closed(self, sender, args):
        try:
            self._search_timer.Stop()
        except Exception:
            pass

        if self.ext_handler is not None:
            self.ext_handler.is_closed = True
            self.ext_handler.clear()
            self.ext_handler.window = None
        if self.ext_event is not None:
            try:
                self.ext_event.Dispose()
            except Exception:
                pass
        if isinstance(self._state, dict):
            self._state["ui"] = None
            self._state["handler"] = None
            self._state["ext_event"] = None
