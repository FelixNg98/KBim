# -*- coding: utf-8 -*-
"""Reusable WPF Room Selector dialog with DataGrid for Room-to-Element tools."""

import os
import sys
from System.Collections.Generic import List
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import GridLength, RoutedEventHandler, Visibility
from System.Windows.Controls import CheckBox
from System.Windows.Controls.Primitives import ButtonBase
from System.Windows.Input import Key
from pyrevit import DB, forms

try:
    from Service.RoomServices import RoomServices, get_element_name, get_id_value
except ImportError:
    from lib.Service.RoomServices import RoomServices, get_element_name, get_id_value


class ComboItem(object):
    """Wrapper item for WPF ComboBox DisplayMemberPath='Name'."""

    def __init__(self, element, name=None):
        self.Element = element
        self.Id = element.Id if element is not None else None
        self.Name = name if name is not None else get_element_name(element)


if "ironpython" in sys.version.lower():
    class RoomRowItem(forms.Reactive):
        """Row view-model for the Room DataGrid (Number, Name, IsSelected)."""

        def __init__(self, room, number, name, is_selected=False):
            super(RoomRowItem, self).__init__()
            self.Room = room
            self._number = number or ""
            self._name = name or ""
            self._is_selected = bool(is_selected)

        @property
        def Number(self):
            return self._number

        @property
        def Name(self):
            return self._name

        @forms.reactive
        def IsSelected(self):
            return self._is_selected

        @IsSelected.setter
        def IsSelected(self, value):
            self._is_selected = bool(value)

        def matches(self, query):
            if not query:
                return True
            q = query.lower()
            return q in self._number.lower() or q in self._name.lower()
else:
    class RoomRowItem(object):
        """CPython-compatible row view-model for the Room DataGrid."""

        def __init__(self, room, number, name, is_selected=False):
            self.Room = room
            self._number = number or ""
            self._name = name or ""
            self._is_selected = bool(is_selected)

        @property
        def Number(self):
            return self._number

        @property
        def Name(self):
            return self._name

        @property
        def IsSelected(self):
            return self._is_selected

        @IsSelected.setter
        def IsSelected(self, value):
            self._is_selected = bool(value)

        def matches(self, query):
            if not query:
                return True
            q = query.lower()
            return q in self._number.lower() or q in self._name.lower()


def report_and_select_results(uidoc, title, item_label_singular, item_label_plural, created, errors):
    """Select newly created elements in Revit and show a concise result dialog."""
    if created and uidoc is not None:
        try:
            id_list = List[DB.ElementId]([elem.Id for elem in created])
            uidoc.Selection.SetElementIds(id_list)
        except Exception:
            pass

    count = len(created)
    noun = item_label_singular if count == 1 else item_label_plural
    msg_lines = ["Successfully created {} {}.".format(count, noun)]

    if errors:
        msg_lines.append("")
        msg_lines.append("Skipped / Failed ({}):".format(len(errors)))
        for room_label, err in errors[:10]:
            msg_lines.append(" - {}: {}".format(room_label, err))
        if len(errors) > 10:
            msg_lines.append(" ... and {} more.".format(len(errors) - 10))

    forms.alert("\n".join(msg_lines), title=title)


