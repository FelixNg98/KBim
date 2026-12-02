# -*- coding: utf-8 -*-
"""Entry point for KTool Select Titleblock pushbutton."""

__title__ = "Select\nTitleblock"
__author__ = "KTool"
__doc__ = """Select Titleblock

Search Revit sheets by sheet number or sheet name in a simple WPF window
and select the titleblock(s) placed on the chosen sheet(s) directly in Revit.
Automatically syncs with currently selected sheets/views or the active sheet.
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


def _purge_select_titleblock_modules():
    """Clear cached Select Titleblock modules in lib/ when reopening the window."""
    exact_or_prefixes = (
        "Service.revit_compat",
        "Service.host_service",
        "Service.titleblock_service",
        "UI.SelectTitleblockWindow",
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
    _SELECT_TITLEBLOCK_SESSION
except NameError:
    _SELECT_TITLEBLOCK_SESSION = {
        "window": None,
        "handler": None,
        "ext_event": None,
    }


def main():
    """Bootstrap SelectTitleblockWindow and ExternalEvent bridge from lib."""
    uidoc = revit.uidoc
    doc = revit.doc
    if doc is None or uidoc is None:
        forms.alert(
            "No active Revit document found. Open a Revit project and try again.",
            title="Select Titleblock",
            exitscript=True,
        )
        return

    existing_win = _SELECT_TITLEBLOCK_SESSION.get("window")
    if existing_win is not None:
        try:
            if existing_win.is_open():
                existing_win.refresh_from_revit(doc=doc, uidoc=uidoc)
                existing_win.Activate()
                existing_win.Focus()
                return
        except Exception:
            pass
        _SELECT_TITLEBLOCK_SESSION["window"] = None
        _SELECT_TITLEBLOCK_SESSION["handler"] = None
        _SELECT_TITLEBLOCK_SESSION["ext_event"] = None

    _purge_select_titleblock_modules()

    from UI.RevitExternalEventHandler import create_external_event_bridge
    from UI.SelectTitleblockWindow import SelectTitleblockWindow

    handler, ext_event = create_external_event_bridge()
    window = SelectTitleblockWindow(
        doc=doc,
        uidoc=uidoc,
        ext_handler=handler,
        ext_event=ext_event,
        db_module=DB,
    )

    if ext_event is not None:
        _SELECT_TITLEBLOCK_SESSION["window"] = window
        _SELECT_TITLEBLOCK_SESSION["handler"] = handler
        _SELECT_TITLEBLOCK_SESSION["ext_event"] = ext_event
        window.show_modeless()
    else:
        window.ShowDialog()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger = script.get_logger()
        logger.error("Select Titleblock failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Select Titleblock encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title="Select Titleblock",
        )
