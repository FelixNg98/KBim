# -*- coding: utf-8 -*-
"""Create Ceiling elements from selected Room boundaries."""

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

from pyrevit import DB, forms, revit
from Service.RoomServices import RoomServices
from UI.RoomSelector import RoomSelectorWindow, report_and_select_results


TITLE = "Room to Ceiling"


def main():
    doc = revit.doc
    uidoc = revit.uidoc

    if doc is None or doc.IsFamilyDocument:
        forms.alert("Please run this tool inside a Revit project document.", title=TITLE)
        return

    if not hasattr(DB.Ceiling, "Create"):
        forms.alert(
            "Ceiling creation via the Revit API requires Autodesk Revit 2022 or newer.",
            title=TITLE,
        )
        return

    service = RoomServices(doc)

    if not service.get_all_placed_rooms():
        forms.alert(
            "No placed and enclosed rooms were found in the current project.",
            title=TITLE,
        )
        return

    ceiling_types = service.get_ceiling_types()
    if not ceiling_types:
        forms.alert("No Ceiling Types were found in the current project.", title=TITLE)
        return

    dialog = RoomSelectorWindow(
        room_service=service,
        element_types=ceiling_types,
        window_title=TITLE,
        subtitle="Select rooms to generate Ceilings from room finish boundaries",
        type_label="Ceiling Type",
        show_offset=True,
        default_offset=service.get_default_ceiling_offset_display(),
        create_button_text="Create Ceilings",
    )
    dialog.ShowDialog()

    if not dialog.is_confirmed:
        return

    created, errors = service.create_ceilings(
        rooms=dialog.selected_rooms,
        ceiling_type_id=dialog.selected_type.Id,
        offset_internal=dialog.offset_internal,
    )
    report_and_select_results(
        uidoc=uidoc,
        title=TITLE,
        item_label_singular="ceiling",
        item_label_plural="ceilings",
        created=created,
        errors=errors,
    )


if __name__ == "__main__":
    main()
