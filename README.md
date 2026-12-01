# KTool — pyRevit Extension (`Host Inspector V3`, `Batch Parameter Editor` & `Parameter Value Combiner`)

Custom **pyRevit** extension for **Autodesk Revit 2022–2024+**, featuring modular MVVM BIM QA/QC and parameter management tools under `KTool.tab\Analysis.panel`.

---

## 0. Overview — Host Inspector V3 (`HostInspector.pushbutton`)

**Host Inspector V3 — BIM Relationship QA/QC** analyzes Host–Hosted relationships in **Autodesk Revit 2024**, distinguishes direct physical Hosts from datum/general dependencies, executes configurable QA/QC checks (`CHK-01`–`CHK-07`), detects orphaned hosted elements without false positives on level/work-plane families, compares peer-group Host consistency, and exports 4-sheet `.xlsx` and `.csv` QA/QC reports.

- **Ribbon Location**: `KTool.tab\Analysis.panel\HostInspector.pushbutton` (`Host Inspector`)
- **Shared Library**: `KTool\lib` (`Models`, `Service`, `Utils`, `ViewModels`, `UI`, `Config`)
- **Full Technical Documentation, Installation Guide & Testing Report**: See [docs/HOST_INSPECTOR_V3.md](docs/HOST_INSPECTOR_V3.md)

---

## 1. Overview — Parameter Value Combiner (`ParaValueCombiner.pushbutton`)

**Parameter Value Combiner** combines values from multiple Instance and/or Type source Parameters into a single String destination Parameter across currently selected Revit Elements.

### Key Capabilities
- **Multi-Source Discovery & Ordering**: Collects Instance and Type Parameters from selected Elements, identifies **Shared**, **Project**, **Family**, and **Built-in** origins, disambiguates same-name Parameters via deterministic identity keys, and supports case-insensitive search + reordering (`Move Up` / `Move Down`).
- **Flexible Combine Rules**:
  - Preset separators (`Hyphen ( - )`, `Hyphen (-)`, `Space`, `Underscore`, `Slash`, `Comma`, `None`) and **Custom Separator**.
  - **Fixed Custom Text** tokens inserted anywhere in the sequence (`+ Insert Text`) as well as **per-parameter Item Labels** (e.g., `Fire Rating: {Fire Rating}`) that automatically disappear when `Skip Empty` is enabled and the value is blank.
  - **Global Prefix & Suffix** (e.g., `[DOOR] D01 - Level 01 - Fire Rated - CHECKED`).
  - **Skip Empty Values** toggle preventing repeated/dangling separators and never emitting `"None"` or `"null"` strings.
  - **Replace Existing** and **Append** (with configurable append separator) output modes.
- **Unit-Aware Value Conversion (Version 1)**:
  - `String`: exact stored text.
  - `Integer`: `Yes`/`No` for boolean specs or formatted integer text.
  - `Double`: Revit 2024 `ForgeTypeId` unit formatting (`AsValueString()` / `UnitFormatUtils.Format`), never raw internal feet.
  - `ElementId`: referenced Element name (e.g., `Level 01`), treating `InvalidElementId (-1)` as empty.
- **Non-Mutating Live Preview**: Displays per-element `Element ID`, `Element Name (Category / Family : Type)`, `Source Values`, `Current Destination`, `New Destination`, color-coded `Status` (`Editable`, `Unchanged`, `Skipped`, `Invalid`, `Conflict`), and detailed reasons without opening a Transaction.
- **Safe Transactional Execution & Type Grouping**:
  - Re-validates live parameter handles and read-only status before starting a single `DB.Transaction`.
  - Skips unchanged values (`new == current`) to avoid unnecessary model writes.
  - Deduplicates **Type Parameter** writes by `TypeId`, displays model-wide affected instance counts, and detects **Instance-to-Type value conflicts** when instances of the same Type evaluate to different combined values.

---

## 2. Project Architecture

Shared logic lives in `KTool\lib` with zero duplication between **Batch Parameter Editor** and **Parameter Value Combiner**:

```text
KTool/
├── KTool.tab/
│   └── Analysis.panel/
│       ├── BatchParameterEditor.pushbutton/   # Existing Batch Parameter Editor ribbon button
│       └── ParaValueCombiner.pushbutton/      # Parameter Value Combiner ribbon button
│           ├── bundle.yaml
│           ├── icon.png
│           ├── icon.dark.png
│           └── script.py
└── lib/
    ├── Models/
    │   ├── element_item.py                    # Shared ElementItem & TypeGroupInfo
    │   ├── parameter_item.py                  # Shared ParameterItem & Origin helpers
    │   ├── edit_result.py                     # Batch Parameter Editor preview/results
    │   ├── combine_item.py                    # Ordered Parameter / Fixed Text source item
    │   ├── combine_rule.py                    # Separator, affix, skip-empty & output mode config
    │   └── combine_result.py                  # Preview rows, Type impacts & execution summary
    ├── Utils/
    │   ├── parameter_identity_utils.py        # Identity key comparison & collision disambiguation
    │   └── parameter_format_utils.py          # Revit 2024 unit-aware value-to-string conversion
    ├── Service/
    │   ├── revit_compat.py                    # IronPython 2.7 / CPython 3 + Revit 2024 helpers
    │   ├── selection_service.py               # Shared active selection & TypeId grouping
    │   ├── parameter_classifier.py            # Shared Scope/Source/ForgeTypeId classifier
    │   ├── parameter_collector.py             # Shared single-pass parameter aggregation
    │   ├── parameter_editor.py                # Batch Parameter Editor write service
    │   ├── parameter_value_service.py         # Per-element source/dest reading & model Type counts
    │   ├── parameter_validation_service.py    # Combiner rule, scope & write validation
    │   └── parameter_combine_service.py       # Non-mutating preview & transactional apply engine
    ├── ViewModels/
    │   ├── batch_parameter_viewmodel.py
    │   └── para_value_combiner_viewmodel.py
    └── UI/
        ├── RevitExternalEventHandler.py       # Shared modeless IExternalEventHandler bridge
        ├── batch_parameter_editor.xaml
        ├── BatchParameterEditorWindow.py
        ├── para_value_combiner.xaml
        └── ParaValueCombinerWindow.py
```

