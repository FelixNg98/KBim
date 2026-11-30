# -*- coding: utf-8 -*-
"""Service for retrieving active Revit selection and grouping shared ElementTypes."""

try:
    from Models.element_item import ElementItem, TypeGroupInfo
    from Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
    )
except ImportError:
    from lib.Models.element_item import ElementItem, TypeGroupInfo
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
    )


class SelectionSnapshot(object):
    """Immutable-style snapshot of currently selected Revit Elements and unique ElementTypes."""

    def __init__(self, element_items=None, type_groups=None, skipped_ids=None):
        self.element_items = list(element_items) if element_items else []
        self.type_groups = list(type_groups) if type_groups else []
        self.skipped_ids = list(skipped_ids) if skipped_ids else []
        self.type_groups_by_id = dict(
            (tg.type_id_value, tg) for tg in self.type_groups
        )

    @property
    def TotalSelectedCount(self):
        return len(self.element_items)

    @property
    def UniqueTypeCount(self):
        return len(self.type_groups)

    @property
    def CategoryCount(self):
        categories = set(
            item.category_name for item in self.element_items if item.category_name
        )
        return len(categories)

    @property
    def IsEmpty(self):
        return len(self.element_items) == 0

    @property
    def SummaryText(self):
        if self.IsEmpty:
            return u"0 Elements selected"
        return u"{} Element(s) | {} Category(s) | {} Unique Type(s)".format(
            self.TotalSelectedCount,
            self.CategoryCount,
            self.UniqueTypeCount,
        )


class SelectionService(object):
    """Retrieves selected Revit Elements and resolves unique ElementTypes without duplicate lookups."""

    def __init__(self, doc, uidoc, db_module=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = get_db(db_module)

    def _is_element_type(self, elem):
        """Return True if elem is itself an Autodesk.Revit.DB.ElementType."""
        if elem is None:
            return False
        if self.db is not None and hasattr(self.db, "ElementType"):
            try:
                if isinstance(elem, self.db.ElementType):
                    return True
            except Exception:
                pass
        return bool(getattr(elem, "IsElementType", False))

    def get_selection_snapshot(self):
        """Read current Revit selection, build ElementItems, and group by unique GetTypeId()."""
        if self.doc is None or self.uidoc is None:
            return SelectionSnapshot()

        try:
            selection = self.uidoc.Selection
            raw_ids = selection.GetElementIds() if selection is not None else []
        except Exception:
            raw_ids = []

        if not raw_ids:
            return SelectionSnapshot()

        seen_element_ids = set()
        element_items = []
        type_groups_by_id = {}
        ordered_type_groups = []
        skipped_ids = []

        for eid in raw_ids:
            if is_invalid_element_id(eid, self.db):
                continue
            eid_val = get_id_value(eid)
            if eid_val in seen_element_ids:
                continue
            seen_element_ids.add(eid_val)

            try:
                elem = self.doc.GetElement(eid)
            except Exception:
                elem = None

            if elem is None:
                skipped_ids.append(eid_val)
                continue

            is_type_elem = self._is_element_type(elem)
            elem_name = get_element_name(elem, self.db)
            cat_name = get_category_name(elem)

            type_group = None
            type_id = None
            type_id_val = -1
            type_name = u""
            family_name = u""

            if is_type_elem:
                type_id = elem.Id
                type_id_val = eid_val
                type_group = type_groups_by_id.get(type_id_val)
                if type_group is None:
                    type_name = elem_name
                    family_name = get_family_name(None, elem, self.db)
                    type_group = TypeGroupInfo(
                        type_id=type_id,
                        type_id_value=type_id_val,
                        element_type=elem,
                        type_name=type_name,
                        family_name=family_name,
                        category_name=cat_name,
                    )
                    type_groups_by_id[type_id_val] = type_group
                    ordered_type_groups.append(type_group)
                else:
                    type_name = type_group.type_name
                    family_name = type_group.family_name
            else:
                try:
                    type_id = elem.GetTypeId()
                except Exception:
                    type_id = None

                if not is_invalid_element_id(type_id, self.db):
                    type_id_val = get_id_value(type_id)
                    type_group = type_groups_by_id.get(type_id_val)
                    if type_group is None:
                        try:
                            elem_type = self.doc.GetElement(type_id)
                        except Exception:
                            elem_type = None

                        if elem_type is not None:
                            t_name = get_element_name(elem_type, self.db)
                            f_name = get_family_name(elem, elem_type, self.db)
                            t_cat = get_category_name(elem_type) or cat_name
                            type_group = TypeGroupInfo(
                                type_id=type_id,
                                type_id_value=type_id_val,
                                element_type=elem_type,
                                type_name=t_name,
                                family_name=f_name,
                                category_name=t_cat,
                            )
                            type_groups_by_id[type_id_val] = type_group
                            ordered_type_groups.append(type_group)

                if type_group is not None:
                    type_name = type_group.type_name
                    family_name = type_group.family_name
                else:
                    family_name = get_family_name(elem, None, self.db)

            item = ElementItem(
                element=elem,
                element_id=eid,
                id_value=eid_val,
                name=elem_name,
                category_name=cat_name,
                family_name=family_name,
                type_id=type_id,
                type_id_value=type_id_val,
                type_name=type_name,
                is_element_type=is_type_elem,
                type_group=type_group,
            )
            if type_group is not None:
                type_group.add_instance(item)

            element_items.append(item)

        return SelectionSnapshot(
            element_items=element_items,
            type_groups=ordered_type_groups,
            skipped_ids=skipped_ids,
        )
