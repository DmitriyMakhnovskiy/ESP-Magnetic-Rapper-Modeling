"""Run one magnetostatic solve using the active Geometry.txt."""

from hashlib import sha256
from functools import lru_cache
import json
from math import isfinite
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Lock


ROOT = Path(__file__).resolve().parent
BUNDLED_FEMM = ROOT / "tools" / "femm42" / "bin" / "femm.exe"
SOLVER_TIMEOUT_S = 120


def _active_model(geometry_path=None):
    geometry_path = ROOT / "Geometry.txt" if geometry_path is None else Path(geometry_path).resolve()
    folder = geometry_path.parent
    try:
        geometry = json.loads(geometry_path.read_text(encoding="ascii"))
        if geometry["schema_version"] != 1:
            raise ValueError("Unsupported geometry schema version.")
        entry = geometry["model"]
        relative = Path(entry["file"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("The model path in Geometry.txt must be relative.")
        path = (folder / relative).resolve()
        if not path.is_relative_to(folder):
            raise ValueError("The model must be inside the project directory.")
        model = path.read_bytes()
        if sha256(model).hexdigest() != entry["sha256"]:
            raise ValueError("The FEMM model does not match Geometry.txt. Run main.py again.")
        settings = geometry["solver_inputs"]
        return model, settings
    except FileNotFoundError as exc:
        raise FileNotFoundError("Geometry.txt or its FEMM model is missing. Run main.py first.") from exc
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid Geometry.txt. Run main.py again.") from exc


def _solver_executable():
    if os.name == "nt" and BUNDLED_FEMM.is_file():
        return BUNDLED_FEMM.resolve()
    value = os.environ.get("FEMM_EXE")
    if value:
        path = Path(value).expanduser()
        found = shutil.which(value)
        if path.is_file():
            return path.resolve()
        if found:
            return Path(found).resolve()
        raise FileNotFoundError("FEMM_EXE does not point to an executable file.")
    for executable in ("femm.exe", "femmcli"):
        found = shutil.which(executable)
        if found:
            return Path(found).resolve()
    if os.name == "nt":
        for root in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")),
                     Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")),
                     Path(os.environ.get("SystemDrive", "C:") + "\\")):
            candidate = root / "femm42" / "bin" / "femm.exe"
            if candidate.is_file():
                return candidate
    raise FileNotFoundError("Set FEMM_EXE to the path of femm.exe or the xFEMM femmcli executable.")


_RUNTIME_LOCK = Lock()


def _runtime_fingerprint(folder):
    """Identify all runtime files, not just femm.exe."""
    digest = sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(folder).as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


@lru_cache(maxsize=None)
def _cached_windows_runtime(executable):
    """Stage a versioned, reusable FEMM runtime outside synced and temp folders."""
    source = executable.parent
    version = _runtime_fingerprint(source)
    base = Path.home() / "AppData" / "Local" / "FINGO" / "FEMM_Runtime"
    if not str(base).isascii():
        raise RuntimeError("FEMM requires a local ASCII-only runtime path. "
                           "Use an ASCII-only FEMM installation.")
    base.mkdir(parents=True, exist_ok=True)
    target = base / version
    if not target.exists():
        # No solver is ever launched from the temporary staging directory.
        # Atomic publication avoids exposing incomplete copies to other processes.
        with tempfile.TemporaryDirectory(prefix=".stage-", dir=base) as staging:
            staged = Path(staging) / "bin"
            shutil.copytree(source, staged)
            if _runtime_fingerprint(staged) != version:
                raise RuntimeError("FEMM runtime changed during copying; retry.")
            try:
                staged.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
    if not target.is_dir() or _runtime_fingerprint(target) != version:
        raise RuntimeError("The cached FEMM runtime is incomplete or modified; "
                           "use a verified ASCII-only FEMM installation.")
    launch = target / executable.name
    if not launch.is_file():
        raise FileNotFoundError(launch)
    return launch


def _windows_launch_executable(executable):
    if os.name != "nt" or executable.stem.lower() == "femmcli" or str(executable).isascii():
        return executable
    # lru_cache alone may run a concurrent first call more than once.
    with _RUNTIME_LOCK:
        return _cached_windows_runtime(executable)


def _upper_gap_lua(settings, shift):
    gap = settings.get("upper_gap_mesh")
    if not gap or gap["refine_below_mm"] is None:
        return ""
    cap = gap["flange_z_mm"]
    tip = gap["plunger_initial_z_mm"] + shift
    width = cap - tip
    if not 0 < width <= gap["refine_below_mm"]:
        return ""

    h = min(gap["mesh_mm"], width / gap["cells_across"])
    r_face, r_bore = gap["face_r_mm"], gap["bore_r_mm"]
    middle_z = (tip + cap) / 2
    air_name = json.dumps(gap["air_material"], ensure_ascii=True)
    def edge_limit(name):
        limit = gap.get(name)
        return h if limit is None else min(h, limit)

    # Split off only the air directly above the tip; the added line has no BC.
    # The guide's inner edge is split at the new node. Keep existing groups.
    return f'''mi_addnode({r_bore:.17g},{tip:.17g})
mi_addsegment({r_face:.17g},{tip:.17g},{r_bore:.17g},{tip:.17g})
mi_addblocklabel({r_face/2:.17g},{middle_z:.17g})
mi_selectlabel({r_face/2:.17g},{middle_z:.17g})
mi_setblockprop({air_name},0,{h:.17g},"<None>",0,0,0)
mi_clearselected()
function gap_edge(r,z,size,group)
    mi_selectsegment(r,z)
    mi_setsegmentprop("<None>",size,0,0,group)
    mi_clearselected()
end
gap_edge({r_face/2:.17g},{tip:.17g},{edge_limit("plunger_end_edge_mm"):.17g},{int(settings["plunger_group"])})
gap_edge({r_bore/2:.17g},{cap:.17g},{edge_limit("upper_flange_edge_mm"):.17g},2)
gap_edge(0,{middle_z:.17g},{h:.17g},7)
gap_edge({r_bore:.17g},{middle_z:.17g},{edge_limit("guide_edge_mm"):.17g},4)
gap_edge({(r_face+r_bore)/2:.17g},{tip:.17g},{h:.17g},0)
'''


def _solve(model, settings, current, shift, *, executable=None, with_coenergy=False):
    executable = _solver_executable() if executable is None else executable
    cli = executable.stem.lower() == "femmcli"
    circuit = json.dumps(settings["circuit"], ensure_ascii=True)
    group = int(settings["plunger_group"])
    integral = int(settings["force_integral"])
    with tempfile.TemporaryDirectory(prefix="molot_") as temp:
        run = Path(temp)
        if os.name == "nt" and not cli and not str(run).isascii():
            raise RuntimeError("FEMM needs an ASCII-only temporary directory. "
                               "Set TEMP and TMP to an ASCII-only path.")
        launch = _windows_launch_executable(executable)
        args = [str(launch), "--lua-script=solve.lua"] if cli else [
            str(launch), "-windowhide", "-lua-script=solve.lua"
        ]
        (run / "model.fem").write_bytes(model)
        coenergy_lua = ("mo_clearblock()\nmo_groupselectblock()\n"
                        "coenergy=mo_blockintegral(17)\n") if with_coenergy else ""
        extra = '," ",coenergy' if with_coenergy else ""
        lua = f'''open("model.fem")
mi_modifycircprop({circuit},1,{current:.17g})
if {shift:.17g} ~= 0 then
    mi_selectgroup({group})
    mi_movetranslate(0,{shift:.17g},4)
    mi_clearselected()
end
{_upper_gap_lua(settings, shift)}mi_analyze(1)
mi_loadsolution()
i,v,linkage=mo_getcircuitproperties({circuit})
mo_groupselectblock({group})
force=mo_blockintegral({integral})
{coenergy_lua}f=openfile("result.txt","w")
write(f,i," ",force," ",linkage{extra})
closefile(f)
mo_close()
mi_close()
'''
        if not cli:
            lua += "quit()\n"
        (run / "solve.lua").write_text(lua, encoding="ascii")
        try:
            proc = subprocess.run(args, cwd=run, timeout=SOLVER_TIMEOUT_S, capture_output=True,
                                  text=True, errors="replace", check=False)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"FEMM did not complete within {SOLVER_TIMEOUT_S} seconds.") from exc
        result = run / "result.txt"
        if proc.returncode or not result.is_file():
            detail = (proc.stderr + "\n" + proc.stdout).strip()[-1600:]
            raise RuntimeError(f"FEMM did not return a solution (exit {proc.returncode}). {detail}".strip())
        try:
            solved_I, *values = map(float, result.read_text(encoding="ascii").split())
            if len(values) != (3 if with_coenergy else 2):
                raise ValueError("Unexpected result field count.")
        except ValueError as exc:
            raise RuntimeError("FEMM returned an invalid result.") from exc
        if not all(isfinite(v) for v in (solved_I, *values)):
            raise RuntimeError("FEMM returned a non-finite result.")
        if abs(solved_I - current) > 1e-9 * max(1.0, abs(current)):
            raise RuntimeError("The returned current does not match the requested current.")
        return tuple(values)


def rapper(I, x):
    """Return (axial force in N, flux linkage in Wb-turn) for I in A and x in mm."""
    current, shift = float(I), float(x)
    if not isfinite(current) or not isfinite(shift):
        raise ValueError("Current and axial displacement must be finite.")
    model, settings = _active_model()
    low = settings["shift_min_exclusive_mm"]
    high = settings["shift_max_exclusive_mm"]
    if not low < shift < high:
        raise ValueError(f"Axial displacement must lie in ({low:g}, {high:g}) mm.")
    return _solve(model, settings, current, shift)
