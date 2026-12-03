# -*- coding: utf-8 -*-
"""Compact WPF Window for toggling Revit Grid bubbles by view-oriented side or end."""

import os
import System
from System.Windows.Interop import WindowInteropHelper
from System.Windows.Media import BrushConverter
from pyrevit import forms

try:
    from Service.grid_bubble_service import (
        SIDE_BOTTOM,
        SIDE_LEFT,
        SIDE_RIGHT,
        SIDE_TOP,
    )
    from Service.revit_compat import get_element_name, to_text
except ImportError:
    from lib.Service.grid_bubble_service import (
        SIDE_BOTTOM,
        SIDE_LEFT,
        SIDE_RIGHT,
        SIDE_TOP,
    )
    from lib.Service.revit_compat import get_element_name, to_text


_BRUSH_CONVERTER = BrushConverter()


def _brush(hex_color):
    return _BRUSH_CONVERTER.ConvertFromString(hex_color)


class GridBubbleToggleWindow(forms.WPFWindow):
    """Compact modal WPF window that toggles grid bubbles live in the active Revit view."""

    def __init__(
        self,
        bubble_service,
        uidoc,
        active_view,
        view_grids,
        selected_grids=None,
        use_selected=False,
        status_message=None,
    ):
        xaml_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "grid_bubble_toggle.xaml",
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

        self.service = bubble_service
        self.uidoc = uidoc
        self.active_view = active_view
        self.view_grids = list(view_grids or [])
        self.selected_grids = list(selected_grids or [])
        self.request_pick_grids = False
        self.request_custom_toggle = False
        self._is_initializing = True

        self._side_controls = {
            SIDE_TOP: (self.TopButton, self.TopButtonTitle, self.TopButtonStatus),
            SIDE_BOTTOM: (self.BottomButton, self.BottomButtonTitle, self.BottomButtonStatus),
            SIDE_LEFT: (self.LeftButton, self.LeftButtonTitle, self.LeftButtonStatus),
            SIDE_RIGHT: (self.RightButton, self.RightButtonTitle, self.RightButtonStatus),
        }

        self._setup_header_and_scope(use_selected, status_message)
        self._wire_events()

        self._is_initializing = False
        self._refresh_ui()

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------
    def _setup_header_and_scope(self, use_selected, status_message):
        view_name = get_element_name(self.active_view, db_module=self.service.db)
        self.ViewSubtitleText.Text = u"Active view: {}".format(view_name)

        self.ScopeViewRadio.Content = u"All Grids in Active View ({})".format(
            len(self.view_grids)
        )
        self.ScopeSelectedRadio.Content = u"Selected Grids ({})".format(
            len(self.selected_grids)
        )
        self.ScopeSelectedRadio.IsEnabled = len(self.selected_grids) > 0

        if use_selected and self.selected_grids:
            self.ScopeSelectedRadio.IsChecked = True
            self.ScopeViewRadio.IsChecked = False
        else:
            self.ScopeViewRadio.IsChecked = True
            self.ScopeSelectedRadio.IsChecked = False

        if status_message:
            self.StatusText.Text = to_text(status_message)

    def _wire_events(self):
        self.ScopeViewRadio.Checked += self._on_scope_changed
        self.ScopeSelectedRadio.Checked += self._on_scope_changed
        self.PickGridsButton.Click += self._on_pick_grids_clicked

        self.TopButton.Click += self._on_top_clicked
        self.BottomButton.Click += self._on_bottom_clicked
        self.LeftButton.Click += self._on_left_clicked
        self.RightButton.Click += self._on_right_clicked

        self.ShowBothButton.Click += self._on_show_both_clicked
        self.SwapEndsButton.Click += self._on_swap_ends_clicked
        self.HideAllButton.Click += self._on_hide_all_clicked
        self.CustomToggleButton.Click += self._on_custom_toggle_clicked
        self.ToggleExtentsButton.Click += self._on_toggle_extents_clicked
        self.CloseButton.Click += self._on_close_clicked

    # ------------------------------------------------------------------
    # State & UI Refresh
    # ------------------------------------------------------------------
    def get_target_grids(self):
        if bool(self.ScopeSelectedRadio.IsChecked) and self.selected_grids:
            return self.selected_grids
        return self.view_grids

    def _apply_side_button_style(self, btn, title_tb, status_tb, stats):
        if stats.total == 0:
            btn.IsEnabled = False
            status_tb.Text = u"N/A"
            try:
                btn.Background = _brush("#F8FAFC")
                btn.BorderBrush = _brush("#E2E8F0")
                title_tb.Foreground = _brush("#94A3B8")
                status_tb.Foreground = _brush("#CBD5E1")
            except Exception:
                pass
            return

        btn.IsEnabled = True
        if stats.all_visible:
            status_tb.Text = u"{}/{} ON".format(stats.visible, stats.total)
            bg, border, fg_title, fg_status = "#EFF6FF", "#2563EB", "#1D4ED8", "#2563EB"
        elif stats.none_visible:
            status_tb.Text = u"0/{} OFF".format(stats.total)
            bg, border, fg_title, fg_status = "#F8FAFC", "#CBD5E1", "#334155", "#64748B"
        else:
            status_tb.Text = u"{}/{} ON".format(stats.visible, stats.total)
            bg, border, fg_title, fg_status = "#FFFBEB", "#F59E0B", "#92400E", "#B45309"

        try:
            btn.Background = _brush(bg)
            btn.BorderBrush = _brush(border)
            title_tb.Foreground = _brush(fg_title)
            status_tb.Foreground = _brush(fg_status)
        except Exception:
            pass

    def _refresh_ui(self):
        if self._is_initializing:
            return

        targets = self.get_target_grids()
        summary = self.service.inspect_bubbles(targets, self.active_view)

        noun = u"Grid" if summary.total_grids == 1 else u"Grids"
        self.CenterCountText.Text = u"{} {}".format(summary.total_grids, noun)
        self.CenterBreakdownText.Text = u"{} V  |  {} H".format(
            summary.vertical_count, summary.horizontal_count
        )

        for side_name, controls in self._side_controls.items():
            btn, title_tb, status_tb = controls
            self._apply_side_button_style(btn, title_tb, status_tb, summary.sides[side_name])

        has_grids = summary.total_grids > 0
        self.ShowBothButton.IsEnabled = has_grids
        self.SwapEndsButton.IsEnabled = has_grids
        self.HideAllButton.IsEnabled = has_grids
        self._update_extents_button(targets)

    def _update_extents_button(self, targets):
        ext_summary = self.service.inspect_extents(targets, self.active_view)
        if ext_summary.total_grids == 0:
            self.ToggleExtentsButton.IsEnabled = False
            self.ToggleExtentsButton.Content = u"2D \u2194 3D Extents (No Grids)"
            return

        self.ToggleExtentsButton.IsEnabled = True
        if ext_summary.all_2d:
            self.ToggleExtentsButton.Content = u"Extents: 2D ({})  \u2192  Switch to 3D".format(
                ext_summary.total_grids
            )
            bg, border, fg = "#F0FDF4", "#86EFAC", "#166534"
        elif ext_summary.all_3d:
            self.ToggleExtentsButton.Content = u"Extents: 3D ({})  \u2192  Switch to 2D".format(
                ext_summary.total_grids
            )
            bg, border, fg = "#F8FAFC", "#CBD5E1", "#334155"
        else:
            self.ToggleExtentsButton.Content = (
                u"Extents: Mixed ({} 2D / {} 3D)  \u2192  Switch to 2D"
            ).format(ext_summary.grids_2d, ext_summary.grids_3d)
            bg, border, fg = "#FFFBEB", "#FCD34D", "#92400E"

        try:
            self.ToggleExtentsButton.Background = _brush(bg)
            self.ToggleExtentsButton.BorderBrush = _brush(border)
            self.ToggleExtentsButton.Foreground = _brush(fg)
        except Exception:
            pass

    def _refresh_revit_view(self):
        if self.uidoc is not None:
            try:
                self.uidoc.RefreshActiveView()
            except Exception:
                pass

    def _set_status(self, message):
        self.StatusText.Text = to_text(message)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _execute_side_toggle(self, side_name):
        targets = self.get_target_grids()
        if not targets:
            self._set_status(u"No target grids available in the active view.")
            return
        try:
            changed, new_state, errors = self.service.toggle_side(
                targets, self.active_view, side_name
            )
            self._refresh_revit_view()
            self._refresh_ui()
            verb = u"Shown" if new_state else u"Hidden"
            msg = u"{} {} bubbles on {} grid(s).".format(
                verb, side_name.capitalize(), changed
            )
            if errors:
                msg = u"{} ({} skipped)".format(msg, len(errors))
            self._set_status(msg)
        except Exception as err:
            self._set_status(u"Failed: {}".format(to_text(err)))

    def _on_scope_changed(self, sender, args):
        self._refresh_ui()

    def _on_pick_grids_clicked(self, sender, args):
        self.request_pick_grids = True
        self.request_custom_toggle = False
        self.Close()

    def _on_custom_toggle_clicked(self, sender, args):
        self.request_custom_toggle = True
        self.request_pick_grids = False
        self.Close()

    def _on_top_clicked(self, sender, args):
        self._execute_side_toggle(SIDE_TOP)

    def _on_bottom_clicked(self, sender, args):
        self._execute_side_toggle(SIDE_BOTTOM)

    def _on_left_clicked(self, sender, args):
        self._execute_side_toggle(SIDE_LEFT)

    def _on_right_clicked(self, sender, args):
        self._execute_side_toggle(SIDE_RIGHT)

    def _on_show_both_clicked(self, sender, args):
        targets = self.get_target_grids()
        if not targets:
            return
        try:
            changed, errors = self.service.set_both_ends(
                targets, self.active_view, show=True
            )
            self._refresh_revit_view()
            self._refresh_ui()
            msg = u"Shown both bubbles on {} grid(s).".format(changed)
            if errors:
                msg = u"{} ({} skipped)".format(msg, len(errors))
            self._set_status(msg)
        except Exception as err:
            self._set_status(u"Failed: {}".format(to_text(err)))

    def _on_hide_all_clicked(self, sender, args):
        targets = self.get_target_grids()
        if not targets:
            return
        try:
            changed, errors = self.service.set_both_ends(
                targets, self.active_view, show=False
            )
            self._refresh_revit_view()
            self._refresh_ui()
            msg = u"Hidden all bubbles on {} grid(s).".format(changed)
            if errors:
                msg = u"{} ({} skipped)".format(msg, len(errors))
            self._set_status(msg)
        except Exception as err:
            self._set_status(u"Failed: {}".format(to_text(err)))

    def _on_swap_ends_clicked(self, sender, args):
        targets = self.get_target_grids()
        if not targets:
            return
        try:
            changed, errors = self.service.swap_ends(targets, self.active_view)
            self._refresh_revit_view()
            self._refresh_ui()
            msg = u"Swapped bubble ends on {} grid(s).".format(changed)
            if errors:
                msg = u"{} ({} skipped)".format(msg, len(errors))
            self._set_status(msg)
        except Exception as err:
            self._set_status(u"Failed: {}".format(to_text(err)))

    def _on_toggle_extents_clicked(self, sender, args):
        targets = self.get_target_grids()
        if not targets:
            self._set_status(u"No target grids available in the active view.")
            return
        try:
            changed, is_now_3d, errors = self.service.toggle_extents_2d_3d(
                targets, self.active_view
            )
            self._refresh_revit_view()
            self._refresh_ui()
            mode_label = u"3D" if is_now_3d else u"2D"
            msg = u"Switched {} grid(s) to {} extents.".format(changed, mode_label)
            if errors:
                msg = u"{} ({} skipped)".format(msg, len(errors))
            self._set_status(msg)
        except Exception as err:
            self._set_status(u"Failed: {}".format(to_text(err)))

    def _on_close_clicked(self, sender, args):
        self.request_pick_grids = False
        self.request_custom_toggle = False
        self.Close()
