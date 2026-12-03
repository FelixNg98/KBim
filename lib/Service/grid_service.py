# -*- coding: utf-8 -*-
"""Grid spacing parsing, custom naming, geometry planning, and Revit Grid creation service."""

import re

try:
    from Service.revit_compat import (
        from_internal_length,
        get_db,
        get_element_name,
        get_id_value,
        get_length_unit_symbol,
        to_internal_length,
        to_text,
    )
except ImportError:
    from lib.Service.revit_compat import (
        from_internal_length,
        get_db,
        get_element_name,
        get_id_value,
        get_length_unit_symbol,
        to_internal_length,
        to_text,
    )


MAX_GRIDS_PER_AXIS = 200
ALPHABET_FULL = u"ABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALPHABET_NO_IO = u"ABCDEFGHJKLMNPQRSTUVWXYZ"

BUBBLE_DEFAULT = u"default"
BUBBLE_BOTH = u"both"
BUBBLE_END = u"end"
BUBBLE_START = u"start"

DIR_POSITIVE = u"positive"  # Left -> Right (X) or Bottom -> Top (Y)
DIR_NEGATIVE = u"negative"  # Right -> Left (X) or Top -> Bottom (Y)

_REPEAT_RE = re.compile(r"^\s*(\d+)\s*[*xX]\s*([+-]?\d+(?:\.\d+)?)\s*$")
_TRAILING_INT_RE = re.compile(r"^(.*?)(\d+)$")
_TRAILING_ALPHA_RE = re.compile(r"^(.*?)([A-Za-z]+)$")


def parse_spacing_pattern(pattern_text, max_grids=MAX_GRIDS_PER_AXIS):
    """Parse a custom spacing pattern into a list of positive floats.

    Supports comma, semicolon, or whitespace-separated values and count*spacing shorthand:
      - "6000, 4500, 6000"        -> [6000.0, 4500.0, 6000.0]
      - "4*6000"                  -> [6000.0, 6000.0, 6000.0, 6000.0]
      - "2*8000, 4500, 2x6000"    -> [8000.0, 8000.0, 4500.0, 6000.0, 6000.0]

    Raises:
        ValueError: If pattern is empty, malformed, contains <= 0 spacing, or exceeds max_grids.
    """
    raw = to_text(pattern_text).strip()
    if not raw:
        raise ValueError(u"Spacing pattern cannot be empty.")

    tokens = [tok.strip() for tok in re.split(r"[,;\s]+", raw) if tok.strip()]
    if not tokens:
        raise ValueError(u"Spacing pattern cannot be empty.")

    spacings = []
    max_spacings = max(1, int(max_grids) - 1)

    for tok in tokens:
        match = _REPEAT_RE.match(tok)
        if match:
            count = int(match.group(1))
            val = float(match.group(2))
            if count <= 0:
                raise ValueError(
                    u"Repeat count must be at least 1 in '{}'.".format(tok)
                )
            if count > max_spacings:
                raise ValueError(
                    u"Repeat count {} in '{}' is too large (max {}). Use count*spacing format, e.g. 4*6000.".format(
                        count, tok, max_spacings
                    )
                )
            if val <= 0.0:
                raise ValueError(
                    u"Spacing value must be greater than 0 in '{}'.".format(tok)
                )
            if len(spacings) + count > max_spacings:
                raise ValueError(
                    u"Total grid count exceeds maximum of {} grids per axis.".format(
                        max_grids
                    )
                )
            spacings.extend([val] * count)
            continue

        try:
            val = float(tok)
        except ValueError:
            raise ValueError(
                u"Invalid spacing token '{}'. Use numbers or count*spacing (e.g. 3*6000, 4500).".format(
                    tok
                )
            )
        if val <= 0.0:
            raise ValueError(
                u"Spacing value must be greater than 0 (got '{}').".format(tok)
            )
        if len(spacings) + 1 > max_spacings:
            raise ValueError(
                u"Total grid count exceeds maximum of {} grids per axis.".format(
                    max_grids
                )
            )
        spacings.append(val)

    return spacings


def _alpha_to_index(letters, alphabet):
    """Convert 1-based bijective base-N alphabetic label (A=1, B=2, ..., AA=N+1) to integer."""
    base = len(alphabet)
    idx = 0
    for ch in letters.upper():
        pos = alphabet.find(ch)
        if pos < 0:
            return None
        idx = idx * base + (pos + 1)
    return idx


