# -*- coding: utf-8 -*-
"""Feature 6 — Multi-sheet XLSX and CSV Report Exporter compatible with IronPython 2.7 and CPython 3."""

import datetime
import io
import os
import zipfile

try:
    from Service.revit_compat import PY2, to_text
except ImportError:
    from lib.Service.revit_compat import PY2, to_text


_MAIN_NS = u"http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_NS = u"http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL_NS = u"http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = u"http://schemas.openxmlformats.org/package/2006/content-types"


def _chr_code(code):
    if PY2:
        return unichr(code)  # noqa: F821
    return chr(code)


def _col_letter(col_idx_1based):
    """Convert 1-based column index to Excel column letters (1 -> A, 27 -> AA)."""
    n = int(col_idx_1based)
    letters = u""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters = _chr_code(65 + rem) + letters
    return letters or u"A"


def _xml_escape(text_val):
    """Escape XML special characters and strip illegal control characters."""
    raw = to_text(text_val)
    if not raw:
        return u""
    cleaned_chars = []
    for ch in raw:
        code = ord(ch)
        if code in (9, 10, 13) or code >= 32:
            cleaned_chars.append(ch)
    s = u"".join(cleaned_chars)
    return (
        s.replace(u"&", u"&amp;")
        .replace(u"<", u"&lt;")
        .replace(u">", u"&gt;")
        .replace(u'"', u"&quot;")
    )


def _csv_escape_cell(val):
    """Format a single CSV cell safely as UTF-8 text."""
    txt = to_text(val)
    if any(ch in txt for ch in (u",", u'"', u"\n", u"\r")):
        return u'"' + txt.replace(u'"', u'""') + u'"'
    return txt


class ExportResult(object):
    """Outcome summary returned by HostReportExporter."""

    def __init__(self, success, file_paths=None, total_rows_written=0, message=u""):
        self.success = bool(success)
        self.file_paths = list(file_paths) if file_paths else []
        self.total_rows_written = int(total_rows_written)
        self.message = to_text(message)


