"""Live, restartable publication of FEMM checkpoint snapshots."""

from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import hashlib
from html import escape
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import quote

TABLES = (
    ("Force.txt", "force_N"),
    ("FluxLinkage.txt", "flux_linkage_Wb_turn"),
    ("Coenergy.txt", "coenergy_J"),
)
SNAPSHOT_INTERVAL_S = 30


@contextmanager
def publication_lock(checkpoint):
    """One writer per checkpoint, with an OS lock released even on a crash."""
    with checkpoint.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("This map checkpoint is already in use.") from exc
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("This map checkpoint is already in use.") from exc
        yield


def atomic_bytes(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".live_", delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.close()  # Windows cannot replace an open named temporary file.
            os.replace(temp, path)
        finally:
            handle.close()
            with suppress(FileNotFoundError):
                temp.unlink()


def write_json(path, value):
    atomic_bytes(path, (json.dumps(value, indent=2, allow_nan=False) + "\n").encode("ascii"))


def _viewer(runtime):
    return r"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>MOLOT | Live magnetostatic maps</title>
<style>body{font:16px system-ui;color:#172838;max-width:1100px;margin:1.5rem auto;padding:0 1rem}
#status{padding:.75rem;background:#eef4fa;font-weight:600}.panel{min-height:120px}</style>
<h1>MOLOT | Live magnetostatic maps</h1>
<p id="status">Waiting for the first checkpoint snapshot…</p>
<p>Automatically refreshes from saved points. Blank cells are not solved values.
Reopen this file after completion for the standalone 3D surfaces.</p>
<div id="force" class="panel"></div><div id="flux" class="panel"></div><div id="coenergy" class="panel"></div>
<script src="__PLOTLY__"></script>
<script>
const statusLine = document.getElementById("status");
const kinds = [
  ["force","Axial force","Force (N)","Viridis"],
  ["flux","Flux linkage","Flux linkage (Wb-turn)","RdBu"],
  ["coenergy","Magnetic co-energy","Co-energy (J)","Cividis"]
];
let lastRevision = "", failures = 0;
function render(d) {
  failures = 0;
  if (d.revision === lastRevision) return;
  lastRevision = d.revision;
  statusLine.textContent = d.status + " — " + d.points + " / " + d.total + " points saved";
  if (!d.points) return;
  if (!window.Plotly) {
    statusLine.textContent += " — Plotly runtime unavailable; tables are still saved.";
    return;
  }
  kinds.forEach(([id,title,unit,color],k) => {
    const z=d.grids[k], traces=[{type:"surface",x:d.currents,y:d.shifts,z,connectgaps:false,
      colorscale:color,showscale:false,name:title}];
    if(d.points<=1000 || d.points<=Math.max(d.currents.length,d.shifts.length)) {
      const px=[],py=[],pz=[];
      z.forEach((row,j)=>row.forEach((v,i)=>{if(v!==null){px.push(d.currents[i]);py.push(d.shifts[j]);pz.push(v);}}));
      traces.push({type:"scatter3d",mode:"markers",x:px,y:py,z:pz,
        marker:{size:2,color:"#305d81"},name:"Solved FEMM points",showlegend:false});
    }
    const layout={height:530,title:{text:title},margin:{l:10,r:10,t:50,b:10},
      uirevision:"live-molot",scene:{aspectmode:"cube",
      xaxis:{title:{text:"Current (A)"},range:[0,d.currents.at(-1)]},
      yaxis:{title:{text:"Shift (mm)"},range:[0,d.shifts.at(-1)]},zaxis:{title:{text:unit}}}};
    Plotly.react(id,traces,layout,{responsive:true,displaylogo:false});
  });
}
function refresh() {
  const script=document.createElement("script");
  script.src="SurfacesData.js?v="+Date.now();
  script.onload=()=>{script.remove(); const d=window.molotSnapshot;
    if(d) render(d);
    if(!d || d.status!=="complete") setTimeout(refresh,10000);
  };
  script.onerror=()=>{script.remove();
    if(++failures>=2) statusLine.textContent="Snapshot not available yet. Retrying…";
    setTimeout(refresh,10000);
  };
  document.head.appendChild(script);
}
refresh();
</script></html>
""".replace("__PLOTLY__", escape(runtime, quote=True))


class LiveRun:
    """Expose committed rows only. MapRun.json is the last file of each snapshot."""

    def __init__(self, db, root, manifest, geometry, geometry_bytes, model):
        root = Path(root)
        token = manifest["geometry_sha256"]
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS publications (geometry TEXT PRIMARY KEY, folder TEXT NOT NULL)")
            record = db.execute("SELECT folder FROM publications WHERE geometry = ?", (token,)).fetchone()
            prior = root / record[0] if record and Path(record[0]).name == record[0] and record[0].startswith("map_") else None
            previous = {}
            if prior is not None and prior.is_dir():
                try:
                    previous = json.loads((prior / "MapRun.json").read_text(encoding="ascii"))
                except (OSError, ValueError):
                    pass
            if (prior is not None and prior.is_dir()
                    and previous.get("geometry_sha256", token) == token
                    and previous.get("status", "running") != "complete"):
                self.folder = prior
                created = previous.get("created_at_utc")
            else:
                now = datetime.now(timezone.utc)
                self.folder = root / now.strftime("map_%Y%m%dT%H%M%S_%fZ")
                self.folder.mkdir()
                created = now.isoformat()
                db.execute("INSERT OR REPLACE INTO publications VALUES (?, ?)", (token, self.folder.name))
        self.base = dict(manifest, created_at_utc=created or datetime.now(timezone.utc).isoformat())
        self.currents = manifest["coordinates"]["I_A"]
        self.shifts = manifest["coordinates"]["x_mm"]
        self.total = len(self.currents) * len(self.shifts)
        self.model_path = self.folder / geometry["model"]["file"]
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_bytes(self.model_path, model)
        atomic_bytes(self.folder / "Geometry.txt", geometry_bytes)
        if "parameter_snapshot" in geometry:
            atomic_bytes(self.folder / "Parameters.txt", geometry["parameter_snapshot"]["text"].encode("utf-8"))
        runtime = Path(__file__).resolve().parent / "assets" / "plotly.min.js"
        try:
            runtime_url = quote(Path(os.path.relpath(runtime, self.folder)).as_posix(), safe="/")
        except ValueError:  # Windows drive letters differ.
            runtime_url = runtime.as_uri()
        atomic_bytes(self.folder / "Surfaces3D.html", _viewer(runtime_url).encode("utf-8"))

    def snapshot(self, rows, status, *, diagnostics=None, render_final=None):
        hashes = {}
        nx = len(self.shifts)
        grids = [[[None] * len(self.currents) for _ in self.shifts] for _ in TABLES]
        for offset, (name, title) in enumerate(TABLES):
            lines = [f"I_A\tx_mm\t{title}\n"]
            for row in rows:
                idx = row[0]
                i, x = divmod(idx, nx)
                value = row[offset + 1]
                grids[offset][x][i] = value
                lines.append("\t".join(format(v, ".17g") for v in (self.currents[i], self.shifts[x], value)) + "\n")
            data = "".join(lines).encode("ascii")
            atomic_bytes(self.folder / name, data)
            hashes[name] = hashlib.sha256(data).hexdigest()
        if render_final is not None:
            render_final(self.folder)
        updated = datetime.now(timezone.utc).isoformat()
        payload = dict(currents=self.currents, shifts=self.shifts, grids=grids,
                       points=len(rows), total=self.total, revision=updated, status=status)
        data = "window.molotSnapshot = " + json.dumps(payload, allow_nan=False, separators=(",", ":")) + ";\n"
        atomic_bytes(self.folder / "SurfacesData.js", data.encode("ascii"))
        write_json(self.folder / "MapRun.json",
                   dict(self.base, updated_at_utc=updated, status=status,
                        completed_points=len(rows), total_points=self.total,
                        table_sha256=hashes, diagnostics=diagnostics))

