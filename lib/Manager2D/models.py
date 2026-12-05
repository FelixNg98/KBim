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
    """Represents a single scanned 2D Revit element with view and sheet metadata.

    NOTE: Intentionally avoids ``__slots__`` so IronPython 2.7 WPF data binding
    resolves instance attributes reliably via ``__dict__``.
    """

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
        is_nested=False,
        notes=u"",
        sheet_status=None,
        view_group_key=None,
        cat_lower=None,
        fam_lower=None,
        type_lower=None,
        view_type_lower=None,
        view_name_lower=None,
        search_prefix_lower=None,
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
        self.IsNested = bool(is_nested)
        self.Notes = to_text(notes)

        if sheet_status is not None:
            self.SheetStatus = sheet_status
        elif self.OnSheet and self.SheetNumber:
            self.SheetStatus = self.SheetNumber
        elif self.OwnerViewIdValue == -1:
            self.SheetStatus = MODEL_SPACE_LABEL
        else:
            self.SheetStatus = u"Not on Sheet"

        self.CategoryGroupKey = self.Category
        if view_group_key is not None:
            self.ViewGroupKey = view_group_key
        elif self.OwnerViewIdValue == -1:
            self.ViewGroupKey = MODEL_SPACE_LABEL
        elif self.OnSheet and self.SheetNumber:
            self.ViewGroupKey = u"{} \u2014 {}  [Sheet: {}]".format(
                self.ViewType, self.ViewName, self.SheetNumber
            )
        else:
            self.ViewGroupKey = u"{} \u2014 {}  [Not on Sheet]".format(
                self.ViewType, self.ViewName
            )

        # Share pre-lowercased strings from scanner caches to skip repeated .lower() calls.
        self._cat_lower = cat_lower if cat_lower is not None else self.Category.lower()
        self._fam_lower = fam_lower if fam_lower is not None else self.FamilyName.lower()
        self._type_lower = type_lower if type_lower is not None else self.TypeName.lower()
        self._vt_lower = view_type_lower if view_type_lower is not None else self.ViewType.lower()
        self._vn_lower = view_name_lower if view_name_lower is not None else self.ViewName.lower()

        if search_prefix_lower is not None:
            if self.Notes:
                self.SearchBlob = u"{} {} {}".format(
                    self.ElementIdText, search_prefix_lower, self.Notes.lower()
                )
            else:
                self.SearchBlob = u"{} {}".format(
                    self.ElementIdText, search_prefix_lower
                )
        else:
            search_parts = [
                self.ElementIdText,
                self.Group.lower(),
                self._cat_lower,
                self._fam_lower,
                self._type_lower,
                self._vt_lower,
                self._vn_lower,
                self.SheetStatus.lower(),
                self.SheetNumber.lower(),
                self.InGroupName.lower(),
                self.Notes.lower(),
            ]
            self.SearchBlob = u" ".join([p for p in search_parts if p])

    @property
    def DisplayLabel(self):
        return u"[ID {}] {} : {} ({})".format(
            self.ElementIdText,
            self.FamilyName,
            self.TypeName,
            self.ViewName,
        )


