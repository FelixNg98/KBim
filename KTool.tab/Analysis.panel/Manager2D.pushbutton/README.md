# 2D Element Manager

## 1. Tool Name & Overview
**2D Element Manager** (`KTool > Analysis > 2D Element Manager`) is a modeless WPF auditing and cleanup tool for 2D elements across the entire active Revit model. It scans, classifies, and maps View/Sheet placement for:
- **Detail Items** (`BuiltInCategory.OST_DetailComponents`)
- **Detail Groups** (`BuiltInCategory.OST_IOSDetailGroups` and `OST_IOSAttachedDetailGroups`)
- **CAD Files** (`ImportInstance` — clearly distinguishing **CAD Link** vs **CAD Import** via `IsLinked`, and noting **Current View Only** vs **3D / Model Space** via `ViewSpecific`)
- **Annotations** (Text Notes, Dimensions & Spot Dimensions, Generic Annotations, Independent/Spatial Tags, and Filled/Masking Regions)

For each element, it extracts `ElementId`, `Category`, `Family Name`, `Type Name`, `OwnerView` (`3D / Model Space` when `OwnerViewId == ElementId.InvalidElementId`), and Sheet placement status (`Sheet Number` when placed on one or more Sheets, or `Not on Sheet`).

## 2. Prerequisites / Inputs
- An open Revit project document (`.rvt`).
- No pre-selection or specific active view is required — the tool scans the full model automatically on launch.
- Delete operations require a modifiable, non-read-only document without another active Transaction in progress.

## 3. Step-by-Step Usage
1. Click **2D Element Manager** on **KTool -> Analysis**.
2. Use the **Search** box (filter by ElementId, Family, Type, View Name, Sheet Number, or CAD status), **Group CheckBoxes**, and **Sheet Filter** dropdown (`All Views`, `On Sheet`, `Not on Sheet`, `3D / Model Space`) to narrow down elements.
3. Switch display mode between **TreeView** and **DataGrid**, and switch grouping between **Category > Family > Type** and **View Type > View Name**.
4. Select rows in DataGrid or check nodes/checkboxes in TreeView, then use the action buttons:
   - **Navigate / Zoom** (or double-click an item): Switches `ActiveView` to the element's `OwnerView` and zooms straight to it via `uidoc.ShowElements`.
   - **Select**: Highlights the selected element(s) in Revit (`uidoc.Selection.SetElementIds`).
   - **Delete**: Prompts for confirmation, deletes inside a guarded `Transaction` (`Delete 2D Elements`), reports any pinned or group-locked items, and refreshes the list.
   - **Refresh (`F5`)**: Re-scans the model for the latest changes.
   - **Export CSV**: Exports the currently filtered list to a UTF-8 BOM CSV file ready for Excel.

## 4. Shared Library Dependencies
- `lib/Manager2D/models.py`:
  - `Element2DItem`, `TreeNodeItem`, `DeleteResult`, `Manager2DRequest`, grouping & filter constants.
- `lib/Manager2D/scanner.py`:
  - `scan_2d_elements`, `build_view_and_sheet_maps`, `filter_2d_items`, `sort_items_for_grouping`, `build_tree_nodes`, `compute_group_counts`, `export_items_to_csv`.
- `lib/Manager2D/revit_actions.py`:
  - `select_elements`, `navigate_and_zoom`, `delete_elements`.
- `lib/Manager2D/ui.py`:
  - `Manager2DExternalHandler`, `Manager2DWindow`.
- `lib/Service/revit_compat.py`:
  - `create_element_id`, `get_category_name`, `get_db`, `get_element_name`, `get_family_name`, `get_id_value`, `is_invalid_element_id`, `to_text`.

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2026+** (`ElementId.Value` / `ElementId.IntegerValue` abstracted via `Service.revit_compat`).
- **Engines:** Compatible with **IronPython 2.7** and **CPython 3** on pyRevit (`__persistentengine__ = True` modeless window via `IExternalEventHandler`).
- **API & Category Notes:**
  - `ViewSheet` is collected inside the single `OfClass(DB.View)` query (avoiding a duplicate sheet scan). Type and View/Sheet metadata are cached per unique `ElementId` for fast large-model scanning.
  - `FilledRegion` is collected before `OST_DetailComponents` and deduplicated because Revit assigns `FilledRegion` elements to `OST_DetailComponents`. Instance property `FilledRegion.IsMasking` is checked first so opaque Filled Regions (`FilledRegionType.IsMasking == True`) are not mislabeled as Masking Regions.
  - Dimensions use `ElementMulticategoryFilter` (`OST_Dimensions`, `OST_SpotElevations`, `OST_SpotCoordinates`, `OST_SpotSlopes`) to avoid pulling internal sketch constraints (`OST_Constraints`).
  - Orphaned tags (`IsOrphaned`) and nested shared family instances (`SuperComponent`) are flagged in the `Notes` column.
  - Multi-document safety: switching active Revit tabs blocks accidental `Select`/`Navigate`/`Delete` against a stale document; pressing **Refresh (`F5`)** adopts the newly active document.
  - Pinned elements, nested shared families, or elements inside a `Group` cannot be deleted directly; batch delete runs inside a `SubTransaction`, omits redundant group members when their parent group is selected, falls back per-element on failure, and rolls back empty transactions if nothing was deleted.
  - Shortcuts: `F5` (Refresh), `Ctrl+F` (Search), `Esc` (Clear search), `Enter` (Navigate/Zoom), `Delete` (Delete selected).