def _index_to_alpha(index, alphabet):
    """Convert 1-based integer to bijective base-N alphabetic label."""
    base = len(alphabet)
    chars = []
    n = int(index)
    while n > 0:
        n -= 1
        chars.append(alphabet[n % base])
        n //= base
    chars.reverse()
    return u"".join(chars)


def generate_sequence_names(count, start_name, prefix=u"", suffix=u"", skip_io=True):
    """Generate a sequence of `count` grid names starting from `start_name`.

    Supports:
      - Numeric starts with optional zero padding ("1" -> 1, 2, 3; "01" -> 01, 02, 03)
      - Alphabetic starts preserving case ("A" -> A, B, C...; "a" -> a, b, c...)
      - Alphanumeric starts ending in digits or letters ("G1" -> G1, G2; "X-A" -> X-A, X-B)
    """
    n_count = int(count)
    if n_count <= 0:
        return []

    start_clean = to_text(start_name).strip()
    if not start_clean:
        raise ValueError(u"Start Name cannot be empty when Custom Names is blank.")

    pref = to_text(prefix)
    suff = to_text(suffix)

    int_match = _TRAILING_INT_RE.match(start_clean)
    if int_match:
        lead = int_match.group(1)
        num_str = int_match.group(2)
        start_num = int(num_str)
        width = len(num_str) if len(num_str) > 1 and num_str.startswith(u"0") else 0
        names = []
        for idx in range(n_count):
            val = start_num + idx
            formatted = (
                to_text(val).zfill(width) if width > 0 else to_text(val)
            )
            names.append(u"{}{}{}{}".format(pref, lead, formatted, suff))
        return names

    alpha_match = _TRAILING_ALPHA_RE.match(start_clean)
    if alpha_match:
        lead = alpha_match.group(1)
        letters = alpha_match.group(2)
        is_lower = letters.islower()
        upper_letters = letters.upper()

        use_skip_io = bool(skip_io) and (u"I" not in upper_letters) and (u"O" not in upper_letters)
        alphabet = ALPHABET_NO_IO if use_skip_io else ALPHABET_FULL
        start_idx = _alpha_to_index(upper_letters, alphabet)
        if start_idx is None:
            alphabet = ALPHABET_FULL
            start_idx = _alpha_to_index(upper_letters, alphabet)

        names = []
        for idx in range(n_count):
            token = _index_to_alpha(start_idx + idx, alphabet)
            if is_lower:
                token = token.lower()
            names.append(u"{}{}{}{}".format(pref, lead, token, suff))
        return names

    return [
        u"{}{}{}{}".format(pref, start_clean, idx + 1, suff)
        for idx in range(n_count)
    ]


def resolve_axis_names(
    count,
    start_name,
    prefix=u"",
    suffix=u"",
    custom_names_text=u"",
    skip_io=True,
):
    """Resolve final grid names for an axis using either Custom Names or Auto sequence."""
    n_count = int(count)
    if n_count <= 0:
        return []

    custom_raw = to_text(custom_names_text).strip()
    pref = to_text(prefix)
    suff = to_text(suffix)

    if custom_raw:
        parts = [p.strip() for p in re.split(r"[,;]+", custom_raw)]
        # Drop single trailing empty entry caused by a trailing comma (e.g. "1, 2, 3,")
        if parts and parts[-1] == u"":
            parts = parts[:-1]
        if any(p == u"" for p in parts):
            raise ValueError(u"Custom names cannot contain empty entries.")
        if len(parts) != n_count:
            raise ValueError(
                u"Expected {} custom name(s) for {} spacing(s), got {}.".format(
                    n_count, n_count - 1, len(parts)
                )
            )
        return [u"{}{}{}".format(pref, p, suff) for p in parts]

    return generate_sequence_names(
        count=n_count,
        start_name=start_name,
        prefix=pref,
        suffix=suff,
        skip_io=skip_io,
    )


def format_distance(value):
    """Format a distance cleanly without trailing .000 noise."""
    val = float(value)
    if abs(val - round(val)) < 1e-6:
        return u"{:,}".format(int(round(val)))
    return u"{:,.2f}".format(val).rstrip(u"0").rstrip(u".")


