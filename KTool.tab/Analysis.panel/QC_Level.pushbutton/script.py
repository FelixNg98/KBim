# -*- coding: utf-8 -*-

__title__ = 'Check Levels'
__doc__ = """Version = 1.2
Date = 02.12.2026
Author: Mateo Lopez"""

__author__ = 'Mateo Lopez'
__helpurl__ = 'https://www.linkedin.com/in/mateo-lopez/'
__min_revit_ver__ = 2022
__max_revit_ver__ = 2026
__highlight__ = 'new'

import os
import sys


def _ensure_lib_path():
    """Walk up from pushbutton directory and add KTool lib folder to sys.path."""
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        lib_candidate = os.path.join(curr, "lib")
        if os.path.isdir(lib_candidate):
            for p in (lib_candidate, curr):
                if p not in sys.path:
                    sys.path.insert(0, p)
            break
        curr = os.path.dirname(curr)


_ensure_lib_path()

import clr
clr.AddReference('System')
clr.AddReference('PresentationCore')
clr.AddReference('PresentationFramework')
clr.AddReference('WindowsBase')
from System.Collections.Generic import List
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import Visibility

from Autodesk.Revit.DB import ElementId, View3D
from pyrevit import forms

try:
    import UI as _UI_PKG
    from Service.qc_level_logic import (
        QC_NAME_KEY,
        apply_qc_views_and_comments,
        filter_mismatch_items,
        scan_view_for_level_mismatches,
    )
except ImportError:
    import lib.UI as _UI_PKG
    from lib.Service.qc_level_logic import (
        QC_NAME_KEY,
        apply_qc_views_and_comments,
        filter_mismatch_items,
        scan_view_for_level_mismatches,
    )


