# Magnetic rapper: magnetostatic force, flux linkage and co-energy maps

**Detailed user manuals:** [English](User_Manual_EN.md) | [Русский](User_Manual_RU.md)

Standalone Python project for an axisymmetric gravity-impact magnetic rapper for electrostatic precipitators. It produces
force, flux-linkage and co-energy maps on one rectangular grid. It does not solve
motion, voltage-driven dynamics, hysteresis, or eddy currents.

## Set inputs in Parameters.txt

- The [geometry] section controls the shell, flanges, guide, removable GFRP former,
  clearances, winding length and position, layers and turns, bare wire
  and radial enamel thickness, the insulation under the first layer and each
  interlayer spacer. Dimensions use mm. The plunger diameter, length,
  initial protrusion and size of the two 45-degree chamfers are editable.
  The included examples use 60 mm, 407 mm and 5 mm, respectively.
- [femm] controls the winding's circuit name and the plunger group used
  for geometric motion and force extraction. The included examples use Coil and 3.
- The [material.*] sections control the physical grade and FEMM record independently for
  each part. Materials.txt supplies default records. Point
  extra_material_library to a FEMM-formatted file for additional records.
  Changing a physical grade label alone does not change the B-H curve.
- i_max_a, n_i and n_x are in [map]. The current range
  is [0, i_max_a]. Zero is always included, regardless of parity of n_i.
  n_i and n_x count points, including the sampled endpoints. Only nonnegative
  currents are solved. For reversible soft-magnetic materials without permanent
  magnets or hysteresis, force and co-energy are even in current; flux linkage
  is odd. Negative-current rows are not stored or solved.
- [mesh] controls the FEMM discretization, separate from n_i and n_x. Boundary
  lengths are in mm; None leaves those edges on automatic sizing. At shared
  edges the smaller specified limit wins. When the upper bore gap is 5 mm
  or less by default, the solver adds a local air subregion with no new
  boundary condition. Its mesh target is min(upper_gap_mesh_mm, actual gap /
  upper_gap_cells_across); this is a size target, not an exact element count.
  Set upper_gap_refine_below_mm to None to disable that local refinement.
  Mesh settings are saved in Geometry.txt. Compare both force and linkage at
  fixed test points with smaller mesh limits before trusting a full map.
- The displacement starts at zero, at the initial plunger position, and
  increases toward the upper flange. Contact travel is calculated from
  the flange's inner face minus the initial plunger upper face. FEMM
  stops contact_gap_mm short of contact to preserve the air gap (20 mm in the supplied parameters). Geometry.txt
  records the exact contact travel; MapRun.json records both endpoints.
  The exact-contact force is not computed, and the last point is not a
  validated contact-force result. Run a mesh study before near-contact use.

The default and both included examples use 251 current points (0–55 A) and 201 displacement points (0–620 mm), or 50,451 solves per map. Geometric upper contact is at 640 mm; the nominal dynamics working constraint is x < 600 mm. These are numerical modeling bounds, not hardware ratings. Check interpolation against independent FEMM points before using it in dynamics.

Edit Parameters.txt in a plain-text editor, then run the project normally.
Unknown or missing settings and malformed values are rejected. The file uses
INI sections and # comments. No external Python packages are required.
For multiple configurations, copy Parameters.txt and select the copy with
'RunMaps.cmd --parameters "Variant.txt"' (paths relative to the launch directory).
Without this option, the program looks for Parameters.txt next to main.py.
Add the new [femm] section and three plunger dimensions to older input files
before using them with this version. The current template includes all defaults.

### Optional coil-end flange

The optional [coil_end_flange] section is backward compatible: missing section
or thickness_mm = 0 preserves the original FEMM model and checkpoint identity.
A positive thickness adds an annulus above the winding while keeping the main
upper housing flange and plunger travel unchanged. The annulus seats against
the inside of the shell. Its bore clears the GFRP former's outside diameter.
The defaults are a 1.0 mm axial gap from the winding and a 0.20 mm radial
gap from the former, both editable in that section. The model rejects a
flange that does not fit strictly below the main housing cap or has no radial
width. Use femm_material = same_as_upper to inherit the current main upper
flange material, or name a record from Materials.txt or the extra library.
The optional grade is a documentation label, not a FEMM material model.

## Generate maps

### Quick start on Windows

