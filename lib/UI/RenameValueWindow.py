# -*- coding: utf-8 -*-
"""WPF Dialog controller binding rename_value_dialog.xaml to RenameValueViewModel."""

import os
from System.Collections.ObjectModel import ObservableCollection
from System.Windows import (
    MessageBox,
    MessageBoxButton,
    MessageBoxImage,
    MessageBoxResult,
    Visibility,
    WindowStartupLocation,
)
from System.Windows.Media import BrushConverter

from pyrevit import forms

try:
    from Models.text_rename_options import CASE_FORMAT_OPTIONS
    from Service.revit_compat import to_text
except ImportError:
    from lib.Models.text_rename_options import CASE_FORMAT_OPTIONS
    from lib.Service.revit_compat import to_text


_BRUSH_CONVERTER = BrushConverter()


def _brush(hex_color):
    """Create a WPF SolidColorBrush from a hex color string."""
    return _BRUSH_CONVERTER.ConvertFromString(hex_color)


class RenameValueWindow(forms.WPFWindow):
    """Modal dialog for Find & Replace, Prefix, Suffix, and Text Formatting with live preview."""

    def __init__(self, viewmodel, owner=None):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "rename_value_dialog.xaml",
        )
        forms.WPFWindow.__init__(self, xaml_path)

        self.vm = viewmodel
        self.is_confirmed = False
        self.target_value_map = {}
        self._suppress_events = False
        self._preview_collection = ObservableCollection[object]()

        try:
            self.Icon = None
        except Exception:
            pass

        if owner is not None:
            try:
                self.Owner = owner
            except Exception:
                pass
        else:
            try:
                setattr(self, "WindowStartupLocation", WindowStartupLocation.CenterScreen)
            except Exception:
                pass

        self.PreviewGrid.ItemsSource = self._preview_collection
        self._init_controls()
        self._wire_events()
        self._sync_ui()

    def _init_controls(self):
        self._suppress_events = True
        try:
            dialog_title = getattr(self.vm, "DialogTitle", None)
            if dialog_title:
                setattr(self, "Title", dialog_title)

            header_title = getattr(self.vm, "HeaderTitle", None)
            if header_title:
                self.HeaderTitleText.Text = header_title

            header_subtitle = getattr(self.vm, "HeaderSubtitle", None)
            if header_subtitle:
                self.HeaderSubtitleText.Text = header_subtitle

            self.ParamNameBadgeText.Text = self.vm.ParameterName or u"Parameter"
            scope_badge_label = getattr(self.vm, "ScopeBadgeLabel", None)
            if scope_badge_label:
                self.ScopeBadgeText.Text = scope_badge_label
            else:
                self.ScopeBadgeText.Text = u"{} Parameter".format(self.vm.ScopeText)

            apply_btn_text = getattr(self.vm, "ApplyButtonText", None)
            if apply_btn_text:
                self.ApplyRenameButton.Content = apply_btn_text

            if self.vm.IsTypeScope:
                self.ScopeBadgeBorder.Background = _brush("#EDE9FE")
                self.ScopeBadgeBorder.BorderBrush = _brush("#DDD6FE")
                self.ScopeBadgeText.Foreground = _brush("#6D28D9")
                self.TypeWarningText.Text = self.vm.TypeWarningText
                self.TypeWarningBanner.Visibility = Visibility.Visible
            else:
                self.TypeWarningBanner.Visibility = Visibility.Collapsed

            self.CaseFormatComboBox.ItemsSource = list(CASE_FORMAT_OPTIONS)
            self.CaseFormatComboBox.SelectedIndex = 0
        finally:
            self._suppress_events = False

    def _wire_events(self):
        self.FindTextBox.TextChanged += self._on_option_changed
        self.ReplaceTextBox.TextChanged += self._on_option_changed
        self.CaseSensitiveCheckBox.Checked += self._on_option_changed
        self.CaseSensitiveCheckBox.Unchecked += self._on_option_changed
        self.UseRegexCheckBox.Checked += self._on_option_changed
        self.UseRegexCheckBox.Unchecked += self._on_option_changed

        self.PrefixTextBox.TextChanged += self._on_option_changed
        self.SuffixTextBox.TextChanged += self._on_option_changed
        self.SkipEmptyCheckBox.Checked += self._on_option_changed
        self.SkipEmptyCheckBox.Unchecked += self._on_option_changed

        self.CaseFormatComboBox.SelectionChanged += self._on_option_changed
        self.TrimWhitespaceCheckBox.Checked += self._on_option_changed
        self.TrimWhitespaceCheckBox.Unchecked += self._on_option_changed
        self.CollapseSpacesCheckBox.Checked += self._on_option_changed
        self.CollapseSpacesCheckBox.Unchecked += self._on_option_changed
        self.RemoveDiacriticsCheckBox.Checked += self._on_option_changed
        self.RemoveDiacriticsCheckBox.Unchecked += self._on_option_changed

        self.ResetButton.Click += self._on_reset_clicked
        self.CancelButton.Click += self._on_cancel_clicked
        self.ApplyRenameButton.Click += self._on_apply_clicked

    def _on_option_changed(self, sender, args):
        if self._suppress_events:
            return
        self.vm.update_options(
            find_text=to_text(self.FindTextBox.Text or u""),
            replace_text=to_text(self.ReplaceTextBox.Text or u""),
            case_sensitive=bool(self.CaseSensitiveCheckBox.IsChecked),
            use_regex=bool(self.UseRegexCheckBox.IsChecked),
            prefix=to_text(self.PrefixTextBox.Text or u""),
            suffix=to_text(self.SuffixTextBox.Text or u""),
            skip_empty=bool(self.SkipEmptyCheckBox.IsChecked),
            case_format=to_text(self.CaseFormatComboBox.SelectedItem or u"No Change"),
            trim_whitespace=bool(self.TrimWhitespaceCheckBox.IsChecked),
            collapse_spaces=bool(self.CollapseSpacesCheckBox.IsChecked),
            remove_diacritics=bool(self.RemoveDiacriticsCheckBox.IsChecked),
        )
        self._sync_ui()

    def _sync_ui(self):
        if self.vm.validation_error:
            self.RegexErrorText.Text = self.vm.validation_error
            self.RegexErrorText.Visibility = Visibility.Visible
        else:
            self.RegexErrorText.Text = u""
            self.RegexErrorText.Visibility = Visibility.Collapsed

        self._preview_collection.Clear()
        for row in self.vm.preview_rows:
            self._preview_collection.Add(row)

        self.ChangedCountText.Text = u"Changed: {}".format(self.vm.ChangedCount)
        self.UnchangedCountText.Text = u"Unchanged: {}".format(self.vm.UnchangedCount)
        self.ReadOnlyCountText.Text = u"Read-only: {}".format(self.vm.ReadOnlyCount)
        self.ApplyRenameButton.IsEnabled = self.vm.CanApply

        if self.vm.validation_error:
            self.FooterSummaryText.Text = self.vm.validation_error
            self.FooterSummaryText.Foreground = _brush("#B91C1C")
        elif self.vm.ChangedCount > 0:
            action_verb = getattr(self.vm, "FooterActionVerb", u"rename")
            default_unit = u"unique Type(s)" if self.vm.IsTypeScope else u"Element(s)"
            unit_label = getattr(self.vm, "TargetUnitLabel", default_unit)
            self.FooterSummaryText.Text = u"Ready to {} {} of {} {}.".format(
                action_verb,
                self.vm.ChangedCount,
                self.vm.TotalTargetCount,
                unit_label,
            )
            self.FooterSummaryText.Foreground = _brush("#15803D")
        else:
            self.FooterSummaryText.Text = (
                u"Enter Find & Replace, Prefix/Suffix, or formatting rules to preview changes."
            )
            self.FooterSummaryText.Foreground = _brush("#475569")

    def _on_reset_clicked(self, sender, args):
        self._suppress_events = True
        try:
            self.FindTextBox.Text = u""
            self.ReplaceTextBox.Text = u""
            self.CaseSensitiveCheckBox.IsChecked = False
            self.UseRegexCheckBox.IsChecked = False
            self.PrefixTextBox.Text = u""
            self.SuffixTextBox.Text = u""
            self.SkipEmptyCheckBox.IsChecked = False
            self.CaseFormatComboBox.SelectedIndex = 0
            self.TrimWhitespaceCheckBox.IsChecked = False
            self.CollapseSpacesCheckBox.IsChecked = False
            self.RemoveDiacriticsCheckBox.IsChecked = False
        finally:
            self._suppress_events = False

        self.vm.reset_options()
        self._sync_ui()

    def _on_cancel_clicked(self, sender, args):
        self.is_confirmed = False
        self.target_value_map = {}
        self.Close()

    def _on_apply_clicked(self, sender, args):
        if not self.vm.CanApply:
            return

        prompt_msg = self.vm.build_confirmation_summary()
        if self.vm.IsTypeScope:
            confirm_title = getattr(
                self.vm, "ConfirmDialogTitle", u"Confirm Type Parameter Rename"
            )
            confirm = MessageBox.Show(
                self,
                prompt_msg,
                confirm_title,
                MessageBoxButton.YesNo,
                MessageBoxImage.Warning,
                MessageBoxResult.No,
            )
        else:
            confirm_title = getattr(
                self.vm, "ConfirmDialogTitle", u"Confirm Rename Parameter Values"
            )
            confirm = MessageBox.Show(
                self,
                prompt_msg,
                confirm_title,
                MessageBoxButton.YesNo,
                MessageBoxImage.Question,
                MessageBoxResult.Yes,
            )

        if confirm != MessageBoxResult.Yes:
            return

        self.target_value_map = self.vm.build_target_value_map()
        self.is_confirmed = True
        self.Close()
