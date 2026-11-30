# -*- coding: utf-8 -*-
"""WPF Window controller binding para_value_combiner.xaml to ParaValueCombinerViewModel."""

import os
import System
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    MessageBox,
    MessageBoxButton,
    MessageBoxImage,
    MessageBoxResult,
    Visibility,
)
from System.Windows.Input import Key
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import BrushConverter

from pyrevit import forms

try:
    from Models.combine_rule import (
        OUTPUT_MODE_APPEND,
        OUTPUT_MODE_OPTIONS,
        SEP_CUSTOM,
        SEPARATOR_PRESET_OPTIONS,
    )
    from Service.revit_compat import to_text
    from Utils.parameter_identity_utils import is_same_parameter_identity
    from ViewModels.para_value_combiner_viewmodel import SOURCE_SCOPE_OPTIONS
except ImportError:
    from lib.Models.combine_rule import (
        OUTPUT_MODE_APPEND,
        OUTPUT_MODE_OPTIONS,
        SEP_CUSTOM,
        SEPARATOR_PRESET_OPTIONS,
    )
    from lib.Service.revit_compat import to_text
    from lib.Utils.parameter_identity_utils import is_same_parameter_identity
    from lib.ViewModels.para_value_combiner_viewmodel import SOURCE_SCOPE_OPTIONS


_BRUSH_CONVERTER = BrushConverter()


def _brush(hex_color):
    """Create a WPF SolidColorBrush from a hex string."""
    return _BRUSH_CONVERTER.ConvertFromString(hex_color)


