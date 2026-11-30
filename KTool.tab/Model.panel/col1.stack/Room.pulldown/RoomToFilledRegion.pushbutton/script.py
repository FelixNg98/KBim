# -*- coding: utf-8 -*-
"""Create Filled Region detail items in the active Plan View from selected Room boundaries."""

import os
import sys


def _ensure_lib_path():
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

from pyrevit import forms, revit
from Service.RoomServices import RoomServices, get_element_name
from UI.RoomSelector import RoomSelectorWindow, report_and_select_results


TITLE = "Room to Filled Region"


def main():
    doc = revit.doc
    uidoc = revit.uidoc

    if doc is None or doc.IsFamilyDocument:
        forms.alert("Please run this tool inside a Revit project document.", title=TITLE)
        return

    active_view = doc.ActiveView
    service = RoomServices(doc)

    if not service.is_valid_filled_region_view(active_view):
        forms.alert(
            "Please open a Plan View (Floor Plan, Ceiling Plan, Structural Plan, or Area Plan) "
            "before running Room to Filled Region.",
            title=TITLE,
        )
        return

    if not service.get_all_placed_rooms():
        forms.alert(
            "No placed and enclosed rooms were found in the current project.",
            title=TITLE,
        )
        return

    region_types = service.get_filled_region_types()
    if not region_types:
        forms.alert(
            "No Filled Region Types were found in the current project.",
            title=TITLE,
        )
        return

    view_name = get_element_name(active_view)
    dialog = RoomSelectorWindow(
        room_service=service,
        element_types=region_types,
        window_title=TITLE,
        subtitle="Select rooms to create Filled Regions in active view '{}'".format(view_name),
        type_label="Filled Region Type",
        show_offset=False,
        create_button_text="Create Regions",
    )
    dialog.ShowDialog()

    if not dialog.is_confirmed:
        return

    created, errors = service.create_filled_regions(
        rooms=dialog.selected_rooms,
        region_type_id=dialog.selected_type.Id,
        view=active_view,
    )
    report_and_select_results(
        uidoc=uidoc,
        title=TITLE,
        item_label_singular="filled region",
        item_label_plural="filled regions",
        created=created,
        errors=errors,
    )


if __name__ == "__main__":
    main()
