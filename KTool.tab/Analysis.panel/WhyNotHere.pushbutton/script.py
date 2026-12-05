# -*- coding: utf-8 -*-
__title__ = "Why Not Here?"
__persistentengine__ = True
__doc__ = """Version = 0.4.0
Date    = 05.12.2026
Target Revit Versions = 2024+
pyRevit Version       = 5.x
________________________________________________________________
Description:
Pick or use one host-model or linked-model element, choose a target graphical
view, and show visibility diagnostics in a modeless WPF form.

The report is grouped into confirmed blockers, possible issues, and checks that
passed. Direct fixes are offered only for scoped, reversible view settings that
are not locked by a View Template or Scope Box.

________________________________________________________________
How-To:
1. Select one element or run the tool and pick a host or linked element.
2. Filter/search and choose a target graphical view (or double-click it).
3. Review blockers, possible issues, and passed checks; apply safe fixes or
   open & zoom directly to the target view.
4. Pick another element directly from the header or click Recheck at any time.

________________________________________________________________
Last Updates:
- [05.12.2026] v0.4.0 Major upgrade & modular refactor:
  * Split into models.py, revit_utils.py, diagnostics.py, fixes.py, ui.py.
  * Fixed stale global uidoc/doc with __persistentengine__ = True across documents.
  * Added View Template lock detection & banner, Scope Box guard, Temporary Hide/Isolate check & reset.
  * Upgraded Phase check (evaluates PhaseFilter presentation via Element.GetPhaseStatus).
  * Upgraded Design Option check (Primary vs Secondary under <Automatic>).
  * Added Subcategory visibility check, Plan Region overlap check, Far Clipping 2D/3D crop check, Detail Level check.
  * Added Linked-model element support (Pick Linked + link visibility & transformed geometry checks).
  * Preserved element graphic overrides during Unhide and preserved Undo history across Recheck.
  * Upgraded WPF UI with Pick Element / Pick Linked, View Type filter, ListBox view picker, and Open & Zoom.
- [27.06.2026] v0.3.17 Split blocker and possible issue header statuses.
- [25.06.2026] v0.1 Initial tool.

________________________________________________________________
Author: Dimitris Koumantakis (upgraded in KBim)"""

import os
import sys
import traceback

_TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOL_DIR not in sys.path:
    sys.path.insert(0, _TOOL_DIR)

from Autodesk.Revit.UI import ExternalEvent
from pyrevit import forms, script

from models import TOOL_NAME
from revit_utils import (
    get_initial_element_target,
    get_selected_single_element_target,
    ids_are_equal,
    require_active_uidoc_and_doc,
)
from ui import WhyNotHereExternalHandler, WhyNotHereWindow

logger = script.get_logger()

try:
    _WNH_STATE
except NameError:
    _WNH_STATE = {
        "handler": None,
        "ext_event": None,
        "ui": None,
    }


def _same_document(doc_a, doc_b):
    if doc_a is None or doc_b is None:
        return False
    try:
        if doc_a.Equals(doc_b):
            return True
    except Exception:
        pass
    try:
        return doc_a.GetHashCode() == doc_b.GetHashCode() and doc_a.Title == doc_b.Title
    except Exception:
        return False


def main():
    uidoc, revit_doc = require_active_uidoc_and_doc()
    existing_ui = _WNH_STATE.get("ui", None)

    if existing_ui is not None:
        try:
            if existing_ui.is_open():
                if _same_document(existing_ui.revit_doc, revit_doc):
                    existing_ui.uidoc = uidoc
                    selected = get_selected_single_element_target(uidoc)
                    if (
                        selected is not None
                        and existing_ui.element_target is not None
                        and not existing_ui.element_target.is_linked
                        and not ids_are_equal(selected.element.Id, existing_ui.element_target.element.Id)
                    ):
                        existing_ui.set_element_target(selected, auto_reanalyze=True)
                    existing_ui.activate()
                    return
                # Switched to a different Revit document -> close stale window
                existing_ui.Close()
        except Exception:
            pass
        _WNH_STATE["ui"] = None
        _WNH_STATE["handler"] = None
        _WNH_STATE["ext_event"] = None

    element_target = get_initial_element_target(uidoc)
    handler = WhyNotHereExternalHandler(_WNH_STATE)
    ext_event = ExternalEvent.Create(handler)
    ui = WhyNotHereWindow(uidoc, revit_doc, element_target, ext_event, handler, _WNH_STATE)

    _WNH_STATE["handler"] = handler
    _WNH_STATE["ext_event"] = ext_event
    _WNH_STATE["ui"] = ui

    ui.show()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as err:
        logger.error("Unhandled error in {0}: {1}".format(TOOL_NAME, err))
        logger.debug(traceback.format_exc())
        error_output = script.get_output()
        error_output.print_md("### {0} failed".format(TOOL_NAME))
        error_output.print_md("```text\n{0}\n```".format(traceback.format_exc()))
        forms.alert(
            "{0} failed.\n\nCheck the pyRevit output window for details.".format(TOOL_NAME),
            exitscript=True
        )
