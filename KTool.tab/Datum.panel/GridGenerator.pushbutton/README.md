# Grid Generator

## 1. Tool Name & Overview
**Grid Generator** is a pyRevit tool in `KTool > Datum` that creates orthogonal Revit **Grids** (Vertical X and/or Horizontal Y) with custom spacing patterns and custom naming through a simple WPF window with live preview.

It speeds up structural and architectural grid setup by supporting variable bay spacings (`3*6000, 4500, 2*8000`), automatic sequential naming (numeric, zero-padded, alphabetic with optional `Skip I, O`, and prefix/suffix), or explicit custom name lists (`1, 1A, 2, 3`), while checking for conflicts against existing project grids before running a transaction.

## 2. Prerequisites / Inputs
- An open Revit **Project** document (not a Family document).
- Active project length units (`mm`, `cm`, `m`, `ft`, `in`) are detected automatically for default values and unit conversion.
- *(Optional)* An active **Plan View** (`FloorPlan`, `CeilingPlan`, `EngineeringPlan`, or `AreaPlan`) if you want to use the **Pick...** origin button or override **Bubbles (Active View)**. Manual Origin X/Y entry works from any view.

## 3. Step-by-Step Usage
1. Click **Grid Generator** on the **KTool -> Datum** panel.
2. Enable **Vertical Grids (X)**, **Horizontal Grids (Y)**, or both, and choose the numbering direction (`Left -> Right` / `Right -> Left`, `Bottom -> Top` / `Top -> Bottom`).
3. Enter **Spacing** in the active project length unit:
   - Comma-, semicolon-, or space-separated bays: `6000, 4500, 6000`
   - Repeat shorthand with `*` or `x`: `3*6000, 4500, 2x8000`
4. Configure **Naming**:
   - **Auto Sequence:** Set **Start Name** (e.g. `1`, `01`, `A`, `G1`), optional **Prefix** / **Suffix**, and optionally toggle **Skip I, O**.
   - **Custom Names (optional):** Enter explicit comma-separated names matching the grid count (e.g. `1, 1A, 2, 3, 4` or `A, B, B', C`).
5. Choose the **Grid Type**, **Origin X / Y** (or click **Pick...** in a Plan View), **Overhang**, and **Bubbles (Active View)**.
6. Review the live preview and summary banner (checks for duplicates and existing project grid name conflicts), then click **Create Grids**.
7. All newly created grids are committed in a single undoable Revit Transaction (`Generate Grids`) and selected automatically in Revit.

## 4. Shared Library Dependencies
- `lib/Service/grid_service.py`:
  - `parse_spacing_pattern`, `generate_sequence_names`, `resolve_axis_names`
  - `AxisConfig`, `GridSpec`, `GridGenerationPlan`, `build_grid_plan`
  - `GridGeneratorService` (`get_grid_types`, `get_existing_grid_names`, `create_grids`)
- `lib/Service/revit_compat.py`:
  - `get_db`, `get_element_name`, `get_id_value`, `to_text`
  - `get_project_length_unit_id`, `get_length_unit_symbol`, `to_internal_length`, `from_internal_length`
- `lib/Service/host_service.py`:
  - `select_elements_in_revit`
- `lib/UI/GridGeneratorWindow.py` & `lib/UI/grid_generator.xaml`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2025+**.
  - Uses `DB.Grid.Create(doc, line)` (standard Revit 2021–2025+ API).
  - Unit conversion supports both Revit 2022+ `ForgeTypeId` (`SpecTypeId.Length` / `UnitTypeId`) and Revit 2021 `UnitType.UT_Length` / `DisplayUnitType` via `Service.revit_compat`.
  - ElementId comparison uses `.Value` (Revit 2024+) with `.IntegerValue` fallback.
- **Engines:** Compatible with both **IronPython 2.7** and **CPython 3** on pyRevit.
- **Revit API Categories & Classes Used:** `DB.BuiltInCategory.OST_Grids`, `DB.Grid`, `DB.GridType`, `DB.DatumEnds`, `DB.Line.CreateBound`, `DB.Transaction`.
- **Single-Axis Generation:** If only Vertical (X) or only Horizontal (Y) is enabled, the perpendicular grid line span defaults to the enabled axis's total span plus overhang on both ends.
