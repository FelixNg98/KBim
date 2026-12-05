# -*- coding: utf-8 -*-
__title__ = "Worksharing\nInfo"
__doc__ = """Version = 1.0.0
Date    = 05.12.2026
Target Revit Versions = 2021-2026+
pyRevit Version       = 4.8+ / 5.x
________________________________________________________________
Description:
Inspect essential Worksharing information in a native Revit TaskDialog:
- When one or more elements are selected: shows Creator, Last Changed By,
  Current Owner, Checkout Status, Central Sync Status, Editing Requests,
  and Workset details (plus Document context in expandable details).
- When nothing is selected: shows Document Worksharing Overview including
  Model Mode (Local / Cloud / Detached / Central), Central & Local paths,
  Active Workset, and User Worksets summary & full list.
- Supports picking elements directly from the TaskDialog and copying the
  full plain-text report to the clipboard.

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
        build_document_dialog_content,
        build_element_dialog_content,
        build_multi_element_dialog_content,
        collect_document_worksharing_info,
        collect_element_worksharing_info,
        collect_selected_elements_worksharing_info,
    )
except ImportError:
    from lib.Service.worksharing_service import (
        build_document_dialog_content,
        build_element_dialog_content,
        build_multi_element_dialog_content,
        collect_document_worksharing_info,
        collect_element_worksharing_info,
        collect_selected_elements_worksharing_info,
    )


TOOL_NAME = "Worksharing Info"

doc = revit.doc
uidoc = revit.uidoc
app = __revit__.Application if "__revit__" in globals() else None
output = script.get_output()
logger = script.get_logger()


def _copy_to_clipboard(text):
    """Copy text to Windows clipboard across IronPython 2.7 and CPython 3."""
    try:
        if hasattr(forms, "clipboard_copy"):
            forms.clipboard_copy(text)
            return True
    except Exception:
        pass
    try:
        import clr
        clr.AddReference("PresentationCore")
        from System.Windows import Clipboard
        Clipboard.SetText(text)
        return True
    except Exception:
        pass
    try:
        import clr
        clr.AddReference("System.Windows.Forms")
        from System.Windows.Forms import Clipboard as WinClipboard
        WinClipboard.SetText(text)
        return True
    except Exception:
        return False


def _show_task_dialog(dialog_content, is_workshared, mode):
    """Display structured Worksharing Info in a native Revit TaskDialog."""
    td = UI.TaskDialog(dialog_content.title)
    td.TitleAutoPrefix = False
    td.MainInstruction = dialog_content.main_instruction
    td.MainContent = dialog_content.main_content
    if dialog_content.expanded_content:
        td.ExpandedContent = dialog_content.expanded_content
    if dialog_content.footer_text:
        td.FooterText = dialog_content.footer_text

    if dialog_content.icon_kind == u"Warning":
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconWarning
    else:
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconInformation

    td.CommonButtons = UI.TaskDialogCommonButtons.Close
    td.DefaultButton = UI.TaskDialogResult.Close

    if is_workshared:
        if mode == "document":
            td.AddCommandLink(
                UI.TaskDialogCommandLinkId.CommandLink1,
                u"Pick an element to inspect",
                u"Select any element in the active view to view its Creator, Owner, Workset, and Central sync status.",
            )
            td.AddCommandLink(
                UI.TaskDialogCommandLinkId.CommandLink2,
                u"Copy full report to clipboard",
                u"Copy document worksharing summary and complete User Worksets list as plain text.",
            )
        else:
            td.AddCommandLink(
                UI.TaskDialogCommandLinkId.CommandLink1,
                u"Pick another element to inspect",
                u"Select a single element in the active view to view its Worksharing Info.",
            )
            td.AddCommandLink(
                UI.TaskDialogCommandLinkId.CommandLink2,
                u"View Document & All Worksets overview",
                u"Inspect Central Model paths, model mode, and every User Workset in this project.",
            )
            td.AddCommandLink(
                UI.TaskDialogCommandLinkId.CommandLink3,
                u"Copy full report to clipboard",
                u"Copy this Worksharing Info report as plain text.",
            )

    return td.Show()


def _show_clipboard_feedback(copied):
    """Show concise native TaskDialog confirmation after copying report."""
    td = UI.TaskDialog(TOOL_NAME)
    td.TitleAutoPrefix = False
    if copied:
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconInformation
        td.MainInstruction = u"Worksharing report copied to clipboard."
        td.MainContent = u"You can now paste the full plain-text report into chat, email, or issue trackers."
    else:
        td.MainIcon = UI.TaskDialogIcon.TaskDialogIconWarning
        td.MainInstruction = u"Unable to access the Windows clipboard."
        td.MainContent = u"The full report has been printed to the pyRevit output window instead."
    td.CommonButtons = UI.TaskDialogCommonButtons.Close
    td.DefaultButton = UI.TaskDialogResult.Close
    td.Show()


def _pick_single_element(active_uidoc, active_doc):
    """Prompt user to pick one element in Revit; return None if canceled."""
    try:
        ref = active_uidoc.Selection.PickObject(
            UI.Selection.ObjectType.Element,
            u"Pick an element to inspect Worksharing Info (ESC to cancel)",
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

    doc_info = collect_document_worksharing_info(doc, app=app, db_module=DB)

    if not doc_info.is_workshared:
        content = build_document_dialog_content(doc_info)
        _show_task_dialog(content, is_workshared=False, mode="document")
        return

    selected_infos = collect_selected_elements_worksharing_info(doc, uidoc, db_module=DB)
    if len(selected_infos) == 1:
        mode = "element"
    elif len(selected_infos) > 1:
        mode = "multi"
    else:
        mode = "document"

    while True:
        if mode == "element" and len(selected_infos) == 1:
            content = build_element_dialog_content(doc_info, selected_infos[0])
        elif mode == "multi" and len(selected_infos) > 1:
            content = build_multi_element_dialog_content(doc_info, selected_infos)
        else:
            mode = "document"
            content = build_document_dialog_content(doc_info)

        result = _show_task_dialog(content, is_workshared=True, mode=mode)

        if result == UI.TaskDialogResult.CommandLink1:
            picked_elem = _pick_single_element(uidoc, doc)
            if picked_elem is None:
                script.exit()
            doc_info = collect_document_worksharing_info(doc, app=app, db_module=DB)
            picked_info = collect_element_worksharing_info(doc, picked_elem, db_module=DB)
            if picked_info is not None:
                selected_infos = [picked_info]
                mode = "element"
            continue

        if mode == "document" and result == UI.TaskDialogResult.CommandLink2:
            copied = _copy_to_clipboard(content.full_report_text)
            if not copied:
                output.print_md("### {0}".format(TOOL_NAME))
                output.print_md("```text\n{0}\n```".format(content.full_report_text))
            _show_clipboard_feedback(copied)
            continue

        if mode in ("element", "multi") and result == UI.TaskDialogResult.CommandLink2:
            doc_info = collect_document_worksharing_info(doc, app=app, db_module=DB)
            mode = "document"
            continue

        if mode in ("element", "multi") and result == UI.TaskDialogResult.CommandLink3:
            copied = _copy_to_clipboard(content.full_report_text)
            if not copied:
                output.print_md("### {0}".format(TOOL_NAME))
                output.print_md("```text\n{0}\n```".format(content.full_report_text))
            _show_clipboard_feedback(copied)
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
