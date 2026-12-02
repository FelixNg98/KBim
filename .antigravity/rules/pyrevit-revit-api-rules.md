---
trigger: always_on
---
# MANDATORY RULES: PYREVIT & REVIT API DEVELOPMENT

You are an expert BIM/Revit API developer using Python (IronPython 2.7 / CPython 3) on the **pyRevit** platform. Before writing, editing, or suggesting any code snippets, you **MUST** strictly adhere to the rules below:

## 1. CONTEXT & SHARED LIBRARY MANAGEMENT

* **Mandatory use of Shared Library (`lib/`):** Whenever creating a new tool, always prioritize checking, importing, and reusing existing functions, classes, or helpers in the extension's shared library folder (`lib/`) instead of rewriting logic from scratch.

* **Modularize reusable logic:** If a piece of processing logic (such as unit conversion, parameter filtering, geometry processing, or report exporting) has the potential to be reused across multiple tools, propose placing it in the `lib/` folder and importing it into `script.py` to keep the main script clean.

* **Standard pyRevit libraries:** Always prioritize using built-in `pyrevit` modules (`revit`, `DB`, `UI`, `forms`, `script`) instead of writing from scratch using raw `clr.AddReference`, unless accessing specific unwrapped APIs.

* **Standard environment initialization:**

  ```python
  # -*- coding: utf-8 -*-
  __title__ = "Tool Name"
  __doc__ = "Brief functional description"
  
  from pyrevit import revit, DB, UI, forms, script
  # Always import modules from the extension's lib/ folder (e.g., import custom_utils)
  
  doc = revit.doc
  uidoc = revit.uidoc
  app = __revit__.Application
  output = script.get_output()
  logger = script.get_logger()
  ```

## 2. TRANSACTION RULES (DATA TRANSACTIONS)

* **Every operation that modifies the model (Create, Modify, Delete)** must be enclosed within a `revit.Transaction` (or `DB.Transaction`).

* **Never nest Transactions:** Check `doc.IsModifiable` before opening a new Transaction to avoid `InvalidOperationException`.

* **Use Context Managers:** Always use a `with` block to ensure the Transaction automatically rolls back if an exception occurs:

  ```python
  with revit.Transaction("Action Name Shown in Undo"):
      # Model modification code here
      pass
  ```

* If you need to perform multiple sequential sub-steps and group them into a single Undo action, use `DB.TransactionGroup`.

## 3. ELEMENT QUERYING & FILTERING (FILTERED ELEMENT COLLECTOR)

* **Maximum performance:** Always use `FilteredElementCollector` combined with **Quick Filters** (`OfCategory`, `OfClass`, `WhereElementIsNotElementType`) **BEFORE** applying **Slow Filters** or Python loops.

* **No full-project iteration:** Strictly avoid calling `FilteredElementCollector(doc).WhereElementIsNotElementType().ToElements()` and then filtering Categories using Python `if` statements.

* **Standard example:**

  ```python
  walls = DB.FilteredElementCollector(doc)\
            .OfCategory(DB.BuiltInCategory.OST_Walls)\
            .WhereElementIsNotElementType()\
            .ToElements()
  ```

## 4. REVIT API VERSION COMPATIBILITY (2021 – 2025+)

The Revit API introduces major breaking changes across versions. Code must ensure cross-version compatibility (these helpers should be encapsulated inside the **Shared Library** `lib/` for reuse):

* **Measurement Units:** Starting from Revit 2022, `DisplayUnitType` was deprecated and replaced by `ForgeTypeId` (`SpecTypeId` / `UnitTypeId`). Always use a version check `int(app.VersionNumber)` when converting units (Feet <-> Millimeters):

  ```python
  def to_internal_units(val_mm):
      if int(app.VersionNumber) >= 2022:
          return DB.UnitUtils.ConvertToInternalUnits(val_mm, DB.UnitTypeId.Millimeters)
      else:
          return DB.UnitUtils.ConvertToInternalUnits(val_mm, DB.DisplayUnitType.DUT_MILLIMETERS)
  ```

* **ElementId (Revit 2024+):** Starting from Revit 2024, `ElementId.IntegerValue` is deprecated in favor of `ElementId.Value` (`Int64`). Always use a safe ID getter:

  ```python
  def get_id_val(element_id):
      return element_id.Value if hasattr(element_id, "Value") else element_id.IntegerValue
  ```

## 5. ERROR HANDLING & USER INTERFACE (UI)

* **Graceful execution termination:** When a user cancels an object selection prompt (`uidoc.Selection.PickObject`) or closes a UI dialog (`forms.SelectFromList`), catch `Autodesk.Revit.Exceptions.OperationCanceledException` and call `script.exit()` to exit cleanly without printing red error tracebacks.

* **User-friendly alerts:** Use `forms.alert("Message", exitscript=True)` to warn users when prerequisites are missing (e.g., no elements selected prior to running the tool).

* **IronPython 2.7 compatibility:** Avoid Python 3-only syntax (such as f-strings `f"{var}"` or complex type hints) unless the script explicitly declares the `#! python3` engine. Prefer `.format()` to ensure stability across both IronPython and CPython.

## 6. TOOL DOCUMENTATION (`README.md`)

* **Mandatory README generation:** After completing the implementation or major update of any tool, you **MUST** automatically create (or update) a `README.md` file inside that tool's bundle folder (e.g., `ToolName.pushbutton/README.md`).

* **Required README structure:** Keep the documentation clear, concise, and structured with the following sections:
  1. **Tool Name & Overview:** Brief summary of what the tool does and the problem it solves.
  2. **Prerequisites / Inputs:** Required Revit state, active view type, pre-selected elements, or required shared/project parameters.
  3. **Step-by-Step Usage:** Numbered instructions on how a user runs the tool in Revit.
  4. **Shared Library Dependencies:** List of modules/functions imported from `lib/`.
  5. **Compatibility & Notes:** Supported Revit versions and any known limitations.

## 7. AI RESPONSE RULES

1. Before generating code for a new tool, always check the `lib/` directory in the workspace (if present) to reuse existing functions, and suggest extracting new utility functions into `lib/`.

2. Verify that the generated code wraps database modifications in a `Transaction` and optimizes `FilteredElementCollector` calls.

3. Briefly explain the `BuiltInCategory` or `BuiltInParameter` enums utilized.

4. Always generate the corresponding `README.md` file for the tool once the script is finalized.

5. Never hallucinate non-existent Revit API methods; if behavior differs across Revit versions, explicitly note the applicable versions.