class QCLevelWindow(forms.WPFWindow):
    """Simple WPF window for inspecting and acting on level mismatches."""

    def __init__(self, doc, uidoc, active_view):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(_UI_PKG.__file__)),
            "qc_level.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.doc = doc
        self.uidoc = uidoc
        self.active_view = active_view
        self._all_elem = []
        self._all_mismatches = []
        self._visible_items = ObservableCollection[object]()
        self._is_updating_filters = False

        self.MismatchedGrid.ItemsSource = self._visible_items
        self.SubtitleText.Text = u"Active 3D View: {}".format(active_view.Name)

        try:
            self.Icon = None
        except Exception:
            pass

        self._wire_events()
        self._run_scan()

    def _wire_events(self):
        self.RescanButton.Click += self._on_rescan_clicked
        self.CategoryFilterCombo.SelectionChanged += self._on_filter_changed
        self.LevelFilterCombo.SelectionChanged += self._on_filter_changed
        self.SearchBox.TextChanged += self._on_filter_changed
        self.ClearFiltersButton.Click += self._on_clear_filters_clicked
        self.MismatchedGrid.MouseDoubleClick += self._on_grid_double_clicked
        self.SelectSelectedButton.Click += self._on_select_clicked
        self.CreateQCButton.Click += self._on_create_qc_clicked
        self.CloseButton.Click += self._on_close_clicked

    def _run_scan(self):
        all_elem, mismatches, err = scan_view_for_level_mismatches(
            self.doc, self.active_view
        )
        self._all_elem = all_elem
        self._all_mismatches = mismatches

        self._populate_filter_combos()
        self._apply_filters()

        if err:
            self.SummaryText.Text = err
            self.StatusText.Text = err
            self.CreateQCButton.IsEnabled = False
            self.SelectSelectedButton.IsEnabled = False
            return

        cat_count = len(set(item.CategoryName for item in mismatches))
        checked_count = len(all_elem)
        mismatch_count = len(mismatches)

        if mismatch_count == 0:
            self.SummaryText.Text = (
                u"Checked: {} element(s) | Congrats! All elements are on the correct level."
                .format(checked_count)
            )
            self.StatusText.Text = u"No level mismatches found."
            self.SelectSelectedButton.IsEnabled = False
            self.CreateQCButton.IsEnabled = True
        else:
            self.SummaryText.Text = (
                u"Checked: {} element(s) | Mismatched: {} | Categories: {}"
                .format(checked_count, mismatch_count, cat_count)
            )
            self.StatusText.Text = (
                u"Found {} element(s) to review. Double-click a row or click 'Select in Revit'."
                .format(mismatch_count)
            )
            self.SelectSelectedButton.IsEnabled = True
            self.CreateQCButton.IsEnabled = True

    def _populate_filter_combos(self):
        self._is_updating_filters = True
        try:
            categories = sorted(set(item.CategoryName for item in self._all_mismatches))
            levels = sorted(set(item.ExpectedLevelName for item in self._all_mismatches))

            self.CategoryFilterCombo.Items.Clear()
            self.CategoryFilterCombo.Items.Add("All Categories")
            for cat in categories:
                self.CategoryFilterCombo.Items.Add(cat)
            self.CategoryFilterCombo.SelectedIndex = 0

            self.LevelFilterCombo.Items.Clear()
            self.LevelFilterCombo.Items.Add("All Levels")
            for lvl in levels:
                self.LevelFilterCombo.Items.Add(lvl)
            self.LevelFilterCombo.SelectedIndex = 0
        finally:
            self._is_updating_filters = False

    def _apply_filters(self):
        cat = self.CategoryFilterCombo.SelectedItem
        lvl = self.LevelFilterCombo.SelectedItem
        query = self.SearchBox.Text

        filtered = filter_mismatch_items(
            self._all_mismatches,
            category_filter=cat,
            level_filter=lvl,
            search_text=query,
        )

        self._visible_items.Clear()
        for item in filtered:
            self._visible_items.Add(item)

        if len(filtered) == 0:
            if len(self._all_mismatches) == 0:
                self.EmptyStateText.Text = u"All checked elements are assigned to the correct level."
            else:
                self.EmptyStateText.Text = u"No elements match the current filters."
            self.EmptyStateText.Visibility = Visibility.Visible
        else:
            self.EmptyStateText.Visibility = Visibility.Collapsed

    def _select_element_ids(self, element_ids):
        if not element_ids:
            self.StatusText.Text = u"Select one or more rows in the table first."
            return
        id_list = List[ElementId](element_ids)
        self.uidoc.Selection.SetElementIds(id_list)
        self.StatusText.Text = u"Selected {} element(s) in Revit.".format(len(element_ids))

    def _on_rescan_clicked(self, sender, args):
        self.active_view = self.doc.ActiveView
        if not isinstance(self.active_view, View3D):
            self.StatusText.Text = u"Active view is no longer a 3D view."
            return
        self.SubtitleText.Text = u"Active 3D View: {}".format(self.active_view.Name)
        self._run_scan()

    def _on_filter_changed(self, sender, args):
        if self._is_updating_filters:
            return
        self._apply_filters()

    def _on_clear_filters_clicked(self, sender, args):
        self._is_updating_filters = True
        try:
            self.CategoryFilterCombo.SelectedIndex = 0
            self.LevelFilterCombo.SelectedIndex = 0
            self.SearchBox.Text = ""
        finally:
            self._is_updating_filters = False
        self._apply_filters()

    def _on_grid_double_clicked(self, sender, args):
        item = self.MismatchedGrid.SelectedItem
        if item is not None:
            self._select_element_ids([item.ElementId])

    def _on_select_clicked(self, sender, args):
        selected_rows = list(self.MismatchedGrid.SelectedItems)
        if not selected_rows:
            selected_rows = list(self._visible_items)
        self._select_element_ids([row.ElementId for row in selected_rows])

    def _on_create_qc_clicked(self, sender, args):
        sch_existed, view_updated, err = apply_qc_views_and_comments(
            self.doc, self._all_elem, self._all_mismatches, qc_name_key=QC_NAME_KEY
        )
        if err:
            forms.alert(
                "Error: {}".format(err),
                title="Script Failed — No Changes Made",
            )
            self.StatusText.Text = u"Failed: {}".format(err)
            return

        sch_status = "updated" if sch_existed else "created"
        if view_updated:
            self.StatusText.Text = (
                u"Comments updated; '{}' schedule {} and 3D view updated."
                .format(QC_NAME_KEY, sch_status)
            )
        else:
            self.StatusText.Text = (
                u"Comments cleared; '{}' schedule {} (no mismatched elements for 3D view)."
                .format(QC_NAME_KEY, sch_status)
            )

    def _on_close_clicked(self, sender, args):
        self.Close()


def main():
    uidoc = __revit__.ActiveUIDocument
    doc = uidoc.Document
    active_view = doc.ActiveView

    if not isinstance(active_view, View3D):
        forms.alert(
            'Please run this script from a 3D view.',
            title='Invalid View',
            warn_icon=True,
            exitscript=True,
        )

    window = QCLevelWindow(doc, uidoc, active_view)
    window.ShowDialog()


if __name__ == '__main__':
    main()
