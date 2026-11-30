# -*- coding: utf-8 -*-
"""Create Floor elements from selected Room boundaries."""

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
from Service.RoomServices import RoomServices
from UI.RoomSelector import RoomSelectorWindow, report_and_select_results


TITLE = "Room to Floor"


def main():
    doc = revit.doc
    uidoc = revit.uidoc

    if doc is None or doc.IsFamilyDocument:
        forms.alert("Please run this tool inside a Revit project document.", title=TITLE)
        return

    service = RoomServices(doc)

    if not service.get_all_placed_rooms():
        forms.alert(
            "No placed and enclosed rooms were found in the current project.",
            title=TITLE,
        )
        return

    floor_types = service.get_floor_types()
    if not floor_types:
        forms.alert("No Floor Types were found in the current project.", title=TITLE)
        return

    dialog = RoomSelectorWindow(
        room_service=service,
        element_types=floor_types,
        window_title=TITLE,
        subtitle="Select rooms to generate Floors from room finish boundaries",
        type_label="Floor Type",
        show_offset=True,
        default_offset="0",
        create_button_text="Create Floors",
    )
    dialog.ShowDialog()

    if not dialog.is_confirmed:
        return

    created, errors = service.create_floors(
        rooms=dialog.selected_rooms,
        floor_type_id=dialog.selected_type.Id,
        offset_internal=dialog.offset_internal,
    )
    report_and_select_results(
        uidoc=uidoc,
        title=TITLE,
        item_label_singular="floor",
        item_label_plural="floors",
        created=created,
        errors=errors,
    )


if __name__ == "__main__":
    main()
