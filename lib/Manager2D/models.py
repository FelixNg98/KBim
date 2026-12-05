# -*- coding: utf-8 -*-
"""Data models and reactive tree node helpers for 2D Element Manager."""

import sys

try:
    from pyrevit import forms as _PYREVIT_FORMS
except ImportError:
    _PYREVIT_FORMS = None

try:
    from Service.revit_compat import to_text
except ImportError:
    from lib.Service.revit_compat import to_text


TOOL_NAME = u"2D Element Manager"

GROUP_DETAIL_ITEMS = u"Detail Items"
GROUP_DETAIL_GROUPS = u"Detail Groups"
GROUP_CAD_FILES = u"CAD Files"
GROUP_ANNOTATIONS = u"Annotations"
ALL_GROUPS = (
    GROUP_DETAIL_ITEMS,
    GROUP_DETAIL_GROUPS,
    GROUP_CAD_FILES,
    GROUP_ANNOTATIONS,
)

VIEW_MODE_TREE = u"tree"
VIEW_MODE_GRID = u"grid"

GROUP_BY_CATEGORY = u"category"
GROUP_BY_VIEW = u"view"

MODEL_SPACE_LABEL = u"3D / Model Space"

SHEET_FILTER_ALL = u"All Views"
SHEET_FILTER_ON_SHEET = u"On Sheet"
SHEET_FILTER_NOT_ON_SHEET = u"Not on Sheet"
SHEET_FILTER_MODEL_SPACE = u"3D / Model Space"


class Element2DItem(object):
    """Represents a single scanned 2D Revit element with view and sheet metadata."""

    def __init__(
        self,
        element_id=None,
        element_id_value=-1,
        group=u"",
        category=u"",
        family_name=u"",
        type_name=u"",
        owner_view_id_value=-1,
        view_type=u"",
        view_name=u"",
        on_sheet=False,
        sheet_number=u"",
        is_linked_cad=None,
        is_current_view_only=None,
        is_pinned=False,
        in_group_name=u"",
        notes=u"",
    ):
        self.ElementId = element_id
        self.ElementIdValue = int(element_id_value)
        self.ElementIdText = to_text(self.ElementIdValue)
        self.Group = to_text(group)
        self.Category = to_text(category) or u"<No Category>"
        self.FamilyName = to_text(family_name) or self.Category
        self.TypeName = to_text(type_name) or u"<No Type>"
        self.OwnerViewIdValue = int(owner_view_id_value)
        self.ViewType = to_text(view_type) or MODEL_SPACE_LABEL
        self.ViewName = to_text(view_name) or MODEL_SPACE_LABEL
        self.OnSheet = bool(on_sheet)
        self.SheetNumber = to_text(sheet_number)
        self.IsLinkedCad = is_linked_cad
        self.IsCurrentViewOnly = is_current_view_only
        self.IsPinned = bool(is_pinned)
        self.InGroupName = to_text(in_group_name)
        self.Notes = to_text(notes)

        if self.OnSheet and self.SheetNumber:
            self.SheetStatus = self.SheetNumber
        elif self.OwnerViewIdValue == -1:
            self.SheetStatus = MODEL_SPACE_LABEL
        else:
            self.SheetStatus = u"Not on Sheet"

        self.CategoryGroupKey = self.Category
        if self.OwnerViewIdValue == -1:
            self.ViewGroupKey = MODEL_SPACE_LABEL
        else:
            self.ViewGroupKey = u"{} \u2014 {}".format(self.ViewType, self.ViewName)

        self.DisplayLabel = u"[ID {}] {} : {} ({})".format(
            self.ElementIdText,
            self.FamilyName,
            self.TypeName,
            self.ViewName,
        )

        search_parts = [
            self.ElementIdText,
            self.Group,
            self.Category,
            self.FamilyName,
            self.TypeName,
            self.ViewType,
            self.ViewName,
            self.SheetStatus,
            self.SheetNumber,
            self.InGroupName,
            self.Notes,
        ]
        self.SearchBlob = u" ".join(
            [part.lower() for part in search_parts if part]
        )