def format_name_preview(names, max_visible=12):
    """Build a concise preview string of grid names for UI display."""
    if not names:
        return u""
    if len(names) <= max_visible:
        return u", ".join(names)
    head = u", ".join(names[: max_visible - 2])
    tail = u", ".join(names[-2:])
    return u"{}, ..., {}".format(head, tail)


class AxisConfig(object):
    """User configuration for one grid axis (Vertical/X or Horizontal/Y)."""

    def __init__(
        self,
        enabled=True,
        spacing_text=u"4*6000",
        start_name=u"1",
        prefix=u"",
        suffix=u"",
        custom_names_text=u"",
        skip_io=True,
        direction=DIR_POSITIVE,
    ):
        self.enabled = bool(enabled)
        self.spacing_text = to_text(spacing_text)
        self.start_name = to_text(start_name)
        self.prefix = to_text(prefix)
        self.suffix = to_text(suffix)
        self.custom_names_text = to_text(custom_names_text)
        self.skip_io = bool(skip_io)
        self.direction = to_text(direction) or DIR_POSITIVE


class AxisPreview(object):
    """Evaluated preview state for a single axis."""

    def __init__(self):
        self.enabled = False
        self.is_valid = True
        self.error = u""
        self.spacings = []
        self.offsets = []
        self.names = []
        self.total_span = 0.0

    @property
    def grid_count(self):
        return len(self.names)


class GridSpec(object):
    """Geometric and naming specification for a single Revit Grid to create (in display units)."""

    def __init__(self, name, axis, start_x, start_y, end_x, end_y):
        self.name = to_text(name)
        self.axis = to_text(axis)  # u"X" (vertical line) or u"Y" (horizontal line)
        self.start_x = float(start_x)
        self.start_y = float(start_y)
        self.end_x = float(end_x)
        self.end_y = float(end_y)


class GridGenerationPlan(object):
    """Complete validated plan for generating vertical and/or horizontal grids."""

    def __init__(self):
        self.x_preview = AxisPreview()
        self.y_preview = AxisPreview()
        self.grid_specs = []
        self.errors = []
        self.duplicate_names = []
        self.conflicting_names = []
        self.total_x_span = 0.0
        self.total_y_span = 0.0

    @property
    def is_valid(self):
        return (
            not self.errors
            and not self.duplicate_names
            and not self.conflicting_names
            and len(self.grid_specs) > 0
        )


def _evaluate_axis(config):
    preview = AxisPreview()
    preview.enabled = bool(config.enabled)
    if not preview.enabled:
        return preview

    try:
        spacings = parse_spacing_pattern(config.spacing_text)
    except ValueError as err:
        preview.is_valid = False
        preview.error = to_text(err)
        return preview

    offsets = [0.0]
    acc = 0.0
    for s in spacings:
        acc += s
        offsets.append(acc)

    try:
        names = resolve_axis_names(
            count=len(offsets),
            start_name=config.start_name,
            prefix=config.prefix,
            suffix=config.suffix,
            custom_names_text=config.custom_names_text,
            skip_io=config.skip_io,
        )
    except ValueError as err:
        preview.is_valid = False
        preview.error = to_text(err)
        return preview

    preview.spacings = spacings
    preview.offsets = offsets
    preview.names = names
    preview.total_span = acc
    preview.is_valid = True
    return preview


