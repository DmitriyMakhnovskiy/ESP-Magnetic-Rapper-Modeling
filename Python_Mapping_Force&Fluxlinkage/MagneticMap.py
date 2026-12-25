"""Build reusable force, flux-linkage and co-energy grids from the current FEMM model."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from time import monotonic, sleep

from LiveMaps import LiveRun, SNAPSHOT_INTERVAL_S, publication_lock
from Rapper import _active_model, _solve, _solver_executable
from ViewMaps import export_surfaces

# A zero air gap would require a different contact topology and force method.
# This gap is numerical only; it is not a manufacturing clearance.
CONTACT_GAP_MM = 0.1
# Three total attempts per point; each launches an isolated FEMM process.
MAX_POINT_ATTEMPTS = 3


@dataclass(frozen=True)
class MapGrid:
    """Use point counts on [0, I_max_A], including both endpoints."""

    I_max_A: float = 20.0
    n_I: int = 9
    n_x: int = 9
    workers: int = 2

    def coordinates(self, x_max_mm):
        for name, value in (("I_max_A", self.I_max_A), ("x_max_mm", x_max_mm)):
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(value) or value <= 0):
                raise ValueError(f"{name} must be positive and finite.")
        for name, minimum in (("n_I", 3), ("n_x", 2), ("workers", 1)):
            value = getattr(self, name)
            if type(value) is not int or value < minimum:
                raise ValueError(f"{name} must be an integer >= {minimum}.")
        currents = [
            self.I_max_A * (k / (self.n_I - 1))
            for k in range(self.n_I)
        ]
        shifts = [x_max_mm * (j / (self.n_x - 1)) for j in range(self.n_x)]
        if len(set(currents)) != self.n_I or len(set(shifts)) != self.n_x:
            raise ValueError("The requested point counts exceed floating-point coordinate resolution.")
        return currents, shifts


def _diagnostics(currents, shifts, results):
    values = {(I, x): (F, lam, w) for I, x, F, lam, w in results}
    d_lambda = min(
        (values[b, x][1] - values[a, x][1]) / (b - a)
        for x in shifts for a, b in zip(currents, currents[1:])
    )
    return {
        "min_adjacent_delta_lambda_over_delta_I_H": d_lambda,
        "max_abs_zero_current_force_N": max(abs(values[0.0, x][0]) for x in shifts),
        "max_abs_zero_current_flux_Wb_turn": max(abs(values[0.0, x][1]) for x in shifts),
        "max_abs_zero_current_coenergy_J": max(abs(values[0.0, x][2]) for x in shifts),
    }


def build_maps(grid, geometry_path, output_root, progress=None, *, contact_gap_mm=None):
    """Publish a live map from checkpointed points, then finalize it in place."""
    if progress is None:
        def progress(message):
            print(message, flush=True)
    geometry_path = Path(geometry_path)
    geometry_bytes = geometry_path.read_bytes()
    model, settings = _active_model(geometry_path)
    geometry = json.loads(geometry_bytes)
    if geometry["model"]["sha256"] != hashlib.sha256(model).hexdigest():
        raise ValueError("Geometry changed while preparing the sweep; regenerate and retry.")
    lo, hi = (settings[n] for n in ("shift_min_exclusive_mm", "shift_max_exclusive_mm"))
    contact_gap_mm = CONTACT_GAP_MM if contact_gap_mm is None else contact_gap_mm
    if not math.isfinite(contact_gap_mm) or contact_gap_mm <= 0:
        raise ValueError("Contact gap must be positive and finite.")
    x_max_mm = hi - contact_gap_mm
    if not lo < 0 < x_max_mm < hi:
        raise ValueError("The model has insufficient travel for the near-contact FEMM grid.")
    currents, shifts = grid.coordinates(x_max_mm)
    progress(f"Upper flange contact: x = {hi:g} mm; last FEMM point: x = {x_max_mm:g} mm.")
    exe = _solver_executable()
    exe_sha256 = hashlib.sha256(exe.read_bytes()).hexdigest()
    jobs = [(I, x) for I in currents for x in shifts]

    def solve(pair):
        I, x = pair
        try:
            force, flux, coenergy = _solve(model, settings, I, x, executable=exe, with_coenergy=True)
            if not all(math.isfinite(v) for v in (force, flux, coenergy)):
                raise ValueError("Non-finite point result.")
        except Exception as exc:
            raise RuntimeError(f"Map solve failed at I = {I} A, x = {x} mm: {exc}") from exc
        return I, x, force, flux, coenergy

    output_root = Path(output_root).resolve()
    checkpoint_dir = output_root / "checkpoints"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    identity = {
        "format": "direct-femm-coenergy-v1",
        "model": geometry["model"]["sha256"], "settings": settings,
        "solver": exe.name, "solver_sha256": exe_sha256,
        "point_code_sha256": hashlib.sha256(Path(__file__).with_name("Rapper.py").read_bytes()).hexdigest(),
        "currents": currents, "shifts": shifts,
    }
    key = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":"))
                         .encode("ascii")).hexdigest()
    checkpoint = checkpoint_dir / f"coenergy_{key}.sqlite3"
    failure_log = checkpoint.with_suffix(".errors.log")
    info = {
        "analysis": "Axisymmetric magnetostatics; no eddy currents or hysteresis",
        "geometry_sha256": hashlib.sha256(geometry_bytes).hexdigest(),
        "model_sha256": hashlib.sha256(model).hexdigest(),
        "solver_executable": exe.name,
        "solver_executable_sha256": exe_sha256,
        "grid": {**asdict(grid), "I_min_A": 0.0, "x_max_mm": x_max_mm},
        "current_domain": "nonnegative; negative current not solved",
        "travel": {"contact_x_mm": hi, "last_sample_x_mm": x_max_mm,
                   "numerical_air_gap_mm": contact_gap_mm},
        "coordinates": {"I_A": currents, "x_mm": shifts},
        "row_order": "current ascending, then relative axial displacement ascending",
        "coenergy_source": "FEMM magnetic field co-energy integral (17), all regions",
        "checkpoint": str(checkpoint.relative_to(output_root)),
    }
    t0 = monotonic()
    with publication_lock(checkpoint), closing(sqlite3.connect(checkpoint, timeout=30)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS points (idx INTEGER PRIMARY KEY, "
                   "force REAL NOT NULL, flux REAL NOT NULL, coenergy REAL NOT NULL)")
        db.commit()
        saved = {idx for idx, in db.execute("SELECT idx FROM points")}
        if any(not 0 <= idx < len(jobs) for idx in saved):
            raise ValueError(f"Invalid checkpoint index in {checkpoint.name}.")
        done_count = len(saved)
        progress(f"Solving {len(jobs)} magnetostatic points ({grid.n_I} x {grid.n_x}); "
                 f"{done_count}/{len(jobs)} recovered.")
        live = LiveRun(db, output_root, info, geometry, geometry_bytes, model)

        def rows_from_checkpoint():
            return db.execute(
                "SELECT idx, force, flux, coenergy FROM points ORDER BY idx"
            ).fetchall()

        def interim(status="running"):
            try:
                live.snapshot(rows_from_checkpoint(), status)
            except OSError as exc:
                progress(f"Could not update the live files (checkpoint kept): {exc}")

        # Publish headers, progress and an openable viewer before scheduling any FEMM job.
        for attempt in range(1, MAX_POINT_ATTEMPTS + 1):
            try:
                live.snapshot(rows_from_checkpoint(), "running")
                break
            except OSError as exc:
                progress(f"Initial publication attempt {attempt}/{MAX_POINT_ATTEMPTS}: {exc}")
                if attempt == MAX_POINT_ATTEMPTS:
                    raise
                sleep(attempt)
        progress(f"Live map files: {live.folder}")
        last_snapshot = monotonic()
        todo = ((idx, pair) for idx, pair in enumerate(jobs) if idx not in saved)
        with ThreadPoolExecutor(max_workers=grid.workers) as pool:
            pending = {}

            def schedule():
                item = next(todo, None)
                if item is not None:
                    idx, pair = item
                    pending[pool.submit(solve, pair)] = (idx, 1)

            for _ in range(min(grid.workers, len(jobs) - done_count)):
                schedule()
            error = None
            try:
                while pending:
                    completed, _ = wait(pending, return_when=FIRST_COMPLETED)
                    # Drain in-flight solves after an exhausted retry; checkpoint every success.
                    free_slots = 0
                    retries = []
                    for future in completed:
                        idx, attempt = pending.pop(future)
                        try:
                            I, x, force, flux, coenergy = future.result()
                        except Exception as exc:
                            I, x = jobs[idx]
                            message = (f"Point {idx}: I={I:g} A, x={x:g} mm; "
                                       f"attempt {attempt}/{MAX_POINT_ATTEMPTS} failed: {exc}")
                            try:
                                with failure_log.open("a", encoding="utf-8") as log:
                                    log.write(f"{datetime.now(timezone.utc).isoformat()} {message}\n")
                            except OSError as log_error:
                                progress(f"Could not write error log: {log_error}")
                            progress(message)
                            if attempt < MAX_POINT_ATTEMPTS:
                                retries.append((idx, attempt + 1))
                            else:
                                error = error or exc
                            continue
                        for write_attempt in range(1, MAX_POINT_ATTEMPTS + 1):
                            try:
                                with db:
                                    db.execute("INSERT OR IGNORE INTO points VALUES (?, ?, ?, ?)",
                                               (idx, force, flux, coenergy))
                                break
                            except sqlite3.OperationalError as exc:
                                progress(f"Checkpoint write attempt {write_attempt}/{MAX_POINT_ATTEMPTS}: {exc}")
                                if write_attempt == MAX_POINT_ATTEMPTS:
                                    raise
                                sleep(write_attempt)
                        done_count += 1
                        free_slots += 1
                        progress(f"Completed {done_count}/{len(jobs)} "
                                 f"({100 * done_count / len(jobs):.1f}%): I={I:g} A, "
                                 f"x={x:g} mm; elapsed {monotonic() - t0:.1f} s.")
                    now = monotonic()
                    if (done_count < len(jobs) and free_slots and
                            (done_count == free_slots or now - last_snapshot >= SNAPSHOT_INTERVAL_S)):
                        interim()
                        last_snapshot = now
                    if error is None:
                        for idx, attempt in retries:
                            pending[pool.submit(solve, jobs[idx])] = (idx, attempt)
                        for _ in range(free_slots):
                            schedule()
                if error is not None:
                    progress(f"Stopped: {done_count}/{len(jobs)} points saved; "
                             f"restart to resume. Error log: {failure_log}")
                    raise error
            except BaseException:
                for future in pending:
                    future.cancel()
                interim("interrupted")
                raise
        rows = rows_from_checkpoint()
        if [r[0] for r in rows] != list(range(len(jobs))):
            interim("interrupted")
            raise RuntimeError("Checkpoint does not cover the complete grid.")
        results = [(*jobs[idx], force, flux, coenergy) for idx, force, flux, coenergy in rows]
        diagnostics = _diagnostics(currents, shifts, results)
        if diagnostics["min_adjacent_delta_lambda_over_delta_I_H"] <= 0:
            progress("Warning: lambda is not strictly increasing with I on this grid.")

        # Full tables remain usable even when the final standalone HTML temporarily fails.
        try:
            live.snapshot(rows, "finalizing", diagnostics=diagnostics)
        except OSError as exc:
            progress(f"Could not publish the final preview (checkpoint kept): {exc}")
        for attempt in range(1, MAX_POINT_ATTEMPTS + 1):
            try:
                live.snapshot(rows, "complete", diagnostics=diagnostics, render_final=export_surfaces)
                break
            except OSError as exc:
                progress(f"Final publication attempt {attempt}/{MAX_POINT_ATTEMPTS}: {exc}")
                if attempt == MAX_POINT_ATTEMPTS:
                    raise
                sleep(attempt)
        progress(f"Text tables and interactive surfaces saved: {live.folder}")
        return live.folder