class _TreeNodeMixin(object):
    """Shared tree hierarchy, subtree-pruned check propagation, and O(1) counts."""

    def _init_node(self, title, subtitle, node_kind, item, is_expanded, is_checked):
        self.Title = to_text(title)
        self.SubTitle = to_text(subtitle)
        self.NodeKind = to_text(node_kind)
        self.Item = item
        self.Parent = None
        self.Children = []
        self._is_leaf = self.NodeKind == u"leaf"
        self.Count = 1 if (self._is_leaf and item is not None) else 0
        self._is_expanded = bool(is_expanded)
        self._is_checked = bool(is_checked)
        self.CheckedCount = self.Count if self._is_checked else 0
        self._updating_check = False

    @property
    def IsLeaf(self):
        return self._is_leaf

    @property
    def IsBranch(self):
        return not self._is_leaf

    @property
    def HeaderText(self):
        if not self._is_leaf:
            return u"{} ({})".format(self.Title, self.Count)
        return self.Title

    def _notify_property_changed(self, prop_name):
        if hasattr(self, "OnPropertyChanged"):
            try:
                self.OnPropertyChanged(prop_name)
            except Exception:
                pass

    def add_child(self, child):
        child.Parent = self
        self.Children.append(child)

    def recalculate_count(self):
        if self._is_leaf:
            self.Count = 1 if self.Item is not None else 0
            self.CheckedCount = self.Count if self._is_checked else 0
            return self.Count
        total = 0
        checked_total = 0
        for child in self.Children:
            total += child.recalculate_count()
            checked_total += child.CheckedCount
        self.Count = total
        self.CheckedCount = checked_total
        return total

    def set_checked(
        self,
        value,
        propagate_children=True,
        update_parent=True,
        notify_self=True,
    ):
        """Update checked state with subtree pruning and incremental CheckedCount."""
        if self._updating_check:
            return
        new_val = bool(value)

        # Fast-path prune when the entire subtree is already in the requested state.
        if new_val:
            if self._is_checked and self.CheckedCount == self.Count:
                return
        else:
            if (not self._is_checked) and self.CheckedCount == 0:
                return

        self._updating_check = True
        try:
            state_changed = self._is_checked != new_val
            self._is_checked = new_val
            if self._is_leaf:
                self.CheckedCount = self.Count if new_val else 0
            elif propagate_children and self.Children:
                for child in self.Children:
                    child.set_checked(
                        new_val,
                        propagate_children=True,
                        update_parent=False,
                        notify_self=True,
                    )
                self.CheckedCount = self.Count if new_val else 0

            if state_changed and notify_self:
                self._notify_property_changed("IsChecked")

            if update_parent and self.Parent is not None:
                self.Parent._sync_checked_from_children()
        finally:
            self._updating_check = False

    def _sync_checked_from_children(self):
        if self._updating_check or not self.Children:
            return
        self._updating_check = True
        try:
            checked_total = 0
            all_checked = True
            for child in self.Children:
                checked_total += child.CheckedCount
                if not child._is_checked:
                    all_checked = False
            self.CheckedCount = checked_total
            if self._is_checked != all_checked:
                self._is_checked = all_checked
                self._notify_property_changed("IsChecked")
            if self.Parent is not None:
                self.Parent._sync_checked_from_children()
        finally:
            self._updating_check = False

    def set_expanded_recursive(self, expanded, max_depth=None, _depth=0):
        if self._is_leaf:
            return
        if max_depth is not None and _depth >= max_depth:
            return
        target = bool(expanded)
        if self._is_expanded != target:
            self._is_expanded = target
            self._notify_property_changed("IsExpanded")
        for child in self.Children:
            if not child._is_leaf:
                child.set_expanded_recursive(target, max_depth=max_depth, _depth=_depth + 1)

    def collect_leaf_items(self):
        if self._is_leaf:
            return [self.Item] if self.Item is not None else []
        items = []
        stack = [self]
        while stack:
            node = stack.pop()
            if node._is_leaf:
                if node.Item is not None:
                    items.append(node.Item)
            elif node.Children:
                # Reverse push preserves left-to-right display order iteratively.
                stack.extend(reversed(node.Children))
        return items

    def collect_checked_items(self):
        """Return checked leaf Element2DItems while pruning unchecked subtrees in O(1)."""
        if self.CheckedCount == 0:
            return []
        if self._is_leaf:
            return [self.Item] if (self._is_checked and self.Item is not None) else []
        items = []
        stack = [self]
        while stack:
            node = stack.pop()
            if node.CheckedCount == 0:
                continue
            if node._is_leaf:
                if node._is_checked and node.Item is not None:
                    items.append(node.Item)
            elif node.Children:
                for child in reversed(node.Children):
                    if child.CheckedCount > 0:
                        stack.append(child)
        return items


_IS_IRONPYTHON = "ironpython" in sys.version.lower()
_USE_REACTIVE = bool(
    _IS_IRONPYTHON
    and _PYREVIT_FORMS is not None
    and hasattr(_PYREVIT_FORMS, "Reactive")
)


if _USE_REACTIVE:
    class TreeNodeItem(_PYREVIT_FORMS.Reactive, _TreeNodeMixin):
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
            _PYREVIT_FORMS.Reactive.__init__(self)
            self._init_node(title, subtitle, node_kind, item, is_expanded, is_checked)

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
            # @forms.reactive fires OnPropertyChanged("IsChecked") for self automatically.
            self.set_checked(
                value,
                propagate_children=True,
                update_parent=True,
                notify_self=False,
            )
else:
    class TreeNodeItem(_TreeNodeMixin):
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
            self._init_node(title, subtitle, node_kind, item, is_expanded, is_checked)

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
            self.set_checked(
                value,
                propagate_children=True,
                update_parent=True,
                notify_self=True,
            )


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
