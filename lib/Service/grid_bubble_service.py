# -*- coding: utf-8 -*-
"""Service for inspecting and toggling Revit Grid bubbles by view-oriented side or end."""

try:
    from Service.revit_compat import (
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        get_db,
        get_element_name,
        get_id_value,
        is_invalid_element_id,
        to_text,
    )


SIDE_TOP = u"top"
SIDE_BOTTOM = u"bottom"
SIDE_LEFT = u"left"
SIDE_RIGHT = u"right"

ACTION_TOGGLE_SIDE = u"toggle_side"
ACTION_SHOW_BOTH = u"show_both"
ACTION_HIDE_BOTH = u"hide_both"
ACTION_SWAP_ENDS = u"swap_ends"

ORIENTATION_VERTICAL = u"vertical"
ORIENTATION_HORIZONTAL = u"horizontal"

EXTENT_2D = u"2D"
EXTENT_3D = u"3D"
EXTENT_MIXED = u"Mixed"

SUPPORTED_VIEW_TYPE_NAMES = (
    "FloorPlan",
    "CeilingPlan",
    "EngineeringPlan",
    "AreaPlan",
    "Section",
    "Elevation",
    "Detail",
)


def _dot(ax, ay, az, bx, by, bz):
    return (float(ax) * float(bx)) + (float(ay) * float(by)) + (float(az) * float(bz))


def is_bubble_supported_view(view, db_module=None):
    """Return True if the view supports 2D grid bubble visibility control."""
    if view is None:
        return False
    if getattr(view, "IsTemplate", False):
        return False
    db = get_db(db_module)
    if db is None or not hasattr(db, "ViewType"):
        return False
    view_type = getattr(view, "ViewType", None)
    allowed = set(
        getattr(db.ViewType, name, None) for name in SUPPORTED_VIEW_TYPE_NAMES
    )
    allowed.discard(None)
    return view_type in allowed


def _get_grid_curve_for_view(grid, view, db_module=None):
    """Return the primary Curve representing a Grid in the given view."""
    db = get_db(db_module)
    if db is not None and hasattr(db, "DatumExtentType") and hasattr(grid, "GetCurvesInView"):
        for extent_attr in ("ViewSpecific", "Model"):
            extent_type = getattr(db.DatumExtentType, extent_attr, None)
            if extent_type is None:
                continue
            try:
                curves = grid.GetCurvesInView(extent_type, view)
                if curves:
                    for curve in curves:
                        if curve is not None:
                            return curve
            except Exception:
                pass
    try:
        curve = getattr(grid, "Curve", None)
        if curve is not None:
            return curve
    except Exception:
        pass
    return None


def classify_grid_in_view(grid, view, db_module=None):
    """Classify a Grid as vertical or horizontal in active view space and map sides to DatumEnds.

    Returns:
        dict with keys:
          - 'orientation': ORIENTATION_VERTICAL or ORIENTATION_HORIZONTAL
          - 'sides': dict mapping side name ('top'/'bottom' or 'left'/'right') -> DB.DatumEnds
    """
    db = get_db(db_module)
    end0 = db.DatumEnds.End0
    end1 = db.DatumEnds.End1

    curve = _get_grid_curve_for_view(grid, view, db_module=db)
    if curve is None:
        return {
            "orientation": ORIENTATION_VERTICAL,
            "sides": {SIDE_BOTTOM: end0, SIDE_TOP: end1},
        }

    try:
        p0 = curve.GetEndPoint(0)
        p1 = curve.GetEndPoint(1)
    except Exception:
        return {
            "orientation": ORIENTATION_VERTICAL,
            "sides": {SIDE_BOTTOM: end0, SIDE_TOP: end1},
        }

    right_dir = getattr(view, "RightDirection", None)
    up_dir = getattr(view, "UpDirection", None)

    rx = getattr(right_dir, "X", 1.0) if right_dir is not None else 1.0
    ry = getattr(right_dir, "Y", 0.0) if right_dir is not None else 0.0
    rz = getattr(right_dir, "Z", 0.0) if right_dir is not None else 0.0

    ux = getattr(up_dir, "X", 0.0) if up_dir is not None else 0.0
    uy = getattr(up_dir, "Y", 1.0) if up_dir is not None else 1.0
    uz = getattr(up_dir, "Z", 0.0) if up_dir is not None else 0.0

    vx = float(p1.X) - float(p0.X)
    vy = float(p1.Y) - float(p0.Y)
    vz = float(p1.Z) - float(p0.Z)

    dx = _dot(vx, vy, vz, rx, ry, rz)
    dy = _dot(vx, vy, vz, ux, uy, uz)

    if abs(dy) >= abs(dx):
        if dy >= 0.0:
            sides = {SIDE_BOTTOM: end0, SIDE_TOP: end1}
        else:
            sides = {SIDE_TOP: end0, SIDE_BOTTOM: end1}
        return {"orientation": ORIENTATION_VERTICAL, "sides": sides}

    if dx >= 0.0:
        sides = {SIDE_LEFT: end0, SIDE_RIGHT: end1}
    else:
        sides = {SIDE_RIGHT: end0, SIDE_LEFT: end1}
    return {"orientation": ORIENTATION_HORIZONTAL, "sides": sides}


