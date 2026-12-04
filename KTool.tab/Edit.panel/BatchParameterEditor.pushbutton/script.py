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


def _purge_bpe_modules():
    """Clear cached Batch Parameter Editor modules in lib/ when reopening window."""
    exact_or_prefixes = (
        "Models",
        "Utils",
        "ViewModels",
        "Service.revit_compat",
        "Service.selection_service",
        "Service.parameter_classifier",
        "Service.parameter_collector",
        "Service.parameter_editor",
        "Service.text_transform_service",
        "Service.parameter_value_service",
        "Service.parameter_validation_service",
        "Service.parameter_combine_service",
        "UI.BatchParameterEditorWindow",
        "UI.RenameValueWindow",
        "UI.ParaValueCombinerWindow",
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
    _BPE_SESSION
except NameError:
    _BPE_SESSION = {
        "window": None,
        "handler": None,
        "ext_event": None,
    }


def main():
    """Bootstrap ViewModel, ExternalEvent bridge, and WPF Window from KTool/lib."""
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

    _purge_bpe_modules()

    from ViewModels.batch_parameter_viewmodel import BatchParameterViewModel
    from UI.BatchParameterEditorWindow import BatchParameterEditorWindow
    from UI.RevitExternalEventHandler import create_external_event_bridge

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
