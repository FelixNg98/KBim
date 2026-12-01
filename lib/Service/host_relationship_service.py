# -*- coding: utf-8 -*-
"""Single-pass Revit Host–Hosted relationship collector, element cache, and hierarchy tree builder."""

import time

try:
    from Models.host_relationship_models import (
        HOSTING_ADAPTIVE_OR_CURVE,
        HOSTING_BEHAVIOR_LABELS,
        HOSTING_FACE_BASED,
        HOSTING_INPLACE,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNKNOWN,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
        REL_CURTAIN_HOST,
        REL_DIRECT_HOST,
        REL_FACE_HOST,
        REL_GENERAL_DEPENDENCY,
        REL_LINKED_FACE_HOST,
        REL_NESTED_COMPONENT,
        REL_OPENING_HOST,
        REL_RAILING_HOST,
        REL_WORKPLANE_REF,
        SCOPE_ACTIVE_VIEW,
        SCOPE_ENTIRE_PROJECT,
        SCOPE_SELECTION,
        CachedElementRecord,
        RelationshipEdge,
        RelationshipRowItem,
        RelationshipTreeNode,
    )
    from Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Models.host_relationship_models import (
        HOSTING_ADAPTIVE_OR_CURVE,
        HOSTING_BEHAVIOR_LABELS,
        HOSTING_FACE_BASED,
        HOSTING_INPLACE,
        HOSTING_LEVEL_BASED,
        HOSTING_REQUIRED,
        HOSTING_SYSTEM_ELEMENT,
        HOSTING_UNKNOWN,
        HOSTING_UNHOSTED,
        HOSTING_WORKPLANE_BASED,
        REL_CURTAIN_HOST,
        REL_DIRECT_HOST,
        REL_FACE_HOST,
        REL_GENERAL_DEPENDENCY,
        REL_LINKED_FACE_HOST,
        REL_NESTED_COMPONENT,
        REL_OPENING_HOST,
        REL_RAILING_HOST,
        REL_WORKPLANE_REF,
        SCOPE_ACTIVE_VIEW,
        SCOPE_ENTIRE_PROJECT,
        SCOPE_SELECTION,
        CachedElementRecord,
        RelationshipEdge,
        RelationshipRowItem,
        RelationshipTreeNode,
    )
    from lib.Service.revit_compat import (
        get_category_name,
        get_db,
        get_element_name,
        get_family_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


SYSTEM_HOST_CATEGORIES = set(
    [
        u"Walls",
        u"Stacked Walls",
        u"Curtain Systems",
        u"Floors",
        u"Ceilings",
        u"Roofs",
        u"Stairs",
        u"Ramps",
        u"Structural Framing",
        u"Structural Columns",
        u"Structural Foundations",
        u"Toposolid",
        u"Topography",
        u"Revit Links",
    ]
)

DATUM_CATEGORIES = set(
    [
        u"Levels",
        u"Reference Planes",
        u"Grids",
    ]
)

CURTAIN_CHILD_CATEGORIES = set(
    [
        u"Curtain Panels",
        u"Curtain Wall Mullions",
    ]
)


def get_host_element_v1_compat(doc, element, db_module=None):
    """Preserve V1/V2 helper: resolve the direct or face Host element of a FamilyInstance."""
    db = get_db(db_module)
    if element is None:
        return None

    is_fi = False
    if db is not None and hasattr(db, "FamilyInstance"):
        try:
            is_fi = isinstance(element, db.FamilyInstance)
        except Exception:
            is_fi = False
    if not is_fi and not hasattr(element, "Host"):
        return None

    try:
        host = getattr(element, "Host", None)
        if host is not None:
            return host
    except Exception:
        pass

    try:
        host_face = getattr(element, "HostFace", None)
        if host_face is not None and doc is not None:
            eid = getattr(host_face, "ElementId", None)
            if not is_invalid_element_id(eid, db):
                return doc.GetElement(eid)
    except Exception:
        pass

    return None


class _TypeMetadataCacheEntry(object):
    """Internal per-ElementType cached metadata to avoid repeated Symbol/Family API lookups."""

    def __init__(
        self,
        type_name=u"",
        family_name=u"",
        is_in_place=False,
        placement_type_name=u"",
        hosting_behavior_code=0,
    ):
        self.type_name = type_name
        self.family_name = family_name
        self.is_in_place = is_in_place
        self.placement_type_name = placement_type_name
        self.hosting_behavior_code = hosting_behavior_code


class HostRelationshipService(object):
    """Collects, caches, and resolves Revit 2024 Host–Hosted and dependency relationships."""

    def __init__(self, doc, uidoc=None, db_module=None, logger=None):
        self.doc = doc
        self.uidoc = uidoc
        self.db = get_db(db_module)
        self.logger = logger

        self._type_cache = {}
        self._level_name_cache = {}
        self._group_name_cache = {}

    def reset_caches(self):
        self._type_cache = {}
        self._level_name_cache = {}
        self._group_name_cache = {}

    def collect_available_model_categories(self):
        """Return sorted list of distinct model Category names present in the active document."""
        if self.doc is None or self.db is None:
            return []
        categories = set()
        try:
            collector = (
                self.db.FilteredElementCollector(self.doc)
                .WhereElementIsNotElementType()
            )
            for elem in collector:
                if not self._is_analyzable_element(elem):
                    continue
                cat_name = get_category_name(elem)
                if cat_name and cat_name != u"<No Category>" and cat_name not in DATUM_CATEGORIES:
                    categories.add(cat_name)
        except Exception as ex:
            if self.logger is not None:
                self.logger.log_exception(
                    u"Collector", u"Failed collecting model categories.", ex
                )
        return sorted(list(categories))

    def collect_relationships(
        self,
        scope_mode=SCOPE_ENTIRE_PROJECT,
        config=None,
        progress_callback=None,
        cancel_check=None,
    ):
        """Perform a single-pass read-only collection of elements, Host relationships, and tree nodes.

        Returns a dict containing:
            elements_by_id, edges, duplicate_edges_detected, relationship_rows,
            tree_roots, was_cancelled, duration_ms
        """
        start_time = time.time()
        self.reset_caches()

        elements_by_id = {}
        raw_elements_by_id = {}
        edges = []
        duplicate_edges_detected = []
        seen_edge_keys = set()
        was_cancelled = False

        selected_cats = (
            set(config.selected_categories)
            if (config is not None and config.selected_categories)
            else set()
        )
        include_deps = (
            bool(config.include_general_dependencies)
            if config is not None
            else True
        )

        raw_elements = self._collect_scope_elements(scope_mode)
        total_raw = len(raw_elements)

        # Pass 1: Filter & cache element metadata once
        for idx, elem in enumerate(raw_elements):
            if cancel_check is not None and (idx % 50 == 0) and cancel_check():
                was_cancelled = True
                break

            if progress_callback is not None and (idx % 100 == 0 or idx == total_raw - 1):
                pct = int(((idx + 1) * 45) / max(total_raw, 1))
                progress_callback(
                    pct,
                    u"Caching elements ({}/{})...".format(idx + 1, total_raw),
                )

            if not self._is_analyzable_element(elem):
                continue

            cat_name = get_category_name(elem)
            if selected_cats and cat_name not in selected_cats:
                continue

            eid = getattr(elem, "Id", None)
            eid_val = get_id_value(eid)
            if eid_val < 0 or eid_val in elements_by_id:
                continue

            record = self._build_cached_element_record(elem, eid, eid_val, cat_name)
            elements_by_id[eid_val] = record
            raw_elements_by_id[eid_val] = elem

        # Pass 2: Extract direct Host relationships and optional dependencies
        cached_ids = list(elements_by_id.keys())
        total_cached = len(cached_ids)

        for idx, eid_val in enumerate(cached_ids):
            if was_cancelled:
                break
            if cancel_check is not None and (idx % 50 == 0) and cancel_check():
                was_cancelled = True
                break

            if progress_callback is not None and (idx % 100 == 0 or idx == total_cached - 1):
                pct = 45 + int(((idx + 1) * 35) / max(total_cached, 1))
                progress_callback(
                    pct,
                    u"Resolving Host relationships ({}/{})...".format(
                        idx + 1, total_cached
                    ),
                )

            elem = raw_elements_by_id.get(eid_val)
            record = elements_by_id[eid_val]
            elem_edges, dup_edges = self._extract_element_relationships(
                elem=elem,
                record=record,
                elements_by_id=elements_by_id,
                include_general_dependencies=include_deps,
            )

            for edge in elem_edges:
                if edge.EdgeKey in seen_edge_keys:
                    duplicate_edges_detected.append(edge)
                else:
                    seen_edge_keys.add(edge.EdgeKey)
                    edges.append(edge)

            for dup in dup_edges:
                duplicate_edges_detected.append(dup)

        # Pass 3: Build flat relationship rows & hierarchical Relationship Tree
        relationship_rows = []
        tree_roots = []
        if not was_cancelled:
            if progress_callback is not None:
                progress_callback(85, u"Building Relationship Tree hierarchy...")
            relationship_rows = self._build_relationship_rows(elements_by_id, edges)
            tree_roots = self.build_relationship_tree(
                elements_by_id=elements_by_id,
                edges=edges,
                include_dependencies=include_deps,
            )

        duration_ms = (time.time() - start_time) * 1000.0
        return {
            "elements_by_id": elements_by_id,
            "edges": edges,
            "duplicate_edges_detected": duplicate_edges_detected,
            "relationship_rows": relationship_rows,
            "tree_roots": tree_roots,
            "was_cancelled": was_cancelled,
            "duration_ms": duration_ms,
        }

    def _collect_scope_elements(self, scope_mode):
        """Collect raw Revit Elements once based on the chosen analysis scope."""
        if self.doc is None:
            return []

        if scope_mode == SCOPE_SELECTION:
            if self.uidoc is None:
                return []
            try:
                sel_ids = list(self.uidoc.Selection.GetElementIds())
            except Exception:
                sel_ids = []
            elems = []
            for eid in sel_ids:
                if not is_invalid_element_id(eid, self.db):
                    try:
                        el = self.doc.GetElement(eid)
                        if el is not None:
                            elems.append(el)
                    except Exception:
                        pass
            return elems

        if self.db is None or not hasattr(self.db, "FilteredElementCollector"):
            return []

        try:
            if scope_mode == SCOPE_ACTIVE_VIEW:
                active_view = getattr(self.doc, "ActiveView", None)
                if active_view is not None and not is_invalid_element_id(
                    getattr(active_view, "Id", None), self.db
                ):
                    return list(
                        self.db.FilteredElementCollector(self.doc, active_view.Id)
                        .WhereElementIsNotElementType()
                        .ToElements()
                    )
            return list(
                self.db.FilteredElementCollector(self.doc)
                .WhereElementIsNotElementType()
                .ToElements()
            )
        except Exception as ex:
            if self.logger is not None:
                self.logger.log_exception(
                    u"Collector",
                    u"FilteredElementCollector failed for scope '{}'.".format(scope_mode),
                    ex,
                )
            return []

    def _is_analyzable_element(self, elem):
        """Filter out ElementTypes, Views, View-specific annotations, and internal non-model objects."""
        if elem is None:
            return False
        if self.db is not None:
            if hasattr(self.db, "ElementType"):
                try:
                    if isinstance(elem, self.db.ElementType):
                        return False
                except Exception:
                    pass
            if hasattr(self.db, "View"):
                try:
                    if isinstance(elem, self.db.View):
                        return False
                except Exception:
                    pass

        if bool(getattr(elem, "IsElementType", False)):
            return False

        if bool(getattr(elem, "ViewSpecific", False)):
            return False

        cat = getattr(elem, "Category", None)
        if cat is None:
            return False

        cat_name = get_category_name(elem)
        if cat_name in DATUM_CATEGORIES:
            return False

        # Restrict to Model categories when CategoryType is exposed
        if self.db is not None and hasattr(self.db, "CategoryType"):
            try:
                cat_type = getattr(cat, "CategoryType", None)
                if cat_type is not None and cat_type != self.db.CategoryType.Model:
                    return False
            except Exception:
                pass

        return True

    def _is_family_instance(self, elem):
        if elem is None:
            return False
        if self.db is not None and hasattr(self.db, "FamilyInstance"):
            try:
                if isinstance(elem, self.db.FamilyInstance):
                    return True
            except Exception:
                pass
        return bool(getattr(elem, "IsFamilyInstance", False)) or (
            hasattr(elem, "Symbol") and hasattr(elem, "Host")
        )

    def _get_type_metadata(self, elem):
        """Return cached _TypeMetadataCacheEntry for an element's ElementType."""
        type_id = None
        try:
            type_id = elem.GetTypeId()
        except Exception:
            type_id = None

        type_id_val = get_id_value(type_id) if not is_invalid_element_id(type_id, self.db) else -1
        if type_id_val >= 0 and type_id_val in self._type_cache:
            return type_id_val, self._type_cache[type_id_val]

        elem_type = None
        if type_id_val >= 0 and self.doc is not None:
            try:
                elem_type = self.doc.GetElement(type_id)
            except Exception:
                elem_type = None
        if elem_type is None:
            elem_type = getattr(elem, "Symbol", None)

        type_name = (
            get_element_name(elem_type, self.db)
            if elem_type is not None
            else get_element_name(elem, self.db)
        )
        family_name = get_family_name(elem, elem_type, self.db)
        is_in_place = False
        placement_type_name = u""
        hosting_behavior_code = 0

        family = getattr(elem_type, "Family", None) if elem_type is not None else None
        if family is None:
            symbol = getattr(elem, "Symbol", None)
            family = getattr(symbol, "Family", None) if symbol is not None else None

        if family is not None:
            try:
                is_in_place = bool(getattr(family, "IsInPlace", False))
            except Exception:
                is_in_place = False

            try:
                fpt = getattr(family, "FamilyPlacementType", None)
                if fpt is not None:
                    raw_fpt = to_text(fpt)
                    if "." in raw_fpt:
                        raw_fpt = raw_fpt.split(".")[-1]
                    placement_type_name = raw_fpt
            except Exception:
                placement_type_name = u""

            hosting_behavior_code = self._read_hosting_behavior_code(family)

        entry = _TypeMetadataCacheEntry(
            type_name=type_name,
            family_name=family_name,
            is_in_place=is_in_place,
            placement_type_name=placement_type_name,
            hosting_behavior_code=hosting_behavior_code,
        )
        if type_id_val >= 0:
            self._type_cache[type_id_val] = entry
        return type_id_val, entry

    def _read_hosting_behavior_code(self, family):
        """Read BuiltInParameter.FAMILY_HOSTING_BEHAVIOR (0..5) from a Revit Family."""
        if family is None:
            return 0
        if hasattr(family, "HostingBehaviorCode"):
            try:
                return int(family.HostingBehaviorCode)
            except Exception:
                pass
        if self.db is not None and hasattr(self.db, "BuiltInParameter"):
            bip = getattr(self.db.BuiltInParameter, "FAMILY_HOSTING_BEHAVIOR", None)
            if bip is not None:
                try:
                    param = family.get_Parameter(bip)
                    if param is not None and param.HasValue:
                        return int(param.AsInteger())
                except Exception:
                    pass
        return 0

    def _resolve_level_info(self, elem):
        """Resolve (level_id_value, level_name) using session cache."""
        lvl_id = getattr(elem, "LevelId", None)
        if is_invalid_element_id(lvl_id, self.db) and self.db is not None and hasattr(self.db, "BuiltInParameter"):
            bip_cls = self.db.BuiltInParameter
            candidate_bips = [
                getattr(bip_cls, "FAMILY_LEVEL_PARAM", None),
                getattr(bip_cls, "SCHEDULE_LEVEL_PARAM", None),
                getattr(bip_cls, "INSTANCE_REFERENCE_LEVEL_PARAM", None),
                getattr(bip_cls, "LEVEL_PARAM", None),
                getattr(bip_cls, "WALL_BASE_CONSTRAINT", None),
                getattr(bip_cls, "RBS_START_LEVEL_PARAM", None),
                getattr(bip_cls, "ROOF_BASE_LEVEL_PARAM", None),
            ]
            for bip in candidate_bips:
                if bip is None:
                    continue
                try:
                    p = elem.get_Parameter(bip)
                    if p is not None and p.HasValue:
                        cand_id = p.AsElementId()
                        if not is_invalid_element_id(cand_id, self.db):
                            lvl_id = cand_id
                            break
                except Exception:
                    pass

        if is_invalid_element_id(lvl_id, self.db):
            return -1, u"<No Level>"

        lvl_val = get_id_value(lvl_id)
        if lvl_val in self._level_name_cache:
            return lvl_val, self._level_name_cache[lvl_val]

        lvl_name = u"<No Level>"
        if self.doc is not None:
            try:
                lvl_elem = self.doc.GetElement(lvl_id)
                if lvl_elem is not None:
                    lvl_name = get_element_name(lvl_elem, self.db) or u"Level {}".format(lvl_val)
            except Exception:
                pass
        self._level_name_cache[lvl_val] = lvl_name
        return lvl_val, lvl_name

    def _resolve_group_info(self, elem):
        """Resolve (group_id_value, group_name) using session cache."""
        grp_id = getattr(elem, "GroupId", None)
        if is_invalid_element_id(grp_id, self.db):
            return -1, u""
        grp_val = get_id_value(grp_id)
        if grp_val in self._group_name_cache:
            return grp_val, self._group_name_cache[grp_val]

        grp_name = u"Group {}".format(grp_val)
        if self.doc is not None:
            try:
                grp_elem = self.doc.GetElement(grp_id)
                if grp_elem is not None:
                    grp_name = get_element_name(grp_elem, self.db) or grp_name
            except Exception:
                pass
        self._group_name_cache[grp_val] = grp_name
        return grp_val, grp_name

    def _read_host_parameter_text(self, elem):
        """Read INSTANCE_FREE_HOST_PARAM ('Host' display parameter on face/work-plane instances)."""
        if hasattr(elem, "HostParameterText"):
            return to_text(elem.HostParameterText)
        if self.db is not None and hasattr(self.db, "BuiltInParameter"):
            bip = getattr(self.db.BuiltInParameter, "INSTANCE_FREE_HOST_PARAM", None)
            if bip is not None:
                try:
                    p = elem.get_Parameter(bip)
                    if p is not None:
                        val = p.AsString() or p.AsValueString()
                        if val:
                            return to_text(val)
                except Exception:
                    pass
        return u""

    def _classify_hosting_requirement(
        self,
        elem,
        cat_name,
        is_fi,
        type_meta,
        has_host_face,
        host_param_text,
        work_plane_name,
    ):
        """Classify element hosting expectation using FamilyPlacementType, HostingBehavior, and API evidence."""
        if not is_fi:
            if hasattr(elem, "Host") and cat_name in (
                u"Shaft Openings",
                u"Wall Openings",
                u"Floor Openings",
                u"Ceiling Openings",
                u"Roof Openings",
                u"Rectangular Straight Wall Opening",
                u"Openings",
            ):
                return HOSTING_REQUIRED, u""
            if cat_name in SYSTEM_HOST_CATEGORIES:
                return HOSTING_SYSTEM_ELEMENT, u""
            if cat_name == u"Railings":
                return HOSTING_LEVEL_BASED, u""
            return HOSTING_UNHOSTED, u""

        if type_meta.is_in_place:
            return (
                HOSTING_INPLACE,
                u"In-Place Family geometry does not use loadable Family hosting.",
            )

        if cat_name in CURTAIN_CHILD_CATEGORIES:
            return HOSTING_REQUIRED, u""

        fpt = type_meta.placement_type_name
        hb = type_meta.hosting_behavior_code

        # Explicit Wall/Floor/Ceiling/Roof hosted placement
        if fpt == u"OneLevelBasedHosted" or hb in (1, 2, 3, 4):
            return HOSTING_REQUIRED, u""

        # Face-based vs Work-plane-based disambiguation
        if hb == 5 or has_host_face:
            return HOSTING_FACE_BASED, u""

        if fpt == u"WorkPlaneBased":
            lower_hp = (host_param_text or u"").strip().lower()
            if lower_hp in (u"<not associated>", u"not associated", u"orphaned"):
                return HOSTING_FACE_BASED, u""
            return HOSTING_WORKPLANE_BASED, u""

        if fpt in (u"OneLevelBased", u"TwoLevelsBased"):
            return HOSTING_LEVEL_BASED, u""

        if fpt in (
            u"CurveBased",
            u"CurveBasedDetail",
            u"CurveDrivenStructural",
            u"Adaptive",
        ):
            return HOSTING_ADAPTIVE_OR_CURVE, u""

        if fpt == u"ViewBased":
            return HOSTING_UNHOSTED, u""

        # If neither FamilyPlacementType nor HostingBehavior is exposed, do not guess Error
        return (
            HOSTING_UNKNOWN,
            u"Family placement type could not be established via Revit API.",
        )

    def _build_cached_element_record(self, elem, eid, eid_val, cat_name):
        """Construct a CachedElementRecord in a single read pass."""
        elem_name = get_element_name(elem, self.db)
        cat_id_val = get_id_value(getattr(getattr(elem, "Category", None), "Id", None))
        is_fi = self._is_family_instance(elem)
        type_id_val, type_meta = self._get_type_metadata(elem)
        lvl_val, lvl_name = self._resolve_level_info(elem)
        grp_val, grp_name = self._resolve_group_info(elem)
        host_param_text = self._read_host_parameter_text(elem) if is_fi else u""

        work_plane_name = u""
        raw_host_id_val = -1
        raw_host_unresolved = False
        has_host_face = False
        host_face_linked = False
        host_face_unresolved = False
        super_comp_id_val = -1

        # Inspect Host property safely
        if hasattr(elem, "Host"):
            try:
                host_obj = elem.Host
                if host_obj is not None:
                    h_id = getattr(host_obj, "Id", None)
                    raw_host_id_val = get_id_value(h_id)
                    h_cat = get_category_name(host_obj)
                    if h_cat in DATUM_CATEGORIES:
                        work_plane_name = get_element_name(host_obj, self.db)
                    elif self.doc is not None and not is_invalid_element_id(h_id, self.db):
                        if self.doc.GetElement(h_id) is None:
                            raw_host_unresolved = True
            except Exception:
                raw_host_unresolved = True

        # Check explicit HostId (e.g., Railing.HostId or custom mock broken host reference)
        if raw_host_id_val < 0 and hasattr(elem, "HostId"):
            try:
                hid = elem.HostId
                if not is_invalid_element_id(hid, self.db):
                    raw_host_id_val = get_id_value(hid)
                    if self.doc is not None and self.doc.GetElement(hid) is None:
                        raw_host_unresolved = True
            except Exception:
                raw_host_unresolved = True

        # Inspect HostFace safely
        if is_fi and hasattr(elem, "HostFace"):
            try:
                hface = elem.HostFace
                if hface is not None:
                    has_host_face = True
                    linked_eid = getattr(hface, "LinkedElementId", None)
                    if linked_eid is not None and not is_invalid_element_id(linked_eid, self.db):
                        host_face_linked = True
                    face_eid = getattr(hface, "ElementId", None)
                    if is_invalid_element_id(face_eid, self.db):
                        host_face_unresolved = True
                    elif self.doc is not None and self.doc.GetElement(face_eid) is None:
                        host_face_unresolved = True
            except Exception:
                # Note: Revit throws InvalidOperationException / InternalException if HostFace is corrupt
                has_host_face = True
                host_face_unresolved = True

        # Inspect SuperComponent safely
        if is_fi and hasattr(elem, "SuperComponent"):
            try:
                sc = elem.SuperComponent
                if sc is not None:
                    super_comp_id_val = get_id_value(getattr(sc, "Id", None))
            except Exception:
                super_comp_id_val = -1

        hosting_req, unsupported_reason = self._classify_hosting_requirement(
            elem=elem,
            cat_name=cat_name,
            is_fi=is_fi,
            type_meta=type_meta,
            has_host_face=has_host_face,
            host_param_text=host_param_text,
            work_plane_name=work_plane_name,
        )

        if unsupported_reason and self.logger is not None:
            self.logger.log_unsupported_element(eid_val, cat_name, unsupported_reason)

        can_be_host = (cat_name in SYSTEM_HOST_CATEGORIES) or is_fi

        return CachedElementRecord(
            id_value=eid_val,
            element_id=eid,
            name=elem_name,
            category_name=cat_name,
            category_id_value=cat_id_val,
            family_name=type_meta.family_name or cat_name,
            type_name=type_meta.type_name or elem_name,
            type_id_value=type_id_val,
            level_name=lvl_name,
            level_id_value=lvl_val,
            group_id_value=grp_val,
            group_name=grp_name,
            is_family_instance=is_fi,
            is_in_place=type_meta.is_in_place,
            placement_type_name=type_meta.placement_type_name,
            hosting_behavior_code=type_meta.hosting_behavior_code,
            hosting_behavior_label=HOSTING_BEHAVIOR_LABELS.get(
                type_meta.hosting_behavior_code, u"Unknown"
            ),
            hosting_requirement=hosting_req,
            work_plane_name=work_plane_name,
            host_parameter_text=host_param_text,
            raw_host_id_value=raw_host_id_val,
            raw_host_unresolved=raw_host_unresolved,
            has_host_face=has_host_face,
            host_face_linked=host_face_linked,
            host_face_unresolved=host_face_unresolved,
            super_component_id_value=super_comp_id_val,
            can_be_host=can_be_host,
            unsupported_reason=unsupported_reason,
        )

    def _ensure_host_cached(self, host_elem, elements_by_id):
        """Ensure a referenced Host element outside current filter/selection is present in elements_by_id."""
        if host_elem is None:
            return None
        hid = getattr(host_elem, "Id", None)
        hid_val = get_id_value(hid)
        if hid_val < 0:
            return None
        if hid_val in elements_by_id:
            return elements_by_id[hid_val]
        cat_name = get_category_name(host_elem)
        rec = self._build_cached_element_record(host_elem, hid, hid_val, cat_name)
        elements_by_id[hid_val] = rec
        return rec

    def _extract_element_relationships(
        self,
        elem,
        record,
        elements_by_id,
        include_general_dependencies=True,
    ):
        """Extract deduplicated RelationshipEdge objects for one element."""
        extracted = []
        duplicates = []
        eid_val = record.id_value
        primary_direct_host_id = -1

        # 1. FamilyInstance / Opening Host & HostFace
        host_elem = None
        if hasattr(elem, "Host"):
            try:
                host_elem = elem.Host
            except Exception:
                host_elem = None

        face_host_elem = None
        face_eid_val = -1
        if record.is_family_instance and hasattr(elem, "HostFace"):
            try:
                hface = elem.HostFace
                if hface is not None:
                    feid = getattr(hface, "ElementId", None)
                    if not is_invalid_element_id(feid, self.db):
                        face_eid_val = get_id_value(feid)
                        if self.doc is not None:
                            face_host_elem = self.doc.GetElement(feid)
            except Exception:
                face_host_elem = None

        if host_elem is not None:
            h_cat = get_category_name(host_elem)
            h_id_val = get_id_value(getattr(host_elem, "Id", None))

            if h_cat in DATUM_CATEGORIES:
                # Datum work-plane reference is a General Dependency, NOT a physical model Host
                if include_general_dependencies and h_id_val >= 0 and h_id_val != eid_val:
                    extracted.append(
                        RelationshipEdge(
                            host_id_value=h_id_val,
                            hosted_id_value=eid_val,
                            relationship_type=REL_WORKPLANE_REF,
                            is_direct_host=False,
                            is_resolved=True,
                            host_category_override=h_cat,
                            notes=u"Placed on {} '{}'".format(
                                h_cat, get_element_name(host_elem, self.db)
                            ),
                        )
                    )
            elif h_id_val >= 0 and h_id_val != eid_val:
                host_rec = self._ensure_host_cached(host_elem, elements_by_id)
                is_resolved = host_rec is not None and not record.raw_host_unresolved
                rel_type = self._determine_direct_rel_type(record, h_cat, face_eid_val == h_id_val)
                primary_direct_host_id = h_id_val
                extracted.append(
                    RelationshipEdge(
                        host_id_value=h_id_val,
                        hosted_id_value=eid_val,
                        relationship_type=rel_type,
                        is_direct_host=True,
                        is_resolved=is_resolved,
                        host_category_override=h_cat,
                    )
                )

        # 2. HostFace when Host was None or points to a different element (e.g. Linked Face)
        if face_eid_val >= 0 and face_eid_val != eid_val:
            if face_eid_val != primary_direct_host_id:
                host_rec = self._ensure_host_cached(face_host_elem, elements_by_id)
                rel_type = (
                    REL_LINKED_FACE_HOST
                    if record.host_face_linked
                    else REL_FACE_HOST
                )
                primary_direct_host_id = face_eid_val
                extracted.append(
                    RelationshipEdge(
                        host_id_value=face_eid_val,
                        hosted_id_value=eid_val,
                        relationship_type=rel_type,
                        is_direct_host=True,
                        is_resolved=face_host_elem is not None,
                        host_category_override=(
                            host_rec.category_name
                            if host_rec is not None
                            else u"<Unresolved Face Host>"
                        ),
                    )
                )

        # 3. Unresolved HostId fallback (e.g. Railing.HostId or broken HostId reference)
        if primary_direct_host_id < 0 and hasattr(elem, "HostId"):
            try:
                hid = elem.HostId
                if not is_invalid_element_id(hid, self.db):
                    hid_val = get_id_value(hid)
                    if hid_val >= 0 and hid_val != eid_val:
                        h_obj = self.doc.GetElement(hid) if self.doc is not None else None
                        h_rec = self._ensure_host_cached(h_obj, elements_by_id)
                        rel_type = (
                            REL_RAILING_HOST
                            if record.category_name == u"Railings"
                            else REL_DIRECT_HOST
                        )
                        primary_direct_host_id = hid_val
                        extracted.append(
                            RelationshipEdge(
                                host_id_value=hid_val,
                                hosted_id_value=eid_val,
                                relationship_type=rel_type,
                                is_direct_host=True,
                                is_resolved=h_obj is not None,
                                host_category_override=(
                                    h_rec.category_name
                                    if h_rec is not None
                                    else u"<Unresolved Host>"
                                ),
                            )
                        )
            except Exception:
                pass

        # 4. Nested Family SuperComponent (supports multi-level parent -> child -> grandchild)
        if record.super_component_id_value >= 0 and record.super_component_id_value != eid_val:
            sc_id_val = record.super_component_id_value
            if sc_id_val == primary_direct_host_id:
                # Legitimate combined nested + host reference; do not emit duplicate tree child
                pass
            else:
                sc_elem = None
                try:
                    sc_elem = getattr(elem, "SuperComponent", None)
                except Exception:
                    sc_elem = None
                sc_rec = self._ensure_host_cached(sc_elem, elements_by_id)
                extracted.append(
                    RelationshipEdge(
                        host_id_value=sc_id_val,
                        hosted_id_value=eid_val,
                        relationship_type=REL_NESTED_COMPONENT,
                        is_direct_host=True,
                        is_resolved=sc_rec is not None,
                        host_category_override=(
                            sc_rec.category_name if sc_rec is not None else u""
                        ),
                    )
                )

        # 5. Explicit custom/duplicate relationship records if attached on element (e.g. extensible data/mocks)
        extra_rels = getattr(elem, "ExtraHostRelationships", None)
        if extra_rels:
            for extra_hid in extra_rels:
                eh_val = get_id_value(extra_hid) if hasattr(extra_hid, "Value") or hasattr(extra_hid, "IntegerValue") else int(extra_hid)
                if eh_val == primary_direct_host_id:
                    duplicates.append(
                        RelationshipEdge(
                            host_id_value=eh_val,
                            hosted_id_value=eid_val,
                            relationship_type=REL_DIRECT_HOST,
                            is_direct_host=True,
                            is_resolved=eh_val in elements_by_id,
                            notes=u"Duplicate direct host relationship record detected.",
                        )
                    )
                elif include_general_dependencies and eh_val >= 0 and eh_val != eid_val:
                    extracted.append(
                        RelationshipEdge(
                            host_id_value=eh_val,
                            hosted_id_value=eid_val,
                            relationship_type=REL_GENERAL_DEPENDENCY,
                            is_direct_host=False,
                            is_resolved=eh_val in elements_by_id,
                            notes=u"Secondary element dependency.",
                        )
                    )

        return extracted, duplicates

    def _determine_direct_rel_type(self, record, host_cat_name, has_matching_face):
        if record.category_name in CURTAIN_CHILD_CATEGORIES:
            return REL_CURTAIN_HOST
        if not record.is_family_instance:
            if record.category_name == u"Railings":
                return REL_RAILING_HOST
            return REL_OPENING_HOST
        if record.host_face_linked:
            return REL_LINKED_FACE_HOST
        if has_matching_face or record.hosting_behavior_code == 5:
            return REL_FACE_HOST
        return REL_DIRECT_HOST

    def _build_relationship_rows(self, elements_by_id, edges):
        """Create flat RelationshipRowItem list covering all relationships and unhosted elements."""
        rows = []
        edges_by_hosted = {}
        for edge in edges:
            edges_by_hosted.setdefault(edge.hosted_id_value, []).append(edge)

        for eid_val in sorted(elements_by_id.keys()):
            rec = elements_by_id[eid_val]
            elem_edges = edges_by_hosted.get(eid_val, [])
            if elem_edges:
                for edge in elem_edges:
                    host_rec = elements_by_id.get(edge.host_id_value)
                    rows.append(
                        RelationshipRowItem(
                            element_record=rec,
                            host_record=host_rec,
                            edge=edge,
                        )
                    )
            else:
                rows.append(
                    RelationshipRowItem(
                        element_record=rec,
                        host_record=None,
                        edge=None,
                    )
                )
        return rows

    def build_relationship_tree(
        self,
        elements_by_id,
        edges,
        include_dependencies=True,
        max_depth=12,
    ):
        """Construct loop-safe, deduplicated multi-level RelationshipTreeNode hierarchy."""
        active_edges = [
            e for e in edges if (e.is_direct_host or include_dependencies)
        ]
        if not active_edges:
            return []

        children_by_host = {}
        hosted_ids_with_parent = set()
        all_host_ids = set()

        for edge in active_edges:
            if edge.host_id_value < 0 or edge.hosted_id_value < 0:
                continue
            if edge.host_id_value == edge.hosted_id_value:
                continue
            children_by_host.setdefault(edge.host_id_value, []).append(edge)
            all_host_ids.add(edge.host_id_value)
            if edge.host_id_value in elements_by_id:
                hosted_ids_with_parent.add(edge.hosted_id_value)

        # Top-level roots are Hosts that are not themselves hosted by another element in the graph
        root_ids = sorted(
            hid for hid in all_host_ids if hid not in hosted_ids_with_parent
        )

        # Fallback: if a pure cycle exists among hosts, break cycle deterministically by lowest ID
        visited_globally = set()
        roots = []

        def _make_record_or_placeholder(elem_id_val, fallback_cat=u"<External / Datum>"):
            rec = elements_by_id.get(elem_id_val)
            if rec is not None:
                return rec
            return CachedElementRecord(
                id_value=elem_id_val,
                name=u"Element {}".format(elem_id_val),
                category_name=fallback_cat,
                family_name=fallback_cat,
                type_name=u"ID {}".format(elem_id_val),
            )

        def _build_subtree(current_id, rel_type, is_direct, depth, ancestor_path, fallback_cat=u""):
            visited_globally.add(current_id)
            rec = _make_record_or_placeholder(current_id, fallback_cat or u"<Host>")
            node = RelationshipTreeNode(
                element_record=rec,
                relationship_type=rel_type,
                is_direct_host=is_direct,
                depth=depth,
                cycle_detected=False,
            )

            if depth >= max_depth:
                return node

            outgoing = children_by_host.get(current_id, [])
            # Sort children by Category, Family, Type, ElementId; prioritize Direct Host over Dependency
            outgoing_sorted = sorted(
                outgoing,
                key=lambda ed: (
                    0 if ed.is_direct_host else 1,
                    elements_by_id[ed.hosted_id_value].category_name
                    if ed.hosted_id_value in elements_by_id
                    else u"",
                    ed.hosted_id_value,
                ),
            )

            seen_child_ids = set()
            next_ancestors = ancestor_path | set([current_id])

            for edge in outgoing_sorted:
                cid = edge.hosted_id_value
                if cid in seen_child_ids:
                    continue
                seen_child_ids.add(cid)

                if cid in next_ancestors:
                    # Cycle guard: prevent infinite recursion
                    cyc_rec = _make_record_or_placeholder(cid, u"<Cycle Reference>")
                    cyc_node = RelationshipTreeNode(
                        element_record=cyc_rec,
                        relationship_type=edge.relationship_type,
                        is_direct_host=edge.is_direct_host,
                        depth=depth + 1,
                        cycle_detected=True,
                    )
                    node.add_child(cyc_node)
                    continue

                child_node = _build_subtree(
                    current_id=cid,
                    rel_type=edge.relationship_type,
                    is_direct=edge.is_direct_host,
                    depth=depth + 1,
                    ancestor_path=next_ancestors,
                )
                node.add_child(child_node)

            return node

        for rid in root_ids:
            sample_edges = children_by_host.get(rid, [])
            fallback_cat = (
                sample_edges[0].host_category_override if sample_edges else u"<Host>"
            )
            roots.append(
                _build_subtree(
                    current_id=rid,
                    rel_type=u"Root Host",
                    is_direct=True,
                    depth=0,
                    ancestor_path=set(),
                    fallback_cat=fallback_cat,
                )
            )

        # Handle any remaining hosts trapped in closed cycles
        for hid in sorted(all_host_ids):
            if hid not in visited_globally:
                roots.append(
                    _build_subtree(
                        current_id=hid,
                        rel_type=u"Root Host (Cycle Broken)",
                        is_direct=True,
                        depth=0,
                        ancestor_path=set(),
                    )
                )

        roots.sort(key=lambda n: (n.CategoryName, n.ElementIdValue))
        return roots

    @staticmethod
    def filter_tree(roots, search_text=u"", direct_only=False, category_filter=u""):
        """Return filtered deep-copied RelationshipTreeNodes matching search & filter criteria."""
        query = to_text(search_text).strip().lower()
        cat_exact = to_text(category_filter).strip()
        if cat_exact == u"All":
            cat_exact = u""

        def _clone_filtered(node, ancestor_matched=False):
            if node.depth > 0 and direct_only and not node.is_direct_host:
                return None

            self_cat_ok = (not cat_exact) or (node.CategoryName == cat_exact)
            self_query_ok = node.matches_query(query)
            self_matches = self_cat_ok and self_query_ok

            kept_children = []
            for child in node.children:
                cloned_child = _clone_filtered(
                    child, ancestor_matched=(ancestor_matched or (self_matches and bool(query or cat_exact)))
                )
                if cloned_child is not None:
                    kept_children.append(cloned_child)

            if self_matches or kept_children or ancestor_matched:
                cloned = RelationshipTreeNode(
                    element_record=node.element_record,
                    relationship_type=node.relationship_type,
                    is_direct_host=node.is_direct_host,
                    depth=node.depth,
                    cycle_detected=node.cycle_detected,
                )
                cloned.is_expanded = True if (query or cat_exact) else node.is_expanded
                for kc in kept_children:
                    cloned.add_child(kc)
                return cloned
            return None

        filtered_roots = []
        for r in roots:
            cr = _clone_filtered(r, ancestor_matched=False)
            if cr is not None and (cr.children or query or cat_exact):
                filtered_roots.append(cr)
        return filtered_roots
