# -*- coding: utf-8 -*-
"""Entry point for KTool Host Inspector V3 — BIM Relationship QA/QC pushbutton."""

__title__ = "Host\nInspector"
__author__ = "KTool"
__doc__ = """Host Inspector V3 — BIM Relationship QA/QC

Analyze Host–Hosted relationships, visualize multi-level hierarchies, execute
configurable QA/QC validation rules (Checks 01–07), detect orphaned hosted
instances, compare peer Host consistency, and export XLSX / CSV QA/QC reports.
"""
__persistentengine__ = True

import os
import sys
import traceback


def _ensure_lib_path():
    """Walk up from pushbutton directory and add KTool/lib (and KTool.tab/lib if present) to sys.path."""
    curr = os.path.dirname(os.path.abspath(__file__))
    while curr and os.path.dirname(curr) != curr:
        lib_candidate = os.path.join(curr, "lib")
        if os.path.isdir(lib_candidate):
            for p in (lib_candidate, curr):
                if p not in sys.path:
                    sys.path.insert(0, p)
        curr = os.path.dirname(curr)


def _purge_host_inspector_modules():
    """Clear cached Host Inspector V3 modules in lib/ when reopening window."""
    exact_or_prefixes = (
        "Models.host_relationship_models",
        "Models.host_validation_models",
        "Utils.host_inspector_logger",
        "Service.revit_compat",
        "Service.host_relationship_service",
        "Service.host_orphan_service",
        "Service.host_consistency_service",
        "Service.host_validation_service",
        "Service.host_report_exporter",
        "Service.host_navigation_service",
        "ViewModels.host_inspector_viewmodel",
        "UI.HostInspectorControls",
        "UI.HostInspectorWindow",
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
    _HI_V3_SESSION
except NameError:
    _HI_V3_SESSION = {
        "window": None,
        "handler": None,
        "ext_event": None,
    }


def main():
    """Bootstrap HostInspectorViewModel, ExternalEvent bridge, and modeless WPF Window."""
    existing_win = _HI_V3_SESSION.get("window")
    if existing_win is not None:
        try:
            if existing_win.is_open():
                existing_win.Activate()
                existing_win.Focus()
                return
        except Exception:
            pass
        _HI_V3_SESSION["window"] = None
        _HI_V3_SESSION["handler"] = None
        _HI_V3_SESSION["ext_event"] = None

    uidoc = revit.uidoc
    doc = revit.doc
    if doc is None or uidoc is None:
        forms.alert(
            "No active Revit document found. Open a Revit project and try again.",
            title="Host Inspector V3",
        )
        return

    if getattr(doc, "IsFamilyDocument", False):
        forms.alert(
            "Host Inspector V3 analyzes project Host–Hosted relationships. Please switch to a Revit project document (.rvt).",
            title="Host Inspector V3",
        )
        return

    _purge_host_inspector_modules()

    from UI.HostInspectorWindow import HostInspectorWindow
    from UI.RevitExternalEventHandler import create_external_event_bridge
    from ViewModels.host_inspector_viewmodel import HostInspectorViewModel

    viewmodel = HostInspectorViewModel(doc=doc, uidoc=uidoc, db_module=DB)
    handler, ext_event = create_external_event_bridge()
    window = HostInspectorWindow(
        viewmodel=viewmodel,
        ext_handler=handler,
        ext_event=ext_event,
    )

    if ext_event is not None:
        _HI_V3_SESSION["window"] = window
        _HI_V3_SESSION["handler"] = handler
        _HI_V3_SESSION["ext_event"] = ext_event
        window.show_modeless()
    else:
        window.ShowDialog()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger = script.get_logger()
        logger.error("Host Inspector V3 failed:\n{}".format(traceback.format_exc()))
        forms.alert(
            "Host Inspector V3 encountered an unexpected error.\n\n{}".format(
                traceback.format_exc().splitlines()[-1]
            ),
            title="Host Inspector V3",
        )