def build_grid_plan(
    x_config,
    y_config,
    origin_x=0.0,
    origin_y=0.0,
    extension=3000.0,
    existing_names=None,
):
    """Validate inputs and compute all GridSpecs in project display units."""
    plan = GridGenerationPlan()
    plan.x_preview = _evaluate_axis(x_config)
    plan.y_preview = _evaluate_axis(y_config)

    ext = float(extension)
    if ext < 0.0:
        plan.errors.append(u"Overhang / Extension must be 0 or greater.")

    if not x_config.enabled and not y_config.enabled:
        plan.errors.append(u"Enable at least one direction (Vertical X or Horizontal Y).")
        return plan

    if x_config.enabled and not plan.x_preview.is_valid:
        plan.errors.append(u"Vertical (X): {}".format(plan.x_preview.error))

    if y_config.enabled and not plan.y_preview.is_valid:
        plan.errors.append(u"Horizontal (Y): {}".format(plan.y_preview.error))

    if plan.errors:
        return plan

    ox = float(origin_x)
    oy = float(origin_y)
    total_x = plan.x_preview.total_span if x_config.enabled else 0.0
    total_y = plan.y_preview.total_span if y_config.enabled else 0.0
    plan.total_x_span = total_x
    plan.total_y_span = total_y

    # When only one axis is enabled, compute a reasonable perpendicular line length.
    if x_config.enabled and not y_config.enabled:
        fallback_span = total_x if total_x > 0.0 else max(ext * 2.0, 10.0)
        y_line_start = oy - ext
        y_line_end = oy + fallback_span + ext
    else:
        y_line_start = oy - ext
        y_line_end = oy + total_y + ext

    if y_config.enabled and not x_config.enabled:
        fallback_span = total_y if total_y > 0.0 else max(ext * 2.0, 10.0)
        x_line_start = ox - ext
        x_line_end = ox + fallback_span + ext
    else:
        x_line_start = ox - ext
        x_line_end = ox + total_x + ext

    if x_config.enabled:
        for name, offset in zip(plan.x_preview.names, plan.x_preview.offsets):
            if x_config.direction == DIR_NEGATIVE:
                x_coord = ox + (total_x - offset)
            else:
                x_coord = ox + offset
            plan.grid_specs.append(
                GridSpec(
                    name=name,
                    axis=u"X",
                    start_x=x_coord,
                    start_y=y_line_start,
                    end_x=x_coord,
                    end_y=y_line_end,
                )
            )

    if y_config.enabled:
        for name, offset in zip(plan.y_preview.names, plan.y_preview.offsets):
            if y_config.direction == DIR_NEGATIVE:
                y_coord = oy + (total_y - offset)
            else:
                y_coord = oy + offset
            plan.grid_specs.append(
                GridSpec(
                    name=name,
                    axis=u"Y",
                    start_x=x_line_start,
                    start_y=y_coord,
                    end_x=x_line_end,
                    end_y=y_coord,
                )
            )

    # Check duplicate names across all grids to create (case-insensitive check matches Revit behavior)
    seen_lower = set()
    dup_seen = set()
    for spec in plan.grid_specs:
        key = spec.name.lower()
        if key in seen_lower:
            if key not in dup_seen:
                dup_seen.add(key)
                plan.duplicate_names.append(spec.name)
        else:
            seen_lower.add(key)

    # Check conflicts with existing grids in the Revit document
    if existing_names:
        existing_lower = set(to_text(n).strip().lower() for n in existing_names if n)
        conflict_seen = set()
        for spec in plan.grid_specs:
            key = spec.name.lower()
            if key in existing_lower and key not in conflict_seen:
                conflict_seen.add(key)
                plan.conflicting_names.append(spec.name)

    return plan


