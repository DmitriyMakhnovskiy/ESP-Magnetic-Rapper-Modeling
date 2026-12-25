"""Export the saved text tables as rotatable, fully offline 3D surfaces."""

import argparse
import csv
import json
import math
import os
import tempfile
from pathlib import Path


def read_grid(path, value_column):
    values = {}
    with path.open(newline="", encoding="ascii") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames != ["I_A", "x_mm", value_column]:
            raise ValueError(f"Unexpected columns in {path.name}.")
        for r in reader:
            point = float(r["I_A"]), float(r["x_mm"])
            value = float(r[value_column])
            if point in values or not all(math.isfinite(v) for v in (*point, value)):
                raise ValueError(f"Invalid or duplicate row in {path.name}: {r}")
            values[point] = value
    currents = sorted({i for i, _ in values})
    shifts = sorted({x for _, x in values})
    if not currents or not shifts or len(values) != len(currents) * len(shifts):
        raise ValueError(f"{path.name} does not contain a complete rectangular grid.")
    return currents, shifts, [[values[i, x] for i in currents] for x in shifts]


def export_surfaces(folder):
    folder = Path(folder)
    f_i, f_x, force = read_grid(folder / "Force.txt", "force_N")
    l_i, l_x, flux = read_grid(folder / "FluxLinkage.txt", "flux_linkage_Wb_turn")
    if (f_i, f_x) != (l_i, l_x):
        raise ValueError("Force and flux tables do not cover the same points.")
    runtime = (Path(__file__).resolve().parent / "assets" / "plotly.min.js").read_text(encoding="utf-8")
    surfaces = [
        ("force", "Axial force", "Force (N)", force, "Viridis"),
        ("flux", "Flux linkage", "Flux linkage (Wb-turn)", flux, "RdBu"),
    ]
    coenergy_path = folder / "Coenergy.txt"
    if coenergy_path.exists():
        c_i, c_x, coenergy = read_grid(coenergy_path, "coenergy_J")
        if (f_i, f_x) != (c_i, c_x):
            raise ValueError("Co-energy table does not cover the same points as force and flux linkage.")
        surfaces.append(("coenergy", "Magnetic co-energy", "Co-energy (J)", coenergy, "Cividis"))
    panels = []
    for panel_id, title, unit, z, colorscale in surfaces:
        trace = {
            "type": "surface", "name": title, "x": f_i, "y": f_x, "z": z,
            "colorscale": colorscale, "showscale": False,
            "hovertemplate": f"Current: %{{x:.4g}} A<br>Shift: %{{y:.6g}} mm<br>{unit}: %{{z:.5g}}<extra></extra>",
        }
        if title == "Flux linkage":
            limit = max(abs(value) for row in z for value in row) or 1
            trace.update(cmin=-limit, cmax=limit)
        layout = {
            "title": {"text": title}, "height": 590,
            "font": {"family": "system-ui, sans-serif", "color": "#172838"},
            "margin": {"l": 12, "r": 12, "t": 64, "b": 12},
            "scene": {
                "xaxis": {"title": {"text": "Current (A)"}},
                "yaxis": {"title": {"text": "Shift (mm)"}},
                "zaxis": {"title": {"text": unit}},
                "camera": {"eye": {"x": 1.46, "y": 1.52, "z": 1.12}},
                "dragmode": "orbit", "aspectmode": "cube",
            },
        }
        panels.append({"id": panel_id, "trace": trace, "layout": layout})
    payload = json.dumps(panels, allow_nan=False, separators=(",", ":"))
    out = folder / "Surfaces3D.html"
    divs = "".join(f'<div class="plot" id="{panel_id}"></div>' for panel_id, *_ in surfaces)
    page = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>MOLOT | Magnetostatic maps</title>
<style>
body{font:16px system-ui,sans-serif;color:#172838;margin:24px}
h1{margin-bottom:6px}
p{margin-top:0}
.plots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
@media(max-width:900px){.plots{grid-template-columns:minmax(0,1fr)}}
.plot{min-width:0}
.plot:last-child:nth-child(3){grid-column:1/-1;width:min(100%,800px);justify-self:center}
</style></head><body>
<h1>MOLOT | Magnetostatic maps</h1><p>Drag to rotate; scroll to zoom. Hover to inspect values.</p>
<div class="plots">""" + divs + """</div>
<script>""" + runtime + """</script>
<script id="map-data" type="application/json">""" + payload + """</script>
<script>
const panels = JSON.parse(document.getElementById("map-data").textContent);
panels.forEach(panel => Plotly.newPlot(panel.id, [panel.trace], panel.layout,
    {responsive: true, scrollZoom: true, displaylogo: false}));
</script></body></html>
"""
    with tempfile.TemporaryDirectory(dir=folder, prefix=".surface_") as tmp:
        draft = Path(tmp) / out.name
        draft.write_text(page, encoding="utf-8")
        os.replace(draft, out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map_folder", type=Path)
    args = parser.parse_args()
    print(export_surfaces(args.map_folder))


if __name__ == "__main__":
    main()