_IS_IRONPYTHON = "ironpython" in sys.version.lower()
_USE_REACTIVE = bool(_IS_IRONPYTHON and _PYREVIT_FORMS is not None and hasattr(_PYREVIT_FORMS, "Reactive"))


if _USE_REACTIVE:
    class TreeNodeItem(_PYREVIT_FORMS.Reactive):
        """Reactive WPF TreeView node supporting TwoWay IsChecked & IsExpanded in IronPython."""

        def __init__(
            self,
            title=u"",
            subtitle=u"",
            node_kind=u"branch",
            item=None,
            is_expanded=False,
            is_checked=False,
        ):
            super(TreeNodeItem, self).__init__()
            self.Title = to_text(title)
            self.SubTitle = to_text(subtitle)
            self.NodeKind = to_text(node_kind)
            self.Item = item
            self.Parent = None
            self.Children = []
            self.Count = 1 if item is not None else 0
            self._is_expanded = bool(is_expanded)
            self._is_checked = bool(is_checked)
            self._updating_check = False

        @property
        def IsLeaf(self):
            return self.NodeKind == u"leaf"

        @property
        def IsBranch(self):
            return self.NodeKind != u"leaf"

        @property
        def HeaderText(self):
            if self.IsBranch:
                return u"{} ({})".format(self.Title, self.Count)
            return self.Title

        @_PYREVIT_FORMS.reactive
        def IsExpanded(self):
            return self._is_expanded

        @IsExpanded.setter
        def IsExpanded(self, value):
            self._is_expanded = bool(value)

        @_PYREVIT_FORMS.reactive
        def IsChecked(self):
            return self._is_checked

        @IsChecked.setter
        def IsChecked(self, value):
            self.set_checked(value, propagate_children=True, update_parent=True)

        def add_child(self, child):
            child.Parent = self
            self.Children.append(child)

        def recalculate_count(self):
            if self.IsLeaf:
                self.Count = 1 if self.Item is not None else 0
                return self.Count
            total = 0
            for child in self.Children:
                total += child.recalculate_count()
            self.Count = total
            return total

        def set_checked(self, value, propagate_children=True, update_parent=True):
            if self._updating_check:
                return
            self._updating_check = True
            try:
                new_val = bool(value)
                self._is_checked = new_val
                if hasattr(self, "OnPropertyChanged"):
                    try:
                        self.OnPropertyChanged("IsChecked")
                    except Exception:
                        pass
                if propagate_children and self.Children:
                    for child in self.Children:
                        child.set_checked(
                            new_val,
                            propagate_children=True,
                            update_parent=False,
                        )
                if update_parent and self.Parent is not None:
                    self.Parent._sync_checked_from_children()
            finally:
                self._updating_check = False

        def _sync_checked_from_children(self):
            if self._updating_check or not self.Children:
                return
            self._updating_check = True
            try:
                all_checked = True
                for child in self.Children:
                    if not child.IsChecked:
                        all_checked = False
                        break
                self._is_checked = all_checked
                if hasattr(self, "OnPropertyChanged"):
                    try:
                        self.OnPropertyChanged("IsChecked")
                    except Exception:
                        pass
                if self.Parent is not None:
                    self.Parent._sync_checked_from_children()
            finally:
                self._updating_check = False

        def set_expanded_recursive(self, expanded):
            if self.IsBranch:
                self.IsExpanded = bool(expanded)
                for child in self.Children:
                    child.set_expanded_recursive(expanded)

        def collect_leaf_items(self):
            if self.IsLeaf:
                return [self.Item] if self.Item is not None else []
            items = []
            for child in self.Children:
                items.extend(child.collect_leaf_items())
            return items

        def collect_checked_items(self):
            if self.IsLeaf:
                if self.IsChecked and self.Item is not None:
                    return [self.Item]
                return []
            items = []
            for child in self.Children:
                items.extend(child.collect_checked_items())
            return items
