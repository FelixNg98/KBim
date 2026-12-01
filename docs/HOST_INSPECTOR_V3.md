# Host Inspector V3 — BIM Relationship QA/QC

Technical Reference, Installation Guide, QA/QC Testing Report, Known Limitations, and Roadmap for **Autodesk Revit 2024** + **pyRevit**.

---

## 1. Architecture & Updated Folder Structure

`Host Inspector V3` follows the existing `KTool` MVVM-inspired architecture: the ribbon entry script lives in `KTool.tab\Analysis.panel\HostInspector.pushbutton` while all reusable Models, Services, Utilities, ViewModels, Configuration, and WPF UI components reside in the shared `KTool\lib` library alongside `Batch Parameter Editor` and `Parameter Value Combiner`.

```text
KTool/
├── KTool.tab/
│   └── Analysis.panel/
│       ├── HostInspector.pushbutton/              # Host Inspector V3 ribbon pushbutton
│       │   ├── bundle.yaml
│       │   ├── icon.png
│       │   ├── icon.dark.png
│       │   └── script.py
│       ├── BatchParameterEditor.pushbutton/
│       └── ParaValueCombiner.pushbutton/
├── lib/
│   ├── Config/
│   │   └── host_inspector_v3_default_rules.json   # Default configurable QA/QC profile
│   ├── Models/
│   │   ├── host_relationship_models.py            # CachedElementRecord, RelationshipEdge, TreeNode, Snapshot
│   │   └── host_validation_models.py              # ValidationIssue, OrphanElementRecord, ConsistencyRecord, Config
│   ├── Service/
│   │   ├── revit_compat.py                        # Reused Revit 2024 64-bit ElementId & IronPython/CPython helpers
│   │   ├── host_relationship_service.py           # Single-pass collector, Type/Level cache, loop-safe Tree builder
│   │   ├── host_orphan_service.py                 # Evidence-based Orphaned Hosted Element detector
│   │   ├── host_consistency_service.py            # Peer-group Host Consistency engine & exception matcher
│   │   ├── host_validation_service.py             # Fault-isolated configurable Checks 01–07 validation engine
│   │   ├── host_report_exporter.py                # Pure-stdlib 4-sheet OpenXML (.xlsx) & UTF-8 (.csv) exporter
│   │   └── host_navigation_service.py             # Select in Revit, Zoom, Parent/Child navigation, V1/V2 Quick Host
│   ├── Utils/
│   │   └── host_inspector_logger.py               # Centralized structured session logger + pyRevit logger forwarder
│   ├── ViewModels/
│   │   └── host_inspector_viewmodel.py            # Presentation state, filters, charts, in-memory rule re-evaluation
│   └── UI/
│       ├── RevitExternalEventHandler.py           # Reused modeless IExternalEventHandler bridge
│       ├── HostInspectorControls.py               # Reusable SummaryMetricCard & DistributionChartCard UserControls
│       ├── host_inspector.xaml                    # 6-view resizable WPF layout with Light/Dark theme resources
│       └── HostInspectorWindow.py                 # WPF controller & Dispatcher progress/cancellation pump
├── tests/
│   └── test_host_inspector_v3.py                  # Automated Revit 2024 QA/QC unit & integration test suite
└── docs/
    └── HOST_INSPECTOR_V3.md                       # Technical documentation & QA/QC test report
```

### Reused Components & Preserved V1/V2 Capabilities
- **`Service.revit_compat`**: Reused for Revit 2024 64-bit `ElementId.Value` / `System.Int64` compatibility and dual IronPython 2.7 / CPython 3 text handling.
- **`UI.RevitExternalEventHandler`**: Reused so `HostInspectorWindow` operates modelessly alongside Revit while executing all Revit API queries and selections safely inside `IExternalEventHandler.Execute(uiapp)`.
- **V1/V2 Host Inspection**: Preserved via `get_host_element_v1_compat()` (`FamilyInstance.Host` + `FamilyInstance.HostFace` fallback) and exposed directly in the left sidebar via **Quick: Select Host of Selection**.

---

## 2. Installation Instructions