class RoomSelectorWindow(forms.WPFWindow):
    """Shared WPF Window for selecting rooms, target type, and optional offset."""

    def __init__(
        self,
        room_service,
        element_types,
        window_title="Room Selector",
        subtitle="Select rooms from the table below",
        type_label="Element Type",
        show_offset=True,
        default_offset="0",
        create_button_text="Create",
    ):
        xaml_path = os.path.join(os.path.dirname(__file__), "room_selector.xaml")
        forms.WPFWindow.__init__(self, xaml_path)

        self.service = room_service
        self._all_room_items = []
        self._visible_collection = ObservableCollection[object]()

        # Output properties read by caller when dialog succeeds
        self.is_confirmed = False
        self.selected_rooms = []
        self.selected_type = None
        self.offset_internal = 0.0

        # Configure labels and title
        self.Title = window_title
        self.TitleText.Text = window_title
        self.SubtitleText.Text = subtitle
        self.TypeLabel.Text = type_label
        self.CreateButton.Content = create_button_text

        # Configure Offset visibility and unit label
        self._show_offset = bool(show_offset)
        if self._show_offset:
            unit_symbol = self.service.get_length_unit_symbol()
            self.OffsetLabel.Text = "Height Offset ({})".format(unit_symbol)
            self.OffsetTextBox.Text = str(default_offset)
        else:
            self.OffsetPanel.Visibility = Visibility.Collapsed
            self.OffsetSpacerColumn.Width = GridLength(0)
            self.OffsetValueColumn.Width = GridLength(0)

        # Populate Type ComboBox
        self._populate_types(element_types)

        # Populate Level ComboBox and select active level
        self._populate_levels()

        # Bind DataGrid source
        self.RoomGrid.ItemsSource = self._visible_collection

        # Load rooms for initial level
        self._reload_rooms_for_selected_level()

        # Wire UI events programmatically (compatible with IronPython and CPython)
        self.LevelComboBox.SelectionChanged += self._on_level_changed
        self.SearchBox.TextChanged += self._on_search_changed
        self.CheckAllButton.Click += self._on_check_all
        self.UncheckAllButton.Click += self._on_uncheck_all
        self.CancelButton.Click += self._on_cancel
        self.CreateButton.Click += self._on_create
        self.RoomGrid.PreviewKeyDown += self._on_grid_keydown
        self.RoomGrid.AddHandler(
            ButtonBase.ClickEvent,
            RoutedEventHandler(self._on_grid_checkbox_click),
        )

    # ------------------------------------------------------------------
    # Data Initialization
    # ------------------------------------------------------------------
    def _populate_types(self, element_types):
        type_items = [ComboItem(t) for t in element_types]
        self.TypeComboBox.ItemsSource = type_items
        if type_items:
            self.TypeComboBox.SelectedIndex = 0

    def _populate_levels(self):
        levels = self.service.get_all_levels()
        active_level = self.service.get_active_level()
        active_id = get_id_value(active_level.Id) if active_level else -1

        level_items = []
        selected_idx = 0
        for idx, lvl in enumerate(levels):
            item = ComboItem(lvl)
            level_items.append(item)
            if get_id_value(lvl.Id) == active_id:
                selected_idx = idx

        self.LevelComboBox.ItemsSource = level_items
        if level_items:
            self.LevelComboBox.SelectedIndex = selected_idx

    def _reload_rooms_for_selected_level(self):
        selected_level_item = self.LevelComboBox.SelectedItem
        if selected_level_item is None:
            self._all_room_items = []
        else:
            rooms = self.service.get_rooms_in_level(selected_level_item.Element)
            self._all_room_items = [
                RoomRowItem(
                    room=r,
                    number=RoomServices.get_room_number(r),
                    name=RoomServices.get_room_name(r),
                    is_selected=False,
                )
                for r in rooms
            ]
        self._apply_filter()

    def _apply_filter(self):
        query = (self.SearchBox.Text or "").strip()
        self.SearchWatermark.Visibility = (
            Visibility.Collapsed if query else Visibility.Visible
        )

        self._visible_collection.Clear()
        for item in self._all_room_items:
            if item.matches(query):
                self._visible_collection.Add(item)

        self._update_selected_count()

    def _update_selected_count(self):
        total_count = len(self._all_room_items)
        checked_count = sum(1 for item in self._all_room_items if item.IsSelected)
        self.SelectedCountText.Text = "Selected: {} of {} rooms".format(
            checked_count, total_count
        )

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------
    def _on_level_changed(self, sender, args):
        self._reload_rooms_for_selected_level()

    def _on_search_changed(self, sender, args):
        self._apply_filter()

    def _on_check_all(self, sender, args):
        for item in self._visible_collection:
            item.IsSelected = True
        self.RoomGrid.Items.Refresh()
        self._update_selected_count()

    def _on_uncheck_all(self, sender, args):
        for item in self._visible_collection:
            item.IsSelected = False
        self.RoomGrid.Items.Refresh()
        self._update_selected_count()

    def _on_grid_checkbox_click(self, sender, args):
        checkbox = args.OriginalSource
        if not isinstance(checkbox, CheckBox):
            return

        clicked_item = checkbox.DataContext
        if not isinstance(clicked_item, RoomRowItem):
            return

        new_state = bool(checkbox.IsChecked)
        clicked_item.IsSelected = new_state

        # If multiple rows are highlighted and user clicked a checkbox inside the selection,
        # apply the toggle across all highlighted rows.
        selected_rows = list(self.RoomGrid.SelectedItems)
        if len(selected_rows) > 1 and clicked_item in selected_rows:
            for row_item in selected_rows:
                if isinstance(row_item, RoomRowItem):
                    row_item.IsSelected = new_state
            self.RoomGrid.Items.Refresh()

        self._update_selected_count()

    def _on_grid_keydown(self, sender, args):
        if args.Key == Key.Space and self.RoomGrid.SelectedItems.Count > 0:
            selected_rows = [
                r for r in self.RoomGrid.SelectedItems if isinstance(r, RoomRowItem)
            ]
            if selected_rows:
                target_state = not all(r.IsSelected for r in selected_rows)
                for row_item in selected_rows:
                    row_item.IsSelected = target_state
                self.RoomGrid.Items.Refresh()
                self._update_selected_count()
                args.Handled = True

    def _on_cancel(self, sender, args):
        self.is_confirmed = False
        self.Close()

    def _on_create(self, sender, args):
        type_item = self.TypeComboBox.SelectedItem
        if type_item is None or type_item.Element is None:
            forms.alert("Please select an element type.", title=self.Title)
            return

        chosen_rooms = [item.Room for item in self._all_room_items if item.IsSelected]
        if not chosen_rooms:
            forms.alert("Please check at least one room in the table.", title=self.Title)
            return

        offset_internal = 0.0
        if self._show_offset:
            raw_offset = (self.OffsetTextBox.Text or "").strip().replace(",", ".")
            if raw_offset == "":
                raw_offset = "0"
            try:
                user_offset = float(raw_offset)
                offset_internal = self.service.to_internal_length(user_offset)
            except ValueError:
                forms.alert(
                    "Invalid Height Offset '{}'. Please enter a valid number.".format(
                        self.OffsetTextBox.Text
                    ),
                    title=self.Title,
                )
                return

        self.selected_type = type_item.Element
        self.selected_rooms = chosen_rooms
        self.offset_internal = offset_internal
        self.is_confirmed = True
        self.Close()
