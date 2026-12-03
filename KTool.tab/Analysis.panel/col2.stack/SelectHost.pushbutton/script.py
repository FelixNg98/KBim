# -*- coding: utf-8 -*-
"""Entry point for KTool Select Host pushbutton."""

__title__ = "Select\nHost"
__author__ = "KTool"
__doc__ = """Select Host

Inspect currently selected Revit elements, display their host elements
in a simple WPF window, and select host elements directly in Revit.
"""
__persistentengine__ = True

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


def _purge_select_host_modules():
    """Clear cached Select Host modules in lib/ when reopening the window."""
    exact_or_prefixes = (
        "Service.revit_compat",
        "Service.host_service",
        "UI.SelectHostWindow",
        "UI.RevitExternalEventHandler",
    )
    stale = [
        mod_name
        for mod_name in list(sys.modules.keys())
        if mod_name in exact_or_prefixes
        or any(mod_name.startswith(p + ".") for p in exact_or_prefixes)
    ]
    for mod_name in stale:
        sys.modules.pop(mod_name, None)


_ensure_lib_path()

import clr  # noqa: E402

clr.AddReference("PresentationCore")
clr.AddReference("PresentationFramework")
clr.AddReference("WindowsBase")

from pyrevit import DB, forms, revit, script  # noqa: E402


try:
    _SELECT_HOST_SESSION
except NameError:
    _SELECT_HOST_SESSION = {
        "window": None,
        "handler": None,
        "ext_event": None,
    }


def main():
    """Bootstrap SelectHostWindow and ExternalEvent bridge from lib."""
    uidoc = revit.uidoc
    doc = revit.doc
    if doc is None or uidoc is None:
        forms.alert(
            "No active Revit document found. Open a Revit project and try again.",
            title="Select Host",
        )
        return

    existing_win = _SELECT_HOST_SESSION.get("window")
    if existing_win is not None:
        try:
            if existing_win.is_open():
                existing_win.refresh_from_revit(doc=doc, uidoc=uidoc)
                existing_win.Activate()
                existing_win.Focus()
                return
        except Exception:
            pass
        _SELECT_HOST_SESSION["window"] = None
        _SELECT_HOST_SESSION["handler"] = None
        _SELECT_HOST_SESSION["ext_event"] = None

    _purge_select_host_modules()

    from UI.RevitExternalEventHandler import create_external_event_bridge
    from UI.SelectHostWindow import SelectHostWindow

    handler, ext_event = create_external_event_bridge()
    window = SelectHostWindow(
        doc=doc,
        uidoc=uidoc,
        ext_handler=handler,
        ext_event=ext_event,
        db_module=DB,
    )

    if ext_event is not None:
        _SELECT_HOST_SESSION["window"] = window
        _SELECT_HOST_SESSION["handler"] = handler
        _SELECT_HOST_SESSION["ext_event"] = ext_event
        window.show_modeless()
    else:
        window.ShowDialog()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger = script.get_logger()
        logger.error("Select Host failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Select Host encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title="Select Host",
        )
