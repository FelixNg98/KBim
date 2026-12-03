# -*- coding: utf-8 -*-
"""Simple WPF Window for generating Revit Grids with custom spacing and custom naming."""

import os
import System
from System.Windows import Visibility
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import BrushConverter
from pyrevit import forms

try:
    from Service.grid_service import (
        BUBBLE_BOTH,
        BUBBLE_DEFAULT,
        BUBBLE_END,
        BUBBLE_START,
        DIR_NEGATIVE,
        DIR_POSITIVE,
        AxisConfig,
        build_grid_plan,
        format_distance,
        format_name_preview,
    )
    from Service.revit_compat import get_element_name, get_id_value, to_text
except ImportError:
    from lib.Service.grid_service import (
        BUBBLE_BOTH,
        BUBBLE_DEFAULT,
        BUBBLE_END,
        BUBBLE_START,
        DIR_NEGATIVE,
        DIR_POSITIVE,
        AxisConfig,
        build_grid_plan,
        format_distance,
        format_name_preview,
    )
    from lib.Service.revit_compat import get_element_name, get_id_value, to_text


_BRUSH_CONVERTER = BrushConverter()


def _brush(hex_color):
    return _BRUSH_CONVERTER.ConvertFromString(hex_color)


class ChoiceItem(object):
    """Simple ComboBox item exposing DisplayMemberPath='Name' and an arbitrary Value."""

    def __init__(self, name, value):
        self.Name = to_text(name)
        self.Value = value


