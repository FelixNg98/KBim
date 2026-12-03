# -*- coding: utf-8 -*-
"""Entry point for KTool Grid Generator pushbutton."""

__title__ = "Grid\nGenerator"
__author__ = "KTool"
__doc__ = """Grid Generator

Create orthogonal Revit grids (Vertical X and/or Horizontal Y) with custom
spacing patterns (e.g. 3*6000, 4500) and custom naming (auto sequence with
prefix/suffix or explicit custom names) through a simple WPF interface.
"""

import os
import sys
import traceback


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

import clr  # noqa: E402

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from Autodesk.Revit.Exceptions import OperationCanceledException  # noqa: E402
from pyrevit import DB, UI, forms, revit, script  # noqa: E402

from Service.grid_service import GridGeneratorService  # noqa: E402
from Service.host_service import select_elements_in_revit  # noqa: E402
from UI.GridGeneratorWindow import GridGeneratorWindow  # noqa: E402


TITLE = "Grid Generator"


def _format_coord_input(value):
    """Format a picked coordinate cleanly for the Origin X / Y input fields."""
    rounded = round(float(value), 2)
    if abs(rounded - round(rounded)) < 1e-6:
        return u"{}".format(int(round(rounded)))
    return u"{:.2f}".format(rounded).rstrip(u"0").rstrip(u".")


def _show_result_dialog(uidoc, created, errors):
    """Select newly created grids in Revit and show a concise summary alert."""
    if created and uidoc is not None:
        try:
            select_elements_in_revit(
                uidoc, [g.Id for g in created], db_module=DB
            )
        except Exception:
            pass

    count = len(created)
    noun = "grid" if count == 1 else "grids"
    lines = ["Successfully created {} {}.".format(count, noun)]

    if errors:
        lines.append("")
        lines.append("Skipped / Failed ({}):".format(len(errors)))
        for grid_name, err in errors[:10]:
            lines.append(" - {}: {}".format(grid_name, err))
        if len(errors) > 10:
            lines.append(" ... and {} more.".format(len(errors) - 10))

    forms.alert("\n".join(lines), title=TITLE)


def main():
    doc = revit.doc
    uidoc = revit.uidoc
    logger = script.get_logger()

    if doc is None or uidoc is None or doc.IsFamilyDocument:
        forms.alert(
            "Please run Grid Generator inside an active Revit project document.",
            title=TITLE,
            exitscript=True,
        )
        return

    service = GridGeneratorService(doc, db_module=DB)
    grid_types = service.get_grid_types()
    existing_names = service.get_existing_grid_names()
    active_view = doc.ActiveView
    can_pick_origin = service.is_plan_view(active_view)

    state = None
    status_message = None

    while True:
        window = GridGeneratorWindow(
            grid_service=service,
            grid_types=grid_types,
            existing_names=existing_names,
            can_pick_origin=can_pick_origin,
            initial_state=state,
            status_message=status_message,
        )
        window.ShowDialog()

        if window.request_pick_origin:
            state = window.get_state()
            try:
                picked = uidoc.Selection.PickPoint(
                    "Pick grid origin point in active plan view (ESC to cancel)"
                )
                ox_disp = service.from_internal_length(picked.X)
                oy_disp = service.from_internal_length(picked.Y)
                state["origin_x"] = _format_coord_input(ox_disp)
                state["origin_y"] = _format_coord_input(oy_disp)
                status_message = u"Origin set to ({}, {}) {}.".format(
                    state["origin_x"],
                    state["origin_y"],
                    service.get_length_unit_symbol(),
                )
            except OperationCanceledException:
                status_message = u"Origin point pick cancelled."
            except Exception as pick_err:
                logger.debug("PickPoint failed: {}".format(pick_err))
                status_message = (
                    u"Could not pick origin in the current view. Enter Origin X/Y manually."
                )
            continue

        if not window.is_confirmed or window.plan is None:
            script.exit()
            return

        selected_type = window.selected_grid_type
        grid_type_id = selected_type.Id if selected_type is not None else None

        created, errors = service.create_grids(
            plan=window.plan,
            grid_type_id=grid_type_id,
            bubble_mode=window.selected_bubble_mode,
            active_view=active_view,
        )
        _show_result_dialog(uidoc, created, errors)
        return


if __name__ == "__main__":
    try:
        main()
    except OperationCanceledException:
        script.exit()
    except Exception:
        logger = script.get_logger()
        logger.error("Grid Generator failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Grid Generator encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title=TITLE,
        )
