# -*- coding: utf-8 -*-
"""Simple WPF Window for searching sheets and selecting their titleblocks in Revit."""

import os
import sys
import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler, Visibility
from System.Windows.Controls import Button, CheckBox
from System.Windows.Controls.Primitives import ButtonBase
from System.Windows.Input import Key
from System.Windows.Interop import WindowInteropHelper

from pyrevit import DB, forms

try:
    from Service.revit_compat import to_text
    from Service.titleblock_service import (
        SheetTitleblockItem,
        collect_sheet_titleblocks,
        collect_unique_titleblock_ids,
        filter_sheet_items,
        get_selected_sheet_id_values,
        select_titleblocks_for_sheets,
    )
except ImportError:
    from lib.Service.revit_compat import to_text
    from lib.Service.titleblock_service import (
        SheetTitleblockItem,
        collect_sheet_titleblocks,
        collect_unique_titleblock_ids,
        filter_sheet_items,
        get_selected_sheet_id_values,
        select_titleblocks_for_sheets,
    )


if "ironpython" in sys.version.lower():
    class SheetRowViewModel(forms.Reactive):
        """IronPython Reactive wrapper so CheckBox TwoWay bindings update immediately."""

        def __init__(self, item):
            super(SheetRowViewModel, self).__init__()
            self.item = item

        @forms.reactive
        def IsSelected(self):
            return self.item.IsSelected

        @IsSelected.setter
        def IsSelected(self, value):
            self.item.IsSelected = bool(value)

        @property
        def SheetNumber(self):
            return self.item.SheetNumber

        @property
        def SheetName(self):
            return self.item.SheetName

        @property
        def TitleblockDisplay(self):
            return self.item.TitleblockDisplay

        @property
        def HasTitleblock(self):
            return self.item.HasTitleblock

        @property
        def sheet_id_value(self):
            return self.item.sheet_id_value

        def matches(self, query):
            return self.item.matches(query)
else:
    class SheetRowViewModel(object):
        """CPython-compatible row wrapper for SheetTitleblockItem."""

        def __init__(self, item):
            self.item = item

        @property
        def IsSelected(self):
            return self.item.IsSelected

        @IsSelected.setter
        def IsSelected(self, value):
            self.item.IsSelected = bool(value)

        @property
        def SheetNumber(self):
            return self.item.SheetNumber

        @property
        def SheetName(self):
            return self.item.SheetName

        @property
        def TitleblockDisplay(self):
            return self.item.TitleblockDisplay

        @property
        def HasTitleblock(self):
            return self.item.HasTitleblock

        @property
        def sheet_id_value(self):
            return self.item.sheet_id_value

        def matches(self, query):
            return self.item.matches(query)


