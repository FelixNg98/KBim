# Toggle Grid Bubbles

## 1. Tool Name & Overview
**Toggle Grid Bubbles** (`toggle_bubble_grid.pushbutton`) is a pyRevit tool in `KTool > Datum` that lets you quickly show, hide, or swap Revit **Grid** bubbles in the active 2D view using a compact WPF control pad.

Instead of manually clicking bubble checkboxes grid-by-grid (or struggling with grids drawn in opposite directions), the tool inspects each grid's geometry in the active view's coordinate space (`RightDirection` / `UpDirection`) so **Top**, **Bottom**, **Left**, and **Right** always align consistently—even on rotated plans, sections, and elevations.

## 2. Prerequisites / Inputs
- An open Revit **Project** document (not a Family document).
- An active 2D graphical view that supports grid bubbles: **Floor Plan**, **Ceiling Plan**, **Engineering Plan**, **Area Plan**, **Section**, **Elevation**, or **Detail View** (not a View Template).
- One or more visible **Grids** in the active view.
- *(Optional)* Pre-select specific **Grids** in Revit before launching the tool; it automatically defaults to **Selected Grids** when grids are selected.

## 3. Step-by-Step Usage
1. *(Optional)* Pre-select the grids you want to edit in the active view.
2. Click **Toggle Bubbles** on the **KTool -> Datum** panel.
3. Choose the scope: **All Grids in Active View**, **Selected Grids**, or click **Pick Grids...** to select grids interactively in Revit.
4. Click any side on the spatial pad (**Top**, **Bottom**, **Left**, **Right**) to toggle bubbles on that side immediately:
   - If any target grids on that side are currently OFF, all matching grids turn **ON**.
   - If all target grids on that side are already ON, all matching grids turn **OFF**.
5. Or use the quick actions: **Show Both**, **Swap Ends** (flips `End0` <-> `End1` on every target grid), or **Hide All**.
6. For **angled (diagonal)** or **curved (arc)** grids, click **Custom Toggle (Pick Grids + End Point)**:
   - **Step 1/2:** Pick one or more grids in the active view and click **Finish**.
   - **Step 2/2:** Click a reference point near the start or end where you want to toggle bubbles. Each picked grid automatically resolves its nearest endpoint (`End0` or `End1`) in the active view plane and toggles its bubble cleanly.
7. Click **Extents: 3D -> Switch to 2D** (or **Extents: 2D -> Switch to 3D**) to convert target grids between **2D View-Specific extents** (`DatumExtentType.ViewSpecific`) and **3D Model extents** (`DatumExtentType.Model`) in a single transaction.
8. Revit refreshes the active view live after each click so you can verify the result immediately. Click **Close** or press `Esc` when finished.

## 4. Shared Library Dependencies
- `lib/Service/grid_bubble_service.py`:
  - `is_bubble_supported_view`, `classify_grid_in_view`, `resolve_nearest_end_in_view`
  - `SideBubbleStats`, `BubbleSummary`, `ExtentSummary`
  - `GridBubbleService` (`get_grids_in_view`, `get_selected_grids_in_view`, `inspect_bubbles`, `inspect_extents`, `toggle_side`, `toggle_nearest_end`, `toggle_extents_2d_3d`, `set_both_ends`, `swap_ends`, `ensure_sketch_plane_for_pick`)
- `lib/Service/revit_compat.py`:
  - `get_db`, `get_element_name`, `get_id_value`, `is_invalid_element_id`, `to_text`
- `lib/Service/host_service.py`:
  - `select_elements_in_revit`
- `lib/UI/GridBubbleToggleWindow.py` & `lib/UI/grid_bubble_toggle.xaml`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2025+** (`DB.DatumPlane` bubble APIs `IsBubbleVisibleInView`, `ShowBubbleInView`, `HideBubbleInView`, `GetCurvesInView`, and `ElementId.Value` / `ElementId.IntegerValue` compatibility via `Service.revit_compat`).
- **Engines:** Compatible with both **IronPython 2.7** and **CPython 3** on pyRevit.
- **Revit API Categories & Enums Used:** `DB.BuiltInCategory.OST_Grids`, `DB.Grid`, `DB.DatumEnds` (`End0`, `End1`), `DB.DatumExtentType` (`ViewSpecific`, `Model`), `DB.ViewType`, `DB.Transaction`, `GetDatumExtentTypeInView`, `SetDatumExtentType`.
- **Sections & Elevations:** In vertical views where grids appear vertically, **Top** and **Bottom** map to upper/lower Z ends automatically while **Left** and **Right** are disabled (`N/A`).
