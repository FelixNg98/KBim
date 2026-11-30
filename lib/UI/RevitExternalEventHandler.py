# -*- coding: utf-8 -*-
"""Revit IExternalEventHandler bridge for thread-safe modeless selection & Transaction execution."""

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text

try:
    from Autodesk.Revit.UI import ExternalEvent, IExternalEventHandler
    HAS_EXTERNAL_EVENT = True
except ImportError:
    ExternalEvent = None
    IExternalEventHandler = object
    HAS_EXTERNAL_EVENT = False


class BatchParameterExternalHandler(IExternalEventHandler):
    """Executes queued ViewModel Revit API actions safely inside Revit's main API context."""

    __namespace__ = "KTool.BatchParameterEditor"

    def __init__(self):
        self._pending_action = None
        self._on_error = None

    def queue(self, action_callable, on_error=None):
        """Schedule a callable(uiapp) to run on the next ExternalEvent raise."""
        self._pending_action = action_callable
        self._on_error = on_error

    def Execute(self, uiapp):
        """Called by Revit on the main thread when ExternalEvent.Raise() is processed."""
        action = self._pending_action
        err_cb = self._on_error
        self._pending_action = None
        self._on_error = None

        if action is None:
            return

        try:
            action(uiapp)
        except Exception as ex:
            if err_cb is not None:
                try:
                    err_cb(to_text(ex))
                except Exception:
                    pass

    def GetName(self):
        return "KTool Batch Parameter Editor External Handler"


def create_external_event_bridge():
    """Instantiate (handler, external_event) or return (None, None) if unavailable."""
    if not HAS_EXTERNAL_EVENT or ExternalEvent is None:
        return None, None
    try:
        handler = BatchParameterExternalHandler()
        ext_event = ExternalEvent.Create(handler)
        return handler, ext_event
    except Exception:
        return None, None
