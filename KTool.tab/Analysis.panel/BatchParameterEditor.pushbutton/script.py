# -*- coding: utf-8 -*-
"""Entry point for KTool Batch Parameter Editor pushbutton."""

__title__ = "Batch Param\nEditor"
__author__ = "KTool"
__doc__ = """Batch Parameter Editor

Collect, search, inspect, filter, preview, and batch-edit Instance and Type
Parameters of currently selected Revit Elements.
"""
__persistentengine__ = True

import os
import sys
import traceback


THIS_DIR = os.path.dirname(os.path.abspath(__file__))


def _configure_paths():
    """Ensure pushbutton root and KTool/lib are available on sys.path."""
    if THIS_DIR not in sys.path:
        sys.path.insert(0, THIS_DIR)

    curr = THIS_DIR
    while curr and os.path.dirname(curr) != curr:
        lib_dir = os.path.join(curr, "lib")
        if os.path.isdir(lib_dir):
            if lib_dir not in sys.path:
                sys.path.insert(1, lib_dir)
            break
        curr = os.path.dirname(curr)


def _purge_local_modules():
    """Clear cached pushbutton modules when re-opening after window close."""
    prefixes = ("models", "services", "viewmodels", "ui")
    stale = [
        mod_name
        for mod_name in list(sys.modules.keys())
        if mod_name in prefixes
        or any(mod_name.startswith(p + ".") for p in prefixes)
    ]
    for mod_name in stale:
        sys.modules.pop(mod_name, None)


_configure_paths()

import clr  # noqa: E402

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from pyrevit import DB, forms, revit, script  # noqa: E402


try:
    _BPE_SESSION
except NameError:
    _BPE_SESSION = {
        "window": None,
        "handler": None,
        "ext_event": None,
    }


def main():
    """Bootstrap ViewModel, ExternalEvent bridge, and WPF Window."""
    existing_win = _BPE_SESSION.get("window")
    if existing_win is not None:
        try:
            if existing_win.is_open():
                existing_win.Activate()
                existing_win.Focus()
                return
        except Exception:
            pass
        _BPE_SESSION["window"] = None
        _BPE_SESSION["handler"] = None
        _BPE_SESSION["ext_event"] = None

    uidoc = revit.uidoc
    doc = revit.doc
    if doc is None or uidoc is None:
        forms.alert(
            "No active Revit document found. Open a Revit project and try again.",
            title="Batch Parameter Editor",
        )
        return

    _purge_local_modules()

    from viewmodels.main_viewmodel import BatchParameterViewModel
    from ui.main_window import BatchParameterEditorWindow
    from ui.revit_event_handler import create_external_event_bridge

    viewmodel = BatchParameterViewModel(doc=doc, uidoc=uidoc, db_module=DB)
    handler, ext_event = create_external_event_bridge()
    window = BatchParameterEditorWindow(
        viewmodel=viewmodel,
        ext_handler=handler,
        ext_event=ext_event,
    )

    if ext_event is not None:
        _BPE_SESSION["window"] = window
        _BPE_SESSION["handler"] = handler
        _BPE_SESSION["ext_event"] = ext_event
        window.show_modeless()
    else:
        window.ShowDialog()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger = script.get_logger()
        logger.error("Batch Parameter Editor failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Batch Parameter Editor encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title="Batch Parameter Editor",
        )
