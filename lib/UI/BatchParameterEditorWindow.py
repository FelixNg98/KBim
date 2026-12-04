# -*- coding: utf-8 -*-
"""WPF Window binding batch_parameter_editor.xaml to BatchParameterViewModel."""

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
    from Service.revit_compat import to_text
    from ViewModels.batch_parameter_viewmodel import (
        READONLY_FILTER_OPTIONS,
        SCOPE_FILTER_OPTIONS,
        SOURCE_FILTER_OPTIONS,
        STORAGE_FILTER_OPTIONS,
    )
except ImportError:
    from lib.Service.revit_compat import to_text
    from lib.ViewModels.batch_parameter_viewmodel import (
        READONLY_FILTER_OPTIONS,
        SCOPE_FILTER_OPTIONS,
        SOURCE_FILTER_OPTIONS,
        STORAGE_FILTER_OPTIONS,
    )


_BRUSH_CONVERTER = BrushConverter()


def _brush(hex_color):
    """Create a WPF SolidColorBrush from a hex color string."""
    return _BRUSH_CONVERTER.ConvertFromString(hex_color)


class BatchParameterEditorWindow(forms.WPFWindow):
    """Clean MVVM-bound WPF interface for Batch Parameter Editor."""

    def __init__(self, viewmodel, ext_handler=None, ext_event=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "batch_parameter_editor.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.vm = viewmodel
        self.ext_handler = ext_handler
        self.ext_event = ext_event
        self._combiner_window = None
        self._combiner_handler = None
        self._combiner_ext_event = None
        self._suppress_filter_events = False
        self._grid_collection = ObservableCollection[object]()

        try:
            self.Icon = None
        except Exception:
            pass

        self.ParameterGrid.ItemsSource = self._grid_collection
        self._init_filter_controls()
        self._wire_events()

        self.vm.refresh_selection()
        self._sync_all_ui()

    def _init_filter_controls(self):
        self._suppress_filter_events = True
        try:
            self.ScopeComboBox.ItemsSource = list(SCOPE_FILTER_OPTIONS)
            self.ScopeComboBox.SelectedIndex = 0

            self.StorageTypeComboBox.ItemsSource = list(STORAGE_FILTER_OPTIONS)
            self.StorageTypeComboBox.SelectedIndex = 0

            self.SourceComboBox.ItemsSource = list(SOURCE_FILTER_OPTIONS)
            self.SourceComboBox.SelectedIndex = 0

            self.ReadOnlyComboBox.ItemsSource = list(READONLY_FILTER_OPTIONS)
            self.ReadOnlyComboBox.SelectedIndex = 0
        finally:
            self._suppress_filter_events = False

    def _wire_events(self):
        self.CombineValuesButton.Click += self._on_open_combiner_clicked
        self.RefreshButton.Click += self._on_refresh_clicked
        self.SearchBox.TextChanged += self._on_search_text_changed
        self.ClearSearchButton.Click += self._on_clear_search_clicked

        self.ScopeComboBox.SelectionChanged += self._on_filter_dropdown_changed
        self.StorageTypeComboBox.SelectionChanged += self._on_filter_dropdown_changed
        self.SourceComboBox.SelectionChanged += self._on_filter_dropdown_changed
        self.ReadOnlyComboBox.SelectionChanged += self._on_filter_dropdown_changed

        self.ParameterGrid.SelectionChanged += self._on_grid_selection_changed
        self.NewValueTextBox.KeyDown += self._on_new_value_keydown

        self.ValidateButton.Click += self._on_validate_clicked
        self.PreviewButton.Click += self._on_preview_clicked
        self.ApplyButton.Click += self._on_apply_clicked
        self.RenameValueButton.Click += self._on_rename_value_clicked
        self.CancelEditButton.Click += self._on_cancel_edit_clicked
        self.CloseWindowButton.Click += self._on_close_clicked

    def is_open(self):
        try:
            return bool(self.IsLoaded and self.IsVisible)
        except Exception:
            return False

    def show_modeless(self):
        """Display window modelessly owned by the Revit main window."""
        try:
            helper = WindowInteropHelper(self)
            helper.Owner = (
                System.Diagnostics.Process.GetCurrentProcess().MainWindowHandle
            )
        except Exception:
            pass
        self.Show()

    def _run_revit_action(self, callback):
        """Run a Revit API action via ExternalEvent when modeless, or synchronously if modal."""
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
        self._sync_grid()
        self._sync_detail_and_edit_panels()
        self._sync_footer()

    def _sync_header(self):
        snap = self.vm.selection_snapshot
        if snap.IsEmpty:
            self.SelectionBadgeText.Text = u"0 Elements Selected"
        else:
            self.SelectionBadgeText.Text = snap.SummaryText

        total_params = len(self.vm.all_parameters)
        shown_params = len(self.vm.filtered_parameters)
        if total_params == shown_params:
            self.ParameterCountBadgeText.Text = u"{} Parameter(s)".format(total_params)
        else:
            self.ParameterCountBadgeText.Text = u"Showing {} of {} Parameters".format(
                shown_params, total_params
            )

    def _sync_grid(self):
        target_selected = self.vm.selected_parameter
        self._grid_collection.Clear()
        for item in self.vm.filtered_parameters:
            self._grid_collection.Add(item)

        if self.vm.selection_snapshot.IsEmpty:
            self.EmptyStateOverlay.Visibility = Visibility.Visible
            self.EmptyStateTitleText.Text = u"No Elements Selected"
            self.EmptyStateSubtitleText.Text = (
                u"Select one or more elements in the active Revit view and click Refresh Selection."
            )
        elif not self.vm.filtered_parameters:
            self.EmptyStateOverlay.Visibility = Visibility.Visible
            self.EmptyStateTitleText.Text = u"No Matching Parameters"
            self.EmptyStateSubtitleText.Text = (
                u"Adjust or clear your search text and filter dropdowns to see collected parameters."
            )
        else:
            self.EmptyStateOverlay.Visibility = Visibility.Collapsed

        if target_selected is not None and target_selected in self.vm.filtered_parameters:
            self.ParameterGrid.SelectedItem = target_selected

    def _sync_detail_and_edit_panels(self, reset_input_box=True):
        param = self.vm.selected_parameter

        if param is None:
            self.DetailParamNameText.Text = u"No parameter selected"
            self.DetailScopeText.Text = u"-"
            self.DetailSourceText.Text = u"-"
            self.DetailStorageTypeText.Text = u"-"
            self.DetailParamIdText.Text = u"-"
            self.DetailGuidText.Text = u"N/A"
            self.DetailBuiltInText.Text = u"N/A"
            self.DetailReadOnlyText.Text = u"-"
            self.DetailAffectedCountText.Text = u"-"
            self.DetailCurrentValueText.Text = u"-"
            self.TypeWarningBanner.Visibility = Visibility.Collapsed

            self.EditHintText.Text = (
                u"Select an editable parameter from the table to enter a new value."
            )
            self.NewValueTextBox.IsEnabled = False
            self.NewValueTextBox.ToolTip = None
            if reset_input_box:
                self.NewValueTextBox.Text = u""
            self.ValidateButton.IsEnabled = False
            self.PreviewButton.IsEnabled = False
            self.ApplyButton.IsEnabled = False
            self.RenameValueButton.IsEnabled = False
            self.RenameValueButton.ToolTip = (
                u"Select an editable String (text) parameter to rename its values."
            )
            self._sync_feedback_box()
            return

        self.DetailParamNameText.Text = param.ParameterName
        self.DetailScopeText.Text = u"{} Parameter".format(param.Scope)
        if param.source_note:
            self.DetailSourceText.Text = u"{} ({})".format(param.Source, param.source_note)
        else:
            self.DetailSourceText.Text = param.Source

        self.DetailStorageTypeText.Text = u"{}  |  {}".format(
            param.StorageType, param.ParameterTypeDisplay
        )
        self.DetailParamIdText.Text = param.ParameterIdText
        self.DetailGuidText.Text = param.GuidText
        self.DetailBuiltInText.Text = param.BuiltInIdText

        if param.IsReadOnly:
            self.DetailReadOnlyText.Text = u"Yes — {}".format(param.ReadOnlyExplanation)
            self.DetailReadOnlyText.Foreground = _brush("#B91C1C")
        elif param.IsPartiallyReadOnly:
            self.DetailReadOnlyText.Text = u"Partial — {}".format(param.ReadOnlyExplanation)
            self.DetailReadOnlyText.Foreground = _brush("#B45309")
        else:
            self.DetailReadOnlyText.Text = u"No (Editable)"
            self.DetailReadOnlyText.Foreground = _brush("#15803D")

        if param.IsTypeScope:
            self.DetailAffectedCountText.Text = (
                u"{} selected Instance(s) across {} unique Element Type(s)"
            ).format(param.ElementCount, param.UniqueTypeCount)
        else:
            self.DetailAffectedCountText.Text = u"{} selected Element(s)".format(
                param.ElementCount
            )

        if param.HasMultipleValues:
            self.DetailCurrentValueText.Text = u"{}  ({})".format(
                param.CurrentValue, param.DistinctValuesPreview
            )
            self.DetailCurrentValueText.Foreground = _brush("#B45309")
        else:
            self.DetailCurrentValueText.Text = (
                param.CurrentValue if param.CurrentValue != u"" else u"<Empty>"
            )
            self.DetailCurrentValueText.Foreground = _brush("#0F172A")

        if param.IsTypeScope:
            self.TypeWarningText.Text = self.vm.get_type_warning_text()
            self.TypeWarningBanner.Visibility = Visibility.Visible
        else:
            self.TypeWarningBanner.Visibility = Visibility.Collapsed

        self.EditHintText.Text = self.vm.get_input_hint(param)
        editable = param.IsEditable
        self.NewValueTextBox.IsEnabled = editable
        self.ValidateButton.IsEnabled = editable
        self.PreviewButton.IsEnabled = editable
        self.ApplyButton.IsEnabled = editable

        can_rename, rename_tooltip = self.vm.can_rename_selected_parameter()
        self.RenameValueButton.IsEnabled = can_rename
        self.RenameValueButton.ToolTip = rename_tooltip

        if not editable:
            self.NewValueTextBox.ToolTip = param.ReadOnlyExplanation
            if reset_input_box:
                self.NewValueTextBox.Text = u""
        else:
            self.NewValueTextBox.ToolTip = self.vm.get_input_hint(param)
            if reset_input_box:
                if not param.HasMultipleValues and param.StorageType in (u"String", u"Integer"):
                    self.NewValueTextBox.Text = param.CurrentValue
                else:
                    self.NewValueTextBox.Text = u""

        self._sync_feedback_box()

    def _sync_feedback_box(self):
        kind = self.vm.feedback_kind
        msg = self.vm.feedback_text or u"No edit staged."
        self.FeedbackTextBox.Text = msg

        if kind == u"valid":
            self.FeedbackBorder.Background = _brush("#F0FDF4")
            self.FeedbackBorder.BorderBrush = _brush("#86EFAC")
            self.FeedbackTextBox.Foreground = _brush("#166534")
        elif kind == u"error":
            self.FeedbackBorder.Background = _brush("#FEF2F2")
            self.FeedbackBorder.BorderBrush = _brush("#FCA5A5")
            self.FeedbackTextBox.Foreground = _brush("#991B1B")
        elif kind == u"preview":
            self.FeedbackBorder.Background = _brush("#EFF6FF")
            self.FeedbackBorder.BorderBrush = _brush("#93C5FD")
            self.FeedbackTextBox.Foreground = _brush("#1E3A8A")
        else:
            self.FeedbackBorder.Background = _brush("#F8FAFC")
            self.FeedbackBorder.BorderBrush = _brush("#E2E8F0")
            self.FeedbackTextBox.Foreground = _brush("#475569")

    def _sync_footer(self):
        self.StatusText.Text = self.vm.status_message or u"Ready."
        self.SuccessCountText.Text = u"Successful: {}".format(
            self.vm.successful_modifications
        )
        self.SkippedCountText.Text = u"Skipped: {}".format(self.vm.skipped_parameters)
        self.FailedCountText.Text = u"Failed: {}".format(self.vm.failed_modifications)

    def _on_refresh_clicked(self, sender, args):
        def _do_refresh():
            self.vm.refresh_selection()
            self._sync_all_ui()

        self._run_revit_action(_do_refresh)

    def _on_open_combiner_clicked(self, sender, args):
        if self._combiner_window is not None:
            try:
                if self._combiner_window.is_open():
                    self._combiner_window.Activate()
                    self._combiner_window.Focus()
                    return
            except Exception:
                pass
            self._combiner_window = None

        def _launch_combiner():
            try:
                from UI.ParaValueCombinerWindow import ParaValueCombinerWindow
                from UI.RevitExternalEventHandler import create_external_event_bridge
                from ViewModels.para_value_combiner_viewmodel import (
                    ParaValueCombinerViewModel,
                )
            except ImportError:
                from lib.UI.ParaValueCombinerWindow import ParaValueCombinerWindow
                from lib.UI.RevitExternalEventHandler import create_external_event_bridge
                from lib.ViewModels.para_value_combiner_viewmodel import (
                    ParaValueCombinerViewModel,
                )

            comb_vm = ParaValueCombinerViewModel(
                doc=self.vm.doc,
                uidoc=self.vm.uidoc,
                db_module=self.vm.db,
            )
            if self.ext_event is not None:
                c_handler, c_event = create_external_event_bridge()
                comb_win = ParaValueCombinerWindow(
                    viewmodel=comb_vm,
                    ext_handler=c_handler,
                    ext_event=c_event,
                )
                self._combiner_handler = c_handler
                self._combiner_ext_event = c_event
                self._combiner_window = comb_win
                comb_win.show_modeless()
            else:
                comb_win = ParaValueCombinerWindow(viewmodel=comb_vm)
                comb_win.ShowDialog()
                self.vm.refresh_selection()
                self._sync_all_ui()

        self._run_revit_action(_launch_combiner)

    def _on_search_text_changed(self, sender, args):
        if self._suppress_filter_events:
            return
        query = to_text(self.SearchBox.Text or u"")
        self.SearchWatermark.Visibility = (
            Visibility.Collapsed if query else Visibility.Visible
        )
        self.vm.update_filters(search_text=query)
        self._sync_header()
        self._sync_grid()
        self._sync_detail_and_edit_panels()

    def _on_clear_search_clicked(self, sender, args):
        self.SearchBox.Text = u""
        self.SearchBox.Focus()

    def _on_filter_dropdown_changed(self, sender, args):
        if self._suppress_filter_events:
            return
        self.vm.update_filters(
            scope_filter=self.ScopeComboBox.SelectedItem,
            storage_filter=self.StorageTypeComboBox.SelectedItem,
            source_filter=self.SourceComboBox.SelectedItem,
            readonly_filter=self.ReadOnlyComboBox.SelectedItem,
        )
        self._sync_header()
        self._sync_grid()
        self._sync_detail_and_edit_panels()

    def _on_grid_selection_changed(self, sender, args):
        selected = self.ParameterGrid.SelectedItem
        if selected is self.vm.selected_parameter:
            return
        self.vm.select_parameter(selected)
        self._sync_detail_and_edit_panels(reset_input_box=True)

    def _on_new_value_keydown(self, sender, args):
        if args.Key == Key.Enter and self.PreviewButton.IsEnabled:
            self._on_preview_clicked(sender, args)
            args.Handled = True

    def _on_validate_clicked(self, sender, args):
        raw_text = to_text(self.NewValueTextBox.Text or u"")

        def _do_validate():
            self.vm.validate_value(raw_text)
            self._sync_feedback_box()
            self._sync_footer()

        self._run_revit_action(_do_validate)

    def _on_preview_clicked(self, sender, args):
        raw_text = to_text(self.NewValueTextBox.Text or u"")

        def _do_preview():
            self.vm.generate_preview(raw_text)
            self._sync_feedback_box()
            self._sync_footer()

        self._run_revit_action(_do_preview)

    def _on_apply_clicked(self, sender, args):
        raw_text = to_text(self.NewValueTextBox.Text or u"")

        def _do_validate_and_apply():
            validation, preview = self.vm.prepare_apply(raw_text)
            self._sync_feedback_box()
            self._sync_footer()

            if not validation.is_valid or preview is None:
                return

            if preview.ModifiableCount == 0:
                MessageBox.Show(
                    self,
                    u"No editable targets are available for '{}'.".format(
                        preview.parameter_item.ParameterName
                    ),
                    u"Batch Parameter Editor",
                    MessageBoxButton.OK,
                    MessageBoxImage.Information,
                )
                return

            self.vm.feedback_kind = u"preview"
            self.vm.feedback_text = preview.format_summary_text()
            self._sync_feedback_box()

            if preview.RequiresTypeConfirmation:
                prompt_msg = (
                    u"{}\n\n"
                    u"Parameter: {}\n"
                    u"New Value: {}\n"
                    u"Unique Element Types to modify: {}\n"
                    u"Selected Instances using these Types: {}\n\n"
                    u"Do you want to apply this Type Parameter change?"
                ).format(
                    preview.type_warning_message,
                    preview.parameter_item.ParameterName,
                    preview.formatted_new_value or u"<Empty>",
                    preview.ModifiableCount,
                    preview.AffectedElementCount,
                )
                confirm = MessageBox.Show(
                    self,
                    prompt_msg,
                    u"Confirm Type Parameter Modification",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Warning,
                    MessageBoxResult.No,
                )
            else:
                prompt_msg = (
                    u"Apply batch edit to Instance Parameter?\n\n"
                    u"Parameter: {}\n"
                    u"Current Value: {}\n"
                    u"New Value: {}\n"
                    u"Selected Elements to modify: {}\n\n"
                    u"Proceed with Revit Transaction?"
                ).format(
                    preview.parameter_item.ParameterName,
                    preview.parameter_item.CurrentValue or u"<Empty>",
                    preview.formatted_new_value or u"<Empty>",
                    preview.ModifiableCount,
                )
                confirm = MessageBox.Show(
                    self,
                    prompt_msg,
                    u"Confirm Batch Parameter Edit",
                    MessageBoxButton.YesNo,
                    MessageBoxImage.Question,
                    MessageBoxResult.Yes,
                )

            if confirm != MessageBoxResult.Yes:
                self.vm.status_message = u"Batch edit canceled by user."
                self._sync_footer()
                return

            self.vm.execute_apply(raw_text)
            self.ParameterGrid.Items.Refresh()
            self._sync_detail_and_edit_panels(reset_input_box=False)
            self._sync_footer()

        self._run_revit_action(_do_validate_and_apply)

    def _on_rename_value_clicked(self, sender, args):
        can_rename, reason = self.vm.can_rename_selected_parameter()
        if not can_rename or self.vm.selected_parameter is None:
            MessageBox.Show(
                self,
                reason,
                u"Rename Parameter Values",
                MessageBoxButton.OK,
                MessageBoxImage.Information,
            )
            return

        try:
            from UI.RenameValueWindow import RenameValueWindow
            from ViewModels.rename_value_viewmodel import RenameValueViewModel
        except ImportError:
            from lib.UI.RenameValueWindow import RenameValueWindow
            from lib.ViewModels.rename_value_viewmodel import RenameValueViewModel

        rename_vm = RenameValueViewModel(self.vm.selected_parameter)
        dialog = RenameValueWindow(viewmodel=rename_vm, owner=self)
        dialog.ShowDialog()

        if not dialog.is_confirmed or not dialog.target_value_map:
            return

        target_value_map = dict(dialog.target_value_map)

        def _do_apply_rename():
            self.vm.execute_per_target_rename(target_value_map)
            self.ParameterGrid.Items.Refresh()
            self._sync_detail_and_edit_panels(reset_input_box=False)
            self._sync_footer()

        self._run_revit_action(_do_apply_rename)

    def _on_cancel_edit_clicked(self, sender, args):
        self.NewValueTextBox.Text = u""
        self.vm.cancel_pending_edit()
        self._sync_feedback_box()
        self._sync_footer()

    def _on_close_clicked(self, sender, args):
        self.Close()