class GridGeneratorWindow(forms.WPFWindow):
    """Modal WPF window for configuring and previewing orthogonal Revit grids."""

    def __init__(
        self,
        grid_service,
        grid_types,
        existing_names=None,
        can_pick_origin=True,
        initial_state=None,
        status_message=None,
    ):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "grid_generator.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        try:
            helper = WindowInteropHelper(self)
            helper.Owner = (
                System.Diagnostics.Process.GetCurrentProcess().MainWindowHandle
            )
        except Exception:
            pass

        try:
            self.Icon = None
        except Exception:
            pass

        self.service = grid_service
        self.grid_types = list(grid_types or [])
        self.existing_names = set(existing_names or [])
        self.unit_symbol = self.service.get_length_unit_symbol()
        self._is_initializing = True

        # Output properties read by script.py after ShowDialog()
        self.is_confirmed = False
        self.request_pick_origin = False
        self.plan = None
        self.selected_grid_type = None
        self.selected_bubble_mode = BUBBLE_DEFAULT

        self._setup_static_labels(can_pick_origin, status_message)
        self._populate_comboboxes()
        self._apply_initial_state(initial_state)
        self._wire_events()

        self._is_initializing = False
        self._refresh_preview()

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------
    def _setup_static_labels(self, can_pick_origin, status_message):
        self.UnitBadgeText.Text = u"Units: {}".format(self.unit_symbol)
        self.XSpacingLabel.Text = u"Spacing ({})".format(self.unit_symbol)
        self.YSpacingLabel.Text = u"Spacing ({})".format(self.unit_symbol)
        self.OriginXLabel.Text = u"Origin X ({})".format(self.unit_symbol)
        self.OriginYLabel.Text = u"Origin Y ({})".format(self.unit_symbol)
        self.ExtensionLabel.Text = u"Overhang ({})".format(self.unit_symbol)

        self.PickOriginButton.IsEnabled = bool(can_pick_origin)
        if not can_pick_origin:
            self.PickOriginButton.ToolTip = (
                u"Switch to a Plan View to pick an origin point graphically."
            )

        if status_message:
            self.StatusText.Text = to_text(status_message)

    def _populate_comboboxes(self):
        x_dirs = [
            ChoiceItem(u"Left \u2192 Right", DIR_POSITIVE),
            ChoiceItem(u"Right \u2192 Left", DIR_NEGATIVE),
        ]
        self.XDirectionComboBox.ItemsSource = x_dirs
        self.XDirectionComboBox.SelectedIndex = 0

        y_dirs = [
            ChoiceItem(u"Bottom \u2192 Top", DIR_POSITIVE),
            ChoiceItem(u"Top \u2192 Bottom", DIR_NEGATIVE),
        ]
        self.YDirectionComboBox.ItemsSource = y_dirs
        self.YDirectionComboBox.SelectedIndex = 0

        type_items = [
            ChoiceItem(
                get_element_name(gt, db_module=self.service.db),
                gt,
            )
            for gt in self.grid_types
        ]
        self.GridTypeComboBox.ItemsSource = type_items
        if type_items:
            self.GridTypeComboBox.SelectedIndex = 0

        bubble_items = [
            ChoiceItem(u"Grid Type Default", BUBBLE_DEFAULT),
            ChoiceItem(u"Both Ends", BUBBLE_BOTH),
            ChoiceItem(u"End Only", BUBBLE_END),
            ChoiceItem(u"Start Only", BUBBLE_START),
        ]
        self.BubbleModeComboBox.ItemsSource = bubble_items
        self.BubbleModeComboBox.SelectedIndex = 0

    def _select_combo_by_value(self, combobox, target_value):
        items = combobox.ItemsSource
        if items is None:
            return
        for idx, item in enumerate(items):
            if getattr(item, "Value", None) == target_value:
                combobox.SelectedIndex = idx
                return

    def _select_grid_type_by_id(self, target_id_val):
        if target_id_val is None or target_id_val == -1:
            return
        items = self.GridTypeComboBox.ItemsSource
        if items is None:
            return
        for idx, item in enumerate(items):
            elem = getattr(item, "Value", None)
            if elem is not None and get_id_value(getattr(elem, "Id", None)) == target_id_val:
                self.GridTypeComboBox.SelectedIndex = idx
                return

    def _apply_initial_state(self, state):
        default_spacing = self.service.get_default_spacing_pattern()
        default_ext = self.service.get_default_extension()

        if not state:
            self.XEnableCheckBox.IsChecked = True
            self.XSpacingTextBox.Text = default_spacing
            self.XStartNameTextBox.Text = u"1"
            self.XPrefixTextBox.Text = u""
            self.XSuffixTextBox.Text = u""
            self.XCustomNamesTextBox.Text = u""
            self.XSkipIOCheckBox.IsChecked = True

            self.YEnableCheckBox.IsChecked = True
            self.YSpacingTextBox.Text = default_spacing
            self.YStartNameTextBox.Text = u"A"
            self.YPrefixTextBox.Text = u""
            self.YSuffixTextBox.Text = u""
            self.YCustomNamesTextBox.Text = u""
            self.YSkipIOCheckBox.IsChecked = True

            self.OriginXTextBox.Text = u"0"
            self.OriginYTextBox.Text = u"0"
            self.ExtensionTextBox.Text = default_ext
            return

        self.XEnableCheckBox.IsChecked = bool(state.get("x_enabled", True))
        self.XSpacingTextBox.Text = to_text(state.get("x_spacing", default_spacing))
        self.XStartNameTextBox.Text = to_text(state.get("x_start_name", u"1"))
        self.XPrefixTextBox.Text = to_text(state.get("x_prefix", u""))
        self.XSuffixTextBox.Text = to_text(state.get("x_suffix", u""))
        self.XCustomNamesTextBox.Text = to_text(state.get("x_custom_names", u""))
        self.XSkipIOCheckBox.IsChecked = bool(state.get("x_skip_io", True))
        self._select_combo_by_value(
            self.XDirectionComboBox, state.get("x_direction", DIR_POSITIVE)
        )

        self.YEnableCheckBox.IsChecked = bool(state.get("y_enabled", True))
        self.YSpacingTextBox.Text = to_text(state.get("y_spacing", default_spacing))
        self.YStartNameTextBox.Text = to_text(state.get("y_start_name", u"A"))
        self.YPrefixTextBox.Text = to_text(state.get("y_prefix", u""))
        self.YSuffixTextBox.Text = to_text(state.get("y_suffix", u""))
        self.YCustomNamesTextBox.Text = to_text(state.get("y_custom_names", u""))
        self.YSkipIOCheckBox.IsChecked = bool(state.get("y_skip_io", True))
        self._select_combo_by_value(
            self.YDirectionComboBox, state.get("y_direction", DIR_POSITIVE)
        )

        self.OriginXTextBox.Text = to_text(state.get("origin_x", u"0"))
        self.OriginYTextBox.Text = to_text(state.get("origin_y", u"0"))
        self.ExtensionTextBox.Text = to_text(state.get("extension", default_ext))
        self._select_grid_type_by_id(state.get("grid_type_id_val"))
        self._select_combo_by_value(
            self.BubbleModeComboBox, state.get("bubble_mode", BUBBLE_DEFAULT)
        )

    def _wire_events(self):
        text_boxes = (
            self.XSpacingTextBox,
            self.XStartNameTextBox,
            self.XPrefixTextBox,
            self.XSuffixTextBox,
            self.XCustomNamesTextBox,
            self.YSpacingTextBox,
            self.YStartNameTextBox,
            self.YPrefixTextBox,
            self.YSuffixTextBox,
            self.YCustomNamesTextBox,
            self.OriginXTextBox,
            self.OriginYTextBox,
            self.ExtensionTextBox,
        )
        for tb in text_boxes:
            tb.TextChanged += self._on_input_changed

        check_boxes = (
            self.XEnableCheckBox,
            self.XSkipIOCheckBox,
            self.YEnableCheckBox,
            self.YSkipIOCheckBox,
        )
        for cb in check_boxes:
            cb.Checked += self._on_input_changed
            cb.Unchecked += self._on_input_changed

        self.XDirectionComboBox.SelectionChanged += self._on_input_changed
        self.YDirectionComboBox.SelectionChanged += self._on_input_changed
        self.BubbleModeComboBox.SelectionChanged += self._on_input_changed

        self.PickOriginButton.Click += self._on_pick_origin_clicked
        self.CancelButton.Click += self._on_cancel_clicked
        self.CreateButton.Click += self._on_create_clicked

    # ------------------------------------------------------------------
    # State Snapshot (preserved across Pick Origin round-trips)
    # ------------------------------------------------------------------
    def _combo_value(self, combobox, default_val):
        item = combobox.SelectedItem
        if item is None:
            return default_val
        return getattr(item, "Value", default_val)

    def get_state(self):
        grid_type = self._combo_value(self.GridTypeComboBox, None)
        grid_type_id_val = (
            get_id_value(getattr(grid_type, "Id", None))
            if grid_type is not None
            else -1
        )
        return {
            "x_enabled": bool(self.XEnableCheckBox.IsChecked),
            "x_spacing": to_text(self.XSpacingTextBox.Text),
            "x_start_name": to_text(self.XStartNameTextBox.Text),
            "x_prefix": to_text(self.XPrefixTextBox.Text),
            "x_suffix": to_text(self.XSuffixTextBox.Text),
            "x_custom_names": to_text(self.XCustomNamesTextBox.Text),
            "x_skip_io": bool(self.XSkipIOCheckBox.IsChecked),
            "x_direction": self._combo_value(self.XDirectionComboBox, DIR_POSITIVE),
            "y_enabled": bool(self.YEnableCheckBox.IsChecked),
            "y_spacing": to_text(self.YSpacingTextBox.Text),
            "y_start_name": to_text(self.YStartNameTextBox.Text),
            "y_prefix": to_text(self.YPrefixTextBox.Text),
            "y_suffix": to_text(self.YSuffixTextBox.Text),
            "y_custom_names": to_text(self.YCustomNamesTextBox.Text),
            "y_skip_io": bool(self.YSkipIOCheckBox.IsChecked),
            "y_direction": self._combo_value(self.YDirectionComboBox, DIR_POSITIVE),
            "origin_x": to_text(self.OriginXTextBox.Text),
            "origin_y": to_text(self.OriginYTextBox.Text),
            "extension": to_text(self.ExtensionTextBox.Text),
            "grid_type_id_val": grid_type_id_val,
            "bubble_mode": self._combo_value(self.BubbleModeComboBox, BUBBLE_DEFAULT),
        }

    # ------------------------------------------------------------------
    # Live Validation & Preview
    # ------------------------------------------------------------------
    def _parse_single_number(self, text_value, field_label):
        raw = to_text(text_value).strip().replace(u",", u".")
        if raw == u"":
            raise ValueError(u"{} cannot be empty.".format(field_label))
        try:
            return float(raw)
        except ValueError:
            raise ValueError(
                u"{} '{}' is not a valid number.".format(field_label, text_value)
            )

    def _set_axis_preview_style(self, border, text_block, is_error, is_disabled=False):
        try:
            if is_disabled:
                border.Background = _brush("#F8FAFC")
                border.BorderBrush = _brush("#E2E8F0")
                text_block.Foreground = _brush("#94A3B8")
            elif is_error:
                border.Background = _brush("#FEF2F2")
                border.BorderBrush = _brush("#FECACA")
                text_block.Foreground = _brush("#B91C1C")
            else:
                border.Background = _brush("#F8FAFC")
                border.BorderBrush = _brush("#E2E8F0")
                text_block.Foreground = _brush("#334155")
        except Exception:
            pass

    def _set_summary_style(self, is_error):
        try:
            if is_error:
                self.SummaryBorder.Background = _brush("#FEF2F2")
                self.SummaryBorder.BorderBrush = _brush("#FECACA")
                self.SummaryText.Foreground = _brush("#B91C1C")
            else:
                self.SummaryBorder.Background = _brush("#F0FDF4")
                self.SummaryBorder.BorderBrush = _brush("#BBF7D0")
                self.SummaryText.Foreground = _brush("#166534")
        except Exception:
            pass

    def _refresh_preview(self):
        if self._is_initializing:
            return

        x_enabled = bool(self.XEnableCheckBox.IsChecked)
        y_enabled = bool(self.YEnableCheckBox.IsChecked)

        self.XInputsPanel.IsEnabled = x_enabled
        self.XInputsPanel.Opacity = 1.0 if x_enabled else 0.45
        self.XDirectionComboBox.IsEnabled = x_enabled

        self.YInputsPanel.IsEnabled = y_enabled
        self.YInputsPanel.Opacity = 1.0 if y_enabled else 0.45
        self.YDirectionComboBox.IsEnabled = y_enabled

        self.XCustomNamesWatermark.Visibility = (
            Visibility.Collapsed
            if to_text(self.XCustomNamesTextBox.Text).strip()
            else Visibility.Visible
        )
        self.YCustomNamesWatermark.Visibility = (
            Visibility.Collapsed
            if to_text(self.YCustomNamesTextBox.Text).strip()
            else Visibility.Visible
        )

        # Parse placement numbers first
        placement_errors = []
        origin_x = 0.0
        origin_y = 0.0
        extension = 0.0
        try:
            origin_x = self._parse_single_number(self.OriginXTextBox.Text, u"Origin X")
        except ValueError as err:
            placement_errors.append(to_text(err))
        try:
            origin_y = self._parse_single_number(self.OriginYTextBox.Text, u"Origin Y")
        except ValueError as err:
            placement_errors.append(to_text(err))
        try:
            extension = self._parse_single_number(self.ExtensionTextBox.Text, u"Overhang")
        except ValueError as err:
            placement_errors.append(to_text(err))

        x_cfg = AxisConfig(
            enabled=x_enabled,
            spacing_text=self.XSpacingTextBox.Text,
            start_name=self.XStartNameTextBox.Text,
            prefix=self.XPrefixTextBox.Text,
            suffix=self.XSuffixTextBox.Text,
            custom_names_text=self.XCustomNamesTextBox.Text,
            skip_io=bool(self.XSkipIOCheckBox.IsChecked),
            direction=self._combo_value(self.XDirectionComboBox, DIR_POSITIVE),
        )
        y_cfg = AxisConfig(
            enabled=y_enabled,
            spacing_text=self.YSpacingTextBox.Text,
            start_name=self.YStartNameTextBox.Text,
            prefix=self.YPrefixTextBox.Text,
            suffix=self.YSuffixTextBox.Text,
            custom_names_text=self.YCustomNamesTextBox.Text,
            skip_io=bool(self.YSkipIOCheckBox.IsChecked),
            direction=self._combo_value(self.YDirectionComboBox, DIR_POSITIVE),
        )

        plan = build_grid_plan(
            x_config=x_cfg,
            y_config=y_cfg,
            origin_x=origin_x,
            origin_y=origin_y,
            extension=extension,
            existing_names=self.existing_names,
        )

        # Update Vertical (X) axis preview
        if not x_enabled:
            self.XPreviewText.Text = u"Disabled"
            self._set_axis_preview_style(
                self.XPreviewBorder, self.XPreviewText, is_error=False, is_disabled=True
            )
        elif not plan.x_preview.is_valid:
            self.XPreviewText.Text = plan.x_preview.error
            self._set_axis_preview_style(
                self.XPreviewBorder, self.XPreviewText, is_error=True
            )
        else:
            self.XPreviewText.Text = u"{} grids: {}  |  Span: {} {}".format(
                plan.x_preview.grid_count,
                format_name_preview(plan.x_preview.names),
                format_distance(plan.x_preview.total_span),
                self.unit_symbol,
            )
            self._set_axis_preview_style(
                self.XPreviewBorder, self.XPreviewText, is_error=False
            )

        # Update Horizontal (Y) axis preview
        if not y_enabled:
            self.YPreviewText.Text = u"Disabled"
            self._set_axis_preview_style(
                self.YPreviewBorder, self.YPreviewText, is_error=False, is_disabled=True
            )
        elif not plan.y_preview.is_valid:
            self.YPreviewText.Text = plan.y_preview.error
            self._set_axis_preview_style(
                self.YPreviewBorder, self.YPreviewText, is_error=True
            )
        else:
            self.YPreviewText.Text = u"{} grids: {}  |  Span: {} {}".format(
                plan.y_preview.grid_count,
                format_name_preview(plan.y_preview.names),
                format_distance(plan.y_preview.total_span),
                self.unit_symbol,
            )
            self._set_axis_preview_style(
                self.YPreviewBorder, self.YPreviewText, is_error=False
            )

        # Update overall summary & Create button availability
        if placement_errors:
            self.plan = None
            self.SummaryText.Text = placement_errors[0]
            self._set_summary_style(is_error=True)
            self.CreateButton.IsEnabled = False
            return

        if plan.errors:
            self.plan = None
            self.SummaryText.Text = plan.errors[0]
            self._set_summary_style(is_error=True)
            self.CreateButton.IsEnabled = False
            return

        if plan.duplicate_names:
            self.plan = None
            self.SummaryText.Text = (
                u"Duplicate grid names in input: {}. Please adjust Start Name, Prefix, or Custom Names."
            ).format(format_name_preview(plan.duplicate_names, max_visible=8))
            self._set_summary_style(is_error=True)
            self.CreateButton.IsEnabled = False
            return

        if plan.conflicting_names:
            self.plan = None
            self.SummaryText.Text = (
                u"Name conflict with existing grids in project: {}. Change Start Name, Prefix, or Custom Names."
            ).format(format_name_preview(plan.conflicting_names, max_visible=8))
            self._set_summary_style(is_error=True)
            self.CreateButton.IsEnabled = False
            return

        self.plan = plan
        total = len(plan.grid_specs)
        parts = []
        if x_enabled:
            parts.append(u"{} Vertical".format(plan.x_preview.grid_count))
        if y_enabled:
            parts.append(u"{} Horizontal".format(plan.y_preview.grid_count))

        footprint = u"{} \u00d7 {} {}".format(
            format_distance(plan.total_x_span),
            format_distance(plan.total_y_span),
            self.unit_symbol,
        )
        self.SummaryText.Text = u"Ready to create {} grid(s) ({})  |  Footprint: {}".format(
            total, u" + ".join(parts), footprint
        )
        self._set_summary_style(is_error=False)
        self.CreateButton.IsEnabled = True

    # ------------------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------------------
    def _on_input_changed(self, sender, args):
        self._refresh_preview()

    def _on_pick_origin_clicked(self, sender, args):
        self.request_pick_origin = True
        self.is_confirmed = False
        self.Close()

    def _on_cancel_clicked(self, sender, args):
        self.is_confirmed = False
        self.request_pick_origin = False
        self.Close()

    def _on_create_clicked(self, sender, args):
        self._refresh_preview()
        if self.plan is None or not self.plan.is_valid:
            forms.alert(
                self.SummaryText.Text or u"Please fix the highlighted errors before creating grids.",
                title=u"Grid Generator",
            )
            return

        self.selected_grid_type = self._combo_value(self.GridTypeComboBox, None)
        self.selected_bubble_mode = self._combo_value(
            self.BubbleModeComboBox, BUBBLE_DEFAULT
        )
        self.is_confirmed = True
        self.request_pick_origin = False
        self.Close()
