# Worksharing Info

## 1. Tool Name & Overview
**Worksharing Info** (`KTool > Analysis > Worksharing Info`) displays essential Revit Worksharing information cleanly inside a native Revit `TaskDialog`.

It helps BIM Coordinators and Revit users instantly answer common worksharing questions without hunting through Worksharing Display modes or multiple dialogs:
- Who **created** or **last modified** an element?
- Who currently **owns / borrowed** an element, and are there pending **editing requests**?
- Is the element **current with Central** or does it require **Reload Latest**?
- Which **Workset** does the element belong to, and is that workset Open / Editable / Owned?
- What is the model's **Worksharing mode** (Local, Cloud, Detached, or accidentally opened Central file directly), **Central Model Path**, **Active Workset**, and **User Worksets** status?

## 2. Prerequisites / Inputs
- An open Revit project document (full worksharing details require a **workshared** project; non-workshared projects and family documents display a clear status notice instead of failing).
- *(Optional)* Pre-select **one element** for detailed element worksharing info, **multiple elements** for an aggregated summary + per-element breakdown, or **select nothing** for the Document & Worksets overview.

## 3. Step-by-Step Usage
1. *(Optional)* Select one or more elements in Revit.
2. Click **Worksharing Info** on the **KTool -> Analysis** panel.
3. Review the native Revit `TaskDialog`:
   - **No Selection:** Displays Document Worksharing Overview (Model Mode, Central & Local paths, Current User, Active Workset, User Worksets summary, and warnings if detached or opened Central directly). Expand **See details** for the full User Worksets list.
   - **Single Element Selected:** Displays Creator, Last Changed By, Current Owner, Checkout Status, Central Sync Status, Editing Requests, Workset & status, Category, Family/Type, and Pinned state. Expand **See details** for the Document Worksharing context.
   - **Multiple Elements Selected:** Displays aggregated counts by Workset, Checkout Status, Owner, Creator, Last Changed By, and Central Sync Status, with alerts for out-of-date or locked elements. Expand **See details** for per-element details.
4. Use the `TaskDialog` Command Links to:
   - **Pick an element / Pick another element to inspect** directly in the active view (press `ESC` to cancel cleanly).
   - **View Document & All Worksets overview** when inspecting elements.
   - **Copy full report to clipboard** to share the complete untruncated text report.
5. Click **Close** (or press `ESC`) to exit.

## 4. Shared Library Dependencies
- `lib/Service/worksharing_service.py`:
  - `WorksetSummary`, `DocumentWorksharingInfo`, `ElementWorksharingInfo`, `TaskDialogContent`
  - `collect_document_worksharing_info`
  - `collect_element_worksharing_info`
  - `collect_selected_elements_worksharing_info`
  - `build_document_dialog_content`
  - `build_element_dialog_content`
  - `build_multi_element_dialog_content`
- `lib/Service/revit_compat.py`:
  - `get_category_name`, `get_db`, `get_element_name`, `get_family_name`, `get_id_value`, `is_invalid_element_id`, `to_text`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2026+**.
  - Uses `revit_compat.get_id_value()` to handle `ElementId.Value` (64-bit, Revit 2024+) and `ElementId.IntegerValue` (Revit 2021–2023), as well as `WorksetId.IntegerValue`.
  - Uses `DB.WorksharingUtils.GetWorksharingTooltipInfo`, `GetCheckoutStatus`, and `GetModelUpdatesStatus` (with safe fallback when the model is detached or Central is unreachable).
  - Uses `DB.BasicFileInfo.Extract` (disposed properly via `finally`) to detect on-disk Central vs. Local status and saved Revit format.
  - Uses `DB.BuiltInParameter.ELEM_PARTITION_PARAM` as a safe fallback when resolving an element's Workset.
- **Engines:** Compatible with both **IronPython 2.7** and **CPython 3** on pyRevit.
- **Read-Only Operation:** Does not modify the Revit database, so no `Transaction` is opened.
- **Dialog Truncation Guard:** Long lists in `TaskDialog.ExpandedContent` are capped at 30 worksets or 25 elements to keep the dialog within screen height; **Copy full report to clipboard** always exports the complete untruncated list.