def resolve_nearest_end_in_view(grid, ref_point, view, db_module=None):
    """Return the DB.DatumEnds (End0 or End1) of `grid` closest to `ref_point` in view space.

    Projects distances onto the active view plane (RightDirection / UpDirection) so this
    works accurately for straight, angled, and curved (arc) grids across plans, sections,
    and elevations regardless of Z/depth offset.
    """
    db = get_db(db_module)
    end0 = db.DatumEnds.End0
    end1 = db.DatumEnds.End1

    if ref_point is None:
        return end1

    curve = _get_grid_curve_for_view(grid, view, db_module=db)
    if curve is None:
        return end1

    try:
        p0 = curve.GetEndPoint(0)
        p1 = curve.GetEndPoint(1)
    except Exception:
        return end1

    right_dir = getattr(view, "RightDirection", None)
    up_dir = getattr(view, "UpDirection", None)

    rx = getattr(right_dir, "X", 1.0) if right_dir is not None else 1.0
    ry = getattr(right_dir, "Y", 0.0) if right_dir is not None else 0.0
    rz = getattr(right_dir, "Z", 0.0) if right_dir is not None else 0.0

    ux = getattr(up_dir, "X", 0.0) if up_dir is not None else 0.0
    uy = getattr(up_dir, "Y", 1.0) if up_dir is not None else 1.0
    uz = getattr(up_dir, "Z", 0.0) if up_dir is not None else 0.0

    ref_x = float(ref_point.X)
    ref_y = float(ref_point.Y)
    ref_z = float(ref_point.Z)

    d0x = _dot(float(p0.X) - ref_x, float(p0.Y) - ref_y, float(p0.Z) - ref_z, rx, ry, rz)
    d0y = _dot(float(p0.X) - ref_x, float(p0.Y) - ref_y, float(p0.Z) - ref_z, ux, uy, uz)
    dist0_sq = (d0x * d0x) + (d0y * d0y)

    d1x = _dot(float(p1.X) - ref_x, float(p1.Y) - ref_y, float(p1.Z) - ref_z, rx, ry, rz)
    d1y = _dot(float(p1.X) - ref_x, float(p1.Y) - ref_y, float(p1.Z) - ref_z, ux, uy, uz)
    dist1_sq = (d1x * d1x) + (d1y * d1y)

    return end0 if dist0_sq <= dist1_sq else end1


def _safe_is_bubble_visible(grid, datum_end, view):
    try:
        return bool(grid.IsBubbleVisibleInView(datum_end, view))
    except Exception:
        return False


def _set_bubble_visible(grid, datum_end, view, show):
    if show:
        grid.ShowBubbleInView(datum_end, view)
    else:
        grid.HideBubbleInView(datum_end, view)


class SideBubbleStats(object):
    """Summary of how many target grids have bubbles ON/OFF for a given view side."""

    def __init__(self, side, total=0, visible=0):
        self.side = side
        self.total = int(total)
        self.visible = int(visible)

    @property
    def all_visible(self):
        return self.total > 0 and self.visible == self.total

    @property
    def none_visible(self):
        return self.total > 0 and self.visible == 0

    @property
    def next_toggle_state(self):
        """Return True (show) if any grid on this side is hidden; False (hide) if all are visible."""
        return not self.all_visible


