# Worksharing Info

## 1. Tool Name & Overview
**Worksharing Info** (`KTool > Analysis > Worksharing Info`) displays concise **Element Ownership & History** in a native Revit `TaskDialog`:
- **Creator**
- **Last Changed By**
- **Current Owner**
- **Checkout Status**
- **Edit Requests** (shown when pending requests exist)

## 2. Prerequisites / Inputs
- An open **workshared** Revit project document.
- Pre-select one or more elements, **or** run the tool directly and pick an element in the active view.

## 3. Step-by-Step Usage
1. *(Optional)* Select one or more elements in Revit.
2. Click **Worksharing Info** on **KTool -> Analysis**.
3. If nothing is selected, click any element in the active view (press `ESC` to cancel).
4. Review Ownership & History in the `TaskDialog` (for multiple elements, expand **See details** for per-element lines).
5. Click **Pick another element** to inspect another element, or **Close** to exit.

## 4. Shared Library Dependencies
- `lib/Service/worksharing_service.py`:
  - `ElementOwnershipInfo`, `TaskDialogContent`
  - `collect_element_ownership_info`
  - `collect_selected_elements_ownership_info`
  - `build_not_workshared_dialog_content`
  - `build_element_dialog_content`
  - `build_multi_element_dialog_content`
- `lib/Service/revit_compat.py`:
  - `get_category_name`, `get_db`, `get_id_value`, `is_invalid_element_id`, `to_text`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2026+** (`ElementId.Value` / `ElementId.IntegerValue` handled via `Service.revit_compat`).
- **Engines:** Compatible with **IronPython 2.7** and **CPython 3** on pyRevit.
- **Read-Only Operation:** Does not modify the Revit database (no `Transaction` opened).