class ParaValueCombinerWindow(forms.WPFWindow):
    """MVVM-driven WPF dialog/modeless window for Parameter Value Combiner."""

    def __init__(self, viewmodel, ext_handler=None, ext_event=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "para_value_combiner.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.vm = viewmodel
        self.ext_handler = ext_handler
        self.ext_event = ext_event
        self._suppress_ui_events = False

        self._available_sources_col = ObservableCollection[object]()
        self._selected_sources_col = ObservableCollection[object]()
        self._dest_options_col = ObservableCollection[object]()
        self._preview_rows_col = ObservableCollection[object]()

        try:
            self.Icon = None
        except Exception:
            pass

        self.AvailableSourceGrid.ItemsSource = self._available_sources_col
        self.SelectedSourceGrid.ItemsSource = self._selected_sources_col
        self.DestinationComboBox.ItemsSource = self._dest_options_col
        self.PreviewDataGrid.ItemsSource = self._preview_rows_col

        self._init_static_dropdowns()
        self._wire_events()

        self.vm.refresh_selection()
        self._sync_all_ui()

    def _init_static_dropdowns(self):
        self._suppress_ui_events = True
        try:
            self.SourceScopeComboBox.ItemsSource = list(SOURCE_SCOPE_OPTIONS)
            self.SourceScopeComboBox.SelectedIndex = 0

            self.SeparatorComboBox.ItemsSource = list(SEPARATOR_PRESET_OPTIONS)
            self.SeparatorComboBox.SelectedIndex = 0

            self.OutputModeComboBox.ItemsSource = list(OUTPUT_MODE_OPTIONS)
            self.OutputModeComboBox.SelectedIndex = 0
        finally:
            self._suppress_ui_events = False

    def _wire_events(self):
        self.RefreshSelectionButton.Click += self._on_refresh_selection_clicked

        self.SourceSearchBox.TextChanged += self._on_source_filter_changed
        self.ClearSourceSearchButton.Click += self._on_clear_source_search_clicked
        self.SourceScopeComboBox.SelectionChanged += self._on_source_filter_changed
        self.AvailableSourceGrid.MouseDoubleClick += self._on_available_source_double_clicked

        self.AddSourceButton.Click += self._on_add_source_clicked
        self.RemoveSourceButton.Click += self._on_remove_source_clicked
        self.MoveUpButton.Click += self._on_move_up_clicked
        self.MoveDownButton.Click += self._on_move_down_clicked
        self.ClearSourcesButton.Click += self._on_clear_sources_clicked

        self.InsertStaticTextButton.Click += self._on_insert_static_text_clicked
        self.StaticTextInputBox.KeyDown += self._on_static_text_keydown
        self.SelectedSourceGrid.SelectionChanged += self._on_selected_source_selection_changed
        self.ItemPrefixTextBox.TextChanged += self._on_selected_item_affix_changed
        self.ItemSuffixTextBox.TextChanged += self._on_selected_item_affix_changed

        self.SeparatorComboBox.SelectionChanged += self._on_combine_rule_changed
        self.CustomSeparatorTextBox.TextChanged += self._on_combine_rule_changed
        self.PrefixTextBox.TextChanged += self._on_combine_rule_changed
        self.SuffixTextBox.TextChanged += self._on_combine_rule_changed
        self.SkipEmptyCheckBox.Checked += self._on_combine_rule_changed
        self.SkipEmptyCheckBox.Unchecked += self._on_combine_rule_changed
        self.OutputModeComboBox.SelectionChanged += self._on_combine_rule_changed
        self.AppendSeparatorTextBox.TextChanged += self._on_combine_rule_changed

        self.DestSearchBox.TextChanged += self._on_dest_filter_changed
        self.EditableStringOnlyCheckBox.Checked += self._on_dest_filter_changed
        self.EditableStringOnlyCheckBox.Unchecked += self._on_dest_filter_changed
        self.DestinationComboBox.SelectionChanged += self._on_destination_selection_changed

        self.RefreshPreviewButton.Click += self._on_refresh_preview_clicked
        self.PreviewActionButton.Click += self._on_refresh_preview_clicked
        self.ApplyActionButton.Click += self._on_apply_clicked
        self.CloseActionButton.Click += self._on_close_clicked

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

    def _run_revit_action(self, callback):
        """Execute Revit API operation via ExternalEvent when modeless, or directly when modal."""
        if self.ext_event is not None and self.ext_handler is not None:
            def _wrapped(uiapp):
                uidoc = getattr(uiapp, "ActiveUIDocument", None)
                doc = uidoc.Document if uidoc is not None else None
                if doc is not None and uidoc is not None:
                    self.vm.bind_document(doc, uidoc)
                callback()

            def _on_err(err_msg):
                self.vm.status_message = u"Revit API error: {}".format(err_msg)
                self._sync_footer()

            self.ext_handler.queue(_wrapped, on_error=_on_err)
            self.ext_event.Raise()
        else:
            callback()

    def _sync_all_ui(self):
        self._sync_header()
        self._sync_available_sources()
        self._sync_selected_sources()
        self._sync_destination_options()
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _sync_header(self):
        snap = self.vm.selection_snapshot
        self.SelectionBadgeText.Text = (
            u"0 Elements Selected" if snap.IsEmpty else snap.SummaryText
        )
        self.ParamCountBadgeText.Text = u"{} Parameter(s)".format(
            len(self.vm.all_parameters)
        )

    def _sync_available_sources(self):
        self._available_sources_col.Clear()
        for item in self.vm.filtered_available_sources:
            self._available_sources_col.Add(item)

    def _sync_selected_sources(self, select_index=None):
        self._selected_sources_col.Clear()
        for item in self.vm.combine_rule.source_items:
            self._selected_sources_col.Add(item)

        if select_index is not None and 0 <= select_index < len(self._selected_sources_col):
            self.SelectedSourceGrid.SelectedIndex = select_index
        self._sync_selected_item_affix_inputs()

    def _sync_selected_item_affix_inputs(self):
        self._suppress_ui_events = True
        try:
            idx = self.SelectedSourceGrid.SelectedIndex
            items = self.vm.combine_rule.source_items
            if 0 <= idx < len(items):
                sel_item = items[idx]
                if sel_item.IsParameter:
                    self.ItemPrefixTextBox.IsEnabled = True
                    self.ItemSuffixTextBox.IsEnabled = True
                    self.ItemPrefixTextBox.Text = sel_item.item_prefix
                    self.ItemSuffixTextBox.Text = sel_item.item_suffix
                else:
                    self.ItemPrefixTextBox.IsEnabled = True
                    self.ItemSuffixTextBox.IsEnabled = False
                    self.ItemPrefixTextBox.Text = sel_item.static_text
                    self.ItemSuffixTextBox.Text = u""
            else:
                self.ItemPrefixTextBox.IsEnabled = False
                self.ItemSuffixTextBox.IsEnabled = False
                self.ItemPrefixTextBox.Text = u""
                self.ItemSuffixTextBox.Text = u""
        finally:
            self._suppress_ui_events = False

    def _sync_destination_options(self):
        self._suppress_ui_events = True
        try:
            self._dest_options_col.Clear()
            selected_opt = None
            curr_dest = self.vm.combine_rule.destination_parameter
            for opt in self.vm.filtered_destination_options:
                self._dest_options_col.Add(opt)
                if is_same_parameter_identity(opt.parameter_item, curr_dest):
                    selected_opt = opt
            self.DestinationComboBox.SelectedItem = selected_opt
        finally:
            self._suppress_ui_events = False

    def _sync_destination_details(self):
        dest = self.vm.combine_rule.destination_parameter
        summary = self.vm.preview_summary

        if dest is None:
            self.DestScopeText.Text = u"-"
            self.DestStorageText.Text = u"-"
            self.DestReadOnlyText.Text = u"Select a String destination parameter"
            self.DestReadOnlyText.Foreground = _brush("#64748B")
            self.DestinationWarningBanner.Visibility = Visibility.Collapsed
            return

        self.DestScopeText.Text = u"{} ({})".format(dest.Scope, dest.OriginDisplay)
        self.DestStorageText.Text = u"{} | {}".format(
            dest.StorageType, dest.ParameterTypeDisplay
        )

        if dest.IsReadOnly:
            self.DestReadOnlyText.Text = u"Yes — {}".format(dest.ReadOnlyExplanation)
            self.DestReadOnlyText.Foreground = _brush("#B91C1C")
        elif dest.IsPartiallyReadOnly:
            self.DestReadOnlyText.Text = u"Partial (Read-only occurrences skipped)"
            self.DestReadOnlyText.Foreground = _brush("#B45309")
        else:
            self.DestReadOnlyText.Text = u"No (Editable on {} element(s))".format(
                dest.ElementCount
            )
            self.DestReadOnlyText.Foreground = _brush("#15803D")

        warning_messages = []
        if summary.type_warning_message:
            warning_messages.append(summary.type_warning_message)
        elif summary.validation_report and not summary.validation_report.is_valid:
            warning_messages.extend(summary.validation_report.errors)
        elif summary.validation_report and summary.validation_report.warnings:
            warning_messages.extend(summary.validation_report.warnings[:2])

        if warning_messages:
            self.DestinationWarningText.Text = u"\n".join(warning_messages)
            self.DestinationWarningBanner.Visibility = Visibility.Visible
        else:
            self.DestinationWarningBanner.Visibility = Visibility.Collapsed

    def _sync_formula_and_preview(self):
        self.FormulaPreviewText.Text = self.vm.combine_rule.build_formula_preview()

        summary = self.vm.preview_summary
        self._preview_rows_col.Clear()
        for row in summary.rows:
            self._preview_rows_col.Add(row)

        self.PreviewEditableBadge.Text = u"Editable: {}".format(summary.EditableCount)
        self.PreviewUnchangedBadge.Text = u"Unchanged: {}".format(summary.UnchangedCount)
        self.PreviewSkippedBadge.Text = u"Skipped: {}".format(summary.SkippedCount)
        self.PreviewInvalidBadge.Text = u"Invalid / Conflict: {}".format(
            summary.InvalidCount
        )

        self.ApplyActionButton.IsEnabled = bool(summary.CanApply)

    def _sync_footer(self):
        val = self.vm.preview_summary.validation_report
        self.FooterStatusText.Text = self.vm.status_message or u"Ready."
        if val is not None and not val.is_valid and not self.vm.selection_snapshot.IsEmpty:
            self.FooterStatusText.Foreground = _brush("#B91C1C")
        else:
            self.FooterStatusText.Foreground = _brush("#334155")

    def _on_refresh_selection_clicked(self, sender, args):
        def _do_refresh():
            self.vm.refresh_selection()
            self._sync_all_ui()

        self._run_revit_action(_do_refresh)

    def _on_source_filter_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        q = to_text(self.SourceSearchBox.Text or u"")
        self.SourceSearchWatermark.Visibility = (
            Visibility.Collapsed if q else Visibility.Visible
        )
        scope_sel = self.SourceScopeComboBox.SelectedItem
        self.vm.apply_source_filters(search_text=q, scope_filter=scope_sel)
        self._sync_available_sources()

    def _on_clear_source_search_clicked(self, sender, args):
        self.SourceSearchBox.Text = u""
        self.SourceSearchBox.Focus()

    def _on_available_source_double_clicked(self, sender, args):
        item = self.AvailableSourceGrid.SelectedItem
        if item is not None:
            self.vm.add_source_parameter(item)
            self._sync_selected_sources(
                select_index=len(self.vm.combine_rule.source_items) - 1
            )
            self._sync_destination_details()
            self._sync_formula_and_preview()
            self._sync_footer()

    def _on_add_source_clicked(self, sender, args):
        selected_items = list(self.AvailableSourceGrid.SelectedItems)
        if not selected_items:
            return
        for p_item in selected_items:
            self.vm.add_source_parameter(p_item)
        self._sync_selected_sources(
            select_index=len(self.vm.combine_rule.source_items) - 1
        )
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_remove_source_clicked(self, sender, args):
        idx = self.SelectedSourceGrid.SelectedIndex
        if idx < 0:
            return
        if self.vm.remove_source_at(idx):
            next_idx = min(idx, len(self.vm.combine_rule.source_items) - 1)
            self._sync_selected_sources(
                select_index=next_idx if next_idx >= 0 else None
            )
            self._sync_destination_details()
            self._sync_formula_and_preview()
            self._sync_footer()

    def _on_move_up_clicked(self, sender, args):
        idx = self.SelectedSourceGrid.SelectedIndex
        if idx <= 0:
            return
        new_idx = self.vm.move_source_up(idx)
        self._sync_selected_sources(select_index=new_idx)
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_move_down_clicked(self, sender, args):
        idx = self.SelectedSourceGrid.SelectedIndex
        if idx < 0:
            return
        new_idx = self.vm.move_source_down(idx)
        self._sync_selected_sources(select_index=new_idx)
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_clear_sources_clicked(self, sender, args):
        self.vm.clear_sources()
        self._sync_selected_sources()
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_insert_static_text_clicked(self, sender, args):
        txt = to_text(self.StaticTextInputBox.Text or u"")
        if txt == u"":
            return
        self.vm.add_static_text_source(txt)
        self.StaticTextInputBox.Text = u""
        self._sync_selected_sources(
            select_index=len(self.vm.combine_rule.source_items) - 1
        )
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_static_text_keydown(self, sender, args):
        if args.Key == Key.Enter:
            self._on_insert_static_text_clicked(sender, args)
            args.Handled = True

    def _on_selected_source_selection_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        self._sync_selected_item_affix_inputs()

    def _on_selected_item_affix_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        idx = self.SelectedSourceGrid.SelectedIndex
        items = self.vm.combine_rule.source_items
        if idx < 0 or idx >= len(items):
            return
        target = items[idx]
        if target.IsStaticText:
            self.vm.update_source_item_affixes(
                idx, static_text=to_text(self.ItemPrefixTextBox.Text or u"")
            )
        else:
            self.vm.update_source_item_affixes(
                idx,
                item_prefix=to_text(self.ItemPrefixTextBox.Text or u""),
                item_suffix=to_text(self.ItemSuffixTextBox.Text or u""),
            )
        self.SelectedSourceGrid.Items.Refresh()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_combine_rule_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        sep_preset = to_text(self.SeparatorComboBox.SelectedItem or u"")
        self.CustomSeparatorTextBox.IsEnabled = sep_preset == SEP_CUSTOM

        out_mode = to_text(self.OutputModeComboBox.SelectedItem or u"")
        self.AppendSeparatorTextBox.IsEnabled = out_mode == OUTPUT_MODE_APPEND

        self.vm.update_combine_options(
            separator_preset=sep_preset,
            custom_separator=to_text(self.CustomSeparatorTextBox.Text or u""),
            prefix=to_text(self.PrefixTextBox.Text or u""),
            suffix=to_text(self.SuffixTextBox.Text or u""),
            skip_empty=bool(self.SkipEmptyCheckBox.IsChecked),
            output_mode=out_mode,
            append_separator=to_text(self.AppendSeparatorTextBox.Text or u""),
        )
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_dest_filter_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        q = to_text(self.DestSearchBox.Text or u"")
        self.DestSearchWatermark.Visibility = (
            Visibility.Collapsed if q else Visibility.Visible
        )
        only_editable_str = bool(self.EditableStringOnlyCheckBox.IsChecked)
        self.vm.apply_destination_filters(
            search_text=q,
            editable_string_only=only_editable_str,
        )
        self._sync_destination_options()
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_destination_selection_changed(self, sender, args):
        if self._suppress_ui_events:
            return
        sel_opt = self.DestinationComboBox.SelectedItem
        param_item = sel_opt.parameter_item if sel_opt is not None else None
        self.vm.set_destination_parameter(param_item)
        self._sync_destination_details()
        self._sync_formula_and_preview()
        self._sync_footer()

    def _on_refresh_preview_clicked(self, sender, args):
        def _do_preview():
            self.vm.refresh_preview()
            self._sync_destination_details()
            self._sync_formula_and_preview()
            self._sync_footer()

        self._run_revit_action(_do_preview)

    def _on_apply_clicked(self, sender, args):
        def _do_apply():
            preview = self.vm.refresh_preview()
            self._sync_destination_details()
            self._sync_formula_and_preview()
            self._sync_footer()

            if not preview.CanApply:
                MessageBox.Show(
                    self,
                    preview.validation_report.PrimaryMessage
                    if not preview.IsValidConfiguration
                    else u"No editable changes are available to apply.",
                    u"Parameter Value Combiner",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information,
                )
                return

            dest = self.vm.combine_rule.destination_parameter
            if preview.is_type_destination:
                confirm_msg = (
                    u"{}\n\n"
                    u"Destination Type Parameter: {}\n"
                    u"Unique Element Types to modify: {}\n"
                    u"Selected Instances using those Types: {}\n\n"
                    u"Proceed with Type Parameter Transaction?"
                ).format(
                    preview.type_warning_message,
                    dest.ParameterName,
                    preview.EditableTypeCount,
                    preview.EditableCount,
                )
                res = MessageBox.Show(
                    self,
                    confirm_msg,
                    u"Confirm Type Parameter Combine",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Warning,
                    MessageBoxResult.No,
                )
            else:
                confirm_msg = (
                    u"Apply combined parameter values?\n\n"
                    u"Destination Parameter: {} (Instance)\n"
                    u"Formula: {}\n"
                    u"Elements to modify: {} (Unchanged: {}, Skipped: {})\n\n"
                    u"Proceed with Revit Transaction?"
                ).format(
                    dest.ParameterName,
                    self.vm.combine_rule.build_formula_preview(),
                    preview.EditableCount,
                    preview.UnchangedCount,
                    preview.SkippedCount,
                )
                res = MessageBox.Show(
                    self,
                    confirm_msg,
                    u"Confirm Parameter Value Combine",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Question,
                    MessageBoxResult.Yes,
                )

            if res != MessageBoxResult.Yes:
                self.vm.status_message = u"Combine operation canceled by user."
                self._sync_footer()
                return

            exec_result = self.vm.execute_apply()
            self._sync_available_sources()
            self._sync_destination_details()
            self._sync_formula_and_preview()
            self._sync_footer()

            MessageBox.Show(
                self,
                exec_result.format_summary_report(),
                u"Parameter Value Combiner — Summary",
                MessageBoxButton.OK,
                MessageBoxImage.Information
                if exec_result.committed
                else MessageBoxImage.Warning,
            )

        self._run_revit_action(_do_apply)

    def _on_close_clicked(self, sender, args):
        self.Close()
