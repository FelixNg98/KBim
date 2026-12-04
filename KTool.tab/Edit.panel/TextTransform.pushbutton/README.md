# Text Transform

## 1. Tool Name & Overview
**Text Transform** (`TextTransform.pushbutton`) is a pyRevit tool in `KTool > Analysis` for batch-formatting and transforming Revit **TextNote** (`DB.TextNote`) elements with a live before/after preview.

It reuses the shared `RenameValueWindow` / `rename_value_dialog.xaml` WPF dialog and `TextTransformService` pipeline to support:
- **Find & Replace** (case-insensitive, case-sensitive, or full Regex with capture groups)
- **Prefix & Suffix** (with optional **Skip empty values**)
- **Letter Case** (`UPPERCASE`, `lowercase`, `Title Case`, `Sentence case`) — automatically clearing inline `FormattedText` AllCaps overrides when lowering case so changes display accurately in Revit
- **Whitespace & Diacritics Cleanup** (trim leading/trailing spaces, collapse repeated spaces, remove Unicode / Vietnamese accents including `đ`/`Đ`)
- **Multi-line TextNote Safety** (preserves Revit `\r` line breaks while stripping Revit's trailing paragraph `\r` during transformation so suffixes stay on the last line, and skips transforms that would produce an illegal empty TextNote)

## 2. Prerequisites / Inputs
- An open Revit document (Project or Family).
- *(Optional)* Pre-selected `DB.TextNote` elements (mixed selections are automatically filtered to keep only `TextNote` elements).
- If no TextNotes are pre-selected, the tool prompts you to choose one of three scopes:
  1. **Pick TextNotes** (interactive Revit selection filtered strictly to `TextNote`)
  2. **All TextNotes in Active View**
  3. **All TextNotes in Entire Project**

## 3. Step-by-Step Usage
1. *(Optional)* Select one or more **TextNotes** in Revit.
2. Click **Text Transform** on the **KTool -> Analysis** panel.
3. If no TextNotes were pre-selected, select a target scope (**Pick TextNotes**, **All TextNotes in Active View**, or **All TextNotes in Entire Project**).
4. Configure one or more transformation rules on the left panel:
   - **1. Find & Replace:** Enter Find / Replace text and toggle *Case-sensitive* or *Use Regex*.
   - **2. Prefix & Suffix:** Add Prefix and/or Suffix text (optional *Skip empty values*).
   - **3. Text Formatting:** Choose *Letter Case*, *Trim leading & trailing spaces*, *Collapse multiple spaces into one*, and/or *Remove accents / diacritics (a-z)*.
5. Inspect the **Live Preview** table on the right (multi-line notes display line breaks as `↵`, and TextNotes inside Groups or owned by another user in workshared models are flagged as read-only).
6. Click **Apply Transform** and confirm to commit all changes in a single undoable Revit Transaction (`Transform Text Notes`).

## 4. Shared Library Dependencies
- `lib/UI/RenameValueWindow.py` & `lib/UI/rename_value_dialog.xaml` — reused WPF modal dialog and XAML layout
- `lib/Service/text_note_service.py` — `TextNoteService`, `TextNoteItem`, `TextNoteTransformResult`, `normalize_text_note_for_transform`, `prepare_text_note_for_revit`, `format_multiline_preview`
- `lib/Service/text_transform_service.py` — `TextTransformService` (`validate_options`, `transform`)
- `lib/ViewModels/text_note_transform_viewmodel.py` — `TextNoteTransformViewModel`, `TextNotePreviewRow`
- `lib/Models/text_rename_options.py` — `TextRenameOptions`, `RenamePreviewRow`, `CASE_FORMAT_OPTIONS`
- `lib/Service/revit_compat.py` — `get_db`, `get_element_name`, `get_id_value`, `is_invalid_element_id`, `to_text`

## 5. Compatibility & Notes
- **Revit Versions:** Compatible with **Revit 2021 – 2025+**.
  - Uses `revit_compat.get_id_value` (`ElementId.Value` for Revit 2024+ with `ElementId.IntegerValue` fallback for Revit 2021–2023).
  - Uses `FilteredElementCollector` with Quick Filters (`OfClass(DB.TextNote)` / `WhereElementIsNotElementType()`) for Active View and Project scopes.
  - All model modifications run inside a single `DB.Transaction` with `doc.IsModifiable` guard and automatic rollback on failure.
- **Revit API Types / Categories Utilized:** `DB.TextNote`, `DB.BuiltInCategory.OST_TextNotes`, `DB.FormattedText`, `DB.FormatStatus`, `DB.WorksharingUtils`, `DB.CheckoutStatus`, `DB.FilteredElementCollector`, `DB.Transaction`.
- **Engines:** Compatible with both **IronPython 2.7** and **CPython 3** on pyRevit.
- **Known Limitations:**
  - Setting `TextNote.Text` replaces plain text content; per-character inline overrides (e.g., a single bold word within a paragraph) are reset by the Revit API, while `TextNoteType` styling (font, size, color) is preserved.
  - TextNotes inside Revit Groups or checked out by another user in a workshared model are automatically marked read-only and skipped.
  - Revit does not allow empty TextNotes (`""`); any rule that reduces a TextNote to an empty string is automatically skipped.