class BubbleSummary(object):
    """Aggregated bubble visibility state across target grids in a view."""

    def __init__(self):
        self.total_grids = 0
        self.vertical_count = 0
        self.horizontal_count = 0
        self.sides = {
            SIDE_TOP: SideBubbleStats(SIDE_TOP),
            SIDE_BOTTOM: SideBubbleStats(SIDE_BOTTOM),
            SIDE_LEFT: SideBubbleStats(SIDE_LEFT),
            SIDE_RIGHT: SideBubbleStats(SIDE_RIGHT),
        }


class ExtentSummary(object):
    """Aggregated 2D (ViewSpecific) vs 3D (Model) extent state across target grids in a view."""

    def __init__(self, total_grids=0, grids_2d=0, grids_3d=0, grids_mixed=0):
        self.total_grids = int(total_grids)
        self.grids_2d = int(grids_2d)
        self.grids_3d = int(grids_3d)
        self.grids_mixed = int(grids_mixed)

    @property
    def all_2d(self):
        return self.total_grids > 0 and self.grids_2d == self.total_grids

    @property
    def all_3d(self):
        return self.total_grids > 0 and self.grids_3d == self.total_grids

    @property
    def current_label(self):
        if self.total_grids == 0:
            return u"N/A"
        if self.all_2d:
            return EXTENT_2D
        if self.all_3d:
            return EXTENT_3D
        return EXTENT_MIXED

    @property
    def next_target_is_3d(self):
        """Return True (switch to 3D) if all grids are already 2D; otherwise False (switch to 2D)."""
        return self.all_2d


