# -*- coding: utf-8 -*-
"""Modeless WPF UI and ExternalEventHandler for 2D Element Manager."""

from collections import deque
import datetime
import re
import time
import traceback

import clr
clr.AddReference("System")
clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

import System
from System.Collections.Generic import List as DotNetList
from System.Windows import (
    ContentElement,
    LogicalTreeHelper,
    MessageBox,
    MessageBoxButton,
    MessageBoxImage,
    MessageBoxResult,
    RoutedEventHandler,
    Visibility,
)
from System.Windows.Controls import (
    CheckBox,
    ComboBox,
    DataGridRow,
    TextBox,
    TreeViewItem,
)
from System.Windows.Controls.Primitives import ButtonBase, ScrollBar
from System.Windows.Data import ListCollectionView
from System.Windows.Input import Cursors, Key, Keyboard, ModifierKeys
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import BrushConverter, Visual, VisualTreeHelper
from System.Windows.Media.Media3D import Visual3D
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
        same_document,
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
        same_document,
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

_LARGE_DATASET_THRESHOLD = 5000
_DEBOUNCE_NORMAL_MS = 120
_DEBOUNCE_LARGE_MS = 250
_BRUSH_CONVERTER = BrushConverter()
_STATUS_NORMAL_BRUSH = _BRUSH_CONVERTER.ConvertFromString("#475569")
_STATUS_ERROR_BRUSH = _BRUSH_CONVERTER.ConvertFromString("#DC2626")
for _br in (_STATUS_NORMAL_BRUSH, _STATUS_ERROR_BRUSH):
    try:
        if _br is not None and _br.CanFreeze:
            _br.Freeze()
    except Exception:
        pass


def _find_visual_ancestor(source, target_types):
    """Walk WPF logical/visual tree safely from OriginalSource to find an ancestor."""
    current = source
    while current is not None:
        if isinstance(current, target_types):
            return current
        try:
            if isinstance(current, (Visual, Visual3D)):
                current = VisualTreeHelper.GetParent(current)
            elif isinstance(current, ContentElement):
                current = LogicalTreeHelper.GetParent(current)
            else:
                break
        except Exception:
            break
    return None


def _to_dotnet_object_list(items):
    """Convert Python iterable to a single off-screen .NET List[object] without change events."""
    net_list = DotNetList[object](len(items))
    for item in items:
        net_list.Add(item)
    return net_list