class SelectTitleblockWindow(forms.WPFWindow):
    """Simple WPF dialog/modeless window to search sheets and select their titleblocks."""

    def __init__(self, doc, uidoc, ext_handler=None, ext_event=None, db_module=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "select_titleblock.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.doc = doc
        self.uidoc = uidoc
        self.ext_handler = ext_handler
        self.ext_event = ext_event
        self.db = db_module if db_module is not None else DB

        self._all_rows = []
        self._visible_rows = ObservableCollection[object]()
        self.SheetGrid.ItemsSource = self._visible_rows

        try:
            self.Icon = None
        except Exception:
            pass

        self._wire_events()
        self._load_sheets(sync_selection=True)
        try:
            self.SearchBox.Focus()
        except Exception:
            pass

    def _wire_events(self):
        self.SyncSelectionButton.Click += self._on_sync_selection_clicked
        self.SearchBox.TextChanged += self._on_search_changed
        self.ClearSearchButton.Click += self._on_clear_search_clicked
        self.CheckAllButton.Click += self._on_check_visible_clicked
        self.UncheckAllButton.Click += self._on_uncheck_all_clicked
        self.SelectTitleblocksButton.Click += self._on_select_titleblocks_clicked
        self.CloseButton.Click += self._on_close_clicked
        self.SheetGrid.MouseDoubleClick += self._on_grid_double_clicked
        self.SheetGrid.PreviewKeyDown += self._on_grid_keydown
        self.SheetGrid.AddHandler(
            ButtonBase.ClickEvent,
            RoutedEventHandler(self._on_grid_control_clicked),
        )

    def is_open(self):
        try:
            return bool(self.IsLoaded and self.IsVisible)
        except Exception:
            return False

    def refresh_from_revit(self, doc=None, uidoc=None):
        """Update document references and reload sheets & pre-selected views from Revit."""
        if doc is not None:
            self.doc = doc
        if uidoc is not None:
            self.uidoc = uidoc
        self._load_sheets(sync_selection=True)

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

    def _run_revit_action(self, callback):
        """Run a Revit API action via ExternalEvent when modeless, or directly when modal."""
        if self.ext_event is not None and self.ext_handler is not None:
            def _wrapped(uiapp):
                uidoc = getattr(uiapp, "ActiveUIDocument", None)
                doc = uidoc.Document if uidoc is not None else None
                if doc is not None and uidoc is not None:
                    self.doc = doc
                    self.uidoc = uidoc
                callback()

            def _on_err(err_msg):
                self._set_status(u"Revit API error: {}".format(err_msg))

            self.ext_handler.queue(_wrapped, on_error=_on_err)
            self.ext_event.Raise()
        else:
            callback()

    def _set_status(self, message):
        self.StatusText.Text = to_text(message)

    def _load_sheets(self, sync_selection=True):
        sheet_items = collect_sheet_titleblocks(self.doc, db_module=self.db)
        preselected_ids = (
            get_selected_sheet_id_values(
                self.doc, self.uidoc, sheet_items=sheet_items, db_module=self.db
            )
            if sync_selection
            else set()
        )

        self._all_rows = []
        for item in sheet_items:
            item.IsSelected = item.sheet_id_value in preselected_ids
            self._all_rows.append(SheetRowViewModel(item))

        self._apply_filter()

        if not self._all_rows:
            self._set_status(u"No sheets found in the active document.")
        elif preselected_ids:
            self._set_status(
                u"Synced {} sheet(s) from Revit selection/active view.".format(
                    len(preselected_ids)
                )
            )
        else:
            self._update_status_summary()

    def _apply_filter(self):
        raw_text = self.SearchBox.Text or u""
        query = raw_text.strip()
        self.SearchWatermark.Visibility = (
            Visibility.Collapsed if raw_text else Visibility.Visible
        )
        self.ClearSearchButton.Visibility = (
            Visibility.Visible if raw_text else Visibility.Collapsed
        )

        matched = filter_sheet_items(self._all_rows, query)
        self._visible_rows.Clear()
        for row in matched:
            self._visible_rows.Add(row)

        if not self._all_rows:
            self.EmptyStateText.Text = u"No sheets found in this Revit document."
            self.EmptyStateText.Visibility = Visibility.Visible
        elif not matched:
            self.EmptyStateText.Text = u"No sheets match '{}'.".format(query)
            self.EmptyStateText.Visibility = Visibility.Visible
        else:
            self.EmptyStateText.Visibility = Visibility.Collapsed

        self._update_status_summary()

    def _get_checked_items(self):
        return [row.item for row in self._all_rows if row.IsSelected]

    def _update_status_summary(self):
        total = len(self._all_rows)
        visible = len(self._visible_rows)
        checked_items = self._get_checked_items()
        checked_count = len(checked_items)
        tb_ids = collect_unique_titleblock_ids(checked_items, db_module=self.db)
        tb_count = len(tb_ids)

        self.SelectTitleblocksButton.IsEnabled = tb_count > 0
        if tb_count > 0:
            self.SelectTitleblocksButton.Content = u"Select Titleblocks ({})".format(
                tb_count
            )
        else:
            self.SelectTitleblocksButton.Content = u"Select Titleblocks"

        if visible < total:
            self._set_status(
                u"Showing {} of {} sheet(s)  |  Checked: {}  |  Titleblocks: {}".format(
                    visible, total, checked_count, tb_count
                )
            )
        else:
            self._set_status(
                u"Sheets: {}  |  Checked: {}  |  Titleblocks: {}".format(
                    total, checked_count, tb_count
                )
            )

    def _select_for_items(self, sheet_items, single_label=None):
        if not sheet_items:
            self._set_status(u"Check at least one sheet to select its titleblock.")
            return

        def _do_select():
            count = select_titleblocks_for_sheets(
                self.uidoc, sheet_items, db_module=self.db
            )
            if count == 0:
                self._set_status(
                    u"Selected sheet(s) have no titleblock placed."
                )
            elif count == 1 and single_label:
                self._set_status(
                    u"Selected titleblock for sheet {}.".format(single_label)
                )
            else:
                self._set_status(
                    u"Selected {} titleblock(s) in Revit.".format(count)
                )

        self._run_revit_action(_do_select)

    def _on_sync_selection_clicked(self, sender, args):
        self._run_revit_action(lambda: self._load_sheets(sync_selection=True))

    def _on_search_changed(self, sender, args):
        self._apply_filter()

    def _on_clear_search_clicked(self, sender, args):
        self.SearchBox.Text = u""
        self.SearchBox.Focus()

    def _on_check_visible_clicked(self, sender, args):
        for row in self._visible_rows:
            row.IsSelected = True
        self.SheetGrid.Items.Refresh()
        self._update_status_summary()

    def _on_uncheck_all_clicked(self, sender, args):
        for row in self._all_rows:
            row.IsSelected = False
        self.SheetGrid.Items.Refresh()
        self._update_status_summary()

    def _on_select_titleblocks_clicked(self, sender, args):
        checked_items = self._get_checked_items()
        if not checked_items:
            # If nothing is checked, fall back to highlighted DataGrid rows
            highlighted = [
                row.item
                for row in list(self.SheetGrid.SelectedItems)
                if isinstance(row, SheetRowViewModel)
            ]
            checked_items = highlighted
        self._select_for_items(checked_items)

    def _on_grid_control_clicked(self, sender, args):
        src = args.OriginalSource
        if isinstance(src, CheckBox):
            self._update_status_summary()
            return
        if isinstance(src, Button):
            if to_text(getattr(src, "Tag", u"")) == u"SelectTitleblockRow":
                row = src.DataContext
                if isinstance(row, SheetRowViewModel) and row.HasTitleblock:
                    label = u"{} - {}".format(row.SheetNumber, row.SheetName)
                    self._select_for_items([row.item], single_label=label)

    def _on_grid_double_clicked(self, sender, args):
        row = self.SheetGrid.SelectedItem
        if isinstance(row, SheetRowViewModel) and row.HasTitleblock:
            label = u"{} - {}".format(row.SheetNumber, row.SheetName)
            self._select_for_items([row.item], single_label=label)

    def _on_grid_keydown(self, sender, args):
        if args.Key == Key.Space:
            selected_rows = [
                row
                for row in list(self.SheetGrid.SelectedItems)
                if isinstance(row, SheetRowViewModel)
            ]
            if selected_rows:
                target_state = not all(r.IsSelected for r in selected_rows)
                for row in selected_rows:
                    row.IsSelected = target_state
                self.SheetGrid.Items.Refresh()
                self._update_status_summary()
                args.Handled = True

    def _on_close_clicked(self, sender, args):
        self.Close()