1. Install [Python 3.10 or later](https://www.python.org/downloads/windows/) and [FEMM 4.2](https://www.femm.info/doku/doku.php?id=download). The reference maps used FEMM 4.2 x64 (21 April 2019 test build, [official archive](https://www.femm.info/doku/doku.php?id=files)), executable SHA-256 recorded in each MapRun.json. If FEMM reports VC90/MFC90 runtime errors, install the official [Visual C++ 2008 SP1 Redistributable](https://www.microsoft.com/en-us/download/details.aspx?id=26368) matching FEMM architecture. The Visual Studio IDE and pyFEMM are not required; see the detailed user manuals. FEMM is an independently installed prerequisite, not distributed with this project.
2. Extract the repository ZIP to a writable local directory (prefer an ASCII-only path, e.g. C:\RapperModel). FEMM also requires an ASCII-only temporary directory and executable path. If the Windows user profile contains non-ASCII characters, install FEMM into an ASCII-only directory and create a writable ASCII-only scratch directory (e.g. C:\RapperTemp); set TEMP and TMP for the Command Prompt session before starting.
3. Open Command Prompt in this folder (in PowerShell, use .\RunMaps.cmd). The script detects a standard FEMM installation, PATH, or FEMM_EXE. If needed set the path explicitly (adjust to your installation):

       set "FEMM_EXE=C:\femm42\bin\femm.exe"

   If the default temporary directory is not ASCII-only, use an existing writable scratch directory, for example:

       set "TEMP=C:\RapperTemp"
       set "TMP=C:\RapperTemp"

4. For a nine-point smoke test, make a local copy of Parameters.txt, name it Parameters_test.txt, and set n_i = 3 and n_x = 3 in [map], leaving the other settings unchanged:

       copy Parameters.txt Parameters_test.txt
       notepad Parameters_test.txt
       RunMaps.cmd --parameters Parameters_test.txt

   It creates three text tables and an interactive HTML viewer. Do not start with the full grid just to verify installation. The two full examples can take many hours or longer, depending on hardware.

5. To generate the default full-length map:

       RunMaps.cmd

   To generate the 500 mm coil map:

       RunMaps.cmd --parameters "maps\Coil 500 mm\Parameters.txt"

No Python packages or virtual environment are required. RunMaps.cmd --solve 10 100 runs a single point; RunMaps.cmd --geometry-only constructs the model. Use --workers 1 for serial processing. A separately installed xFEMM femmcli can also be selected with FEMM_EXE on Linux, but the reference calculations and smoke tests use Windows FEMM, not xFEMM.

### Included results

| Example | Winding length | Turns | Additional coil-end flange | Grid |
|---|---:|---:|---:|---:|
| Full coil length (Rev D) | 737.908 mm | 2,045 | None | 251 × 201 |
| Coil 500 mm (Rev E) | 498.306 mm | 1,656 | 20 mm | 251 × 201 |

Each example includes the exact parameter snapshot, a geometry manifest, FEMM model, map manifest, all three numerical tables, an independent HTML viewer and a model illustration. Both sets contain 50,451 points. No dynamics is calculated by this subproject. Generated maps are placed in timestamped folders, so the supplied examples are preserved.

Each sweep creates its run directory in maps before the first FEMM job, with three
tab-separated tables and Surfaces3D.html. Tables start with headers and get their
first solved row immediately, then refresh roughly every 30 seconds when new
points are available. Unsolved points are omitted, not filled with zero. The first two retain their original names and columns:

- Force.txt: I_A, x_mm, force_N
- FluxLinkage.txt: I_A, x_mm, flux_linkage_Wb_turn
- Coenergy.txt: I_A, x_mm, coenergy_J

The three tables contain identical coordinates in the same order. In each
point solve, the postprocessor evaluates magnetic field co-energy with FEMM
block integral 17 over all model regions after calculating axial force and
flux linkage. No second field solve is used. Co-energy is in joules.
MapRun.json records the method, grid, solver, file hashes, status and point count.
Use tables for downstream complete-grid calculations only when status is complete. Copies of
Parameters.txt, Geometry.txt and the FEMM model are saved alongside the tables.

The sweep commits each completed point to SQLite in maps/checkpoints.
Rerun with the same model, settings, solver and grid to recover completed
points and continue publishing in the same interrupted run folder. Signed-current grids have different checkpoint identities. Older two-output checkpoints cannot supply directly integrated
co-energy, so they are not reused or overwritten. Keep completed older maps
as-is. Live files and the checkpoint remain usable if final standalone HTML generation
fails. The ordinary launcher will retry publication on restart without re-solving saved points.

## Rotate the surfaces in 3D

Surfaces3D.html shows axial force, flux linkage and magnetic co-energy as
interactive 3D surfaces. Open in a WebGL-capable browser, drag to rotate,
and use the wheel to zoom. While a map is running, the live viewer uses SurfacesData.js
and assets/plotly.min.js, updates automatically, and leaves unsolved cells blank.
After completion the same filename is a standalone offline HTML; reopen it to use or
copy that final single file. Keep assets/plotly.min.js with the project.

To rebuild the view without running FEMM:

    python ViewMaps.py "maps/<run-folder>"

Older run folders with only Force.txt and FluxLinkage.txt still show the
two original surfaces. For the direct co-energy check at constant current,
compare the co-energy change between two positions with the force integral
over the same interval, using metres for displacement.

### Dependencies and provenance

Python uses its standard library only. Plotly.js 4.1.1 is included for offline rendering; see assets/LICENSE-plotly.txt. FEMM (and its Triangle and Lua components) has separate licensing terms; see [FEMM license](https://www.femm.info/doku/doku.php?id=license). Download FEMM independently from the official site. The project's own code is under the repository license; third-party components and material data retain their applicable attribution and terms.

Material curve reference: https://www.femm.info/doku/doku.php?id=SoftMagneticMaterials . Materials.txt contains the records used to build the reference models. The B–H values of 1006 Steel (plunger and lower flange), 1010 Steel (upper flange) and hot-rolled low-carbon steel (shell) match the corresponding FEMM magnetic library values (38, 38 and 33 points, respectively, up to text rounding). They are referenced numerical inputs, not experimentally measured production-material properties; no separate MIT authorship is claimed for those third-party data. The grade labels are model assumptions, not certified material specifications.

For a smoke test, compare the 3 × 3 output with the same coordinates (0, 27.5, 55 A; 0, 310, 620 mm) in the supplied full-length tables. The MapRun.json files list table and geometry hashes. The .gitattributes file preserves the exact bytes of the published examples on Windows Git checkouts. The code was tested on Windows using these same coordinates for both example configurations; results are model predictions, not experimental validation.