class GridBubbleService(object):
    """Revit API service to query view/selected grids and toggle grid bubbles cleanly."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def is_supported_view(self, view):
        return is_bubble_supported_view(view, db_module=self.db)

    def get_grids_in_view(self, view):
        """Return all Grid elements visible in the given view using a view-scoped collector."""
        if self.doc is None or self.db is None or view is None:
            return []
        collector = (
            self.db.FilteredElementCollector(self.doc, view.Id)
            .OfCategory(self.db.BuiltInCategory.OST_Grids)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        grids = []
        for elem in collector:
            if hasattr(elem, "CanBeVisibleInView"):
                try:
                    if not elem.CanBeVisibleInView(view):
                        continue
                except Exception:
                    pass
            grids.append(elem)
        return grids

    def get_selected_grids_in_view(self, uidoc, view):
        """Return currently selected Grid elements that are visible in the given view."""
        if self.doc is None or uidoc is None or view is None or self.db is None:
            return []

        try:
            sel_ids = uidoc.Selection.GetElementIds()
        except Exception:
            sel_ids = []

        if not sel_ids:
            return []

        view_grids = self.get_grids_in_view(view)
        view_grid_map = {}
        for g in view_grids:
            view_grid_map[get_id_value(getattr(g, "Id", None))] = g

        selected = []
        seen = set()
        for eid in sel_ids:
            if is_invalid_element_id(eid, self.db):
                continue
            val = get_id_value(eid)
            if val in seen:
                continue
            if val in view_grid_map:
                seen.add(val)
                selected.append(view_grid_map[val])
        return selected

    def inspect_bubbles(self, grids, view):
        """Analyze bubble visibility per geometric side (Top/Bottom/Left/Right) for the given grids."""
        summary = BubbleSummary()
        if not grids or view is None or self.db is None:
            return summary

        summary.total_grids = len(grids)
        counts = {
            SIDE_TOP: [0, 0],
            SIDE_BOTTOM: [0, 0],
            SIDE_LEFT: [0, 0],
            SIDE_RIGHT: [0, 0],
        }

        for grid in grids:
            info = classify_grid_in_view(grid, view, db_module=self.db)
            if info["orientation"] == ORIENTATION_VERTICAL:
                summary.vertical_count += 1
            else:
                summary.horizontal_count += 1

            for side_name, datum_end in info["sides"].items():
                counts[side_name][0] += 1
                if _safe_is_bubble_visible(grid, datum_end, view):
                    counts[side_name][1] += 1

        for side_name, pair in counts.items():
            summary.sides[side_name] = SideBubbleStats(
                side=side_name, total=pair[0], visible=pair[1]
            )
        return summary

    def _run_in_transaction(self, tx_name, operation):
        if self.doc is None or self.db is None:
            raise RuntimeError(u"Active Revit document is unavailable.")
        if getattr(self.doc, "IsModifiable", False):
            raise RuntimeError(
                u"Document already has an open Transaction; cannot start a nested Transaction."
            )

        tx = self.db.Transaction(self.doc, tx_name)
        started = False
        try:
            tx.Start()
            started = True
            result = operation()
            tx.Commit()
            return result
        except Exception:
            if started:
                try:
                    tx.RollBack()
                except Exception:
                    pass
            raise

    def toggle_side(self, grids, view, side, force_state=None):
        """Toggle (or force show/hide) grid bubbles on a specific view-oriented side.

        If force_state is None, turns all matching grids ON if any are OFF; otherwise turns all OFF.

        Returns:
            tuple(affected_count, new_state, errors)
        """
        if not grids or view is None or self.db is None:
            return 0, False, []

        targets = []
        for grid in grids:
            info = classify_grid_in_view(grid, view, db_module=self.db)
            if side in info["sides"]:
                targets.append((grid, info["sides"][side]))

        if not targets:
            return 0, False, []

        if force_state is None:
            all_on = all(
                _safe_is_bubble_visible(grid, end, view) for grid, end in targets
            )
            target_state = not all_on
        else:
            target_state = bool(force_state)

        tx_label = u"{} {} Grid Bubbles".format(
            u"Show" if target_state else u"Hide", side.capitalize()
        )

        def _apply():
            changed = 0
            errors = []
            for grid, datum_end in targets:
                try:
                    _set_bubble_visible(grid, datum_end, view, target_state)
                    changed += 1
                except Exception as err:
                    errors.append(
                        (get_element_name(grid, db_module=self.db), to_text(err))
                    )
            return changed, target_state, errors

        return self._run_in_transaction(tx_label, _apply)

    def set_both_ends(self, grids, view, show):
        """Show or hide bubbles at both ends (End0 and End1) for all target grids.

        Returns:
            tuple(affected_count, errors)
        """
        if not grids or view is None or self.db is None:
            return 0, []

        show_flag = bool(show)
        end0 = self.db.DatumEnds.End0
        end1 = self.db.DatumEnds.End1
        tx_label = (
            u"Show Both Grid Bubbles" if show_flag else u"Hide All Grid Bubbles"
        )

        def _apply():
            changed = 0
            errors = []
            for grid in grids:
                try:
                    _set_bubble_visible(grid, end0, view, show_flag)
                    _set_bubble_visible(grid, end1, view, show_flag)
                    changed += 1
                except Exception as err:
                    errors.append(
                        (get_element_name(grid, db_module=self.db), to_text(err))
                    )
            return changed, errors

        return self._run_in_transaction(tx_label, _apply)

    def swap_ends(self, grids, view):
        """Swap bubble visibility between End0 and End1 for each target grid.

        Returns:
            tuple(affected_count, errors)
        """
        if not grids or view is None or self.db is None:
            return 0, []

        end0 = self.db.DatumEnds.End0
        end1 = self.db.DatumEnds.End1

        def _apply():
            changed = 0
            errors = []
            for grid in grids:
                try:
                    vis0 = _safe_is_bubble_visible(grid, end0, view)
                    vis1 = _safe_is_bubble_visible(grid, end1, view)
                    _set_bubble_visible(grid, end0, view, vis1)
                    _set_bubble_visible(grid, end1, view, vis0)
                    changed += 1
                except Exception as err:
                    errors.append(
                        (get_element_name(grid, db_module=self.db), to_text(err))
                    )
            return changed, errors

        return self._run_in_transaction(u"Swap Grid Bubbles", _apply)

    def toggle_nearest_end(self, grids, view, ref_point, force_state=None):
        """Toggle (or force show/hide) the bubble end closest to `ref_point` for each grid.

        Ideal for angled (diagonal) and curved (arc) grids where Top/Bottom/Left/Right
        alignment is ambiguous.

        Returns:
            tuple(affected_count, new_state, errors)
        """
        if not grids or view is None or ref_point is None or self.db is None:
            return 0, False, []

        targets = [
            (grid, resolve_nearest_end_in_view(grid, ref_point, view, db_module=self.db))
            for grid in grids
        ]

        if force_state is None:
            all_on = all(
                _safe_is_bubble_visible(grid, end, view) for grid, end in targets
            )
            target_state = not all_on
        else:
            target_state = bool(force_state)

        tx_label = u"Custom {} Grid Bubbles".format(
            u"Show" if target_state else u"Hide"
        )

        def _apply():
            changed = 0
            errors = []
            for grid, datum_end in targets:
                try:
                    _set_bubble_visible(grid, datum_end, view, target_state)
                    changed += 1
                except Exception as err:
                    errors.append(
                        (get_element_name(grid, db_module=self.db), to_text(err))
                    )
            return changed, target_state, errors

        return self._run_in_transaction(tx_label, _apply)

    def inspect_extents(self, grids, view):
        """Inspect 2D (ViewSpecific) vs 3D (Model) datum extents for the given grids in view."""
        if not grids or view is None or self.db is None:
            return ExtentSummary()
        if not (hasattr(self.db, "DatumEnds") and hasattr(self.db, "DatumExtentType")):
            return ExtentSummary(total_grids=len(grids))

        end0 = self.db.DatumEnds.End0
        end1 = self.db.DatumEnds.End1
        type_2d = self.db.DatumExtentType.ViewSpecific
        type_3d = self.db.DatumExtentType.Model

        count_2d = 0
        count_3d = 0
        count_mixed = 0

        for grid in grids:
            try:
                e0 = grid.GetDatumExtentTypeInView(end0, view)
                e1 = grid.GetDatumExtentTypeInView(end1, view)
                if e0 == type_2d and e1 == type_2d:
                    count_2d += 1
                elif e0 == type_3d and e1 == type_3d:
                    count_3d += 1
                else:
                    count_mixed += 1
            except Exception:
                count_mixed += 1

        return ExtentSummary(
            total_grids=len(grids),
            grids_2d=count_2d,
            grids_3d=count_3d,
            grids_mixed=count_mixed,
        )

    def toggle_extents_2d_3d(self, grids, view, target_3d=None):
        """Switch target grids between 2D (ViewSpecific) and 3D (Model) datum extents in view.

        If target_3d is None, switches all grids to 3D when all are currently 2D;
        otherwise switches all grids to 2D.

        Returns:
            tuple(affected_count, is_now_3d, errors)
        """
        if not grids or view is None or self.db is None:
            return 0, False, []
        if not (hasattr(self.db, "DatumEnds") and hasattr(self.db, "DatumExtentType")):
            raise RuntimeError(u"DatumExtentType API is unavailable in this Revit environment.")

        if target_3d is None:
            summary = self.inspect_extents(grids, view)
            to_3d = summary.next_target_is_3d
        else:
            to_3d = bool(target_3d)

        end0 = self.db.DatumEnds.End0
        end1 = self.db.DatumEnds.End1
        target_extent = (
            self.db.DatumExtentType.Model
            if to_3d
            else self.db.DatumExtentType.ViewSpecific
        )
        tx_label = (
            u"Switch Grid Extents to 3D" if to_3d else u"Switch Grid Extents to 2D"
        )

        def _apply():
            changed = 0
            errors = []
            for grid in grids:
                try:
                    grid.SetDatumExtentType(end0, view, target_extent)
                    grid.SetDatumExtentType(end1, view, target_extent)
                    changed += 1
                except Exception as err:
                    errors.append(
                        (get_element_name(grid, db_module=self.db), to_text(err))
                    )
            return changed, to_3d, errors

        return self._run_in_transaction(tx_label, _apply)

    def ensure_sketch_plane_for_pick(self, view):
        """Ensure active view has a SketchPlane so Selection.PickPoint works in Sections/Elevations.

        Returns True if a sketch plane is available (either pre-existing or newly set).
        """
        if view is None or self.doc is None or self.db is None:
            return False
        try:
            if getattr(view, "SketchPlane", None) is not None:
                return True
        except Exception:
            pass

        if not (hasattr(self.db, "Plane") and hasattr(self.db, "SketchPlane")):
            return False

        try:
            normal = getattr(view, "ViewDirection", None)
            origin = getattr(view, "Origin", None)
            if normal is None or origin is None:
                return False

            def _set_plane():
                plane = self.db.Plane.CreateByNormalAndOrigin(normal, origin)
                sp = self.db.SketchPlane.Create(self.doc, plane)
                view.SketchPlane = sp
                return True

            return bool(self._run_in_transaction(u"Set Work Plane for Grid Pick", _set_plane))
        except Exception:
            return False
