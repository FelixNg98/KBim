# Select Titleblock

## 1. Overview
**Select Titleblock** is a pyRevit tool in `KTool > Analysis` that lets you quickly search sheets by **Sheet Number** or **Sheet Name** in a lightweight WPF window and select the **Titleblock** instance(s) placed on the chosen sheet(s) directly in Revit.

It eliminates the need to manually open each sheet one by one just to select titleblocks for inspecting or batch-editing titleblock parameters in the Properties palette.

## 2. Prerequisites / Inputs
- An open Revit project document containing one or more non-placeholder sheets (`ViewSheet`).
- *(Optional)* Pre-select one or more **Sheets**, **Views** placed on sheets, **Viewports**, or **Schedule Sheet Instances** in Revit (or have a sheet/placed view active). The tool automatically pre-checks matching sheets on launch or when clicking **Sync from Selection**.

## 3. Step-by-Step Usage
1. *(Optional)* Select one or more sheets or views in the Project Browser, or open a sheet/view in Revit.
2. Click **Select Titleblock** on the **KTool -> Analysis** panel.
3. Type a **Sheet Number** or **Sheet Name** in the search box to filter the sheet list in real time.
4. Check one or more sheets (use **Check Visible**, **Uncheck All**, or press `Space` on highlighted rows).
5. Click **Select Titleblocks** to select all titleblocks on the checked sheets in Revit — or click **Select** on any individual row (or double-click a row) to select that sheet's titleblock immediately.
6. Use the Revit Properties palette to inspect or edit the selected titleblock(s). Because the window is modeless, you can keep searching and selecting without reopening the tool.

## 4. Shared Library Dependencies
- `lib/Service/titleblock_service.py`:
  - `SheetTitleblockItem`
  - `collect_sheet_titleblocks`
  - `get_selected_sheet_id_values`
  - `filter_sheet_items`
  - `collect_unique_titleblock_ids`
  - `select_titleblocks_for_sheets`
- `lib/Service/host_service.py`:
  - `select_elements_in_revit`
- `lib/Service/revit_compat.py`:
  - `get_db`, `get_element_name`, `get_family_name`, `get_id_value`, `is_invalid_element_id`, `to_text`
- `lib/UI/SelectTitleblockWindow.py` & `lib/UI/select_titleblock.xaml`
- `lib/UI/RevitExternalEventHandler.py`:
  - `create_external_event_bridge`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2025+** (uses `ElementId.Value` / `ElementId.IntegerValue` compatibility helpers via `Service.revit_compat`).
- **Engines:** Compatible with both **IronPython 2.7** and **CPython 3** on pyRevit.
- **Read-Only Model Operation:** Selecting elements via `uidoc.Selection.SetElementIds` does not modify the Revit database, so no `Transaction` is required.
- **Placeholder Sheets:** Placeholder sheets (`IsPlaceholder == True`) are excluded because they do not host titleblock instances.
- **Sheets Without Titleblocks:** Sheets with no placed titleblock display `No Titleblock` and have their per-row **Select** button disabled.
