# User manual: magnetostatic force, flux linkage and co-energy mapping

**ESP-Magnetic-Rapper-Modeling / Python_Mapping_Force&Fluxlinkage**

[Русская версия](User_Manual_RU.md) · [Project overview](README.md)

## 1. Purpose, model and workflow

This module builds a two-dimensional axisymmetric finite-element model of a gravity-impact electromagnetic rapper for electrostatic precipitators (ESPs). The magnetic circuit has a steel shell, lower and solid upper flanges, a nonmagnetic guide, a GFRP coil former, a homogenized round-wire winding and a free steel plunger. A supplementary annular magnetic flange can be placed above a shortened winding.

The calculation is **magnetostatic**, with nonlinear single-valued B–H curves; FEMM frequency = 0. For prescribed current I and axial displacement x it produces:
- axial force F(I,x) [N], positive upward toward the upper housing flange, negative downward;
- coil flux linkage λ(I,x) [Wb-turn];
- magnetic co-energy W′(I,x) [J].

The coordinate x=0 is the prescribed initial plunger position, not the geometric origin z=0. The project builds the mesh/model anew for each sampled position/current through automated FEMM calls. It does not solve the voltage-driven current, trajectory, impact, coil thermal response, eddy currents, hysteresis, mechanical friction or dust removal. The interactive 3D graphs show surfaces in the variable space (I,x), **not a three-dimensional finite-element solution**. The two examples illustrate the method and are not an optimization or experimental validation.

Workflow: configure `Parameters.txt` and material records → `main.py` generates model + geometry → `MagneticMap.py` schedules grid → `Rapper.py` runs one FEMM solution per point → `LiveMaps.py` stores/reports progress → `ViewMaps.py` builds offline HTML.

## 2. Download and install (Windows)

### 2.1 Get the project

