# -*- coding: utf-8 -*-
"""Entry point for KTool Text Transform pushbutton."""

__title__ = "Text\nTransform"
__author__ = "KTool"
__doc__ = """Text Transform

Find & Replace (literal or Regex), add Prefix / Suffix, change Letter Case
(UPPERCASE, lowercase, Title Case, Sentence case), trim/collapse whitespace,
and strip Vietnamese/Unicode diacritics on Revit TextNotes with live preview.
"""

import os
import sys
import traceback


def _ensure_lib_path():
    """Walk up from pushbutton directory and add root KTool/lib to sys.path."""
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

from Service.revit_compat import get_element_name  # noqa: E402
from Service.text_note_service import TextNoteService  # noqa: E402
from UI.RenameValueWindow import RenameValueWindow  # noqa: E402
from ViewModels.text_note_transform_viewmodel import (  # noqa: E402
    TextNoteTransformViewModel,
)


TITLE = u"Text Note Transform"
SCOPE_PICK = u"Pick TextNotes"
SCOPE_ACTIVE_VIEW = u"All TextNotes in Active View"
SCOPE_ENTIRE_PROJECT = u"All TextNotes in Entire Project"


class TextNoteSelectionFilter(UI.Selection.ISelectionFilter):
    """Selection filter allowing only Revit TextNote elements."""

    def AllowElement(self, elem):
        return isinstance(elem, DB.TextNote)

    def AllowReference(self, reference, position):
        return False


def _collect_target_text_notes(doc, uidoc, service):
    """Resolve target TextNotes from current selection or an interactive scope prompt.

    Returns:
        tuple: (list_of_text_notes, scope_label) or (None, None) if cancelled.
    """
    selected_notes = service.get_selected_text_notes(uidoc)
    if selected_notes:
        return selected_notes, u"Selection ({})".format(len(selected_notes))

    active_view = getattr(doc, "ActiveView", None)
    options = [SCOPE_PICK]
    if active_view is not None:
        options.append(SCOPE_ACTIVE_VIEW)
    options.append(SCOPE_ENTIRE_PROJECT)

    choice = forms.CommandSwitchWindow.show(
        options,
        message=u"No TextNotes are currently selected. Choose a target scope:",
    )
    if not choice:
        return None, None

    if choice == SCOPE_PICK:
        refs = uidoc.Selection.PickObjects(
            UI.Selection.ObjectType.Element,
            TextNoteSelectionFilter(),
            "Select TextNotes to transform (click Finish when done, ESC to cancel)",
        )
        picked_notes = []
        for ref in refs:
            if ref is None:
                continue
            elem = doc.GetElement(ref.ElementId)
            if service.is_text_note(elem):
                picked_notes.append(elem)
        return picked_notes, u"Picked ({})".format(len(picked_notes))

    if choice == SCOPE_ACTIVE_VIEW:
        view_notes = service.get_text_notes_in_view(active_view)
        view_name = get_element_name(active_view, DB)
        return view_notes, u"Active View: {} ({})".format(view_name, len(view_notes))

    project_notes = service.get_all_text_notes_in_project()
    return project_notes, u"Entire Project ({})".format(len(project_notes))


def main():
    doc = revit.doc
    uidoc = revit.uidoc
    if doc is None or uidoc is None:
        forms.alert(
            "No active Revit document found. Open a Revit project and try again.",
            title=TITLE,
            exitscript=True,
        )
        return

    service = TextNoteService(doc, db_module=DB)
    target_notes, scope_label = _collect_target_text_notes(doc, uidoc, service)
    if target_notes is None:
        script.exit()
        return

    if not target_notes:
        forms.alert(
            "No TextNote elements were found in the selected scope.",
            title=TITLE,
            exitscript=True,
        )
        return

    items = service.build_text_note_items(target_notes)
    if not items:
        forms.alert(
            "No valid TextNote elements could be loaded.",
            title=TITLE,
            exitscript=True,
        )
        return

    vm = TextNoteTransformViewModel(items, scope_label=scope_label)
    dialog = RenameValueWindow(viewmodel=vm, owner=None)
    dialog.ShowDialog()

    if not dialog.is_confirmed or not dialog.target_value_map:
        return

    result = service.apply_text_transforms(
        text_note_items=items,
        target_value_map=dialog.target_value_map,
        clear_all_caps=vm.ShouldClearAllCaps,
        transaction_name=u"Transform Text Notes",
    )

    try:
        uidoc.RefreshActiveView()
    except Exception:
        pass

    forms.alert(result.SummaryMessage, title=TITLE)


if __name__ == "__main__":
    try:
        main()
    except OperationCanceledException:
        script.exit()
    except Exception:
        logger = script.get_logger()
        logger.error("Text Note Transform failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Text Note Transform encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title=TITLE,
        )
