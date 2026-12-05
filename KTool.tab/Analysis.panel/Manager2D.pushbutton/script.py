# -*- coding: utf-8 -*-
__title__ = "2D Element\nManager"
__persistentengine__ = True
__doc__ = """Version = 1.0.0
Date    = 05.12.2026
Target Revit Versions = 2021-2026+
pyRevit Version       = 4.8+ / 5.x
________________________________________________________________
Description:
Modeless 2D Element Manager for auditing, grouping, locating,
exporting, and cleaning up 2D elements across the entire Revit model:
- Detail Items (OST_DetailComponents)
- Detail Groups (OST_IOSDetailGroups / OST_IOSAttachedDetailGroups)
- CAD Files (ImportInstance: CAD Link vs CAD Import, Current View Only)
- Annotations (Text Notes, Dimensions, Generic Annotations, Tags, Filled Regions)
________________________________________________________________
Author: KTool"""

import os
import sys
import traceback

from Autodesk.Revit.UI import ExternalEvent
from pyrevit import forms, revit, script


def _ensure_lib_path():
    """Walk up from pushbutton directory and add KTool lib folder to sys.path."""
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        lib_candidate = os.path.join(curr, "lib")
        if os.path.isdir(lib_candidate):
            for path_entry in (lib_candidate, curr):
                if path_entry not in sys.path:
                    sys.path.insert(0, path_entry)
            break
        curr = os.path.dirname(curr)


_ensure_lib_path()

try:
    from Manager2D.models import TOOL_NAME
    from Manager2D.scanner import scan_2d_elements
    from Manager2D.ui import (
        Manager2DExternalHandler,
        Manager2DWindow,
    )
except ImportError:
    from lib.Manager2D.models import TOOL_NAME
    from lib.Manager2D.scanner import scan_2d_elements
    from lib.Manager2D.ui import (
        Manager2DExternalHandler,
        Manager2DWindow,
    )


logger = script.get_logger()
_XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Manager2D.xaml")

try:
    _MANAGER2D_STATE
except NameError:
    _MANAGER2D_STATE = {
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
    uidoc = revit.uidoc
    doc = revit.doc
    if uidoc is None or doc is None:
        forms.alert(
            u"No active Revit document found. Open a project and run this tool again.",
            title=TOOL_NAME,
            warn_icon=True,
            exitscript=True,
        )

    existing_ui = _MANAGER2D_STATE.get("ui", None)
    if existing_ui is not None:
        try:
            if existing_ui.is_open():
                if _same_document(existing_ui.doc, doc):
                    existing_ui.uidoc = uidoc
                    existing_ui.activate()
                    existing_ui._on_refresh_clicked(None, None)
                    return
                existing_ui.Close()
        except Exception:
            pass
        _MANAGER2D_STATE["ui"] = None
        _MANAGER2D_STATE["handler"] = None
        _MANAGER2D_STATE["ext_event"] = None

    initial_items = scan_2d_elements(doc)
    handler = Manager2DExternalHandler(_MANAGER2D_STATE)
    ext_event = ExternalEvent.Create(handler)

    window = Manager2DWindow(
        doc,
        uidoc,
        initial_items,
        _XAML_FILE,
        ext_event,
        handler,
        _MANAGER2D_STATE,
    )

    _MANAGER2D_STATE["handler"] = handler
    _MANAGER2D_STATE["ext_event"] = ext_event
    _MANAGER2D_STATE["ui"] = window

    window.show_modeless()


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
            u"{0} failed.\n\nCheck the pyRevit output window for details.".format(TOOL_NAME),
            exitscript=True,
        )
