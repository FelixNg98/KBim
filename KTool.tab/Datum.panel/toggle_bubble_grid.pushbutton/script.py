# -*- coding: utf-8 -*-
"""Entry point for KTool Toggle Grid Bubbles pushbutton."""

__title__ = "Toggle\nBubbles"
__author__ = "KTool"
__doc__ = """Toggle Grid Bubbles

Toggle Revit Grid bubbles in the active 2D view (Plan, Section, Elevation, or
Detail) by view-oriented side (Top, Bottom, Left, Right), Show Both, Swap Ends,
or Hide All for selected grids or all grids in the active view.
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

from Service.grid_bubble_service import GridBubbleService  # noqa: E402
from Service.host_service import select_elements_in_revit  # noqa: E402
from UI.GridBubbleToggleWindow import GridBubbleToggleWindow  # noqa: E402


TITLE = "Toggle Grid Bubbles"


class GridSelectionFilter(UI.Selection.ISelectionFilter):
    """Selection filter allowing only Revit Grid elements."""

    def AllowElement(self, elem):
        return isinstance(elem, DB.Grid)

    def AllowReference(self, reference, position):
        return False


def main():
    doc = revit.doc
    uidoc = revit.uidoc

    if doc is None or uidoc is None or doc.IsFamilyDocument:
        forms.alert(
            "Please run Toggle Grid Bubbles inside an active Revit project document.",
            title=TITLE,
            exitscript=True,
        )
        return

    active_view = doc.ActiveView
    service = GridBubbleService(doc, db_module=DB)

    if not service.is_supported_view(active_view):
        forms.alert(
            "Active view does not support 2D grid bubble toggling.\n\n"
            "Switch to a Plan, Section, Elevation, or Detail view and try again.",
            title=TITLE,
            exitscript=True,
        )
        return

    view_grids = service.get_grids_in_view(active_view)
    if not view_grids:
        forms.alert(
            "No visible grids were found in the active view.",
            title=TITLE,
            exitscript=True,
        )
        return

    selected_grids = service.get_selected_grids_in_view(uidoc, active_view)
    use_selected = len(selected_grids) > 0
    status_message = None

    while True:
        window = GridBubbleToggleWindow(
            bubble_service=service,
            uidoc=uidoc,
            active_view=active_view,
            view_grids=view_grids,
            selected_grids=selected_grids,
            use_selected=use_selected,
            status_message=status_message,
        )
        window.ShowDialog()

        if window.request_pick_grids:
            try:
                refs = uidoc.Selection.PickObjects(
                    UI.Selection.ObjectType.Element,
                    GridSelectionFilter(),
                    "Select grids to toggle bubbles (click Finish when done, ESC to cancel)",
                )
                picked_ids = [ref.ElementId for ref in refs if ref is not None]
                if picked_ids:
                    select_elements_in_revit(uidoc, picked_ids, db_module=DB)
                selected_grids = service.get_selected_grids_in_view(uidoc, active_view)
                use_selected = len(selected_grids) > 0
                status_message = u"Selected {} grid(s) in active view.".format(
                    len(selected_grids)
                )
            except OperationCanceledException:
                status_message = u"Grid selection cancelled."
            continue

        return


if __name__ == "__main__":
    try:
        main()
    except OperationCanceledException:
        script.exit()
    except Exception:
        logger = script.get_logger()
        logger.error("Toggle Grid Bubbles failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Toggle Grid Bubbles encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title=TITLE,
        )