else:
    class TreeNodeItem(object):
        """Standard Python TreeView node model for CPython / unit testing."""

        def __init__(
            self,
            title=u"",
            subtitle=u"",
            node_kind=u"branch",
            item=None,
            is_expanded=False,
            is_checked=False,
        ):
            self.Title = to_text(title)
            self.SubTitle = to_text(subtitle)
            self.NodeKind = to_text(node_kind)
            self.Item = item
            self.Parent = None
            self.Children = []
            self.Count = 1 if item is not None else 0
            self._is_expanded = bool(is_expanded)
            self._is_checked = bool(is_checked)
            self._updating_check = False

        @property
        def IsLeaf(self):
            return self.NodeKind == u"leaf"

        @property
        def IsBranch(self):
            return self.NodeKind != u"leaf"

        @property
        def HeaderText(self):
            if self.IsBranch:
                return u"{} ({})".format(self.Title, self.Count)
            return self.Title

        @property
        def IsExpanded(self):
            return self._is_expanded

        @IsExpanded.setter
        def IsExpanded(self, value):
            self._is_expanded = bool(value)

        @property
        def IsChecked(self):
            return self._is_checked

        @IsChecked.setter
        def IsChecked(self, value):
            self.set_checked(value, propagate_children=True, update_parent=True)

        def add_child(self, child):
            child.Parent = self
            self.Children.append(child)

        def recalculate_count(self):
            if self.IsLeaf:
                self.Count = 1 if self.Item is not None else 0
                return self.Count
            total = 0
            for child in self.Children:
                total += child.recalculate_count()
            self.Count = total
            return total

        def set_checked(self, value, propagate_children=True, update_parent=True):
            if self._updating_check:
                return
            self._updating_check = True
            try:
                new_val = bool(value)
                self._is_checked = new_val
                if propagate_children and self.Children:
                    for child in self.Children:
                        child.set_checked(
                            new_val,
                            propagate_children=True,
                            update_parent=False,
                        )
                if update_parent and self.Parent is not None:
                    self.Parent._sync_checked_from_children()
            finally:
                self._updating_check = False

        def _sync_checked_from_children(self):
            if self._updating_check or not self.Children:
                return
            self._updating_check = True
            try:
                all_checked = True
                for child in self.Children:
                    if not child.IsChecked:
                        all_checked = False
                        break
                self._is_checked = all_checked
                if self.Parent is not None:
                    self.Parent._sync_checked_from_children()
            finally:
                self._updating_check = False

        def set_expanded_recursive(self, expanded):
            if self.IsBranch:
                self.IsExpanded = bool(expanded)
                for child in self.Children:
                    child.set_expanded_recursive(expanded)

        def collect_leaf_items(self):
            if self.IsLeaf:
                return [self.Item] if self.Item is not None else []
            items = []
            for child in self.Children:
                items.extend(child.collect_leaf_items())
            return items

        def collect_checked_items(self):
            if self.IsLeaf:
                if self.IsChecked and self.Item is not None:
                    return [self.Item]
                return []
            items = []
            for child in self.Children:
                items.extend(child.collect_checked_items())
            return items


class DeleteResult(object):
    """Result summary for deleting 2D elements from Revit."""

    def __init__(
        self,
        requested_count=0,
        deleted_count=0,
        already_missing_count=0,
        failed_items=None,
        summary_text=u"",
    ):
        self.requested_count = int(requested_count)
        self.deleted_count = int(deleted_count)
        self.already_missing_count = int(already_missing_count)
        self.failed_items = list(failed_items) if failed_items else []
        self.summary_text = to_text(summary_text)


class Manager2DRequest(object):
    """Queued request dispatched to Manager2DExternalHandler."""

    def __init__(self, action, payload=None):
        self.action = action
        self.payload = payload
