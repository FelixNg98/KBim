# -*- coding: utf-8 -*-
"""Services for querying rooms and creating floors, ceilings, and filled regions."""

import re
from System.Collections.Generic import List
from pyrevit import DB


def get_id_value(element_id):
    """Return integer value of an ElementId across Revit versions (2020-2026+)."""
    if element_id is None:
        return -1
    if hasattr(element_id, "Value"):
        return element_id.Value
    return element_id.IntegerValue


def get_element_name(elem):
    """Safely retrieve an element or ElementType name in IronPython and CPython."""
    if elem is None:
        return ""
    try:
        name = DB.Element.Name.__get__(elem)
        if name:
            return name
    except Exception:
        pass
    try:
        param = elem.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
        if param and param.AsString():
            return param.AsString()
    except Exception:
        pass
    try:
        if elem.Name:
            return elem.Name
    except Exception:
        pass
    return "ID {}".format(get_id_value(elem.Id))


def _natural_sort_key(text):
    """Generate a sort key that orders room numbers naturally (e.g. 2 before 10)."""
    if not text:
        return []
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", str(text))
    ]


class RoomServices(object):
    """Helper service for Room queries and boundary-based element generation."""

    PLAN_VIEW_TYPES = set([
        DB.ViewType.FloorPlan,
        DB.ViewType.CeilingPlan,
        DB.ViewType.EngineeringPlan,
        DB.ViewType.AreaPlan,
    ])

    def __init__(self, doc):
        self.doc = doc

    # ------------------------------------------------------------------
    # Room & Level Queries
    # ------------------------------------------------------------------
    @staticmethod
    def get_room_number(room):
        """Return the room's Number string."""
        param = room.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
        if param and param.AsString():
            return param.AsString()
        try:
            return room.Number or ""
        except Exception:
            return ""

    @staticmethod
    def get_room_name(room):
        """Return the true Room Name (without Room Number appended)."""
        param = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
        if param and param.AsString():
            return param.AsString()
        return get_element_name(room)

    def get_all_levels(self):
        """Return all Level elements in the document ordered by elevation."""
        levels = (
            DB.FilteredElementCollector(self.doc)
            .OfClass(DB.Level)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        return sorted(levels, key=lambda lvl: lvl.Elevation)

    def get_active_level(self, view=None):
        """Determine the level associated with the active view, or fallback to first level."""
        target_view = view or self.doc.ActiveView
        if target_view is not None:
            try:
                if target_view.GenLevel is not None:
                    return target_view.GenLevel
            except Exception:
                pass
            try:
                lvl_param = target_view.get_Parameter(DB.BuiltInParameter.PLAN_VIEW_LEVEL)
                if lvl_param and lvl_param.AsElementId() != DB.ElementId.InvalidElementId:
                    lvl = self.doc.GetElement(lvl_param.AsElementId())
                    if lvl is not None:
                        return lvl
            except Exception:
                pass

        levels = self.get_all_levels()
        return levels[0] if levels else None

    def get_rooms_in_level(self, level):
        """Return all placed, enclosed rooms on the specified Level, sorted by Room Number."""
        if level is None:
            return []
        target_id = get_id_value(level.Id)
        collector = (
            DB.FilteredElementCollector(self.doc)
            .OfCategory(DB.BuiltInCategory.OST_Rooms)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        placed_rooms = []
        for room in collector:
            try:
                if get_id_value(room.LevelId) == target_id and room.Area > 0:
                    placed_rooms.append(room)
            except Exception:
                continue

        placed_rooms.sort(key=lambda r: _natural_sort_key(self.get_room_number(r)))
        return placed_rooms

    def get_all_placed_rooms(self):
        """Return all placed, enclosed rooms across all levels in the document."""
        collector = (
            DB.FilteredElementCollector(self.doc)
            .OfCategory(DB.BuiltInCategory.OST_Rooms)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        placed_rooms = [r for r in collector if getattr(r, "Area", 0) > 0]
        placed_rooms.sort(key=lambda r: _natural_sort_key(self.get_room_number(r)))
        return placed_rooms

    # ------------------------------------------------------------------
    # Element Types Queries
    # ------------------------------------------------------------------
    def get_floor_types(self):
        """Return non-foundation FloorType elements sorted by name."""
        collector = (
            DB.FilteredElementCollector(self.doc)
            .OfClass(DB.FloorType)
            .ToElements()
        )
        floor_types = [
            ft for ft in collector
            if not getattr(ft, "IsFoundationSlab", False)
        ]
        floor_types.sort(key=lambda t: get_element_name(t).lower())
        return floor_types

    def get_ceiling_types(self):
        """Return CeilingType elements sorted by name."""
        collector = (
            DB.FilteredElementCollector(self.doc)
            .OfClass(DB.CeilingType)
            .ToElements()
        )
        ceiling_types = list(collector)
        ceiling_types.sort(key=lambda t: get_element_name(t).lower())
        return ceiling_types

    def get_filled_region_types(self):
        """Return FilledRegionType elements sorted by name."""
        collector = (
            DB.FilteredElementCollector(self.doc)
            .OfClass(DB.FilledRegionType)
            .ToElements()
        )
        region_types = list(collector)
        region_types.sort(key=lambda t: get_element_name(t).lower())
        return region_types

    # ------------------------------------------------------------------
    # Units Helpers
    # ------------------------------------------------------------------
    def _get_length_unit_id(self):
        """Return the project length UnitTypeId (Revit 2021+) or DisplayUnitType."""
        units = self.doc.GetUnits()
        if hasattr(DB, "SpecTypeId"):
            fmt_opts = units.GetFormatOptions(DB.SpecTypeId.Length)
            return fmt_opts.GetUnitTypeId()
        fmt_opts = units.GetFormatOptions(DB.UnitType.UT_Length)
        return fmt_opts.DisplayUnits

    def get_length_unit_symbol(self):
        """Return a short human-readable unit label for the project's length unit."""
        try:
            unit_id = self._get_length_unit_id()
            if hasattr(DB, "UnitTypeId"):
                mapping = {
                    "Millimeters": "mm",
                    "Centimeters": "cm",
                    "Decimeters": "dm",
                    "Meters": "m",
                    "Feet": "ft",
                    "Inches": "in",
                    "FractionalInches": "in",
                    "FeetFractionalInches": "ft",
                }
                for attr_name, short_label in mapping.items():
                    if hasattr(DB.UnitTypeId, attr_name) and unit_id == getattr(DB.UnitTypeId, attr_name):
                        return short_label
                return DB.LabelUtils.GetLabelForUnit(unit_id)
            return str(unit_id)
        except Exception:
            return "mm"

    def to_internal_length(self, user_value):
        """Convert a numeric value from project length units to Revit internal feet."""
        unit_id = self._get_length_unit_id()
        return DB.UnitUtils.ConvertToInternalUnits(float(user_value), unit_id)

    def from_internal_length(self, internal_feet):
        """Convert Revit internal feet to project length units."""
        unit_id = self._get_length_unit_id()
        return DB.UnitUtils.ConvertFromInternalUnits(float(internal_feet), unit_id)

    def get_default_ceiling_offset_display(self):
        """Return a sensible default ceiling offset in the project's display length units."""
        symbol = self.get_length_unit_symbol()
        if symbol == "mm":
            return "2700"
        if symbol == "cm":
            return "270"
        if symbol == "m":
            return "2.7"
        if symbol == "ft":
            return "9"
        if symbol == "in":
            return "108"
        # Generic conversion from ~8.858 ft (2700 mm)
        val = self.from_internal_length(8.8582677)
        return str(round(val, 2))

    # ------------------------------------------------------------------
    # Room Boundary Extraction
    # ------------------------------------------------------------------
    def get_room_curveloops(self, room, target_z=None):
        """Extract closed CurveLoops (outer + inner islands) for a room.

        :param room: Autodesk.Revit.DB.Architecture.Room
        :param target_z: Optional float Z elevation (internal feet) to project loops onto.
        :return: System.Collections.Generic.List[DB.CurveLoop]
        """
        options = DB.SpatialElementBoundaryOptions()
        options.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Finish
        boundary_loops = room.GetBoundarySegments(options)
        if not boundary_loops:
            return None

        short_tol = self.doc.Application.ShortCurveTolerance
        result_loops = List[DB.CurveLoop]()

        for seg_loop in boundary_loops:
            raw_curves = [seg.GetCurve() for seg in seg_loop if seg.GetCurve() is not None]
            if not raw_curves:
                continue

            if target_z is not None:
                current_z = raw_curves[0].GetEndPoint(0).Z
                dz = target_z - current_z
                if abs(dz) > 1e-6:
                    transform = DB.Transform.CreateTranslation(DB.XYZ(0.0, 0.0, dz))
                    raw_curves = [c.CreateTransformed(transform) for c in raw_curves]

            curve_loop = self._build_curveloop(raw_curves, short_tol)
            if curve_loop is not None:
                result_loops.Add(curve_loop)

        return result_loops if result_loops.Count > 0 else None

    def _build_curveloop(self, curves, short_tol):
        """Build a DB.CurveLoop, healing micro-gaps or short segments if needed."""
        try:
            net_curves = List[DB.Curve](curves)
            return DB.CurveLoop.Create(net_curves)
        except Exception:
            pass

        # Fallback: filter segments shorter than tolerance and heal small endpoint gaps
        filtered = [c for c in curves if c.Length > short_tol]
        if len(filtered) < 3:
            return None

        healed = []
        count = len(filtered)
        for i in range(count):
            curr = filtered[i]
            nxt = filtered[(i + 1) % count]
            end_pt = curr.GetEndPoint(1)
            next_start = nxt.GetEndPoint(0)
            gap = end_pt.DistanceTo(next_start)

            if gap <= 1e-6:
                healed.append(curr)
            elif isinstance(curr, DB.Line) and curr.GetEndPoint(0).DistanceTo(next_start) > short_tol:
                # Snap line endpoint directly to next curve's start point
                healed.append(DB.Line.CreateBound(curr.GetEndPoint(0), next_start))
            elif gap > short_tol:
                healed.append(curr)
                healed.append(DB.Line.CreateBound(end_pt, next_start))
            else:
                healed.append(curr)

        net_healed = List[DB.Curve](healed)
        return DB.CurveLoop.Create(net_healed)

    # ------------------------------------------------------------------
    # Element Creation Operations
    # ------------------------------------------------------------------
    def is_valid_filled_region_view(self, view):
        """Return True if Filled Regions from plan rooms can be placed in the given view."""
        if view is None or view.IsTemplate:
            return False
        return view.ViewType in self.PLAN_VIEW_TYPES

    def create_floors(self, rooms, floor_type_id, offset_internal=0.0):
        """Create Floor elements from the given rooms inside a Transaction.

        :return: (created_elements_list, errors_list_of_tuples)
        """
        created = []
        errors = []

        tx = DB.Transaction(self.doc, "KTool: Room to Floor")
        tx.Start()
        try:
            for room in rooms:
                label = "{} - {}".format(self.get_room_number(room), self.get_room_name(room))
                try:
                    curve_loops = self.get_room_curveloops(room)
                    if not curve_loops:
                        errors.append((label, "No valid closed boundary found."))
                        continue

                    if hasattr(DB.Floor, "Create"):
                        floor = DB.Floor.Create(self.doc, curve_loops, floor_type_id, room.LevelId)
                    else:
                        floor = self._create_floor_legacy(curve_loops, floor_type_id, room.LevelId)

                    if floor is not None:
                        offset_param = floor.get_Parameter(
                            DB.BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM
                        )
                        if offset_param and not offset_param.IsReadOnly:
                            offset_param.Set(float(offset_internal))
                        created.append(floor)
                except Exception as ex:
                    errors.append((label, str(ex)))
            tx.Commit()
        except Exception:
            if tx.HasStarted():
                tx.RollBack()
            raise

        return created, errors

    def _create_floor_legacy(self, curve_loops, floor_type_id, level_id):
        """Fallback Floor creation for Revit 2021 and earlier."""
        loops = list(curve_loops)
        loops.sort(key=lambda lp: lp.GetExactLength(), reverse=True)
        outer_array = DB.CurveArray()
        for crv in loops[0]:
            outer_array.Append(crv)

        floor_type = self.doc.GetElement(floor_type_id)
        level = self.doc.GetElement(level_id)
        floor = self.doc.Create.NewFloor(outer_array, floor_type, level, False)

        if len(loops) > 1:
            self.doc.Regenerate()
            for inner_loop in loops[1:]:
                inner_array = DB.CurveArray()
                for crv in inner_loop:
                    inner_array.Append(crv)
                self.doc.Create.NewOpening(floor, inner_array, True)
        return floor

    def create_ceilings(self, rooms, ceiling_type_id, offset_internal):
        """Create Ceiling elements from the given rooms inside a Transaction (Revit 2022+).

        :return: (created_elements_list, errors_list_of_tuples)
        """
        if not hasattr(DB.Ceiling, "Create"):
            raise RuntimeError(
                "Ceiling creation via API requires Autodesk Revit 2022 or newer."
            )

        created = []
        errors = []

        tx = DB.Transaction(self.doc, "KTool: Room to Ceiling")
        tx.Start()
        try:
            for room in rooms:
                label = "{} - {}".format(self.get_room_number(room), self.get_room_name(room))
                try:
                    curve_loops = self.get_room_curveloops(room)
                    if not curve_loops:
                        errors.append((label, "No valid closed boundary found."))
                        continue

                    ceiling = DB.Ceiling.Create(
                        self.doc, curve_loops, ceiling_type_id, room.LevelId
                    )
                    if ceiling is not None:
                        offset_param = ceiling.get_Parameter(
                            DB.BuiltInParameter.CEILING_HEIGHTABOVELEVEL_PARAM
                        )
                        if offset_param and not offset_param.IsReadOnly:
                            offset_param.Set(float(offset_internal))
                        created.append(ceiling)
                except Exception as ex:
                    errors.append((label, str(ex)))
            tx.Commit()
        except Exception:
            if tx.HasStarted():
                tx.RollBack()
            raise

        return created, errors

    def create_filled_regions(self, rooms, region_type_id, view):
        """Create FilledRegion elements in the given plan view from the selected rooms.

        :return: (created_elements_list, errors_list_of_tuples)
        """
        if not self.is_valid_filled_region_view(view):
            raise RuntimeError(
                "Active view must be a Plan View (Floor Plan, Ceiling Plan, Structural Plan, or Area Plan)."
            )

        target_z = view.GenLevel.Elevation if view.GenLevel is not None else 0.0
        created = []
        errors = []

        tx = DB.Transaction(self.doc, "KTool: Room to Filled Region")
        tx.Start()
        try:
            for room in rooms:
                label = "{} - {}".format(self.get_room_number(room), self.get_room_name(room))
                try:
                    curve_loops = self.get_room_curveloops(room, target_z=target_z)
                    if not curve_loops:
                        errors.append((label, "No valid closed boundary found."))
                        continue

                    region = DB.FilledRegion.Create(
                        self.doc, region_type_id, view.Id, curve_loops
                    )
                    if region is not None:
                        created.append(region)
                except Exception as ex:
                    errors.append((label, str(ex)))
            tx.Commit()
        except Exception:
            if tx.HasStarted():
                tx.RollBack()
            raise

        return created, errors
