# -*- coding: utf-8 -*-
"""Centralized structured logging for Host Inspector V3 QA/QC sessions."""

import datetime
import traceback

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text

try:
    from pyrevit import script as _pyrevit_script
except ImportError:
    _pyrevit_script = None


LOG_INFO = u"INFO"
LOG_WARNING = u"WARNING"
LOG_ERROR = u"ERROR"
LOG_DEBUG = u"DEBUG"


class LogEntry(object):
    """Represents a single timestamped log record in Host Inspector V3."""

    def __init__(self, level, category, message, details=u"", timestamp=None):
        self.timestamp = timestamp or datetime.datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        self.level = to_text(level)
        self.category = to_text(category)
        self.message = to_text(message)
        self.details = to_text(details)

    @property
    def Timestamp(self):
        return self.timestamp

    @property
    def Level(self):
        return self.level

    @property
    def Category(self):
        return self.category

    @property
    def Message(self):
        return self.message

    @property
    def Details(self):
        return self.details

    @property
    def FormattedLine(self):
        base = u"[{}] [{}] [{}] {}".format(
            self.timestamp, self.level, self.category, self.message
        )
        if self.details:
            return u"{} — {}".format(base, self.details)
        return base

    def __repr__(self):
        return self.FormattedLine


class HostInspectorLogger(object):
    """Centralized logger capturing QA/QC execution events, rule runs, exports, and exceptions."""

    def __init__(self, max_entries=2500, forward_to_pyrevit=True):
        self._entries = []
        self._max_entries = int(max_entries)
        self._forward_to_pyrevit = bool(forward_to_pyrevit)
        self._pyrevit_logger = None
        if self._forward_to_pyrevit and _pyrevit_script is not None:
            try:
                self._pyrevit_logger = _pyrevit_script.get_logger()
            except Exception:
                self._pyrevit_logger = None

    @property
    def entries(self):
        return list(self._entries)

    @property
    def error_count(self):
        return sum(1 for e in self._entries if e.level == LOG_ERROR)

    @property
    def warning_count(self):
        return sum(1 for e in self._entries if e.level == LOG_WARNING)

    @property
    def latest_error_message(self):
        for entry in reversed(self._entries):
            if entry.level == LOG_ERROR:
                return entry.message
        return u""

    def clear(self):
        self._entries = []

    def log(self, level, category, message, details=u""):
        entry = LogEntry(
            level=level,
            category=category,
            message=message,
            details=details,
        )
        self._entries.append(entry)
        if len(self._entries) > self._max_entries:
            self._entries = self._entries[-self._max_entries :]

        if self._pyrevit_logger is not None:
            try:
                line = entry.FormattedLine
                if level == LOG_ERROR:
                    self._pyrevit_logger.error(line)
                elif level == LOG_WARNING:
                    self._pyrevit_logger.warning(line)
                elif level == LOG_DEBUG:
                    self._pyrevit_logger.debug(line)
                else:
                    self._pyrevit_logger.info(line)
            except Exception:
                pass
        return entry

    def info(self, category, message, details=u""):
        return self.log(LOG_INFO, category, message, details)

    def warning(self, category, message, details=u""):
        return self.log(LOG_WARNING, category, message, details)

    def error(self, category, message, details=u""):
        return self.log(LOG_ERROR, category, message, details)

    def debug(self, category, message, details=u""):
        return self.log(LOG_DEBUG, category, message, details)

    def log_analysis_start(self, doc_title, scope_mode, category_filter_count=0):
        details = u"Scope='{}', CategoryFilters={}".format(
            to_text(scope_mode), int(category_filter_count)
        )
        return self.info(
            u"Analysis",
            u"Started Host Inspector V3 analysis on document '{}'.".format(
                to_text(doc_title) or u"<Untitled>"
            ),
            details=details,
        )

    def log_analysis_complete(
        self,
        total_elements,
        total_relationships,
        total_issues,
        duration_ms,
        cancelled=False,
    ):
        state = u"Cancelled" if cancelled else u"Completed"
        return self.info(
            u"Analysis",
            u"{} QA/QC analysis in {:.1f} ms.".format(state, float(duration_ms)),
            details=u"Elements={}, Relationships={}, Issues={}".format(
                int(total_elements), int(total_relationships), int(total_issues)
            ),
        )

    def log_rule_execution(self, rule_id, rule_name, issue_count, skipped=False):
        if skipped:
            return self.debug(
                u"Validation",
                u"Rule {} ({}) skipped (disabled in configuration).".format(
                    to_text(rule_id), to_text(rule_name)
                ),
            )
        return self.info(
            u"Validation",
            u"Executed {} ({}): {} finding(s).".format(
                to_text(rule_id), to_text(rule_name), int(issue_count)
            ),
        )

    def log_unsupported_element(self, element_id_val, category_name, reason):
        return self.info(
            u"Unsupported",
            u"Element ID {} ({}) marked unsupported/not-evaluated.".format(
                element_id_val, to_text(category_name)
            ),
            details=to_text(reason),
        )

    def log_export(self, export_format, file_path, row_count, success=True, error_msg=u""):
        if success:
            return self.info(
                u"Export",
                u"Exported {} report to '{}'.".format(
                    to_text(export_format), to_text(file_path)
                ),
                details=u"Rows written={}".format(int(row_count)),
            )
        return self.error(
            u"Export",
            u"Failed to export {} report to '{}'.".format(
                to_text(export_format), to_text(file_path)
            ),
            details=to_text(error_msg),
        )

    def log_exception(self, category, context_message, exc=None):
        tb_text = traceback.format_exc()
        if not tb_text or tb_text.strip() == "NoneType: None":
            tb_text = to_text(exc) if exc is not None else u""
        return self.error(category, context_message, details=tb_text)

    def format_all_text(self):
        return u"\n".join(e.FormattedLine for e in self._entries)
