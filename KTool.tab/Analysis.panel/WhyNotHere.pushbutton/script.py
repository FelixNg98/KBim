# -*- coding: utf-8 -*-
__title__ = "Why Not Here?"
__persistentengine__ = True
__doc__ = """Version = 0.5.0
Date    = 05.12.2026
Target Revit Versions = 2022-2026+ (Enhanced RVT Link checks on 2024+)
pyRevit Version       = 5.x
________________________________________________________________
Description:
Opens a modeless white-themed WPF diagnostic window immediately so you can
pick a host or linked element, use your current selection, or enter an
Element ID directly inside the UI, then diagnose why it is not visible in
any target graphical view (with safe, reversible fixes).

________________________________________________________________
How-To:
1. Click "Why Not Here?" to open the diagnostic window immediately.
   (If a single element is already selected in Revit, it is pre-loaded.)
2. Click Pick Element, Pick Linked, Use Selection, or enter an Element ID.
3. Filter/search target views (including Active/Open views and Detail/Callout
   views) and click Analyze (or double-click / press Enter).
4. Review confirmed blockers, possible issues, ground-truth visibility check,
   and passed checks; apply single fixes or Fix All Safe, copy report, or
   Open & Zoom directly to the target view.

________________________________________________________________
Last Updates:
- [05.12.2026] v0.5.0 Complete 3-Phase Upgrade:
  * Removed blocking PickObject on launch: opens WPF window immediately for
    in-UI picking (Pick Element, Pick Linked, Use Selection, Load by ID).
  * Redesigned UI with clean pure-white (#FFFFFF) background, copyable
    evidence fields, Open Views Only filter, Details & Callouts support,
    Fix All Safe (single TransactionGroup), Copy Report, and shortcuts.
  * Moved modules to namespaced lib/WhyNotHere/ package (eliminates
    sys.modules collisions under __persistentengine__ = True) and reused
    lib/Service/revit_compat.py + active Project Units formatting.
  * Fixed critical bugs: ViewPlan CropBox Z false positives, Section/Elevation
    Behind-Cut vs Far Clip separation, 3D Section Box + Crop Box combo,
    Unlimited PlanViewRange & RCP (CeilingPlan) support, linked category
    View Template lock, Workset Undo restoring UseGlobalSetting, IsValidObject
    and IsModifiable guards, and busy cursor/card locking.
  * Added new diagnostics: Ground-truth FilteredElementCollector visibility
    check, Master Category toggles (AreModelCategoriesHidden, etc.), Revit 2024+
    RevitLinkGraphicsSettings (ByHostView/ByLinkedView/Custom) + link workset
    & phase mapping, Structural non-bearing wall check, PartsVisibility,
    View Scale (coarser than), Non-MEP above-cut, Family orientation visibility,
    and new safe fixes (Expand 3D Section Box, Far Clip Offset, Multi-subcategory,
    Master Category toggle, Detail Level).
- [05.12.2026] v0.4.0 Modular refactor, template lock, linked support.
- [25.06.2026] v0.1 Initial tool.

________________________________________________________________
Author: Dimitris Koumantakis (upgraded in KTool)"""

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


_ensure_lib_path()

from Autodesk.Revit.UI import ExternalEvent
from pyrevit import forms, script

try:
    from WhyNotHere.models import TOOL_NAME
    from WhyNotHere.revit_utils import (
        collect_target_views,
        get_selected_single_element_target,
        ids_are_equal,
        require_active_uidoc_and_doc,
    )
    from WhyNotHere.ui import WhyNotHereExternalHandler, WhyNotHereWindow
except ImportError:
    from lib.WhyNotHere.models import TOOL_NAME
    from lib.WhyNotHere.revit_utils import (
        collect_target_views,
        get_selected_single_element_target,
        ids_are_equal,
        require_active_uidoc_and_doc,
    )
    from lib.WhyNotHere.ui import WhyNotHereExternalHandler, WhyNotHereWindow

logger = script.get_logger()
_XAML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "WhyNotHere.xaml")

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
                    refreshed_views = collect_target_views(uidoc, revit_doc)
                    if (
                        selected is not None
                        and (
                            existing_ui.element_target is None
                            or (
                                not existing_ui.element_target.is_linked
                                and not ids_are_equal(selected.element.Id, existing_ui.element_target.element.Id)
                            )
                        )
                    ):
                        existing_ui.set_element_target(
                            selected,
                            auto_reanalyze=True,
                            refreshed_views=refreshed_views
                        )
                    else:
                        existing_ui.target_views = refreshed_views
                        existing_ui.filter_view_list()
                    existing_ui.activate()
                    return
                # Switched to a different Revit document -> close stale window
                existing_ui.Close()
        except Exception:
            pass
        _WNH_STATE["ui"] = None
        _WNH_STATE["handler"] = None
        _WNH_STATE["ext_event"] = None

    # Open UI immediately without blocking PickObject!
    # Pre-load current selection only if exactly 1 valid host element is already selected.
    element_target = get_selected_single_element_target(uidoc)
    initial_views = collect_target_views(uidoc, revit_doc)

    handler = WhyNotHereExternalHandler(_WNH_STATE)
    ext_event = ExternalEvent.Create(handler)
    ui = WhyNotHereWindow(
        uidoc,
        revit_doc,
        element_target,
        initial_views,
        _XAML_FILE,
        ext_event,
        handler,
        _WNH_STATE
    )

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
