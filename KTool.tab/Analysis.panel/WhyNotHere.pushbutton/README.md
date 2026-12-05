# Why Not Here? (v0.5.0)

## 1. Overview

**Why Not Here?** is a modeless visibility diagnostic tool for Revit that identifies why a host-model or linked-model element is missing from a target graphical view — and provides safe, reversible one-click fixes (with Undo).

The tool opens immediately into a clean white-background WPF window so you can pick a host element, pick a linked element, load your current Revit selection, or enter an Element ID directly from the UI without any blocking prompt on launch.

---

## 2. Prerequisites / Inputs

- An open Revit project document (`.rvt`).
- **No pre-selection is required.** If exactly one valid host element is already selected in Revit when launching the tool, it is pre-loaded automatically; otherwise, pick or enter an element inside the UI.
- Supported target view types:
  - Floor Plans, Reflected Ceiling Plans (RCP), Structural/Engineering Plans, Area Plans
  - Sections, Elevations, **Detail / Callout Views**
  - 3D Views

---

## 3. Step-by-Step Usage

1. Click **Why Not Here?** on the **KTool → Analysis** panel to open the diagnostic window immediately.
2. Choose the element to investigate directly inside the window:
   - **Pick Element:** Pick a visible host-model element in Revit.
   - **Pick Linked:** Pick an element inside a Revit Link instance.
   - **Use Selection:** Load the currently selected single host element in Revit.
   - **Element ID → Load ID:** Type or paste a host Element ID and press `Enter`.
3. Choose the target view where the element is missing:
   - Filter by search text (view name, type, or sheet number), **View type**, or **Open views only**.
   - Click **Analyze** (or double-click a view / press `Enter`).
4. Review the diagnostic report:
   - **Ground-Truth Revit View Check Banner:** Confirms via `FilteredElementCollector(doc, target_view.Id)` whether Revit considers the element present or absent in the target view.
   - **View Template Banner:** Shows when a View Template is active and locks specific settings.
   - **Confirmed Blockers / Possible Issues / Passed Checks:** Each card shows copyable Evidence and Recommended actions.
5. Act on the findings:
   - Apply an individual safe **Fix** (with **Undo**) or click **Fix All Safe** (applies all unlocked safe fixes in a single undoable `TransactionGroup`).
   - Click **Open & Zoom** to open the target view, select the host element, and zoom to it.
   - Click **Copy Report** to copy a formatted Markdown report to the clipboard.
   - Press `F5` to **Recheck** after making manual Revit changes, or `Esc` to close.

---

## 4. Diagnostic Coverage & Safe Fixes

- **View-Specific Ownership** (`OwnerViewId`)
- **Temporary Hide/Isolate** (with Reset fix)
- **Individual Element Hide** (with Unhide fix preserving graphic overrides + Undo)
- **Master Visibility/Graphics Toggles** (`AreModelCategoriesHidden`, `AreAnnotationCategoriesHidden`, `AreImportCategoriesHidden`, `AreAnalyticalModelCategoriesHidden`, `ArePointCloudsHidden` + Fix/Undo)
- **Category & Subcategories** (including multi-subcategory Fix/Undo using target view geometry context)
- **View Filters** (`ParameterFilterElement` & `SelectionFilterElement`, including host filters on linked elements + Fix/Undo)
- **Worksets** (closed workset, hidden in view, hidden by global default — Undo accurately restores `UseGlobalSetting` vs `Hidden`)
- **Phases & Phase Filters** (`Element.GetPhaseStatus` + `PhaseFilter.GetPhaseStatusPresentation`, plus host-to-link Phase Mapping)
- **Design Options** (locked option mismatch and Primary vs Secondary under `<Automatic>`)
- **Structural Discipline Non-Bearing Wall Filter** (`WALL_STRUCTURAL_SIGNIFICANT == 0` in Structural views)
- **Parts Visibility** (`ShowOriginalOnly` / `ShowPartsOnly` vs `Part` / `PartUtils.HasAssociatedParts`)
- **View Scale** (`Hide at scales coarser than` vs target view scale)
- **Plan View Range & Plan Regions** (FloorPlan, RCP/CeilingPlan, Unlimited planes, Non-MEP above Cut Plane, MEP above Cut Plane discipline check + Fix/Undo)
- **Crop Region, Scope Box, Behind-Cut, Far Clipping & 3D Section Box** (separates 2D X/Y Crop, Behind Cut Plane, Far Clip Offset, and 3D Section Box + Fix/Undo)
- **Detail Level & Family View-Orientation Visibility** (`Options.DetailLevel` and `Options.View = target_view` + Detail Level Fix/Undo)
- **Revit Links** (load status, link hide/category/workset/filter, linked inner workset, and Revit 2024+ `RevitLinkGraphicsSettings` `ByHostView` / `ByLinkedView` / `Custom`)

---

## 5. Shared Library Dependencies

- `lib/Service/revit_compat.py` — Cross-version `ElementId` (`Value` / `IntegerValue`), Unicode text handling, category/element naming, and active Project Units length formatting.
- `lib/WhyNotHere/models.py` — Data structures (`CheckResult`, `ElementTarget`, `ViewChoice`, `AnalysisReport`) and constants.
- `lib/WhyNotHere/revit_utils.py` — Guarded transactions (`IsModifiable`), `TransactionGroup`, `IsValidObject` checks, project-unit formatting, view collection, and geometry helpers.
- `lib/WhyNotHere/diagnostics.py` — Full visibility diagnostic engine and Markdown report formatter.
- `lib/WhyNotHere/fixes.py` — Safe single & grouped fix/undo actions.
- `lib/WhyNotHere/ui.py` — Modeless WPF window and `WhyNotHereExternalHandler` (`IExternalEventHandler`).

---

## 6. Compatibility & Notes

- **Supported Revit versions:** Revit 2022–2026+ (pyRevit 5.x, IronPython 2.7 & CPython 3).
- **Revit 2024+ enhancements:** `View.GetLinkOverrides()` (`RevitLinkGraphicsSettings`) is used automatically on Revit 2024+ to inspect `ByHostView`, `ByLinkedView`, and `Custom` RVT link settings; on older versions it falls back gracefully.
- **Safety:** Settings controlled by a View Template or Scope Box are detected automatically and never forcibly modified.