1. Open [the repository](https://github.com/DmitriyMakhnovskiy/ESP-Magnetic-Rapper-Modeling), select **Code → Download ZIP**, then extract the complete archive with Explorer (do not launch from inside ZIP). Alternatively use Git and clone the repository.
2. Locate the folder `Python_Mapping_Force&Fluxlinkage`. Use a writable local location, not Program Files. Prefer an ASCII-only path outside a cloud-synced folder, e.g. `C:\RapperModel\Python_Mapping_Force&Fluxlinkage`. Keep file and subfolder names unchanged. The ampersand in the folder name is legitimate; quote paths in commands.
3. The supplied example maps are data products and can be inspected immediately (open the HTML or read the tables), even without Python or FEMM. To calculate new maps, install both applications.

### 2.2 Python

Download standard 64-bit Python 3.10 or newer for Windows from [Python.org](https://www.python.org/downloads/windows/). Enable the Python launcher and/or ensure Python is on PATH. Open Command Prompt (Win+R → type `cmd` → Enter):

~~~bat
py -3 --version
~~~

If the launcher is not installed, test `python --version`. RunMaps.cmd prefers `py -3` and falls back to `python` only if py.exe is absent. Confirm Python 3.10+. The validated Windows reference smoke tests used Python 3.14.6/3.14.7. The code supports Python 3.10 syntax and uses the standard library, so **no virtual environment, pip install, NumPy, SciPy, pyFEMM or pywin32 is required** by this module.

### 2.3 FEMM 4.2: separate installation

[FEMM official Download page](https://www.femm.info/doku/doku.php?id=Download) lists installers. For direct reference reproducibility, the supplied maps used the **x64 FEMM 4.2 test build dated 21 April 2019**. The [official archive](https://www.femm.info/doku/doku.php?id=files) offers `femm42bin_x64_21Apr2019.exe` and the 32-bit variant. The current distribution is also suitable for testing, but a different FEMM/mesh version may change numerical values; do not expect identical hashes unless the same solver and inputs are used.

- Choose x64 for the reference on 64-bit Windows. Download from the official site; use the vendor's provided checksums when available.
- Run the installer and select its normal complete installation, for example `C:\femm42` or `C:\Program Files\femm42`. Keep its `bin` folder intact, including `femm.exe`, `fkn.exe`, `triangle.exe` and library/script files; do not copy just the main .exe.
- Launch FEMM from Start or its executable once and confirm the main window opens normally. For example:

~~~bat
"C:\femm42\bin\femm.exe"
~~~

- Close the FEMM GUI after this check. The Python program starts and closes its own processes. It needs no manual FEMM model preparation.
- FEMM and its components are separately licensed, and the installer and executable files are intentionally not included in this repository. See [FEMM licence](https://www.femm.info/doku/doku.php?id=license).

### 2.4 Visual C++ 2008 runtime, not the Visual Studio IDE

The tested x64 copies of femm.exe, fkn.exe and triangle.exe were inspected: they import Visual C++ 9.0 runtime components (MSVCR90.dll, and for the GUI MFC90.dll/MSVCP90.dll; embedded VC90 CRT/MFC references). This is why an older PC may have required a Visual Studio 2008-related install.

If FEMM already opens and its solver runs, **do not reinstall a runtime unnecessarily**. If it fails with a missing MSVCR90/MFC90 DLL, SideBySide/configuration error, or immediately exits, consult [FEMM FAQ question 19](https://www.femm.info/doku/doku.php?id=faq) and install the official [Microsoft Visual C++ 2008 SP1 Redistributable MFC Security Update, KB2538243](https://www.microsoft.com/en-us/download/details.aspx?id=26368). Select `vcredist_x64.exe` for the x64 FEMM binary; `vcredist_x86.exe` for 32-bit FEMM, even on a 64-bit Windows system. Do not choose IA64 for an ordinary x64 PC. Full Visual Studio 2008, the C++ compiler, IDE and source build are not needed to run the supplied FEMM binary. The redistributable is a legacy, out-of-support runtime; use the official Microsoft package only, and follow your organization's software policies. A modern 2015–2026 v14 package does not replace VC90. Restart if the official installer requests it, then test FEMM again. See [Microsoft runtime version information](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

### 2.5 How Python locates and communicates with FEMM

The program checks the following (in order):
1. Windows optional local path `tools\femm42\bin\femm.exe` inside the project (not supplied or required).
2. Environment variable `FEMM_EXE`, as a file path or command resolvable on PATH.
3. `femm.exe` or `femmcli` on PATH.
4. Standard Windows install locations: FEMM's `femm42\bin\femm.exe` under Program Files, Program Files (x86), or the system drive root.

For a different installation set the variable **in the same Command Prompt** before running:

~~~bat
set "FEMM_EXE=C:\Program Files\femm42\bin\femm.exe"
~~~

PowerShell equivalent:

~~~powershell
$env:FEMM_EXE = 'C:\Program Files\femm42\bin\femm.exe'
~~~

Use your real path. No modification to Python code or copying FEMM into the project is necessary. A variable set for one terminal applies to that terminal and its child processes. If the file is missing, the program raises a clear FEMM_EXE error. In PowerShell, inspect the executable checksum (example):

~~~powershell
Get-FileHash -Algorithm SHA256 'C:\femm42\bin\femm.exe'
~~~

Reference executable SHA-256: `5e83cf0899cabae2017868ddcce338e3ba4ac25d1bf8e511eac77eda2bc92a21`. This is the executable digest, not the installer digest.

**Communication method.** The standard Python module `subprocess` starts native FEMM with `-windowhide -lua-script=solve.lua`. Python writes an ASCII model and Lua script in a distinct temporary working directory for each point. The Lua commands set circuit current, move the plunger group, refine the upper air gap if required, analyze, load solution, extract circuit flux linkage and weighted-stress axial force (block integral 19), and for maps integrate co-energy (block integral 17) across all blocks. The script writes a simple `result.txt`, closes FEMM; Python parses and validates the return. The project uses embedded Lua, not COM. Official [FEMM FAQ command-line scripting](https://www.femm.info/doku/doku.php?id=faq) explains the Lua command-line options. The separately available [pyFEMM](https://www.femm.info/doku/doku.php?id=pyfemm) uses a Windows ActiveX interface via win32com, but it is **not used in this implementation**.

FEMM's native Windows scripts require an ASCII-only temporary path. If your Windows user name or TEMP contains non-Latin characters, create a writable ASCII-only folder such as `C:\RapperTemp` (with the permissions allowed on your computer), install FEMM at an ASCII path and set:

~~~bat
set "TEMP=C:\RapperTemp"
set "TMP=C:\RapperTemp"
~~~

Each point has independent scratch files that are cleaned when its temporary directory closes. For a non-ASCII executable path, the revised launcher can cache a verified runtime once under a stable ASCII user-local location, not create a new executable path for each point. If the user profile is non-ASCII, use an ASCII FEMM installation instead of relying on this cache. For sustained runs prefer local storage over synchronization directories. No protected Windows service or security settings need alteration.

Linux: the program recognizes an explicitly supplied xFEMM femmcli path with the CLI switch. The tested reference is Windows native FEMM; Linux support and bitwise equivalence have not been independently verified.

## 3. Folder structure

~~~text
Python_Mapping_Force&Fluxlinkage/
  README.md, User_Manual_EN.md, User_Manual_RU.md
  Parameters.txt                    default configuration (Rev D)
  Materials.txt                     selected FEMM material records
  RunMaps.cmd                       Windows launcher
  main.py                           input validation, geometry/model generation
  Rapper.py                         point FEMM interface
  MagneticMap.py                    map grid, scheduling, checkpoint
  LiveMaps.py                       atomic output snapshots and viewer
  ViewMaps.py                       final offline Plotly visualisation
  assets/plotly.min.js              offline JavaScript library and its licence
  maps/Full coil length/            Rev D published example
  maps/Coil 500 mm/                 Rev E published example
~~~

Each example has its exact Parameters snapshot, Geometry manifest, model, three maps, MapRun manifest, self-contained Surfaces3D.html and an illustration. Root `Geometry.txt` and `models/`, `maps/checkpoints/` and timestamped `maps/map_.../` are generated at execution time; there is no need to create them by hand. The supplied examples are preserved. The repository does not contain local Python environments or generated checkpoints. .gitignore excludes ordinary runtime products, and .gitattributes preserves exact bytes of published examples.

## 4. First run and all command options

In Command Prompt navigate to the extracted project:

~~~bat
cd /d "C:\RapperModel\Python_Mapping_Force&Fluxlinkage"
RunMaps.cmd --help
copy Parameters.txt Parameters_test.txt
notepad Parameters_test.txt
~~~

In the copy, change only the two settings in [map] to n_i = 3 and n_x = 3. Save and close Notepad, then run:

~~~bat
RunMaps.cmd --parameters Parameters_test.txt
~~~

Parameters_test.txt is a local test file you create yourself, not supplied in the repository. In PowerShell use `Set-Location -LiteralPath 'C:\RapperModel\Python_Mapping_Force&Fluxlinkage'` and copy the configuration with `Copy-Item -LiteralPath Parameters.txt -Destination Parameters_test.txt`; edit the two grid counts, then run `.\RunMaps.cmd --parameters Parameters_test.txt`. Keep the terminal open to read progress and errors.

The quick test solves 9 points at I=0,27.5,55 A and x=0,310,620 mm. It should print a completed grid and output paths. Typical execution took around 40–60 seconds on a tested PC, but depends on hardware. At I=27.5 A, x=310 mm the full-length reference is F≈−274.079288 N, λ≈6.81707371 Wb-turn, W′≈134.587205 J; compare the same nodes with `maps/Full coil length`. Different build or rounding may introduce differences. At zero current, the reference has zero force, flux linkage and co-energy. If the test fails, troubleshoot before starting a full run.

| Command (Command Prompt) | Function |
|---|---|
| `RunMaps.cmd` | Read root Parameters.txt and compute its complete grid. |
| `RunMaps.cmd --parameters "Variant.txt"` | Select an alternative input, relative to current working directory or absolute. |
| `RunMaps.cmd --parameters "maps\Coil 500 mm\Parameters.txt"` | Compute the short-coil example as a new run. |
| `RunMaps.cmd --geometry-only` | Create geometry manifest and FEMM model, no field solve. |
| `RunMaps.cmd --solve 10 100` | Compute one point, 10 A and x=100 mm; print force and flux linkage (not a full map or co-energy table). |
| `RunMaps.cmd --workers 1` | Override parallel workers, leaving configured grid unchanged; useful for troubleshooting. |
| `py -3 main.py --parameters Parameters_test.txt` | Equivalent direct entry point, without .cmd wrapper. |
| `py -3 ViewMaps.py "maps\Coil 500 mm"` | Rebuild standalone HTML from already-computed complete tables. |

The reference full grid is 50,451 solves per configuration: many hours or several days depending on hardware. Do not run both full examples merely to install or check the project. Pause other heavy computations, allow sufficient disk space and keep the computer awake. Start with a small grid and 1–2 workers.

## 5. Configure Parameters.txt

This plain UTF-8 INI file is the user-facing input. Edit a copy with Notepad or a code editor. Keep the same section and key names (case and exact material names matter); numbers use a decimal **point**, not decimal comma. A comma separates individual interlayer thicknesses. Text after # is a comment. The parser rejects missing/unknown keys and sections, malformed numbers, nonpositive or incompatible geometry, and reserved FEMM groups. A BOM is accepted; no eval of Python code. All geometry and mesh lengths are in mm unless explicitly stated. `[coil_end_flange]` is optional; if present, thickness_mm is required and other keys use defaults.

| Section | Key | Rev D | Meaning and constraint |
|---|---|---|---|
| `[map]` | `i_max_a` | 55.0 A | Maximum sampled positive current; finite and >0. |
| `[map]` | `n_i` | 251 | Number of current nodes, including 0 and Imax; integer ≥3. |
| `[map]` | `n_x` | 201 | Number of displacement nodes, including both endpoints; integer ≥2. |
| `[map]` | `map_workers` | 2 | Number of simultaneous independent FEMM jobs; integer ≥1. Begin with 1–2. |
| `[map]` | `contact_gap_mm` | 20.0 | Residual distance to the geometric upper contact at the final map node; >0 and smaller than free travel. |
| `[femm]` | `circuit` | Coil | Series circuit name, ASCII letters, digits, spaces, underscore or hyphen. |
| `[femm]` | `plunger_group` | 3 | Integer 1–32767, not a stationary group (2, 4, 6, 7, 8, 9, 10, 11). |
| `[geometry]` | `assembly_lower_z` | 623.0 | Axial coordinate of outside lower flange face; datum, not physical thickness. |
| `[geometry]` | `shell_od` | 159.0 | Outer diameter of the magnetic shell. |
| `[geometry]` | `shell_wall` | 8.0 | Radial thickness of shell. |
| `[geometry]` | `shell_length` | 742.0 | Distance between inner faces of lower and upper housing flanges. |
| `[geometry]` | `lower_flange_thickness` | 16.0 | Axial thickness of lower housing flange. |
| `[geometry]` | `upper_flange_thickness` | 20.0 | Axial thickness of solid upper housing flange. |
| `[geometry]` | `lower_flange_bore` | 68.0 | Diameter of lower flange bore; not smaller than guide outside diameter. |
| `[geometry]` | `guide_od` | 68.0 | Outside diameter of stainless guide. |
| `[geometry]` | `guide_wall` | 3.2 | Radial wall thickness; guide ID = guide_od − 2 guide_wall. |
| `[geometry]` | `former_wall` | 1.30 | Radial wall of GFRP coil former. |
| `[geometry]` | `former_radial_clearance` | 0.20 | Radial assembly clearance between guide and former per side. |
| `[geometry]` | `former_lower_offset` | 1.0 | Axial distance from lower flange inside face to former start. |
| `[geometry]` | `former_length` | 740.0 | Axial former length; fits strictly inside housing. |
| `[geometry]` | `coil_lower_offset` | 2.0 | Axial distance from lower flange inside face to winding start. |
| `[geometry]` | `coil_length` | 737.908 | Occupied winding length, not shell length. Rev E: 498.306. |
| `[geometry]` | `ground_insulation` | 0.50 | Radial insulation underneath first layer. |
| `[geometry]` | `interlayer_insulation` | 0.125, 0.125, 0.125, 0.125 | Comma-separated thicknesses; exactly layers−1 values, nonnegative; blank for one layer. |
| `[geometry]` | `wire_copper_diameter` | 1.60 | Bare round copper diameter, excludes enamel. Rev E: 1.40. |
| `[geometry]` | `wire_enamel_radial_thickness` | 0.054 | Radial enamel thickness per side. Rev E: 0.053. |
| `[geometry]` | `layers` | 5 | Positive integer; Rev E: 6. |
| `[geometry]` | `turns_per_layer` | 409 | Integer ≥2, identical for each layer. Rev E: 276. |
| `[geometry]` | `plunger_diameter_mm` | 60.0 | Plunger OD, strictly smaller than guide ID. |
| `[geometry]` | `plunger_length_mm` | 407.0 | Total tip-to-tip plunger length. |
| `[geometry]` | `plunger_chamfer_mm` | 5.0 | Leg of each 45° end chamfer, smaller than radius and half-length. |
| `[geometry]` | `plunger_initial_protrusion` | 289.0 | Length protruding below lower outside flange face at x=0; insertion = plunger length − protrusion. |
| `[geometry]` | `air_radius` | 550.0 | Radial extent of computational air domain; greater than shell radius. |
| `[geometry]` | `air_lower_margin` | 623.0 | Air domain extent below lower outside flange face. |
| `[geometry]` | `air_upper_margin` | 350.0 | Air domain extent above upper outside flange face. |
| `[coil_end_flange]` | `thickness_mm` | 0.0 | Zero: absent. Positive: additional steel annulus above winding. Rev E: 20. |
| `[coil_end_flange]` | `femm_material` | same_as_upper | Inherit upper flange data or exact material record name. |
| `[coil_end_flange]` | `grade` | (blank) | Optional documentation label, inherits upper grade if applicable. |
| `[coil_end_flange]` | `axial_clearance_mm` | 1.0 | Positive gap from winding upper end to added flange lower face. |
| `[coil_end_flange]` | `former_radial_clearance_mm` | 0.20 | Positive radial gap from former outside radius to added flange bore. |
| `[mesh]` | `coil_edge_mm` | 4.0 | Homogenized winding edge. |
| `[mesh]` | `former_edge_mm` | 6.0 | GFRP former edge. |
| `[mesh]` | `guide_edge_mm` | 3.0 | Guide tube edge. |
| `[mesh]` | `ring_edge_mm` | 2.0 | Centering ring / associated shared edge. |
| `[mesh]` | `shell_edge_mm` | 6.0 | Magnetic shell edge. |
| `[mesh]` | `lower_flange_edge_mm` | 3.0 | Lower housing flange edge. |
| `[mesh]` | `upper_flange_edge_mm` | 3.0 | Upper housing flange edge before local refinement. |
| `[mesh]` | `plunger_side_edge_mm` | 4.0 | Long plunger side. |
| `[mesh]` | `plunger_end_edge_mm` | 1.0 | Plunger end and chamfer edges. |
| `[mesh]` | `outer_air_boundary_mm` | None | Outer domain edge, automatic when None. |
| `[mesh]` | `upper_gap_refine_below_mm` | 10.0 | Activate local refinement at gap ≤ threshold; None disables it. |
| `[mesh]` | `upper_gap_mesh_mm` | 0.20 | Positive local upper-gap edge-size target. |
| `[mesh]` | `upper_gap_cells_across` | 4 | Positive integer used to cap target by gap divided by this value; not exact cell count. |
| `[material_library]` | `extra_material_library` | None | Optional FEMM-formatted library file; absolute path or relative to chosen Parameters file. |

### 5.1 Derived geometry and winding

For clarity, the computational model uses:
- Shell inner radius = shell_od/2 − shell_wall.
- Guide inner radius = guide_od/2 − guide_wall, plunger radial clearance = guide inner radius − plunger_diameter_mm/2. Reference: 61.6 mm guide ID, 60 mm plunger and 0.8 mm clearance.
- Former inner radius = guide OD/2 + former_radial_clearance; former outer radius adds former_wall. Winding inner radius = former outer radius + ground_insulation.
- Enamelled wire outside diameter d_e = wire_copper_diameter + 2 wire_enamel_radial_thickness. Radial winding thickness = layers × d_e + sum(interlayer_insulation).
- Total turns N = layers × turns_per_layer. This model takes the physical occupied axial envelope from coil_length, and uses effective pitch h_eff = coil_length / turns_per_layer for helix-length calculation and the basic nonoverlap check. It is not a turn-by-turn mesh. If using a winding calculator with end-to-end length b=d_e+(n−1)h, its h need not exactly equal h_eff. Keep b, actual count and wire diameter consistent; do not enter a separate pitch key.
- Each layer center radius r_k is used to estimate helical length L_wire = n × sum(sqrt((2πr_k)^2 + h_eff^2)) / 1000 m. R_est = L_wire /(σ × πd_c²/4), with σ in MS/m and d_c in mm; the label "20C" assumes the selected conductivity at that temperature. This is a winding-only estimate, excludes leads/contact resistance, and is not a measured value.
- The initial upper plunger face is z_lower_face − protrusion + plunger_length; upper contact x_contact = z_inner_upper_flange − z_initial_tip. For both examples: protrusion 289 mm, insertion 118 mm, x_contact=640 mm. The map ends at x_max=x_contact−contact_gap_mm=620 mm. The separate dynamics working limit <600 mm is not enforced by this mapper as a motion constraint.

Validation requires strict radial and axial fit: plunger inside guide, guide fits bore, former and winding inside shell, winding strictly inside former length, upper plunger face below upper flange, initial lower plunger above computational bottom. With the additional annulus on, its bottom is winding top + axial gap; its top must lie strictly below upper housing flange and its inner radius must clear the former and remain below shell inner radius. Thickness=0 omits the ring. The annulus does not remove or move the upper housing flange.

### 5.2 Two configurations and changing them

| Parameter | Rev D full length | Rev E short |
|---|---:|---:|
| Occupied winding length, mm | 737.908 | 498.306 |
| Copper diameter / radial enamel, mm | 1.60 / 0.054 | 1.40 / 0.053 |
| Layers × turns | 5 × 409 | 6 × 276 |
| Total turns | 2045 | 1656 |
| Actual winding OD, mm (model) | 90.08 | 91.322 |
| Estimated wire length, m | 520.659 | 424.850 |
| Estimated R at stated conductivity, Ω | 4.46464 | 4.75830 |
| Additional flange thickness, mm | 0 | 20 |
| Additional flange ID/OD, mm | absent | 71.4 / 143 |
| Map | 251 × 201 | 251 × 201 |

Copy one Parameters file to a working variant rather than edit the published example. For a shortened winding, edit coil_length, layers, turns_per_layer, bare/enamel diameters, insulation list and flange together; do not assume one parameter represents all changes. Use the repository's companion solenoid calculators for physical winding design, then transfer the resulting dimensions and turns. Review the generated Geometry.txt and view the FEMM model after `--geometry-only`. First solve a few points and inspect mesh/results. Do not use the supplied design figures as manufacturing specifications.

### 5.3 Grid, FEMM mesh and accuracy

The map grid concerns the sampled independent variables, not the magnetic-field element size:
I_k = k I_max/(n_i−1), x_j = j x_max/(n_x−1), all endpoints included. For the reference ΔI=0.22 A, Δx=3.1 mm. n_i and n_x govern interpolation resolution and runtime. Mesh parameters are positive edge-size targets; None enables FEMM automatic sizing for optional fields. The shared edge adopts the smaller applicable limit. Local refinement activates only when the upper gap is at or below the configured threshold, and uses min(upper_gap_mesh_mm, gap/upper_gap_cells_across). In the current 20-mm final gap and 10-mm threshold, the local rule is not activated. Near-contact force needs its own mesh convergence study; exact contact is not calculated.

For new geometries/materials, compare F, λ and W′ on representative nodes at low, moderate and high current, including saturating conditions. Refine the FEMM mesh and enlarge the outer air domain independently; only then refine the sampled I,x grid. FEMM numerical convergence and smoother plots do not alone prove physical validity. Treat zero-current symmetry, nonnegative differential flux slope and co-energy consistency as checks, not experimental proof.

## 6. Configure Materials.txt

This file uses FEMM's text material record format, not INI. An ordinary single block starts with <BeginBlock>, has a quoted <BlockName>, material properties, <BHPoints>, the stated number of following tabulated B H pairs (B in T first, H in A/m second), and closes with <EndBlock>. The [BlockProps] header describes the count of records (8 supplied; role assignments can reuse a record). Keep ASCII for names/fields, decimal points and exact opening/closing tags, the declared number of B–H rows, and physically reasonable positive conductivity/permeability where appropriate. The parser reads complete blocks by their BlockName; do not rely on duplicate names (within a file the first block is used).

| Field | Meaning |
|---|---|
| `BlockName` | Exact ASCII material-record name, quoted. |
| `Mu_x, Mu_y` | Relative permeabilities for the linear material formulation; nonlinear B–H records supply the magnetic curve. |
| `H_c, H_cAngle` | Coercive field (A/m) and orientation angle (deg); zero for these non-permanent-magnet examples. |
| `J_re, J_im` | Applied volumetric current density components (MA/m²); normally zero here, since current is imposed through the circuit. |
| `Sigma` | Conductivity in MS/m. Used in the estimated winding resistance; eddy currents are not solved at frequency 0. |
| `d_lam, LamFill, LamType` | Lamination thickness (mm), fill fraction and FEMM material type. LamType=3 selects magnet wire; 0 is ordinary bulk material. |
| `Phi_h, Phi_hx, Phi_hy` | FEMM AC hysteresis phase lag fields (degrees); retained records do not make the present magnetostatic calculation a hysteresis model. |
| `NStrands, WireD` | Strands per turn and bare diameter (mm). This program requires NStrands=1 for winding and overwrites WireD from geometry. |
| `BHPoints` | Number of following numeric pairs, B (T) then H (A/m). Zero means no tabulated nonlinear curve. |

Illustrative linear-air record (not a new steel curve):

~~~text
<BeginBlock>
  <BlockName> = "Example Air"
  <Mu_x> = 1
  <Mu_y> = 1
  <H_c> = 0
  <H_cAngle> = 0
  <J_re> = 0
  <J_im> = 0
  <Sigma> = 0
  <d_lam> = 0
  <Phi_h> = 0
  <Phi_hx> = 0
  <Phi_hy> = 0
  <LamType> = 0
  <LamFill> = 1
  <NStrands> = 0
  <WireD> = 0
  <BHPoints> = 0
<EndBlock>
~~~

For a nonlinear soft-magnetic material, insert the validated measured or referenced curve with a correct <BHPoints> count and strictly sensible increasing field and induction samples, including the origin for the reversible unmagnetized example. Use the existing FEMM model format or export a record through FEMM Properties → Materials Library; do not invent data or convert H to oersted accidentally. FEMM interpolates tabulated curves and may extrapolate in saturation; include the relevant field range and check the result.

### 6.1 Roles and material assignments

Each [material.role] section in Parameters.txt has two mandatory values:
- grade = physical material specification / engineering annotation; changing this text alone **does not** change the FEMM constitutive law.
- femm_material = exact name in the available material blocks; the parser uses this to embed the actual properties, renaming the block for that physical role in the generated model.

| Section | `femm_material` | Model assignment |
|---|---|---|
| `[material.air]` | `Air` | Air |
| `[material.winding]` | `Cu 1.50mm - PET-200-2` | Round enamelled copper |
| `[material.guide]` | `316 Stainless Steel` | AISI 316 guide |
| `[material.plunger]` | `1006 Steel [Plunger]` | AISI 1006, 38 B–H points |
| `[material.shell]` | `Hot rolled low-carbon steel [Shell]` | Proxy, hot rolled low-carbon steel, 33 B–H points |
| `[material.lower_flange]` | `1006 Steel [Lower flange]` | AISI 1006, 38 B–H points |
| `[material.upper_flange]` | `1010 Steel [Upper flange]` | AISI 1010, 38 B–H points |
| `[material.former]` | `GFRP winding former` | GFRP |
| `[material.centering_ring]` | `316 Stainless Steel` | Required even if ring absent |

When the additional flange is enabled, its material is selected by [coil_end_flange] femm_material and grade. same_as_upper uses the main upper flange record. The default Cu template name mentions 1.50 mm, but code substitutes the actual bare diameter from the chosen geometry. It requires LamType=3, positive Sigma and NStrands=1; multi-strand/rectangular-wire construction is not modeled by this geometry code.

### 6.2 Add or change a material without modifying the default library

1. Keep the supplied Materials.txt unchanged if reproducing the examples. Copy a FEMM-format material library to a separate file, e.g. MyMaterials.dat, containing the desired record with a unique ASCII name. FEMM's default magnetic matlib.dat is in its installation bin folder.
2. In a copy of Parameters.txt set:

~~~ini
[material_library]
extra_material_library = MyMaterials.dat

[material.plunger]
grade = My independently characterised steel
femm_material = MySteelCurve
~~~

Keep all other sections and keys. Use an existing complete record called MySteelCurve, not an invented example curve. The extra library is read relative to the selected Parameters file (or use an absolute path); it overrides bundled records with an identical name. For portability use a relative path and include the extra file in your private experiment folder. The default Materials.txt is always read from the project root. Geometry.txt records the actual material definitions, assigned role and source filename. The resulting model hash changes when physical data change; the old checkpoint is not reused for the new model.

### 6.3 Material-data provenance

The numeric B–H values in the example 1006 Steel (plunger/lower flange, 38 points each), 1010 Steel (upper flange, 38 points) and hot-rolled low-carbon steel (shell, 33 points) match the corresponding FEMM magnetic material-library entries, allowing for text-rounding differences. They are **reference inputs, not measured production-component properties**. The shell's actual procurement grade is unspecified. See FEMM [soft magnetic material reference and conductivity sources](https://www.femm.info/doku/doku.php?id=SoftMagneticMaterials), including historical curves and underlying references. Embedded model and manifest records reproduce the selected numerical inputs; the project does not redistribute the whole FEMM material database or binaries. Original Python code is covered by the repository's MIT notice; third-party material data and software retain their applicable rights and attribution, not a newly claimed MIT copyright. FEMM and bundled Triangle/Lua have their independent licensing terms, and Plotly.js 4.1.1 is included under its own MIT notice in assets/LICENSE-plotly.txt.

## 7. Results, checkpoint and 3D surfaces

A sweep creates `maps/map_YYYYMMDDTHHMMSS_ffffffZ/` before the first FEMM point. The suffix uses UTC. The active directory path is printed in the terminal. Each point is committed to SQLite, the first solved row is published promptly, then snapshots are refreshed approximately every 30 seconds when points are available. Unsolved points are omitted, not written as zeros.

| File | Data and purpose |
|---|---|
| `Force.txt` | Tab-separated header I_A, x_mm, force_N. Positive F increases x. |
| `FluxLinkage.txt` | I_A, x_mm, flux_linkage_Wb_turn; total winding flux linkage, not flux per turn. |
| `Coenergy.txt` | I_A, x_mm, coenergy_J; FEMM magnetic field co-energy integral 17 across model regions. |
| `MapRun.json` | Grid, arrays of coordinates, status and point counts, timestamps, solver/model/geometry SHA-256, completed table hashes, numerical diagnostics and checkpoint reference. |
| `Parameters.txt` | Snapshot of input settings for this run. |
| `Geometry.txt` | JSON-formatted manifest (despite .txt extension): input snapshot, derived dimensions, r/z nodes, segments/labels/groups, materials, mesh, solver inputs and model SHA-256. Root copy reflects last generated geometry. |
| `models/MOLOT_<hash>.fem` | Generated initial-position FEMM model. Open in FEMM when inspecting geometry. File name identifies content; full model checksum is in manifest. |
| `SurfacesData.js` | Live snapshot of numerical surfaces; needed during active live visualization. |
| `Surfaces3D.html` | Live viewer while running; fully self-contained offline HTML on completion. |
| `maps/checkpoints/coenergy_<key>.sqlite3` | Local recovery database, not shipped for example maps. Associated .lock and possible .errors.log are runtime products. |

### 7.1 Restart or finish rendering

If a long sweep is interrupted, keep its checkpoint and run directory. Start the same command with unchanged model, solver, settings, point-code version and coordinate grid. It recovers committed points and, for the interrupted run, resumes publication in the same directory. A previously completed sweep can republish into a new timestamped directory with all points recovered and no new solve. Do not rename an old checkpoint to disguise a changed model. Changes in material data/geometry, map grid or solver and point-code identity create another key. Do not run overlapping instances of the same checkpoint or edit configuration while running; for independent cases use distinct project copies to avoid racing shared root Geometry.txt. FEMM point solver timeout is 120 s with up to three attempts; errors are recorded. If final HTML creation fails, the numerical checkpoint and complete tables remain; rerun with the same inputs or regenerate HTML from complete tables.

### 7.2 Viewing and downstream use

Double-click Surfaces3D.html. Use a desktop browser with WebGL support, drag to rotate and scroll to zoom. The live view depends on the relative assets folder and SurfacesData.js; keep the project structure during a calculation. On completion the HTML contains Plotly and the numeric arrays and can be copied on its own. If GitHub shows source instead of running HTML, download the file and open locally. ViewMaps.py rebuilds an offline view from a complete rectangular Force and FluxLinkage grid, plus Coenergy when present; it checks that coordinate arrays agree. It cannot fill missing points.

Use text tables in a downstream dynamics solver only when MapRun.json says status=complete, completed_points=total_points, all three tables share identical coordinates, and hashes match when reproducibility matters. They are ordered current ascending then x ascending. To check hash values in PowerShell:

~~~powershell
Get-FileHash -Algorithm SHA256 '.\maps\Full coil length\Force.txt'
Get-FileHash -Algorithm SHA256 '.\maps\Full coil length\FluxLinkage.txt'
Get-FileHash -Algorithm SHA256 '.\maps\Full coil length\Coenergy.txt'
~~~

Compare to MapRun.json table_sha256. The repository preserves LF/byte identity for complete example tables and FEMM models. Archive ZIP bytes can change even when extracted files are identical; compare extracted file hashes at a pinned commit.

For reversible soft magnetic material without permanent magnets, force and co-energy are even in current, flux linkage is odd. Positive-only sampling is intentional. The force must be compared with the derivative of co-energy at constant current, F = ∂W′/∂x, where x is in metres for SI force; when using millimetres multiply the per-mm derivative by 1000. Similarly λ = ∂W′/∂I at fixed x. Discretization and numerical quadrature cause deviations; independent point/mesh checks are needed before interpolating. A map is not a driver safety specification. In dynamics, do not extrapolate beyond sampled current or displacement; enforce a separate working travel limit, and verify impact/contact assumptions.

## 8. Troubleshooting checklist

| Symptom | What to do |
|---|---|
| `py` / `python` not found | Install Python 3.10+, ensure launcher or PATH, open a new Command Prompt. |
| `Set FEMM_EXE...` / executable not found | Install FEMM completely, verify femm.exe location, set FEMM_EXE in same terminal; ensure it points to the actual file. |
| FEMM fails to open; MSVCR90, MFC90 or SideBySide error | Check architecture; use official 2008 SP1 VC90 Redistributable if missing; see `2.4. Do not substitute random DLL downloads. |
| ASCII temporary-path message | Use writable ASCII TEMP/TMP and an ASCII FEMM install, then rerun. |
| Invalid Parameters or unknown material | Check exact keys, required sections, decimal points, layer/spacer count, material names, file encoding and library location. Geometry-only can identify errors without solving. |
| Cannot fit winding/flange/plunger | Review radial and axial constraints, winding calculator transfer and extra flange thickness. Do not bypass geometry checks. |
| FEMM does not return solution / timeout | Test FEMM GUI and one point, use --workers 1, inspect checkpoint error log, refine sensible mesh/domain, consider runtime or geometry problems. Do not immediately start a 50,451-point grid. |
| This map checkpoint is already in use | Another job may own the lock. Allow it to finish or close it normally; don't delete a live checkpoint. |
| Partial/blank surfaces | Wait for points; incomplete rows are omitted. Preserve relative paths, open completed HTML offline or rebuild with ViewMaps.py. |
| Saved maps differ from reference | Compare parameter snapshot, exact FEMM executable/build, model/material SHA, coordinates, mesh, units and solver settings. A change of solver can legitimately change floating-point output. |
| Computer slows during sweep | Reduce --workers, use local disk, allow sufficient space, keep stable executable installation. Run a small pilot before a full grid. |

## 9. Verification and references

The distributed example tables each contain 50,451 points and include their manifests. Local tests used the Windows x64 FEMM reference binary with independent 3×3 pilot runs on both example geometries; all 54 numerical values across the three output tables matched the corresponding reference nodes. A Git archive extraction into a new path containing spaces and an ampersand was also tested (full-length quick run, checkpoint reuse, short-coil geometry rebuild and HTML regeneration). These are numerical reproducibility tests on the available machines, not testing every Windows configuration or validating measurements.

- [FEMM download](https://www.femm.info/doku/doku.php?id=Download) and [2019 build archive](https://www.femm.info/doku/doku.php?id=files).
- [FEMM FAQ](https://www.femm.info/doku/doku.php?id=faq) (Lua command line, runtime and force extraction); [official user manual](https://www.femm.info/wiki/Documentation).
- [pyFEMM interface](https://www.femm.info/doku/doku.php?id=pyfemm) (optional, not a dependency here).
- [Microsoft VC++ redistributables](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist) and [VC++ 2008 SP1 MFC update](https://www.microsoft.com/en-us/download/details.aspx?id=26368).
- [FEMM soft magnetic material data references](https://www.femm.info/doku/doku.php?id=SoftMagneticMaterials) and [FEMM licence](https://www.femm.info/doku/doku.php?id=license).
- [Python](https://www.python.org/downloads/windows/) and [Plotly.js](https://github.com/plotly/plotly.js).

For research citation, give the repository URL, exact release or commit, solver version/digest, input snapshot and map manifest. The module automates the FEMM workflow; the two illustrative maps are not a claim of experimental or design optimization.