def _doc_title_safe(doc):
    try:
        if is_valid_object(doc) and getattr(doc, "Title", None):
            return to_text(doc.Title)
    except Exception:
        pass
    return u"-"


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
        if (
            request.action == self.REFRESH
            and self._queue
            and self._queue[-1].action == self.REFRESH
        ):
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
        if self.window is None or self.is_closed:
            return

        try:
            active_uidoc = getattr(uiapp, "ActiveUIDocument", None)
            active_doc = getattr(active_uidoc, "Document", None) if active_uidoc is not None else None
            bound_doc = self.window.doc
            bound_valid = is_valid_object(bound_doc)
            active_valid = is_valid_object(active_doc)

            if req.action == self.REFRESH:
                if not active_valid and not bound_valid:
                    self._done(
                        req,
                        u"No active Revit document found. Open a project and reopen 2D Element Manager.",
                        True,
                        None,
                    )
                    return

                switched_doc = False
                if active_valid and (not bound_valid or not same_document(active_doc, bound_doc)):
                    self.window.doc = active_doc
                    self.window.uidoc = active_uidoc
                    target_doc = active_doc
                    switched_doc = True
                else:
                    if active_valid and same_document(active_doc, bound_doc):
                        self.window.uidoc = active_uidoc
                    target_doc = bound_doc

                t0 = time.time()
                items = scan_2d_elements(target_doc)
                elapsed = time.time() - t0
                if switched_doc:
                    msg = u"Switched to document '{}' — scanned {} 2D element(s) in {:.2f}s.".format(
                        _doc_title_safe(target_doc), len(items), elapsed
                    )
                else:
                    msg = u"Scanned {} 2D element(s) in {:.2f}s.".format(len(items), elapsed)
                self._done(req, msg, False, {"items": items})
                return

            if not bound_valid:
                self._done(
                    req,
                    u"The associated Revit document was closed. Click Refresh (F5) or reopen 2D Element Manager.",
                    True,
                    None,
                )
                return

            if not active_valid:
                self._done(
                    req,
                    u"No active Revit view/document session is available.",
                    True,
                    None,
                )
                return

            if not same_document(active_doc, bound_doc):
                self._done(
                    req,
                    u"Active Revit document changed to '{}'. Switch back to '{}' or click Refresh (F5) first.".format(
                        _doc_title_safe(active_doc), _doc_title_safe(bound_doc)
                    ),
                    True,
                    None,
                )
                return

            self.window.uidoc = active_uidoc

            if req.action == self.SELECT:
                id_values = req.payload or []
                sel_count, missing_count = select_elements(bound_doc, active_uidoc, id_values)
                msg = u"Selected {} element(s) in Revit.".format(sel_count)
                if missing_count:
                    msg += u" ({} no longer in model)".format(missing_count)
                self._done(req, msg, False, None)

            elif req.action == self.NAVIGATE:
                id_values = req.payload or []
                ok, msg = navigate_and_zoom(bound_doc, active_uidoc, id_values)
                self._done(req, msg, not ok, None)

            elif req.action == self.DELETE:
                id_values = req.payload or []
                del_res = delete_elements(bound_doc, id_values)
                if del_res.deleted_count > 0 or del_res.already_missing_count > 0:
                    t0 = time.time()
                    refreshed_items = scan_2d_elements(bound_doc)
                    elapsed = time.time() - t0
                    msg = u"{} (refreshed {} items in {:.2f}s).".format(
                        del_res.summary_text, len(refreshed_items), elapsed
                    )
                    self._done(
                        req,
                        msg,
                        bool(del_res.failed_items) and del_res.deleted_count == 0,
                        {"items": refreshed_items, "delete_result": del_res},
                    )
                else:
                    self._done(
                        req,
                        del_res.summary_text,
                        bool(del_res.failed_items),
                        {"delete_result": del_res},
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

    def __init__(
        self,
        doc,
        uidoc,
        initial_items,
        xaml_path,
        ext_event,
        ext_handler,
        state_dict,
        initial_scan_seconds=None,
    ):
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
        self._tree_roots = []
        self._sorted_cache_key = None
        self._sorted_cache_items = []
        self._last_filter_key = None
        self._tree_dirty = True
        self._grid_dirty = True
        self._built_tree_group_by = None
        self._built_grid_group_by = None

        self._suppress_events = False
        self._suppress_selection_events = False
        self._is_busy = False

        self._search_timer = DispatcherTimer()
        self._update_debounce_interval()
        self._search_timer.Tick += self._on_search_timer_tick

        try:
            self.Icon = None
        except Exception:
            pass

        self._init_controls()
        self._wire_events()
        self._update_doc_header()
        self._refresh_group_checkbox_counts()
        self._apply_filters_and_rebuild(force=True)
        if initial_scan_seconds is not None:
            self._set_status(
                u"Loaded {} 2D element(s) in {:.2f}s.".format(
                    len(self._all_items), float(initial_scan_seconds)
                )
            )
        else:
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

    def request_refresh(self):
        """Public trigger to queue a model re-scan via ExternalEvent."""
        self._set_status(u"Refreshing 2D elements from model...")
        self._dispatch_action(Manager2DExternalHandler.REFRESH)

    def _update_debounce_interval(self):
        delay = (
            _DEBOUNCE_LARGE_MS
            if len(self._all_items) > _LARGE_DATASET_THRESHOLD
            else _DEBOUNCE_NORMAL_MS
        )
        self._search_timer.Interval = System.TimeSpan.FromMilliseconds(delay)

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
        self.SubtitleText.Text = u"Document: {}".format(_doc_title_safe(self.doc))

    def _current_display_mode(self):
        if bool(self.RadioDataGrid.IsChecked):
            return VIEW_MODE_GRID
        return VIEW_MODE_TREE

    def _current_group_by(self):
        if bool(self.RadioGroupView.IsChecked):
            return GROUP_BY_VIEW
        return GROUP_BY_CATEGORY

    def _get_enabled_groups(self):
        groups = []
        if bool(self.ChkDetailItems.IsChecked):
            groups.append(GROUP_DETAIL_ITEMS)
        if bool(self.ChkDetailGroups.IsChecked):
            groups.append(GROUP_DETAIL_GROUPS)
        if bool(self.ChkCadFiles.IsChecked):
            groups.append(GROUP_CAD_FILES)
        if bool(self.ChkAnnotations.IsChecked):
            groups.append(GROUP_ANNOTATIONS)
        return frozenset(groups)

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

    def _get_sorted_filtered_items(self, group_by):
        if self._sorted_cache_key != group_by:
            self._sorted_cache_items = sort_items_for_grouping(
                self._filtered_items, group_by=group_by
            )
            self._sorted_cache_key = group_by
        return self._sorted_cache_items

    def _apply_filters_and_rebuild(self, force=False):
        sheet_filter = to_text(self.SheetFilterCombo.SelectedItem or SHEET_FILTER_ALL)
        raw_search = to_text(self.SearchBox.Text or u"")
        normalized_search = u" ".join(raw_search.strip().lower().split())
        enabled_groups = self._get_enabled_groups()

        self.SearchPlaceholder.Visibility = (
            Visibility.Collapsed if raw_search else Visibility.Visible
        )

        filter_key = (enabled_groups, normalized_search, sheet_filter)
        if not force and filter_key == self._last_filter_key:
            return
        self._last_filter_key = filter_key

        self._filtered_items = filter_2d_items(
            self._all_items,
            enabled_groups=enabled_groups,
            search_text=normalized_search,
            sheet_filter=sheet_filter,
        )
        self._sorted_cache_key = None
        self._sorted_cache_items = []
        self._tree_dirty = True
        self._grid_dirty = True
        self._sync_active_view()

    def _sync_active_view(self):
        mode = self._current_display_mode()
        group_by = self._current_group_by()

        if mode == VIEW_MODE_TREE:
            self.ElementTreeView.Visibility = Visibility.Visible
            self.ElementDataGrid.Visibility = Visibility.Collapsed
            self.TreeToolbarPanel.Visibility = Visibility.Visible
            if self._tree_dirty or self._built_tree_group_by != group_by:
                self._rebuild_tree(group_by)
        else:
            self.ElementTreeView.Visibility = Visibility.Collapsed
            self.ElementDataGrid.Visibility = Visibility.Visible
            self.TreeToolbarPanel.Visibility = Visibility.Collapsed
            if self._grid_dirty or self._built_grid_group_by != group_by:
                self._rebuild_grid(group_by)

        has_rows = len(self._filtered_items) > 0
        self.EmptyStateText.Visibility = Visibility.Collapsed if has_rows else Visibility.Visible
        self._update_selection_summary()

    def _rebuild_tree(self, group_by):
        sorted_items = self._get_sorted_filtered_items(group_by)
        roots = build_tree_nodes(sorted_items, group_by=group_by, already_sorted=True)
        self._tree_roots = roots
        net_roots = _to_dotnet_object_list(roots)

        self._suppress_selection_events = True
        try:
            self.ElementTreeView.ItemsSource = net_roots
        finally:
            self._suppress_selection_events = False

        self._tree_dirty = False
        self._built_tree_group_by = group_by

    def _rebuild_grid(self, group_by):
        sorted_items = self._get_sorted_filtered_items(group_by)
        net_list = _to_dotnet_object_list(sorted_items)
        items_source = net_list

        if HAS_GROUP_DESCRIPTION and _CallableGroupDescription is not None and sorted_items:
            try:
                view = ListCollectionView(net_list)
                defer = view.DeferRefresh()
                try:
                    view.GroupDescriptions.Clear()
                    if group_by == GROUP_BY_VIEW:
                        view.GroupDescriptions.Add(
                            _CallableGroupDescription(lambda it: it.ViewGroupKey)
                        )
                    else:
                        view.GroupDescriptions.Add(
                            _CallableGroupDescription(lambda it: it.CategoryGroupKey)
                        )
                finally:
                    defer.Dispose()
                items_source = view
            except Exception:
                items_source = net_list

        self._suppress_selection_events = True
        try:
            self.ElementDataGrid.ItemsSource = items_source
        finally:
            self._suppress_selection_events = False

        self._grid_dirty = False
        self._built_grid_group_by = group_by

    def _get_checked_tree_count(self):
        total = 0
        for root in self._tree_roots:
            total += root.CheckedCount
        return total

    def _get_selected_count(self):
        if self._current_display_mode() == VIEW_MODE_GRID:
            try:
                return int(self.ElementDataGrid.SelectedItems.Count)
            except Exception:
                return 0

        checked_count = self._get_checked_tree_count()
        if checked_count > 0:
            return checked_count

        selected_node = self.ElementTreeView.SelectedItem
        if selected_node is not None and hasattr(selected_node, "Count"):
            return int(selected_node.Count)
        return 0

    def _get_checked_tree_items(self):
        checked = []
        for root in self._tree_roots:
            if root.CheckedCount > 0:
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
        selected_count = self._get_selected_count()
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
        msg = to_text(text)
        self.StatusText.Text = msg
        self.StatusText.ToolTip = msg
        try:
            self.StatusText.Foreground = (
                _STATUS_ERROR_BRUSH if is_error else _STATUS_NORMAL_BRUSH
            )
        except Exception:
            pass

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
            self._update_debounce_interval()
            self._update_doc_header()
            self._refresh_group_checkbox_counts()
            self._apply_filters_and_rebuild(force=True)

        if payload and "delete_result" in payload:
            del_res = payload["delete_result"]
            if del_res.failed_items:
                preview_lines = []
                for eid_val, reason in del_res.failed_items[:10]:
                    preview_lines.append(u"- ID {}: {}".format(eid_val, reason))
                if len(del_res.failed_items) > 10:
                    preview_lines.append(
                        u"... and {} more.".format(len(del_res.failed_items) - 10)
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
        self.request_refresh()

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
        self._search_timer.Stop()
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
        self._sync_active_view()

    def _on_group_by_changed(self, sender, args):
        if self._suppress_events:
            return
        self._sync_active_view()

    def _on_expand_all_clicked(self, sender, args):
        if not self._tree_roots:
            return
        max_depth = None
        if len(self._filtered_items) > _LARGE_DATASET_THRESHOLD:
            choice = MessageBox.Show(
                self,
                u"There are {} visible elements. Expanding every leaf node may take a moment.\n\n"
                u"Click Yes to expand all levels, No to expand group branches only, or Cancel.".format(
                    len(self._filtered_items)
                ),
                TOOL_NAME,
                MessageBoxButton.YesNoCancel,
                MessageBoxImage.Information,
            )
            if choice == MessageBoxResult.Cancel:
                return
            if choice == MessageBoxResult.No:
                max_depth = 2 if self._current_group_by() == GROUP_BY_CATEGORY else 1

        self.Cursor = Cursors.Wait
        try:
            for root in self._tree_roots:
                root.set_expanded_recursive(True, max_depth=max_depth)
        finally:
            if not self._is_busy:
                self.Cursor = None

    def _on_collapse_all_clicked(self, sender, args):
        for root in self._tree_roots:
            root.set_expanded_recursive(False)

    def _on_uncheck_all_clicked(self, sender, args):
        for root in self._tree_roots:
            if root.CheckedCount > 0 or root.IsChecked:
                root.set_checked(False, propagate_children=True, update_parent=False)
        self._update_selection_summary()

    def _on_tree_checkbox_clicked(self, sender, args):
        source = getattr(args, "OriginalSource", None)
        if isinstance(source, CheckBox):
            node = getattr(source, "Tag", None)
            if node is not None and hasattr(node, "set_checked"):
                desired = bool(source.IsChecked)
                # Avoid double subtree traversal when TwoWay binding already updated node.IsChecked.
                if node.IsChecked != desired or (desired and node.CheckedCount != node.Count) or (
                    (not desired) and node.CheckedCount != 0
                ):
                    node.set_checked(desired, propagate_children=True, update_parent=True)
            self._update_selection_summary()

    def _on_tree_selection_changed(self, sender, args):
        if self._suppress_selection_events:
            return
        self._update_selection_summary()

    def _on_grid_selection_changed(self, sender, args):
        if self._suppress_selection_events:
            return
        self._update_selection_summary()

    def _on_tree_double_clicked(self, sender, args):
        source = getattr(args, "OriginalSource", None)
        if _find_visual_ancestor(source, (ButtonBase, ScrollBar)) is not None:
            return
        tvi = _find_visual_ancestor(source, TreeViewItem)
        if tvi is None:
            return
        node = getattr(tvi, "DataContext", None)
        if node is not None and getattr(node, "IsLeaf", False) and node.Item is not None:
            args.Handled = True
            self._dispatch_action(
                Manager2DExternalHandler.NAVIGATE,
                [node.Item.ElementIdValue],
            )

    def _on_grid_double_clicked(self, sender, args):
        source = getattr(args, "OriginalSource", None)
        if _find_visual_ancestor(source, (ButtonBase, ScrollBar)) is not None:
            return
        row = _find_visual_ancestor(source, DataGridRow)
        if row is None:
            return
        item = getattr(row, "Item", None)
        if item is not None and hasattr(item, "ElementIdValue"):
            args.Handled = True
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
        nested_count = 0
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
            if getattr(it, "IsNested", False):
                nested_count += 1
            if it.Group == GROUP_CAD_FILES:
                cad_count += 1

        warnings = []
        if pinned_count:
            warnings.append(
                u"- {} pinned element(s) will fail unless unpinned.".format(pinned_count)
            )
        if grouped_count:
            warnings.append(
                u"- {} element(s) belong to a Group.".format(grouped_count)
            )
        if nested_count:
            warnings.append(
                u"- {} nested shared family element(s) cannot be deleted directly.".format(
                    nested_count
                )
            )
        if cad_count:
            warnings.append(
                u"- {} CAD Link/Import instance(s) included.".format(cad_count)
            )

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

        raw_title = _doc_title_safe(self.doc)
        if raw_title == u"-":
            raw_title = u"RevitModel"
        safe_title = re.sub(r'[\\/:*?"<>|]+', u"_", raw_title).strip() or u"RevitModel"
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M")

        dlg = SaveFileDialog()
        dlg.Title = u"Export 2D Elements to CSV"
        dlg.Filter = u"CSV files (*.csv)|*.csv|All files (*.*)|*.*"
        dlg.DefaultExt = u".csv"
        dlg.FileName = u"2D_Elements_{}_{}.csv".format(safe_title, stamp)

        if dlg.ShowDialog(self):
            self.Cursor = Cursors.Wait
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
            finally:
                if not self._is_busy:
                    self.Cursor = None

    def _on_close_clicked(self, sender, args):
        self.Close()

    def _on_preview_key_down(self, sender, args):
        focused = Keyboard.FocusedElement
        if args.Key == Key.F5:
            args.Handled = True
            self.request_refresh()
        elif (
            args.Key == Key.F
            and (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control
        ):
            args.Handled = True
            self.SearchBox.Focus()
            self.SearchBox.SelectAll()
        elif args.Key == Key.Escape and focused is self.SearchBox and self.SearchBox.Text:
            args.Handled = True
            self._search_timer.Stop()
            self.SearchBox.Text = u""
            self._apply_filters_and_rebuild()
        elif args.Key == Key.Enter:
            if isinstance(focused, (TextBox, ButtonBase, ComboBox)):
                return
            if self._current_display_mode() == VIEW_MODE_GRID:
                if self.ElementDataGrid.SelectedItems.Count > 0:
                    args.Handled = True
                    self._on_navigate_clicked(sender, args)
            else:
                node = self.ElementTreeView.SelectedItem
                if node is not None and getattr(node, "IsLeaf", False) and node.Item is not None:
                    args.Handled = True
                    self._dispatch_action(
                        Manager2DExternalHandler.NAVIGATE,
                        [node.Item.ElementIdValue],
                    )
        elif args.Key == Key.Delete:
            if not isinstance(focused, (TextBox, ComboBox)):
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
        if isinstance(self._state, dict) and self._state.get("ui") is self:
            self._state["ui"] = None
            self._state["handler"] = None
            self._state["ext_event"] = None