class GridGeneratorService(object):
    """Revit API service for querying GridTypes, existing Grids, and creating Grids."""

    def __init__(self, doc, db_module=None):
        self.doc = doc
        self.db = get_db(db_module)

    def get_length_unit_symbol(self):
        return get_length_unit_symbol(self.doc, db_module=self.db)

    def to_internal_length(self, user_value):
        return to_internal_length(self.doc, user_value, db_module=self.db)

    def from_internal_length(self, internal_feet):
        return from_internal_length(self.doc, internal_feet, db_module=self.db)

    def get_default_spacing_pattern(self):
        """Return a sensible default spacing pattern for the active project length unit."""
        sym = self.get_length_unit_symbol().lower()
        if sym == u"mm":
            return u"4*6000"
        if sym == u"cm":
            return u"4*600"
        if sym == u"m":
            return u"4*6"
        if sym == u"ft":
            return u"4*20"
        if sym == u"in":
            return u"4*240"
        return u"4*6000"

    def get_default_extension(self):
        """Return a sensible default overhang extension string for the active project length unit."""
        sym = self.get_length_unit_symbol().lower()
        if sym == u"mm":
            return u"3000"
        if sym == u"cm":
            return u"300"
        if sym == u"m":
            return u"3"
        if sym == u"ft":
            return u"10"
        if sym == u"in":
            return u"120"
        return u"3000"

    def get_grid_types(self):
        """Return all GridType elements in the document sorted alphabetically."""
        if self.doc is None or self.db is None:
            return []
        collector = (
            self.db.FilteredElementCollector(self.doc)
            .OfClass(self.db.GridType)
            .ToElements()
        )
        grid_types = list(collector)
        grid_types.sort(key=lambda gt: get_element_name(gt, db_module=self.db).lower())
        return grid_types

    def get_existing_grid_names(self):
        """Return a set of existing Grid names in the document."""
        if self.doc is None or self.db is None:
            return set()
        grids = (
            self.db.FilteredElementCollector(self.doc)
            .OfCategory(self.db.BuiltInCategory.OST_Grids)
            .WhereElementIsNotElementType()
            .ToElements()
        )
        names = set()
        for grid in grids:
            name = get_element_name(grid, db_module=self.db).strip()
            if name:
                names.add(name)
        return names

    def is_plan_view(self, view):
        """Return True if the view is a plan view suitable for PickPoint and bubble visibility."""
        if view is None or self.db is None or not hasattr(self.db, "ViewType"):
            return False
        vt = getattr(view, "ViewType", None)
        plan_types = set(
            getattr(self.db.ViewType, name, None)
            for name in ("FloorPlan", "CeilingPlan", "EngineeringPlan", "AreaPlan")
        )
        plan_types.discard(None)
        return vt in plan_types

    def _apply_bubble_mode(self, grid, bubble_mode, active_view):
        """Apply bubble visibility on active plan view if explicitly requested."""
        if not bubble_mode or bubble_mode == BUBBLE_DEFAULT:
            return
        if active_view is None or not self.is_plan_view(active_view):
            return
        if not hasattr(self.db, "DatumEnds"):
            return
        try:
            end0 = self.db.DatumEnds.End0
            end1 = self.db.DatumEnds.End1
            if bubble_mode == BUBBLE_BOTH:
                grid.ShowBubbleInView(end0, active_view)
                grid.ShowBubbleInView(end1, active_view)
            elif bubble_mode == BUBBLE_END:
                grid.HideBubbleInView(end0, active_view)
                grid.ShowBubbleInView(end1, active_view)
            elif bubble_mode == BUBBLE_START:
                grid.ShowBubbleInView(end0, active_view)
                grid.HideBubbleInView(end1, active_view)
        except Exception:
            pass

    def create_grids(
        self,
        plan,
        grid_type_id=None,
        bubble_mode=BUBBLE_DEFAULT,
        active_view=None,
        transaction_name=u"Generate Grids",
    ):
        """Create Revit Grids from a validated GridGenerationPlan inside a single Transaction.

        Returns:
            tuple(created_grids, errors) where errors is list of (grid_name, error_message).
        """
        if self.doc is None or self.db is None:
            raise RuntimeError(u"Active Revit document is unavailable.")
        if getattr(self.doc, "IsModifiable", False):
            raise RuntimeError(
                u"Document already has an open Transaction; cannot start a nested Transaction."
            )
        if plan is None or not plan.grid_specs:
            return [], [(u"Plan", u"No grids to create.")]

        created = []
        errors = []
        target_type_val = get_id_value(grid_type_id) if grid_type_id is not None else -1

        tx = self.db.Transaction(self.doc, transaction_name)
        started = False
        try:
            tx.Start()
            started = True

            for spec in plan.grid_specs:
                try:
                    p0 = self.db.XYZ(
                        self.to_internal_length(spec.start_x),
                        self.to_internal_length(spec.start_y),
                        0.0,
                    )
                    p1 = self.db.XYZ(
                        self.to_internal_length(spec.end_x),
                        self.to_internal_length(spec.end_y),
                        0.0,
                    )
                    line = self.db.Line.CreateBound(p0, p1)
                    grid = self.db.Grid.Create(self.doc, line)

                    if grid_type_id is not None and target_type_val != -1:
                        try:
                            if get_id_value(grid.GetTypeId()) != target_type_val:
                                grid.ChangeTypeId(grid_type_id)
                        except Exception:
                            pass

                    grid.Name = spec.name
                    self._apply_bubble_mode(grid, bubble_mode, active_view)
                    created.append(grid)
                except Exception as err:
                    errors.append((spec.name, to_text(err)))

            if created:
                tx.Commit()
            else:
                tx.RollBack()
        except Exception:
            if started:
                try:
                    tx.RollBack()
                except Exception:
                    pass
            raise

        return created, errors
