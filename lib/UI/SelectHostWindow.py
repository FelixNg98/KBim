# -*- coding: utf-8 -*-
"""Simple WPF Window for inspecting and selecting Revit host elements."""

import os
import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import RoutedEventHandler, Visibility
from System.Windows.Controls import Button
from System.Windows.Controls.Primitives import ButtonBase
from System.Windows.Interop import WindowInteropHelper

from pyrevit import DB, forms

try:
    from Service.host_service import (
        HostResultItem,
        collect_host_items,
        collect_unique_host_ids,
        select_elements_in_revit,
    )
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.host_service import (
        HostResultItem,
        collect_host_items,
        collect_unique_host_ids,
        select_elements_in_revit,
    )
    from lib.Service.revit_compat import to_text


class SelectHostWindow(forms.WPFWindow):
    """Simple WPF dialog/modeless window to inspect and select host elements in Revit."""

    def __init__(self, doc, uidoc, ext_handler=None, ext_event=None, db_module=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "select_host.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.doc = doc
        self.uidoc = uidoc
        self.ext_handler = ext_handler
        self.ext_event = ext_event
        self.db = db_module if db_module is not None else DB

        self._items = ObservableCollection[object]()
        self.HostGrid.ItemsSource = self._items

        try:
            self.Icon = None
        except Exception:
            pass

        self._wire_events()
        self._load_selection()

    def _wire_events(self):
        self.RefreshButton.Click += self._on_refresh_clicked
        self.SelectAllHostsButton.Click += self._on_select_all_hosts_clicked
        self.CloseButton.Click += self._on_close_clicked
        self.HostGrid.MouseDoubleClick += self._on_grid_double_clicked
        self.HostGrid.AddHandler(
            ButtonBase.ClickEvent,
            RoutedEventHandler(self._on_grid_button_clicked),
        )

    def is_open(self):
        try:
            return bool(self.IsLoaded and self.IsVisible)
        except Exception:
            return False

    def refresh_from_revit(self, doc=None, uidoc=None):
        """Update document references and reload host items from current Revit selection."""
        if doc is not None:
            self.doc = doc
        if uidoc is not None:
            self.uidoc = uidoc
        self._load_selection()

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

    def _load_selection(self):
        items = collect_host_items(self.doc, self.uidoc, db_module=self.db)
        self._items.Clear()
        for item in items:
            self._items.Add(item)

        total_count = len(items)
        hosted_count = sum(1 for item in items if item.HasHost)
        unique_host_ids = collect_unique_host_ids(items, db_module=self.db)
        unique_count = len(unique_host_ids)
        no_host_count = total_count - hosted_count

        self.SummaryText.Text = (
            u"Selected: {} element(s)  |  Hosts found: {} ({} unique)  |  No host: {}"
        ).format(total_count, hosted_count, unique_count, no_host_count)

        self.EmptyStateText.Visibility = (
            Visibility.Visible if total_count == 0 else Visibility.Collapsed
        )
        self.SelectAllHostsButton.IsEnabled = unique_count > 0

        if total_count == 0:
            self._set_status(u"No elements currently selected in Revit.")
        elif unique_count == 0:
            self._set_status(u"None of the selected elements have a host.")
        else:
            self._set_status(
                u"Found {} unique host element(s). Click 'Select Host' or 'Select All Hosts'.".format(
                    unique_count
                )
            )

    def _select_host_ids(self, host_ids, label=None):
        if not host_ids:
            self._set_status(u"No host element available to select.")
            return

        def _do_select():
            count = select_elements_in_revit(self.uidoc, host_ids, db_module=self.db)
            if count == 0:
                self._set_status(u"Could not select host element(s) in Revit.")
            elif count == 1 and label:
                self._set_status(u"Selected host in Revit: {}".format(label))
            else:
                self._set_status(u"Selected {} host element(s) in Revit.".format(count))

        self._run_revit_action(_do_select)

    def _on_refresh_clicked(self, sender, args):
        self._run_revit_action(self._load_selection)

    def _on_select_all_hosts_clicked(self, sender, args):
        unique_host_ids = collect_unique_host_ids(list(self._items), db_module=self.db)
        self._select_host_ids(unique_host_ids)

    def _on_grid_button_clicked(self, sender, args):
        btn = args.OriginalSource
        if not isinstance(btn, Button):
            return
        if to_text(getattr(btn, "Tag", u"")) != u"SelectHostRow":
            return

        row_item = btn.DataContext
        if isinstance(row_item, HostResultItem) and row_item.HasHost:
            label = u"{} (ID {})".format(row_item.HostName, row_item.HostIdDisplay)
            self._select_host_ids([row_item.host_id], label=label)

    def _on_grid_double_clicked(self, sender, args):
        row_item = self.HostGrid.SelectedItem
        if isinstance(row_item, HostResultItem) and row_item.HasHost:
            label = u"{} (ID {})".format(row_item.HostName, row_item.HostIdDisplay)
            self._select_host_ids([row_item.host_id], label=label)

    def _on_close_clicked(self, sender, args):
        self.Close()
