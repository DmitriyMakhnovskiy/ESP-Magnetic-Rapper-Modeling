import argparse
import configparser
from dataclasses import asdict, dataclass, fields
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile

from MagneticMap import MapGrid, build_maps


ROOT = Path(__file__).resolve().parent

# Bootstrap default only; the file can be selected through --parameters.
DEFAULT_PARAMETERS_PATH = ROOT / "Parameters.txt"
_USE_CONFIG = object()


@dataclass(frozen=True)
class MeshSettings:
    """FEMM mesh controls, independent of the current/displacement grid."""

    coil_edge_mm: float | None
    former_edge_mm: float | None
    guide_edge_mm: float | None
    ring_edge_mm: float | None
    shell_edge_mm: float | None
    lower_flange_edge_mm: float | None
    upper_flange_edge_mm: float | None
    plunger_side_edge_mm: float | None
    plunger_end_edge_mm: float | None
    outer_air_boundary_mm: float | None
    upper_gap_refine_below_mm: float | None
    upper_gap_mesh_mm: float
    upper_gap_cells_across: int

    def validate(self):
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name == "upper_gap_cells_across":
                require(type(value) is int and value >= 1,
                        f"{item.name} must be a positive integer.")
            elif value is not None or item.name == "upper_gap_mesh_mm":
                require(type(value) in (int, float) and math.isfinite(value) and value > 0,
                        f"{item.name} must be positive and finite when specified.")


@dataclass(frozen=True)
class Geometry:
    """All editable dimensions are in millimetres."""

    assembly_lower_z: float
    shell_od: float
    shell_wall: float
    shell_length: float
    lower_flange_thickness: float
    upper_flange_thickness: float
    lower_flange_bore: float
    guide_od: float
    guide_wall: float
    former_wall: float
    former_radial_clearance: float
    former_lower_offset: float
    former_length: float
    coil_lower_offset: float
    coil_length: float
    ground_insulation: float
    interlayer_insulation: tuple[float, ...]
    wire_copper_diameter: float
    wire_enamel_radial_thickness: float
    layers: int
    turns_per_layer: int
    plunger_diameter_mm: float
    plunger_length_mm: float
    plunger_chamfer_mm: float
    plunger_initial_protrusion: float
    air_radius: float
    air_lower_margin: float
    air_upper_margin: float


@dataclass(frozen=True)
class MaterialChoice:
    """The physical specification is distinct from its FEMM data record."""

    grade: str
    femm_material: str


@dataclass(frozen=True)
class CoilEndFlange:
    """Optional annulus that seats against the shell and clears the former."""

    thickness_mm: float = 0.0
    axial_clearance_mm: float = 1.0
    former_radial_clearance_mm: float = 0.2
    femm_material: str = "same_as_upper"
    grade: str = ""

    def validate(self):
        for name in ("thickness_mm", "axial_clearance_mm", "former_radial_clearance_mm"):
            value = getattr(self, name)
            valid = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
            require(valid and (value >= 0 if name == "thickness_mm" else value > 0),
                    f"[coil_end_flange] {name} must be finite and "
                    + ("non-negative." if name == "thickness_mm" else "positive."))
        require(isinstance(self.femm_material, str) and bool(self.femm_material.strip()),
                "[coil_end_flange] femm_material must not be empty.")

    def material_choice(self, upper):
        if self.femm_material.casefold() == "same_as_upper":
            return MaterialChoice(self.grade or upper.grade, upper.femm_material)
        return MaterialChoice(self.grade or self.femm_material, self.femm_material)


@dataclass(frozen=True)
class Materials:
    air: MaterialChoice
    winding: MaterialChoice
    guide: MaterialChoice
    plunger: MaterialChoice
    shell: MaterialChoice
    lower_flange: MaterialChoice
    upper_flange: MaterialChoice
    former: MaterialChoice
    centering_ring: MaterialChoice


@dataclass(frozen=True)
class FemmSettings:
    circuit: str
    plunger_group: int

    def validate(self):
        require(re.fullmatch(r"[A-Za-z0-9_ -]+", self.circuit) is not None,
                "[femm] circuit must use ASCII letters, digits, spaces, underscores or hyphens.")
        require(type(self.plunger_group) is int and 1 <= self.plunger_group <= 32767,
                "[femm] plunger_group must be an integer in 1-32767.")
        require(self.plunger_group not in {2, 4, 6, 7, 8, 9, 10, 11},
                "[femm] plunger_group conflicts with a stationary FEMM group.")


