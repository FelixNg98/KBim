# -*- coding: utf-8 -*-
__title__ = "Worksharing\nInfo"
__doc__ = """Version = 1.1.0
Date    = 05.12.2026
Target Revit Versions = 2021-2026+
pyRevit Version       = 4.8+ / 5.x
________________________________________________________________
Description:
Display concise Element Ownership & History in a native Revit TaskDialog:
- Creator
- Last Changed By
- Current Owner
- Checkout Status
- Edit Requests (when present)

Read-only tool: does not modify the Revit model (no Transaction needed).
________________________________________________________________
Author: KTool"""

import os
import sys
import traceback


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

from pyrevit import revit, DB, UI, forms, script

try:
    from Autodesk.Revit.Exceptions import OperationCanceledException
except ImportError:
    OperationCanceledException = Exception

try:
    from Service.worksharing_service import (
        build_element_dialog_content,
        build_multi_element_dialog_content,
        build_not_workshared_dialog_content,
        collect_element_ownership_info,
        collect_selected_elements_ownership_info,
    )
except ImportError:
    from lib.Service.worksharing_service import (
        build_element_dialog_content,
        build_multi_element_dialog_content,
        build_not_workshared_dialog_content,
        collect_element_ownership_info,
        collect_selected_elements_ownership_info,
    )


TOOL_NAME = "Worksharing Info"

doc = revit.doc
uidoc = revit.uidoc
output = script.get_output()
logger = script.get_logger()


def _show_task_dialog(dialog_content, allow_pick=True):
    """Display Element Ownership & History in a native Revit TaskDialog."""
    td = UI.TaskDialog(dialog_content.title)
    td.TitleAutoPrefix = False
    td.MainInstruction = dialog_content.main_instruction
    td.MainContent = dialog_content.main_content
    if dialog_content.expanded_content:
        td.ExpandedContent = dialog_content.expanded_content

    if dialog_content.icon_kind == u"Warning":
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconWarning
    else:
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconInformation

    td.CommonButtons = UI.TaskDialogCommonButtons.Close
    td.DefaultButton = UI.TaskDialogResult.Close

    if allow_pick:
        td.AddCommandLink(
            UI.TaskDialogCommandLinkId.CommandLink1,
            u"Pick another element",
        )

    return td.Show()


def _pick_single_element(active_uidoc, active_doc):
    """Prompt user to pick one element in Revit; return None if canceled."""
    try:
        ref = active_uidoc.Selection.PickObject(
            UI.Selection.ObjectType.Element,
            u"Pick an element to inspect Ownership & History (ESC to cancel)",
        )
    except OperationCanceledException:
        return None
    if ref is None:
        return None
    try:
        return active_doc.GetElement(ref.ElementId)
    except Exception:
        return None


def main():
    if doc is None or uidoc is None:
        forms.alert(
            u"No active Revit document found.\nPlease open a project and run {0} again.".format(TOOL_NAME),
            title=TOOL_NAME,
            exitscript=True,
        )

    if not bool(getattr(doc, "IsWorkshared", False)):
        _show_task_dialog(build_not_workshared_dialog_content(), allow_pick=False)
        return

    selected_infos = collect_selected_elements_ownership_info(doc, uidoc, db_module=DB)
    if not selected_infos:
        picked = _pick_single_element(uidoc, doc)
        if picked is None:
            script.exit()
        info = collect_element_ownership_info(doc, picked, db_module=DB)
        if info is None:
            script.exit()
        selected_infos = [info]

    while True:
        if len(selected_infos) == 1:
            content = build_element_dialog_content(selected_infos[0])
        else:
            content = build_multi_element_dialog_content(selected_infos)

        result = _show_task_dialog(content, allow_pick=True)
        if result == UI.TaskDialogResult.CommandLink1:
            picked = _pick_single_element(uidoc, doc)
            if picked is None:
                script.exit()
            info = collect_element_ownership_info(doc, picked, db_module=DB)
            if info is not None:
                selected_infos = [info]
            continue

        break


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except OperationCanceledException:
        script.exit()
    except Exception as err:
        logger.error("Unhandled error in {0}: {1}".format(TOOL_NAME, err))
        logger.debug(traceback.format_exc())
        output.print_md("### {0} failed".format(TOOL_NAME))
        output.print_md("```text\n{0}\n```".format(traceback.format_exc()))
        forms.alert(
            u"{0} failed.\n\nCheck the pyRevit output window for details.".format(TOOL_NAME),
            title=TOOL_NAME,
            exitscript=True,
        )