class HostReportExporter(object):
    """Exports Host Inspector V3 QA/QC results to multi-sheet .xlsx and .csv files without external dependencies."""

    def __init__(self, logger=None):
        self.logger = logger

    def build_workbook_datasets(
        self,
        snapshot,
        selected_issues_only=False,
        selected_issues_override=None,
        export_timestamp=None,
    ):
        """Assemble the 4 standardized QA/QC export sheets from an AnalysisSessionSnapshot."""
        now_str = export_timestamp or datetime.datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        doc_title = snapshot.document_title if snapshot else u"<No Document>"
        analysis_ts = (
            snapshot.analysis_timestamp if (snapshot and snapshot.analysis_timestamp) else now_str
        )
        scope_mode = snapshot.scope_mode if snapshot else u"N/A"

        # Determine issue list (all vs selected)
        if selected_issues_override is not None:
            issues = list(selected_issues_override)
        elif snapshot is not None:
            if selected_issues_only:
                issues = [i for i in snapshot.issues if i.IsSelected]
            else:
                issues = list(snapshot.issues)
        else:
            issues = []

        selected_elem_ids = (
            set(i.element_id_value for i in issues if i.element_id_value >= 0)
            if selected_issues_only
            else None
        )

        # Sheet 1: Summary
        summary_headers = [u"Metric", u"Value", u"Notes"]
        if snapshot is not None:
            summary_rows = [
                ([u"Project Information", doc_title, u"Scope: {}".format(scope_mode)], set()),
                ([u"Analysis Date", analysis_ts, u"Exported: {}".format(now_str)], set()),
                ([u"Export Mode", u"Selected Results Only" if selected_issues_only else u"All Results", u"Host Inspector V3"], set()),
                ([u"Total Elements", to_text(snapshot.TotalElementsAnalyzed), u"Cached model elements analyzed"], set()),
                ([u"Total Host Elements", to_text(snapshot.TotalHostElements), u"Distinct elements hosting children"], set()),
                ([u"Total Hosted Elements", to_text(snapshot.TotalHostedElements), u"Distinct elements with direct Hosts"], set()),
                ([u"Total Relationships", to_text(snapshot.TotalRelationships), u"Direct: {} | Dependencies: {}".format(snapshot.TotalDirectRelationships, snapshot.TotalDependencyRelationships)], set()),
                ([u"Total Errors", to_text(snapshot.TotalErrors), u"High-priority hosting issues"], set()),
                ([u"Total Warnings", to_text(snapshot.TotalWarnings), u"Review recommended"], set()),
                ([u"Total Information", to_text(snapshot.TotalInfo), u"Advisory dependency / datum notes"], set()),
                ([u"Not Evaluated", to_text(snapshot.TotalNotEvaluated), u"Unsupported / in-place elements"], set()),
            ]
        else:
            summary_rows = [
                ([u"Project Information", u"No Active Session", u""], set()),
                ([u"Analysis Date", now_str, u"Empty dataset export"], set()),
                ([u"Total Elements", u"0", u""], set()),
                ([u"Total Relationships", u"0", u""], set()),
                ([u"Total Errors", u"0", u""], set()),
                ([u"Total Warnings", u"0", u""], set()),
                ([u"Not Evaluated", u"0", u""], set()),
            ]

        # Sheet 2: Relationship Data (Element ID & Host ID strictly preserved as text)
        rel_headers = [
            u"Element ID",
            u"Element Category",
            u"Family",
            u"Type",
            u"Level",
            u"Host ID",
            u"Host Category",
            u"Relationship Type",
            u"Timestamp",
        ]
        rel_rows = []
        if snapshot is not None:
            for r in snapshot.relationship_rows:
                if selected_elem_ids is not None and r.element_id_value not in selected_elem_ids:
                    continue
                rel_rows.append(
                    (
                        [
                            to_text(r.ElementId),
                            to_text(r.ElementCategory),
                            to_text(r.Family),
                            to_text(r.Type),
                            to_text(r.Level),
                            to_text(r.HostId),
                            to_text(r.HostCategory),
                            to_text(r.RelationshipType),
                            analysis_ts,
                        ],
                        set([0, 5]),  # Force text cell style on Element ID & Host ID
                    )
                )

        # Sheet 3: QA/QC Issues
        issue_headers = [
            u"Issue ID",
            u"Rule ID",
            u"Severity",
            u"Element ID",
            u"Element Category",
            u"Family",
            u"Type",
            u"Host ID",
            u"Host Category",
            u"Description",
            u"Suggested Action",
            u"Timestamp",
        ]
        issue_rows = []
        for iss in issues:
            issue_rows.append(
                (
                    [
                        to_text(iss.IssueId),
                        to_text(iss.RuleId),
                        to_text(iss.Severity),
                        to_text(iss.ElementId),
                        to_text(iss.Category),
                        to_text(iss.Family),
                        to_text(iss.Type),
                        to_text(iss.HostId),
                        to_text(iss.HostCategory),
                        to_text(iss.Description),
                        to_text(iss.SuggestedAction),
                        analysis_ts,
                    ],
                    set([0, 1, 3, 7]),  # Force text cell style on IDs
                )
            )

        # Sheet 4: Host Consistency
        cons_headers = [
            u"Group",
            u"Family",
            u"Type",
            u"Element ID",
            u"Host ID",
            u"Host Category",
            u"Validation Status",
            u"Timestamp",
        ]
        cons_rows = []
        if snapshot is not None:
            for crec in snapshot.consistency_records:
                if (
                    selected_elem_ids is not None
                    and crec.element_id_value not in selected_elem_ids
                    and not crec.IsSelected
                ):
                    continue
                cons_rows.append(
                    (
                        [
                            to_text(crec.Group),
                            to_text(crec.Family),
                            to_text(crec.Type),
                            to_text(crec.ElementId),
                            to_text(crec.HostId),
                            to_text(crec.HostCategory),
                            to_text(crec.Status),
                            analysis_ts,
                        ],
                        set([3, 4]),  # Force text cell style on Element ID & Host ID
                    )
                )

        return [
            (u"Summary", summary_headers, summary_rows),
            (u"Relationship Data", rel_headers, rel_rows),
            (u"QA-QC Issues", issue_headers, issue_rows),
            (u"Host Consistency", cons_headers, cons_rows),
        ]

    def export_xlsx(
        self,
        file_path,
        snapshot,
        selected_issues_only=False,
        selected_issues_override=None,
    ):
        """Write a valid 4-sheet OpenXML .xlsx workbook preserving Element IDs strictly as text."""
        target_path = os.path.abspath(to_text(file_path))
        try:
            parent_dir = os.path.dirname(target_path)
            if parent_dir and not os.path.isdir(parent_dir):
                os.makedirs(parent_dir)

            sheets = self.build_workbook_datasets(
                snapshot=snapshot,
                selected_issues_only=selected_issues_only,
                selected_issues_override=selected_issues_override,
            )

            total_rows = sum(len(rows) for _, _, rows in sheets)
            self._write_openxml_package(target_path, sheets)

            if self.logger is not None:
                self.logger.log_export(
                    u"XLSX", target_path, total_rows, success=True
                )
            return ExportResult(
                success=True,
                file_paths=[target_path],
                total_rows_written=total_rows,
                message=u"Exported 4-sheet XLSX report ({} data rows) to {}".format(
                    total_rows, target_path
                ),
            )
        except Exception as ex:
            err_txt = to_text(ex)
            if self.logger is not None:
                self.logger.log_export(
                    u"XLSX", target_path, 0, success=False, error_msg=err_txt
                )
            return ExportResult(
                success=False,
                file_paths=[],
                total_rows_written=0,
                message=u"XLSX export failed: {}".format(err_txt),
            )

    def export_csv_bundle(
        self,
        base_csv_path,
        snapshot,
        selected_issues_only=False,
        selected_issues_override=None,
    ):
        """Export all 4 QA/QC sheets as UTF-8 BOM CSV files preserving Element IDs as text.

        Writes the primary QA/QC Issues file to base_csv_path and companion
        _Summary.csv, _RelationshipData.csv, and _HostConsistency.csv alongside it.
        """
        target_path = os.path.abspath(to_text(base_csv_path))
        try:
            parent_dir = os.path.dirname(target_path)
            if parent_dir and not os.path.isdir(parent_dir):
                os.makedirs(parent_dir)

            stem, ext = os.path.splitext(target_path)
            if not ext:
                ext = u".csv"

            sheets = self.build_workbook_datasets(
                snapshot=snapshot,
                selected_issues_only=selected_issues_only,
                selected_issues_override=selected_issues_override,
            )

            suffix_map = {
                u"Summary": stem + u"_Summary" + ext,
                u"Relationship Data": stem + u"_RelationshipData" + ext,
                u"QA-QC Issues": stem + ext,
                u"Host Consistency": stem + u"_HostConsistency" + ext,
            }

            written_files = []
            total_rows = 0
            for sheet_name, headers, rows in sheets:
                out_file = suffix_map.get(
                    sheet_name,
                    stem + u"_" + sheet_name.replace(u" ", u"") + ext,
                )
                self._write_single_csv(out_file, headers, rows)
                written_files.append(out_file)
                total_rows += len(rows)

            if self.logger is not None:
                self.logger.log_export(
                    u"CSV", target_path, total_rows, success=True
                )
            return ExportResult(
                success=True,
                file_paths=written_files,
                total_rows_written=total_rows,
                message=u"Exported {} CSV report files ({} total rows).".format(
                    len(written_files), total_rows
                ),
            )
        except Exception as ex:
            err_txt = to_text(ex)
            if self.logger is not None:
                self.logger.log_export(
                    u"CSV", target_path, 0, success=False, error_msg=err_txt
                )
            return ExportResult(
                success=False,
                file_paths=[],
                total_rows_written=0,
                message=u"CSV export failed: {}".format(err_txt),
            )

    def _write_single_csv(self, file_path, headers, rows):
        """Write a single UTF-8-SIG CSV file with explicit quoting on ID columns to preserve text."""
        with io.open(file_path, mode="w", encoding="utf-8-sig", newline="") as fp:
            fp.write(u",".join(_csv_escape_cell(h) for h in headers) + u"\r\n")
            for row_values, text_col_indices in rows:
                formatted_cells = []
                for idx, val in enumerate(row_values):
                    txt = to_text(val)
                    if idx in text_col_indices and txt:
                        # Quote ID strings explicitly in CSV
                        formatted_cells.append(u'"' + txt.replace(u'"', u'""') + u'"')
                    else:
                        formatted_cells.append(_csv_escape_cell(txt))
                fp.write(u",".join(formatted_cells) + u"\r\n")

    def _write_openxml_package(self, target_path, sheets):
        """Write an ISO OpenXML SpreadsheetML (.xlsx) archive using only Python's zipfile module."""
        content_types_xml = self._build_content_types_xml(len(sheets))
        root_rels_xml = self._build_root_rels_xml()
        workbook_xml = self._build_workbook_xml(sheets)
        workbook_rels_xml = self._build_workbook_rels_xml(len(sheets))
        styles_xml = self._build_styles_xml()

        with zipfile.ZipFile(target_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types_xml.encode("utf-8"))
            zf.writestr("_rels/.rels", root_rels_xml.encode("utf-8"))
            zf.writestr("xl/workbook.xml", workbook_xml.encode("utf-8"))
            zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml.encode("utf-8"))
            zf.writestr("xl/styles.xml", styles_xml.encode("utf-8"))

            for idx, (sheet_name, headers, rows) in enumerate(sheets, 1):
                sheet_xml = self._build_worksheet_xml(
                    headers=headers,
                    rows=rows,
                    is_first=(idx == 1),
                )
                zf.writestr(
                    "xl/worksheets/sheet{}.xml".format(idx),
                    sheet_xml.encode("utf-8"),
                )

    def _build_content_types_xml(self, sheet_count):
        parts = [
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            u'<Types xmlns="' + _CT_NS + u'">',
            u'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
            u'<Default Extension="xml" ContentType="application/xml"/>',
            u'<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
            u'<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        ]
        for idx in range(1, sheet_count + 1):
            parts.append(
                u'<Override PartName="/xl/worksheets/sheet{}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'.format(
                    idx
                )
            )
        parts.append(u"</Types>")
        return u"".join(parts)

    def _build_root_rels_xml(self):
        return (
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            u'<Relationships xmlns="' + _PKG_REL_NS + u'">'
            u'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            u"</Relationships>"
        )

    def _build_workbook_xml(self, sheets):
        parts = [
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            u'<workbook xmlns="' + _MAIN_NS + u'" xmlns:r="' + _REL_NS + u'">',
            u"<sheets>",
        ]
        for idx, (sheet_name, _, _) in enumerate(sheets, 1):
            safe_name = _xml_escape(sheet_name[:31])
            parts.append(
                u'<sheet name="{}" sheetId="{}" r:id="rId{}"/>'.format(
                    safe_name, idx, idx
                )
            )
        parts.append(u"</sheets></workbook>")
        return u"".join(parts)

    def _build_workbook_rels_xml(self, sheet_count):
        parts = [
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            u'<Relationships xmlns="' + _PKG_REL_NS + u'">',
        ]
        for idx in range(1, sheet_count + 1):
            parts.append(
                u'<Relationship Id="rId{}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{}.xml"/>'.format(
                    idx, idx
                )
            )
        parts.append(
            u'<Relationship Id="rId{}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'.format(
                sheet_count + 1
            )
        )
        parts.append(u"</Relationships>")
        return u"".join(parts)

    def _build_styles_xml(self):
        """Stylesheet defining:
        s=0: Default Calibri 11pt
        s=1: Header bold white on slate-blue (#1E3A8A)
        s=2: Explicit Text format (@, numFmtId=49) so Element IDs stay text in Excel
        """
        return (
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            u'<styleSheet xmlns="' + _MAIN_NS + u'">'
            u'<fonts count="2">'
            u'<font><sz val="11"/><name val="Segoe UI"/></font>'
            u'<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Segoe UI"/></font>'
            u"</fonts>"
            u'<fills count="3">'
            u'<fill><patternFill patternType="none"/></fill>'
            u'<fill><patternFill patternType="gray125"/></fill>'
            u'<fill><patternFill patternType="solid"><fgColor rgb="FF1E3A8A"/></patternFill></fill>'
            u"</fills>"
            u'<borders count="2">'
            u"<border><left/><right/><top/><bottom/><diagonal/></border>"
            u'<border><left style="thin"><color rgb="FFCBD5E1"/></left><right style="thin"><color rgb="FFCBD5E1"/></right><top style="thin"><color rgb="FFCBD5E1"/></top><bottom style="thin"><color rgb="FFCBD5E1"/></bottom><diagonal/></border>'
            u"</borders>"
            u'<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            u'<cellXfs count="3">'
            u'<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
            u'<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"><alignment vertical="center"/></xf>'
            u'<xf numFmtId="49" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1"/>'
            u"</cellXfs>"
            u"</styleSheet>"
        )

    def _build_worksheet_xml(self, headers, rows, is_first=False):
        n_cols = max(len(headers), 1)
        last_col = _col_letter(n_cols)
        last_row = len(rows) + 1
        tab_sel = u' tabSelected="1"' if is_first else u""

        parts = [
            u'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            u'<worksheet xmlns="' + _MAIN_NS + u'">',
            u"<sheetViews><sheetView" + tab_sel + u' workbookViewId="0">',
            u'<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>',
            u"</sheetView></sheetViews>",
            u"<cols>",
        ]

        for ci, header_text in enumerate(headers, 1):
            width = 22
            h_low = header_text.lower()
            if u"description" in h_low or u"action" in h_low or u"notes" in h_low:
                width = 44
            elif u"id" in h_low or u"severity" in h_low or u"status" in h_low:
                width = 16
            elif u"group" in h_low or u"family" in h_low or u"type" in h_low:
                width = 28
            parts.append(
                u'<col min="{0}" max="{0}" width="{1}" customWidth="1"/>'.format(
                    ci, width
                )
            )
        parts.append(u"</cols><sheetData>")

        # Header row (r=1)
        parts.append(u'<row r="1" ht="22" customHeight="1">')
        for ci, header_text in enumerate(headers, 1):
            cell_ref = _col_letter(ci) + u"1"
            parts.append(
                u'<c r="{}" t="inlineStr" s="1"><is><t>{}</t></is></c>'.format(
                    cell_ref, _xml_escape(header_text)
                )
            )
        parts.append(u"</row>")

        # Data rows (r=2..N) — all strings written as inlineStr; ID columns get s="2" (@ Text format)
        for ri, (row_values, text_col_indices) in enumerate(rows, 2):
            ri_txt = to_text(ri)
            parts.append(u'<row r="{}">'.format(ri_txt))
            for ci, cell_val in enumerate(row_values, 1):
                col_idx0 = ci - 1
                style_idx = u"2" if col_idx0 in text_col_indices else u"0"
                cell_ref = _col_letter(ci) + ri_txt
                escaped = _xml_escape(cell_val)
                parts.append(
                    u'<c r="{}" t="inlineStr" s="{}"><is><t xml:space="preserve">{}</t></is></c>'.format(
                        cell_ref, style_idx, escaped
                    )
                )
            parts.append(u"</row>")

        parts.append(u"</sheetData>")
        parts.append(u'<autoFilter ref="A1:{}{}"/>'.format(last_col, last_row))
        parts.append(u"</worksheet>")
        return u"".join(parts)