@dataclass(frozen=True)
class Parameters:
    design: Geometry
    materials: Materials
    mesh: MeshSettings
    grid: MapGrid
    contact_gap_mm: float
    extra_material_library: Path | None
    femm: FemmSettings
    source_name: str
    source_text: str
    coil_end_flange: CoilEndFlange = CoilEndFlange()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_parameters(path=None):
    """Read the editable text configuration; no Python code is evaluated."""
    path = (DEFAULT_PARAMETERS_PATH if path is None else Path(path)).resolve()
    raw = path.read_text(encoding="utf-8-sig")
    parser = configparser.ConfigParser(interpolation=None,
                                       inline_comment_prefixes=("#",))
    parser.read_string(raw, source=str(path))
    roles = [f.name for f in fields(Materials)]
    geometry_fields = {f.name for f in fields(Geometry)}
    mesh_fields = {f.name for f in fields(MeshSettings)}
    expected = {
        "map": {"i_max_a", "n_i", "n_x", "map_workers", "contact_gap_mm"},
        "geometry": geometry_fields,
        "femm": {"circuit", "plunger_group"},
        "mesh": mesh_fields,
        "material_library": {"extra_material_library"},
        **{f"material.{role}": {"grade", "femm_material"} for role in roles},
    }
    require(not parser.defaults(), "Parameters.txt must not contain a DEFAULT section.")
    optional_sections = {"coil_end_flange"}
    missing = set(expected) - set(parser.sections())
    unknown = set(parser.sections()) - set(expected) - optional_sections
    require(not missing and not unknown,
            f"Parameters.txt sections: missing {sorted(missing)}; unknown {sorted(unknown)}.")
    for section, names in expected.items():
        keys = set(parser[section])
        require(keys == names,
                f"[{section}] missing {sorted(names-keys)}; unknown {sorted(keys-names)}.")

    def read_value(section, key, converter):
        value = parser[section][key]
        try:
            return converter(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid [{section}] {key}: {value!r}.") from exc

    def spacers(value):
        return tuple(float(v.strip()) for v in value.split(",")) if value.strip() else ()

    def optional_float(value):
        return None if value.strip().lower() == "none" else float(value)

    geom = Geometry(**{
        k: read_value("geometry", k, spacers if k == "interlayer_insulation" else
                      int if k in ("layers", "turns_per_layer") else float)
        for k in geometry_fields})
    mesh = MeshSettings(**{
        k: read_value("mesh", k, int if k == "upper_gap_cells_across" else
                      float if k == "upper_gap_mesh_mm" else optional_float)
        for k in mesh_fields})
    materials = Materials(**{
        role: MaterialChoice(**{key: parser[f"material.{role}"][key].strip()
                                for key in ("grade", "femm_material")})
        for role in roles})
    for role in roles:
        choice = getattr(materials, role)
        require(choice.grade and choice.femm_material, f"[material.{role}] values must not be empty.")
    grid = MapGrid(I_max_A=read_value("map", "i_max_a", float),
                   n_I=read_value("map", "n_i", int),
                   n_x=read_value("map", "n_x", int),
                   workers=read_value("map", "map_workers", int))
    contact_gap = read_value("map", "contact_gap_mm", float)
    require(math.isfinite(contact_gap) and contact_gap > 0,
            "[map] contact_gap_mm must be positive and finite.")
    grid.coordinates(1.0)
    mesh.validate()
    library = parser["material_library"]["extra_material_library"].strip()
    library = None if library.lower() == "none" else (path.parent / library).resolve()
    femm = FemmSettings(read_value("femm", "circuit", str.strip),
                        read_value("femm", "plunger_group", int))
    femm.validate()
    section = "coil_end_flange"
    defaults = CoilEndFlange()
    values = {}
    if parser.has_section(section):
        allowed = {f.name for f in fields(CoilEndFlange)}
        keys = set(parser[section])
        require(not keys - allowed, f"[{section}] unknown {sorted(keys-allowed)}.")
        require("thickness_mm" in keys, f"[{section}] thickness_mm is required when the section is present.")
        for key in keys:
            values[key] = read_value(section, key, float if key.endswith("_mm") else str.strip)
    flange = CoilEndFlange(**(asdict(defaults) | values))
    derived(geom, flange)
    return Parameters(geom, materials, mesh, grid, contact_gap, library, femm, path.name, raw, flange)


def __getattr__(name):
    # Preserve helper access without reading the default file at import time.
    if name == "PARAMETERS_FILE":
        return DEFAULT_PARAMETERS_PATH
    if name == "INPUTS":
        return read_parameters()
    keys = {"DESIGN": "design", "MATERIALS": "materials", "MESH": "mesh",
            "EXTRA_MATERIAL_LIBRARY": "extra_material_library"}
    if name in keys:
        return getattr(read_parameters(), keys[name])
    raise AttributeError(name)


def number(value):
    return format(value, ".14g")


def derived(g, flange=None):
    flange = CoilEndFlange() if flange is None else flange
    flange.validate()
    for f in fields(g):
        if f.name == "interlayer_insulation":
            continue
        v = getattr(g, f.name)
        require(isinstance(v, (int, float)) and not isinstance(v, bool)
                and math.isfinite(v) and v > 0, f"{f.name} must be positive and finite.")
    for name in ("layers", "turns_per_layer"):
        require(type(getattr(g, name)) is int, f"{name} must be an integer.")
    require(g.layers >= 1 and g.turns_per_layer >= 2,
            "At least one layer and two turns per layer are required.")
    spacers = g.interlayer_insulation
    require(isinstance(spacers, (tuple, list)) and len(spacers) == g.layers - 1,
            "Specify exactly one interlayer thickness for each adjacent pair of winding layers.")
    require(all(isinstance(t, (int, float)) and not isinstance(t, bool)
                and math.isfinite(t) and t >= 0 for t in spacers),
            "Every interlayer thickness must be finite and non-negative.")

    require(g.plunger_chamfer_mm < min(g.plunger_diameter_mm, g.plunger_length_mm) / 2,
            "plunger_chamfer_mm must be smaller than the plunger radius and half its length.")
    shell_out = g.shell_od / 2
    shell_in = shell_out - g.shell_wall
    guide_out = g.guide_od / 2
    guide_in = guide_out - g.guide_wall
    former_in = guide_out + g.former_radial_clearance
    former_out = former_in + g.former_wall
    coil_in = former_out + g.ground_insulation
    enamel_od = g.wire_copper_diameter + 2 * g.wire_enamel_radial_thickness
    r = coil_in
    winding_layers, insulation_layers = [], []
    for i in range(g.layers):
        copper_layer = {"layer": i + 1, "turns": g.turns_per_layer,
                        "r_inner_mm": r, "wire_center_r_mm": r + enamel_od / 2,
                        "r_outer_mm": r + enamel_od}
        winding_layers.append(copper_layer)
        r = copper_layer["r_outer_mm"]
        if i < len(spacers):
            spacer = {"after_layer": i + 1, "before_layer": i + 2, "thickness_mm": spacers[i],
                      "r_inner_mm": r, "r_outer_mm": r + spacers[i]}
            insulation_layers.append(spacer)
            r = spacer["r_outer_mm"]
    coil_out = r
    bore = g.lower_flange_bore / 2

    require(g.plunger_diameter_mm / 2 < guide_in < guide_out <= bore < shell_in < shell_out < g.air_radius,
            "Radial dimensions do not leave space for the plunger, guide and shell, or the guide exceeds the flange bore.")
    require(guide_out < former_in < former_out < coil_in < coil_out < shell_in,
            "The former and winding must fit between the guide and the shell.")
    former_end = g.former_lower_offset + g.former_length
    coil_end = g.coil_lower_offset + g.coil_length
    require(0 < g.former_lower_offset < former_end < g.shell_length,
            "The former must fit inside the shell with clearance to both flanges.")
    require(g.former_lower_offset < g.coil_lower_offset < coil_end < former_end,
            "The winding must fit inside the former with clearance at both ends.")

    lo = g.assembly_lower_z
    low_joint = lo + g.lower_flange_thickness
    high_joint = low_joint + g.shell_length
    hi = high_joint + g.upper_flange_thickness
    bottom = lo - g.air_lower_margin
    top = hi + g.air_upper_margin
    plunger_lo = lo - g.plunger_initial_protrusion
    plunger_hi = plunger_lo + g.plunger_length_mm
    require(bottom < plunger_lo < plunger_hi < high_joint,
            "The initial plunger position must stay inside the air domain and below the upper cap.")
    flange_geometry = {}
    if flange.thickness_mm > 0:
        ring_z0 = low_joint + coil_end + flange.axial_clearance_mm
        ring_z1 = ring_z0 + flange.thickness_mm
        ring_r0 = former_out + flange.former_radial_clearance_mm
        require(low_joint + coil_end < ring_z0 < ring_z1 < high_joint,
                "The winding, its axial clearance, and the coil-end flange must fit strictly "
                "below the upper housing flange.")
        require(former_out < ring_r0 < shell_in,
                "The coil-end flange bore must clear the former and leave radial steel up to the shell.")
        flange_geometry["coil_end_flange"] = {
            "z_start_mm": ring_z0, "z_end_mm": ring_z1, "thickness_mm": flange.thickness_mm,
            "r_inner_mm": ring_r0, "r_outer_mm": shell_in,
            "id_mm": 2 * ring_r0, "od_mm": 2 * shell_in,
            "axial_clearance_mm": flange.axial_clearance_mm,
            "former_radial_clearance_mm": flange.former_radial_clearance_mm,
            "upper_housing_clearance_mm": high_joint - ring_z1,
        }
    active = g.coil_length
    pitch = active / g.turns_per_layer
    require(pitch >= enamel_od, "Axial winding pitch is below the enamel diameter.")

    radii = [layer["wire_center_r_mm"] for layer in winding_layers]
    wire_m = g.turns_per_layer * sum(math.hypot(2 * math.pi * r, pitch) for r in radii) / 1000
    return {
        "lower_face_z": lo, "lower_joint_z": low_joint, "upper_joint_z": high_joint, "upper_face_z": hi,
        "air_lower_z": bottom, "air_upper_z": top,
        "shell_r_outer": shell_out, "shell_r_inner": shell_in, "lower_bore_r": bore,
        "guide_r_outer": guide_out, "guide_r_inner": guide_in, "guide_length": high_joint - lo,
        "centering_ring_radial_wall_mm": bore - guide_out,
        "guide_id": 2 * guide_in, "plunger_radial_clearance": guide_in - g.plunger_diameter_mm / 2,
        "former_r_inner": former_in, "former_r_outer": former_out,
        "former_id": 2 * former_in, "former_od": 2 * former_out, "former_wall": g.former_wall,
        "former_z_start": low_joint + g.former_lower_offset,
        "former_z_end": low_joint + former_end,
        "former_length": g.former_length,
        "coil_r_inner": coil_in, "coil_r_outer": coil_out,
        "coil_z_start": low_joint + g.coil_lower_offset,
        "coil_z_end": low_joint + coil_end,
        "coil_lower_shell_clearance": g.coil_lower_offset,
        "coil_upper_shell_clearance": g.shell_length - coil_end,
        "coil_length": active, "coil_od": 2 * coil_out, "axial_winding_pitch": pitch,
        "wire_enamel_od": enamel_od, "wire_interturn_clearance": pitch - enamel_od,
        "total_turns": g.layers * g.turns_per_layer, "winding_layer_center_radii": radii,
        "winding_layers": winding_layers, "interlayer_insulation_bands": insulation_layers,
        "ground_insulation_band": {"thickness_mm": g.ground_insulation,
                                   "r_inner_mm": former_out, "r_outer_mm": coil_in},
        "helical_wire_length_m": wire_m,
        "plunger_z_start": plunger_lo, "plunger_z_end": plunger_hi,
        "min_offset_exclusive": bottom - plunger_lo,
        "max_offset_exclusive": high_joint - plunger_hi,
        **flange_geometry,
    }


def sections(g, d, mesh, plunger_group):
    lo, lj, uj, hi = (d[k] for k in ("lower_face_z", "lower_joint_z", "upper_joint_z", "upper_face_z"))
    si, so, bore = (d[k] for k in ("shell_r_inner", "shell_r_outer", "lower_bore_r"))
    gi, go = d["guide_r_inner"], d["guide_r_outer"]
    bot, top = d["air_lower_z"], d["air_upper_z"]
    low, high = d["plunger_z_start"], d["plunger_z_end"]
    ci, co, cz1, cz2 = (d[k] for k in ("coil_r_inner", "coil_r_outer", "coil_z_start", "coil_z_end"))
    fi, fo, fz1, fz2 = (d[k] for k in ("former_r_inner", "former_r_outer", "former_z_start", "former_z_end"))
    pr, chamfer = g.plunger_diameter_mm / 2, g.plunger_chamfer_mm

    points = [
        (bore, lo, 2), (bore, lj, 2), (si, lj, 2), (si, uj, 2), (so, hi, 2), (so, lo, 2),
        (bore, uj, 4), (gi, lo, 4), (gi, uj, 4), (0, uj, 2),
        (0, low, plunger_group), (pr - chamfer, low, plunger_group),
        (pr - chamfer, high, plunger_group), (0, high, plunger_group),
        (pr, low + chamfer, plunger_group), (pr, high - chamfer, plunger_group),
        (0, hi, 2), (0, bot, 7), (g.air_radius, bot, 7), (g.air_radius, top, 7), (0, top, 7),
        (ci, cz1, 6), (co, cz1, 6), (co, cz2, 6), (ci, cz2, 6),
        (so, lj, 2), (so, uj, 2), (go, lo, 4), (go, lj, 4), (go, uj, 4),
        (fi, fz1, 10), (fo, fz1, 10), (fo, fz2, 10), (fi, fz2, 10),
    ]
    # These edge chains encode the topology shared by all dimension variants.
    segments = []
    def chain(group, indices, limit=None):
        segments.extend((i, j, -1 if limit is None else limit, group)
                        for i, j in zip(indices, indices[1:]))

    def shared(a, b):
        return min((v for v in (a, b) if v is not None), default=None)

    chain(2, [0, 1], shared(mesh.lower_flange_edge_mm, mesh.ring_edge_mm))
    chain(2, [1, 2, 25, 5, 0], mesh.lower_flange_edge_mm)
    ring = d.get("coil_end_flange")
    if ring is None:
        chain(2, [2, 3, 6], mesh.shell_edge_mm)
    else:
        z0, z1, inner = (ring[k] for k in ("z_start_mm", "z_end_mm", "r_inner_mm"))
        n = len(points)
        points.extend([(si, z0, 2), (si, z1, 2), (inner, z0, 9), (inner, z1, 9)])
        edge = shared(mesh.upper_flange_edge_mm, ring["thickness_mm"] / 2)
        # Reuse the two shell nodes. One shared edge separates shell and ring.
        chain(2, [2, n], mesh.shell_edge_mm)
        chain(2, [n, n + 1], shared(mesh.shell_edge_mm, edge))
        chain(2, [n + 1, 3, 6], mesh.shell_edge_mm)
        chain(9, [n, n + 2, n + 3, n + 1], edge)
    chain(2, [25, 26], mesh.shell_edge_mm)
    chain(2, [3, 26], mesh.upper_flange_edge_mm)
    chain(2, [4, 16, 9, 8, 29, 6], mesh.upper_flange_edge_mm)
    chain(2, [4, 26], mesh.upper_flange_edge_mm)
    chain(4, [7, 8], mesh.guide_edge_mm)
    chain(4, [7, 27], mesh.guide_edge_mm)
    chain(4, [28, 29], mesh.guide_edge_mm)
    chain(4, [27, 0], shared(mesh.lower_flange_edge_mm, mesh.ring_edge_mm))
    chain(4, [1, 28, 27], shared(mesh.guide_edge_mm, mesh.ring_edge_mm))
    chain(plunger_group, [10, 11, 14], mesh.plunger_end_edge_mm)
    chain(plunger_group, [14, 15], mesh.plunger_side_edge_mm)
    chain(plunger_group, [15, 12, 13], mesh.plunger_end_edge_mm)
    chain(plunger_group, [13, 10])
    chain(7, [10, 17])
    chain(7, [17, 18, 19, 20, 16], mesh.outer_air_boundary_mm)
    chain(7, [9, 13])
    chain(6, [21, 22, 23, 24, 21], mesh.coil_edge_mm)
    chain(10, [30, 31, 32, 33, 30], mesh.former_edge_mm)

    # The material slot order is defined by the Materials dataclass.
    id_by_role = {f.name: i for i, f in enumerate(fields(Materials), 1)}
    if ring is not None:
        id_by_role["coil_end_flange"] = len(id_by_role) + 1
    mid = lambda a, b: (a + b) / 2
    zc, z_coil, z_former = mid(lj, uj), mid(cz1, cz2), mid(fz1, fz2)
    labels = [
        (mid(so, g.air_radius), zc, "air", 0, 0, 1),
        (pr / 2, mid(low, high), "plunger", 0, plunger_group, 1),
        (mid(gi, go), zc, "guide", 0, 4, 1),
        (mid(bore, so), mid(lo, lj), "lower_flange", 0, 8, 1),
        # With the ring present this air remains connected via the positive
        # ring-to-former clearance. Keep its label safely below the ring.
        (mid(co, si), zc if ring is None else z_coil, "air", 0, 0, 1),
        (mid(ci, co), z_coil, "winding", 1, 6, d["total_turns"]),
        (mid(si, so), zc, "shell", 0, 2, 1),
        (so / 2, mid(uj, hi), "upper_flange", 0, 9, 1),
        (mid(go, bore), mid(lo, lj), "centering_ring", 0, 11, 1),
        (mid(fi, fo), z_former, "former", 0, 10, 1),
    ]
    if ring is not None:
        labels.append((mid(ring["r_inner_mm"], si), mid(ring["z_start_mm"], ring["z_end_mm"]),
                       "coil_end_flange", 0, 9, 1))
    if go == bore:
        # The guide directly fills the flange bore. Collapse the old ring
        # faces onto the common guide/flange boundary and omit its label.
        coincident = {27: 0, 28: 1, 29: 6}
        keep = [i for i in range(len(points)) if i not in coincident]
        index = {old: new for new, old in enumerate(keep)}
        unique = {}
        for a, b, limit, group in segments:
            a = index[coincident.get(a, a)]
            b = index[coincident.get(b, b)]
            if a == b:
                continue
            key = tuple(sorted((a, b)))
            if key not in unique:
                unique[key] = (a, b, limit, group)
            elif limit > 0:
                u, v, previous_limit, previous_group = unique[key]
                unique[key] = (u, v, limit if previous_limit < 0 else min(limit, previous_limit),
                               previous_group)
        points = [points[i] for i in keep]
        segments = list(unique.values())
        labels = [label for label in labels if label[2] != "centering_ring"]
    return points, segments, [(r, z, id_by_role[role], ci, gr, nt)
                              for r, z, role, ci, gr, nt in labels]


def read_material_blocks(path):
    data = path.read_text(encoding="utf-8-sig", errors="replace")
    blocks = {}
    for record in re.findall(r"<BeginBlock>.*?<EndBlock>", data, flags=re.DOTALL | re.IGNORECASE):
        found = re.search(r'<BlockName>\s*=\s*"([^"]+)"', record, flags=re.IGNORECASE)
        if found:
            blocks.setdefault(found.group(1), record)
    require(bool(blocks), f"No FEMM material records found in {path.name}.")
    return blocks


def material_definitions(g, materials, extra_library, coil_end_flange_material=None):
    bundled = ROOT / "Materials.txt"
    available = read_material_blocks(bundled)
    source = {name: bundled.name for name in available}
    if extra_library is not None:
        external = Path(extra_library)
        if not external.is_absolute():
            external = ROOT / external
        for name, record in read_material_blocks(external).items():
            available[name] = record
            source[name] = external.name

    resolved, blocks = {}, []
    choices = [(f.name, getattr(materials, f.name)) for f in fields(materials)]
    if coil_end_flange_material is not None:
        choices.append(("coil_end_flange", coil_end_flange_material))
    for role, choice in choices:
        require(isinstance(choice, MaterialChoice) and bool(choice.grade.strip()),
                f"Specify a physical grade and FEMM record for {role}.")
        name = choice.femm_material
        require(name in available, f"Unknown FEMM material for {role}: {name!r}.")
        alias = f"{role}: {name}"
        block = re.sub(r'<BlockName>\s*=\s*"[^"]+"', lambda _: f'<BlockName> = "{alias}"',
                       available[name], count=1, flags=re.IGNORECASE)
        if role == "winding":
            require(bool(re.search(r"<LamType>\s*=\s*3(?:\s|$)", block, re.IGNORECASE)),
                    "The winding FEMM material must be a magnet-wire record (LamType = 3).")
            block, count = re.subn(r"(<WireD>\s*=\s*)[+-]?[0-9.]+(?:[eE][+-]?\d+)?",
                                   lambda m: m[1] + number(g.wire_copper_diameter), block,
                                   count=1, flags=re.IGNORECASE)
            require(count == 1, "The winding FEMM material has no WireD parameter.")
            sigma = re.search(r"<Sigma>\s*=\s*([+-]?[0-9.]+(?:[eE][+-]?\d+)?)", block,
                              flags=re.IGNORECASE)
            strand = re.search(r"<NStrands>\s*=\s*(\d+)", block, flags=re.IGNORECASE)
            require(sigma is not None and math.isfinite(float(sigma[1])) and float(sigma[1]) > 0,
                    "The winding FEMM material must have positive electrical conductivity.")
            require(strand is not None and int(strand[1]) == 1,
                    "This winding calculation supports one strand per turn.")
        try:
            block.encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError(f"Use ASCII FEMM material names and data for {role}.") from exc
        resolved[role] = {**asdict(choice), "model_name": alias, "source_file": source[name],
                          "block_index": len(blocks) + 1}
        if role == "winding":
            resolved[role]["conductivity_MS_per_m"] = float(sigma[1])
            resolved[role]["bare_wire_diameter_mm"] = g.wire_copper_diameter
        blocks.append(block)
    return f"[BlockProps] = {len(blocks)}\n" + "\n".join(blocks) + "\n", resolved


def model_text(points, segments, labels, materials, circuit_name):
    header = """[Format] = 4.0
[Frequency] = 0
[Precision] = 1e-008
[MinAngle] = 30
[DoSmartMesh] = 1
[Depth] = 1
[LengthUnits] = millimeters
[ProblemType] = axisymmetric
[Coordinates] = cartesian
[ACSolver] = 0
[PrevType] = 0
[PrevSoln] = ""
[Comment] = "MOLOT axisymmetric Rev B. Generated by main.py."
[PointProps] = 0
[BdryProps] = 0
"""
    circuit = f"""[CircuitProps] = 1
<BeginCircuit>
<CircuitName> = "{circuit_name}"
<TotalAmps_re> = 2
<TotalAmps_im> = 0
<CircuitType> = 1
<EndCircuit>
"""
    out = [header + materials.strip() + "\n" + circuit.rstrip()]
    out.append(f"[NumPoints] = {len(points)}")
    out.extend(f"{number(r)}\t{number(z)}\t0\t{group}" for r, z, group in points)
    out.append(f"[NumSegments] = {len(segments)}")
    out.extend(f"{i}\t{j}\t{number(mesh)}\t0\t0\t{group}" for i, j, mesh, group in segments)
    out.extend(("[NumArcSegments] = 0", "[NumHoles] = 0", f"[NumBlockLabels] = {len(labels)}"))
    out.extend(f"{number(r)}\t{number(z)}\t{mat}\t-1\t{circ}\t0\t{group}\t{turns}\t0"
               for r, z, mat, circ, group, turns in labels)
    return "\n".join(out) + "\n"


def atomic_write(path, contents):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(contents)
            handle.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def build_geometry(config=None, output_dir=ROOT, *, materials=None, mesh=None,
                   extra_material_library=_USE_CONFIG, inputs=None):
    """Write a FEMM model and its paired, machine-readable Geometry.txt."""
    defaults = read_parameters() if inputs is None else inputs
    config = defaults.design if config is None else config
    materials = defaults.materials if materials is None else materials
    mesh = defaults.mesh if mesh is None else mesh
    if extra_material_library is _USE_CONFIG:
        extra_material_library = defaults.extra_material_library
    femm = defaults.femm
    flange = defaults.coil_end_flange
    d = derived(config, flange)
    mesh.validate()
    femm.validate()
    points, segments, labels = sections(config, d, mesh, femm.plunger_group)
    flange_material = flange.material_choice(materials.upper_flange) if flange.thickness_mm > 0 else None
    material_data, resolved = material_definitions(config, materials, extra_material_library, flange_material)
    d["estimated_resistance_20C_ohm"] = d["helical_wire_length_m"] / (
        resolved["winding"]["conductivity_MS_per_m"] * math.pi * config.wire_copper_diameter**2 / 4
    )
    model = model_text(points, segments, labels, material_data, femm.circuit).encode("ascii")
    hash_value = hashlib.sha256(model).hexdigest()

    out = Path(output_dir).resolve()
    (out / "models").mkdir(parents=True, exist_ok=True)
    relative_model = Path("models") / f"MOLOT_{hash_value[:16]}.fem"
    atomic_write(out / relative_model, model)
    manifest = {
        "schema_version": 1,
        "analysis": "Axisymmetric magnetostatics; no transient simulation",
        "units": {"length": "mm", "current": "A", "force": "N", "flux_linkage": "Wb-turn"},
        "model": {"file": relative_model.as_posix(), "sha256": hash_value},
        "solver_inputs": {"circuit": femm.circuit, "plunger_group": femm.plunger_group, "force_integral": 19,
                          "shift_min_exclusive_mm": d["min_offset_exclusive"],
                          "shift_max_exclusive_mm": d["max_offset_exclusive"],
                          "upper_gap_mesh": {
                              "refine_below_mm": mesh.upper_gap_refine_below_mm,
                              "mesh_mm": mesh.upper_gap_mesh_mm,
                              "cells_across": mesh.upper_gap_cells_across,
                              "flange_z_mm": d["upper_joint_z"],
                              "plunger_initial_z_mm": d["plunger_z_end"],
                              "face_r_mm": config.plunger_diameter_mm / 2 - config.plunger_chamfer_mm,
                              "bore_r_mm": d["guide_r_inner"],
                              "air_material": resolved["air"]["model_name"],
                              "plunger_end_edge_mm": mesh.plunger_end_edge_mm,
                              "upper_flange_edge_mm": mesh.upper_flange_edge_mm,
                              "guide_edge_mm": mesh.guide_edge_mm,
                          }},
        "plunger_travel_to_upper_flange_mm": d["max_offset_exclusive"],
        "plunger": {"diameter_mm": config.plunger_diameter_mm, "length_mm": config.plunger_length_mm,
                    "end_chamfer_mm": config.plunger_chamfer_mm, "end_chamfer_deg": 45},
        "design": asdict(config),
        "mesh": asdict(mesh),
        "derived": d,
        "geometry": {
            "point_fields": ["r_mm", "z_mm", "group"],
            "segment_fields": ["start_index", "end_index", "max_segment_mm", "group"],
            "block_label_fields": ["r_mm", "z_mm", "material_index", "circuit_index", "group", "turns"],
            "points": points, "segments": segments, "block_labels": labels,
        },
        "initial_plunger_position": {
            "reference": "x = 0; positive x moves toward the upper flange",
            "protrusion_below_lower_face_mm": config.plunger_initial_protrusion,
            "lower_end_z_mm": d["plunger_z_start"],
            "upper_end_z_mm": d["plunger_z_end"],
            "center_z_mm": (d["plunger_z_start"] + d["plunger_z_end"]) / 2,
        },
        "material_assignments": resolved,
        "material_definitions": material_data,
        "notes": ["Positive shift moves the plunger toward the solid upper flange.",
                  "Shift bounds prevent geometric overlap, not unsafe mechanical operation.",
                  "The former is a distinct FEMM region. Enamel and interlayer insulation set the winding geometry.",
                  "The winding is homogenized, not meshed turn-by-turn. Ground insulation is magnetically equivalent to air.",
                  "No mounting hardware, seam gaps, or as-built tolerances are represented."],
    }
    if flange.thickness_mm > 0:
        manifest["coil_end_flange"] = {**d["coil_end_flange"], **resolved["coil_end_flange"],
                                       "seat": "shell inner face; bore clears the GFRP former"}
    if inputs is not None:
        manifest["calculation"] = {**asdict(inputs.grid), "I_min_A": 0.0,
                                   "contact_gap_mm": inputs.contact_gap_mm}
        manifest["parameter_snapshot"] = {
            "filename": inputs.source_name,
            "text": inputs.source_text,
            "normalized_sha256": hashlib.sha256(inputs.source_text.encode("utf-8")).hexdigest(),
        }
    atomic_write(out / "Geometry.txt", (json.dumps(manifest, indent=2, allow_nan=False) + "\n").encode("ascii"))
    return out / relative_model


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--solve", nargs=2, type=float, metavar=("I_A", "X_MM"),
                      help="Run a single DC test instead of the grid sweep.")
    mode.add_argument("--geometry-only", action="store_true", help="Build the FEMM model without solving.")
    parser.add_argument("--workers", type=int, help="Override the configured parallel solver count.")
    parser.add_argument("--parameters", type=Path, metavar="FILE",
                        help="Read inputs from FILE instead of Parameters.txt next to main.py.")
    args = parser.parse_args()
    try:
        inputs = read_parameters(args.parameters)
    except (OSError, ValueError, configparser.Error) as exc:
        parser.error(str(exc))
    grid = inputs.grid if args.workers is None else MapGrid(
        I_max_A=inputs.grid.I_max_A, n_I=inputs.grid.n_I, n_x=inputs.grid.n_x,
        workers=args.workers)
    grid.coordinates(1.0)
    if args.workers is not None:
        from dataclasses import replace
        inputs = replace(inputs, grid=grid)
    model = build_geometry(inputs=inputs)
    print(f"Parameters: {inputs.source_name}")
    print(f"Model: {model.relative_to(ROOT)}")
    print("Geometry log: Geometry.txt")
    if inputs.coil_end_flange.thickness_mm > 0:
        flange = derived(inputs.design, inputs.coil_end_flange)["coil_end_flange"]
        print(f"Coil-end flange: {flange['thickness_mm']:g} mm, "
              f"ID {flange['id_mm']:g} mm, OD {flange['od_mm']:g} mm; "
              f"clearance to upper housing flange: {flange['upper_housing_clearance_mm']:g} mm.")
    if args.solve is not None:
        from Rapper import rapper
        force, linkage = rapper(*args.solve)
        print(f"Axial force: {force:.9g} N")
        print(f"Flux linkage: {linkage:.9g} Wb-turn")
    elif not args.geometry_only:
        folder = build_maps(grid, ROOT / "Geometry.txt", ROOT / "maps",
                            contact_gap_mm=inputs.contact_gap_mm)
        print(f"Map tables: {folder.relative_to(ROOT)}")
        print(f"Interactive surfaces: {(folder / 'Surfaces3D.html').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