1. Ensure **Autodesk Revit 2024** (compatible with 2022–2026+) and **pyRevit** (v4.8+ or v5.x) are installed.
2. Add the parent directory of `KTool` (or rename/symlink `KTool` as `KTool.extension`) in **pyRevit → Settings → Custom Extension Directories**.
3. Click **Reload** in the pyRevit ribbon tab.
4. Open any Revit project document (`.rvt`) and click **Host Inspector** under **KTool → Analysis**.
5. *(Optional)* Customize team-wide validation rules in **3. Host Validation** or import [host_inspector_v3_default_rules.json](file:///D:/Antigravity/KTool/lib/Config/host_inspector_v3_default_rules.json) from **6. Reports & Logs**.

---

## 3. Core Technical Design

### 3.1 Direct Host vs. General Dependency Separation
Revit exposes multiple inter-element references that are **not** all physical Host relationships:
- **Direct Host Relationships (`is_direct_host = True`)**:
  - `FamilyInstance.Host` when pointing to a physical 3D model element (`Walls`, `Ceilings`, `Floors`, `Roofs`, etc.).
  - `FamilyInstance.HostFace` (`Reference.ElementId` or `LinkedElementId` for face-based instances and linked models). When both `Host` and `HostFace` resolve to the same `ElementId`, they are consolidated into a single relationship edge so duplicate tree nodes are never created.
  - `FamilyInstance.SuperComponent` for shared nested families, enabling multi-level trees (`Wall → Door → Nested Vision Louver`).
  - `Opening.Host` and `Railing.HostId`.
- **General Dependency Relationships (`is_direct_host = False`)**:
  - Datum references where `FamilyInstance.Host` points to a `Level` or `ReferencePlane` (`REL_WORKPLANE_REF`), as well as secondary dependencies (`REL_GENERAL_DEPENDENCY`). Users can toggle **Include General Dependencies** or filter the Relationship Tree to **Direct Host Relationships Only**.

### 3.2 Evidence-Based Orphan Classification
Revit allows legitimate unhosted, level-based, adaptive, curve-based, and work-plane-based families where `FamilyInstance.Host` is `None`. `HostRelationshipService` and `HostOrphanService` inspect:
1. `Family.FamilyPlacementType` (`OneLevelBasedHosted`, `WorkPlaneBased`, `OneLevelBased`, `TwoLevelsBased`, `Adaptive`, `CurveBased`, etc.).
2. `BuiltInParameter.FAMILY_HOSTING_BEHAVIOR` (`0: None`, `1: Wall`, `2: Floor`, `3: Ceiling`, `4: Roof`, `5: Face`).
3. `BuiltInParameter.INSTANCE_FREE_HOST_PARAM` (detecting `<not associated>` when a face-based instance loses its original 3D host).
4. `Family.IsInPlace` (classified as `Not Evaluated` / `Information` rather than an error).

### 3.3 Configurable Validation Engine (Checks 01–07)
| Rule ID | Check Name | Default Severity | Evaluation Logic |
|---|---|---|---|
| `CHK-01` | Missing Host | `Error` / `Warning` | Flags `OneLevelBasedHosted` or hosted-behavior families with no Host, and face-based instances reporting `<not associated>` (`Error`) or lacking any host/datum (`Warning`). |
| `CHK-02` | Invalid Host Reference | `Error` | Flags elements whose `Host`, `HostId`, or `HostFace.ElementId` cannot be resolved via `Document.GetElement()`. |
| `CHK-03` | Unexpected Host Category | `Warning` | Compares resolved Host category against user-configurable `Category → Allowed Host Categories` rules and `FAMILY_HOSTING_BEHAVIOR`. |
| `CHK-04` | Host Consistency | `Warning` / `Information` | Compares peer instances grouped by configurable criteria (`Category`, `Family`, `Type`, `Level`, `Model Group`) against the peer group's dominant Host category; respects user-ignored exception patterns. |
| `CHK-05` | Host Dependency | `Information` | Highlights linked-model face hosting (`REL_LINKED_FACE_HOST`), multi-level nested component chains, and datum work-plane placements for typically hosted categories. |
| `CHK-06` | Duplicate Relationships | `Warning` | Reports redundant relationship records between the same `(HostId, HostedId)` pair without penalizing valid multi-element hosting. |
| `CHK-07` | Unsupported Relationship | `Not Evaluated` | Transparently surfaces In-Place families or custom API elements whose hosting requirement cannot be deterministically established. |

Each check executes inside an isolated `try...except` block and logs to `HostInspectorLogger`, ensuring an exception in one rule never aborts the remaining checks.

### 3.4 Pure-Stdlib Multi-Sheet XLSX & CSV Export
Because pyRevit environments frequently run IronPython 2.7 or CPython without `openpyxl`, `HostReportExporter` generates compliant ISO OpenXML `.xlsx` workbooks directly via `zipfile` + SpreadsheetML XML:
- Produces all 4 sheets: **`Summary`**, **`Relationship Data`**, **`QA-QC Issues`**, and **`Host Consistency`**.
- Writes ID cells using `t="inlineStr"` paired with Excel Number Format `49` (`@` Text) so 64-bit Revit 2024 `ElementId` values are **never** mangled into scientific notation or truncated integers.
- Exports UTF-8-SIG `.csv` report bundles with quoted ID fields.

---

## 4. QA/QC Testing Report

Automated test suite execution command:
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

| Case # | Test Scenario | Verified Outcome | Status |
|---|---|---|---|
| 1 | Door hosted by Wall | Identified under parent Wall `10001` as `Direct Host` (`Normal`, `0` issues). | PASS |
| 2 | Window hosted by Wall | Identified under parent Wall `10001` with `Host` + `HostFace` deduplicated to 1 edge. | PASS |
| 3 | Lighting Fixture hosted by Ceiling | Identified under parent Ceiling `10002` with expected Host category `Ceilings`. | PASS |
| 4 | Face-based Generic Model hosted by Floor | Resolved via `FamilyInstance.HostFace` (`REL_FACE_HOST`) when `Host` is `None`. | PASS |
| 5 | Work-plane-based Family on Reference Plane | Recorded as `Work-Plane Reference (Dependency)` (`is_direct_host=False`); `0` Errors/Warnings. | PASS |
| 6 | Level-based Family without Host | Classified as `Level-Based (Unhosted)`; `0` Errors/Warnings. | PASS |
| 7 | Unhosted / Adaptive Generic Model | Classified as `Curve / Adaptive`; `0` Errors/Warnings. | PASS |
| 8 | Missing / Invalid Host References | Unhosted Window & `<not associated>` Face-Based flagged by `CHK-01` (`Error`); unresolved `HostId 99999` flagged by `CHK-02` (`Error`). | PASS |
| 9 | Multiple elements + nested child on same Wall | Parent Wall `10001` lists all hosted children + nested grandchild `20099` without duplicates; circular `SuperComponent` test passes cycle guard. | PASS |
| 10 | Large model (2,500+ FamilyInstances) | Analyzed 2,525+ elements in `< 150 ms`; `FamilySymbol` queried via `GetElement` **once**; mid-run cancellation exits cleanly with `0` transactions. | PASS |
| 11 | Consistency Check & Ignored Exceptions | 3 Doors on `Walls` (`Normal`) vs 1 Door on `Floors` (`Warning`); marking pattern as Ignored Exception updates status to `Ignored Exception`. | PASS |
| 12 | 4-Sheet `.xlsx` & `.csv` Export | Verified all 4 worksheets in `.xlsx` archive and confirmed 64-bit ElementId `100000987654` is stored as text (`inlineStr` + `numFmtId="49"`). | PASS |

---

## 5. Known Revit API Limitations

1. **Distinguishing Unassociated Face-Based vs. Pure Work-Plane Families in Custom Templates**: In the Revit API, both Face-Based and Work-Plane-Based loadable families report `FamilyPlacementType.WorkPlaneBased`. While `BuiltInParameter.FAMILY_HOSTING_BEHAVIOR == 5` and `INSTANCE_FREE_HOST_PARAM == "<not associated>"` reliably identify standard Face-Based families, a family authored originally from a generic Work-Plane template (`FAMILY_HOSTING_BEHAVIOR == 0`) that was manually placed on a face and later detached onto a datum plane cannot always be distinguished from an intentionally datum-placed Work-Plane family via public Revit API properties alone. Such cases are conservatively reported as `Information` or `Warning` rather than false `Error`s.
2. **Linked Element Category Resolution when Link is Unloaded**: For elements hosted on faces of a `RevitLinkInstance` (`HostFace.LinkedElementId`), if the linked `.rvt` document is currently unloaded in Revit, `RevitLinkInstance.GetLinkDocument()` returns `None`. `Host Inspector V3` resolves the host to the `RevitLinkInstance` (`Revit Links` category) and flags `CHK-05` (`Host Dependency` — `Information`), but cannot inspect the internal linked Wall/Ceiling category until the link is loaded.
3. **In-Place Families & DirectShapes**: In-Place families (`Family.IsInPlace == True`) and `DirectShape` geometry imported from IFC/Rhino do not participate in loadable family hosting (`OneLevelBasedHosted` / `HostFace`). They are explicitly classified as `Not Evaluated` (`CHK-07`) rather than reported as missing-host errors.
4. **Geometry-Only Proximity Hosting**: Elements placed visually adjacent to a Wall or Ceiling using an unhosted Level-Based family (e.g., an unhosted Furniture or Generic Model family moved flush against a Wall without physical API hosting) have no topological Host reference in the Revit database; geometric clash/proximity inference is intentionally excluded from deterministic Host relationship QA/QC.

---

## 6. Future Development Recommendations

1. **Loaded `RevitLinkInstance` Deep Inspection**: When `RevitLinkInstance.GetLinkDocument()` is loaded, resolve `HostFace.LinkedElementId` inside the linked document to validate `CHK-03` (Expected Host Category) across split Architectural / MEP federated models.
2. **Geometric Bounding-Box & Raycast Re-Hosting Assistant**: Offer an optional, user-confirmed transactional "Suggest Nearby Host" workflow using `ReferenceIntersector` in a 3D view to help BIM modelers re-host orphaned MEP fixtures onto overhead ceilings.
3. **Scheduled Headless Batch QA/QC Runner**: Integrate with Revit Journal / Design Automation or pyRevit CLI to export nightly `.xlsx` and `.csv` QA/QC trend snapshots across multi-model BIM 360 / ACC projects.
4. **3D Section-Box Isolation View Generator**: Add an optional utility button (explicitly transactional and user-triggered) to create a dedicated `QAQC_HostInspector_3D` view isolating checked Dashboard issues with color overrides by Severity.