---

## 3. Integration with Batch Parameter Editor

`Parameter Value Combiner` is integrated in two ways:
1. **Standalone Ribbon Pushbutton**: Located at `KTool.tab\Analysis.panel\ParaValueCombiner.pushbutton` (`Param Value Combiner` on the pyRevit `Analysis` panel).
2. **In-App Launch from Batch Parameter Editor**: Clicking **Combine Values...** in the top-right header of `Batch Parameter Editor` opens `ParaValueCombinerWindow` directly using the same `SelectionService`, `ParameterCollectorService`, and `RevitExternalEventHandler` infrastructure:
   - When running modelessly via `ExternalEvent`, `ParaValueCombinerWindow` opens modelessly alongside `Batch Parameter Editor`.
   - When running modally (`ShowDialog()`), `Batch Parameter Editor` automatically refreshes its parameter values upon closing the Combiner dialog.

---

## 4. Test Scenarios & Expected Results

Run the automated test suite from the repository root:

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

| # | Scenario | Configuration | Expected Result |
|---|---|---|---|
| 1 | Multi-source combine with units & ElementId | Sources: `Mark` (`D01`), `Level` (`Level 01`), `Comments` (`Fire Rated`), Separator ` - `, Prefix `[DOOR] `, Suffix ` - CHECKED`, Dest: `Description` | Preview & Apply produce `[DOOR] D01 - Level 01 - Fire Rated - CHECKED`. |
| 2 | `Skip Empty` enabled on partial blank values | Element has `Mark="D02"`, `Level="Level 02"`, `Comments=""` | Produces `[DOOR] D02 - Level 02 - CHECKED` with no repeated ` -  - ` separator. |
| 3 | Per-item label (`Fire Rating: {Fire Rating}`) with blank value | `Item Label="Fire Rating: "`, `Skip Empty=True` | Label is included when `Fire Rating` is populated and omitted cleanly when blank/missing. |
| 4 | `Append` output mode | Current Dest `Old Desc`, Append Separator ` // `, Combined `D01 - Fire Rated` | Updates destination to `Old Desc // D01 - Fire Rated` (or `D01 - Fire Rated` if current destination was empty). |
| 5 | Mixed Categories (e.g., Doors + Rooms) | Selected Room lacks `Description` destination parameter | Doors update; Room row is marked `Skipped` (`Instance parameter 'Description' does not exist on this element`). |
| 6 | Unchanged destination value | Combined result already equals current destination value | Row marked `Unchanged`; `Parameter.Set()` is not called during `Apply`. |
| 7 | Type destination with consistent values | Multiple selected Doors of `Type D1` evaluate to `Z-NORTH - Oak Veneer` on `Type Tag` | Shows shared Type impact warning (with total model instance count) and writes `Type D1` **once** per Transaction. |
| 8 | Type destination with conflicting Instance sources | Doors of `Type D1` have `Mark="D01"` and `Mark="D02"` targeting `Type Tag` | Rows marked `Conflict` with conflicting values listed; `Type D1` is protected from ambiguous overwrites. |
| 9 | Invalid destination (`Read-only`, `Integer`/`Double`, or self-selected as source) | Select `Locked Output`, `Acoustic Rated`, or include `Description` in both Source and Destination | Validation blocks `Apply` with an explicit reason; zero Transactions started. |

---

## 5. Known Limitations (Version 1)

1. **String Destination Parameters Only**: Version 1 intentionally restricts destination Parameters to `StorageType.String` so numeric, boolean, or `ElementId` Parameters are never silently coerced from concatenated text.
2. **Active Document Selection**: Operates on Elements in the active document (`uidoc.Selection`); Elements inside linked RVT models are not editable.
3. **Group / Design Option Constraints**: Elements locked inside Revit Model Groups where the parameter cannot vary by group instance, or Elements in inactive Worksets/Design Options, will be reported as Read-only or Failed per Revit API rules.
4. **Family Parameter Classification**: In the Revit project environment, non-shared, non-built-in parameters with positive Element IDs that are not bound in `Document.ParameterBindings` are identified as `Family` parameters; rare third-party extensible/dynamic parameters without bindings may also fall under this heuristic.
