# Verifier "templates": findings [15], [16c], [16d]

State of the data: 2026-12-20, 03:10 to 04:20 local. 129 run folders, 128 with stdout.txt and batch.log.
`d3_mf_h500_dt125` was running during this check (its numbers below are partial and marked).
`d3_amg_h250_dt62p5` is the hand-written placeholder. Nothing under the project folder was written or executed.
COMSOL was not started. Everything here comes from reading the two templates, the frozen `legacy_v1` scripts,
the run folders, and the COMSOL 6.4 documentation installed on this PC (HTML help and Javadoc).

All scripts and tables are in this folder (see the list at the end). Numbers were recomputed from
`stdout.txt` / `batch.log` / `runner.json`, not taken from `results/summary.csv` or `review/*.csv`.

## 1. Verdicts in one table

| id | claim | verdict | category |
| --- | --- | --- | --- |
| 15a | Method names are checked only with `startsWith("imp_")`; a misspelt `imp_*` name runs the matrix-free branch | confirmed | code_bug |
| 15b | Failure of the order, mass, output-selection or preconditioner-removal step only prints WARN and the case goes on; values are not read back | confirmed (no run is affected) | code_bug |
| 15c | Matrix-free format and 3D symmetry also only warn | partly confirmed: both already stop the case on failure; what is missing is a read-back | documentation_or_labelling |
| 15d | Material properties and plane strain may not be what was intended | partly confirmed: not recorded, but verified correct in all three physics from the existing signals | documentation_or_labelling |
| 15e | Reduced integration (explicit linear elements) is an unrecorded default | confirmed from the 6.4 documentation; no evidence in the logs | documentation_or_labelling |
| 15f | Geometric nonlinearity may be on in the explicit study | not verifiable now; documented default is off; effect on signals negligible at these strains | measurement_limitation |
| 15g | Generalized-alpha rho_inf = 0.75 adds numerical damping to the accuracy comparison | partly confirmed: real, but below 0.1 % amplitude at dt <= 125 ns; not recorded in META | documentation_or_labelling |
| 16c | min(h, 0.5 mm) may not be the smallest element | partly confirmed: exact for every 2D case and for 3D h = 1 mm; wrong for 3D h = 0.5 mm (true 0.25 mm) | code_bug |
| 16d-1 | 43.46 and 37.25 iterations per step; the plot merges the two plates | confirmed | documentation_or_labelling |
| 16d-2 | The title must not state "follow the time-step ratio, not the DOF count" | confirmed: partly supported for matrix-free CG, contradicted for AMG | documentation_or_labelling |

Extra findings (section 8): the 3D h = 0.5 mm mesh has three element layers, not two (high);
the dG step is pinned by the 0.5 mm layers for every h >= 0.5 mm (medium); a failed solve still ends with
`phase,done` and exit 0, and COMSOL's own status file says `Error` for all 127 finished runs (medium);
matrix-free solves are split in two when CG needs more than about 100 iterations (low to medium);
direct-solver timings rest on two factorizations per run (medium, interpretation); several smaller ones.

## 2. [15] Configuration steps in the two templates

Line numbers: `src/LambPlate2D.java.tmpl` / `src/LambPlate3D.java.tmpl`.
"Throws" means the exception is not caught, so `run()` ends there and no SIG lines are printed.
"Read back" means the effective value is fetched from COMSOL and printed, not the requested one.

| step | 2D / 3D lines | what it sets | on failure | read back? | independent evidence in existing logs |
| --- | --- | --- | --- | --- | --- |
| CFG parsing | 48-51 / 40-43 | key=value pairs | unknown keys are silently ignored, so a misspelt key means the default is used | no | META prints h, order, dt, tend, dtout as requested |
| method dispatch | 52-56 / 44-48 | `implicit = method.startsWith("imp_")`; `exp_dg`, `exp_cg` by equality | anything else throws `unknown method`; any `imp_xxx` is accepted | no | all 114 benchmark runs have a whitelisted method that matches the case name (`name_check.txt`) |
| implicit solver branch | 181-204 / 205-230 | `imp_direct`, else create Iterative; `imp_amg`, else matrix-free | a misspelt `imp_*` name lands in the last `else`, the matrix-free branch | no | - |
| numeric keys | 60-64 / 52-56, 60 | h, dt, tend, dtout, lx, w | `Double.parseDouble` throws | no | - |
| `order` for exp_cg | 61 / 53 | forced to "1"; a given `order` is ignored without a message | - | no | log: "Geometry shape function: Linear Lagrange"; DOF count |
| `notch` | 71 / 58 | anything except "0" means notched | - | no | element and DOF counts |
| geometry, material | 90-120 / 83-121 | rectangles or blocks, E, nu, rho | throws | no | wave speeds, section 4 |
| selections | 107-114 / 104-115 | box selections; prints entity counts | count itself is not checked; WARN only if `entities()` throws | yes (counts) | sel_src = sel_rcv1 = sel_rcv2 = 1 in all 128 runs; sel_symf = 14 in the 3D pristine runs |
| physics create | 122 / 123 | interface type | throws | no | META physics is the requested string |
| element order | 123-130 / 124-131 | `ShapeProperty.order_displacement` (solid) or `order_velocity` + `order_strain` (dG); nothing for exp_cg | **WARN,order and continue** with the default order; META,order was printed before, so it shows the requested value | no | DOF count matches the order exactly in every run (section 3) |
| boundary load | 131-136 / 132-136 | `forceType=ForceArea`, `forceReferenceArea` | throws | no | dG and FEM agree to 0.7 % or better on the fine 2D meshes (p_direct_h125_dt31p25 against p_dg4_h250: 0.67 %) |
| symmetry (3D) | - / 138-153 | tries `SymmetrySolid`, `Symmetry`, `Roller` (solid) or `Symmetry`, `SymmetrySolid` (dG) | WARN per failed type, **throws if none works**; a fallback to another type is only visible as a WARN plus the META line | type created is printed | META symmetry: SymmetrySolid 11 runs, Symmetry 2 runs; no WARN |
| mesh | 138-145 / 155-172 | hmax = h, hmin = h/10, mapped (2D), mapped bottom + two sweeps (3D) | throws; num_elem WARN only | num_elem, num_hex | element counts, section 6 |
| output selection | 156-163 / 180-187 | `outputmap` = selection, `outputselectionmap` = "rcv1;rcv2" | **WARN,outputmap and continue**, then every field is stored | no (META,store is the requested value) | peak virtual memory 1.0 to 1.3 GB in runs where a full field history would need 6 to 13 GB |
| mass matrix (exp_cg) | 164-169 / 188-193 | study step `mlinsolver` = lumped or consistent | **WARN,mass and continue** with the default (lumped) | no | step size differs by exactly 1/sqrt(3) |
| time stepping, implicit | 175-180 / 199-204 | genalpha, manual step, rhoinf, consistent off | throws | no; **rhoinf is not printed at all** | log: "Generalized alpha"; Stepsize column equals dt in all 84 implicit runs |
| direct solver | 181-184 / 205-208 | `dDef.linsolver` = mumps, pardiso or cudss | throws on an invalid name | no | "Using cuDSS." in the 3 cuDSS logs; nothing in the log names MUMPS or PARDISO |
| AMG | 186-191 / 213-218 | Iterative i1 (cg) + Multigrid mg1 (`prefun` = amg) | throws | no | none (3 iterations per step is typical of multigrid, not proof) |
| matrix-free format | 194 / 220 | `aDef.matrixformat = matrixfree` | **throws** | no | "Symmetry detection has been postponed." in exactly the 23 MF logs and in no other; no warning line in any log |
| preconditioner removal | 195-201 / 221-227 | remove `ilDef`, else deactivate it | **WARN,precond and continue** if both fail; COMSOL would then assemble the matrix (it says so in the 6.4 manual, with a warning) | outcome printed (removed / deactivated) | `META,precond,removed` in all 23 MF runs |
| explicit step | 206-208 / 232-234 | nothing is set | - | **yes**: `timemethodexp`, `tstepping` via `getString` | Stepsize column; 4 residuals per step for dG |
| solve | 217-224 / 241-248 | `study.run()` | **exception is caught**: prints `META,solve_failed,1`, WARN, then goes on to evaluate and print signals, `META,phase,done`, exit 0 | - | no run has `solve_failed` |
| evaluation | 248-264 / 266-282 | Point Evaluation at the receivers | WARN,eval and continue | shape printed | rows = 1601 (2D) or 801 (3D) in all finished benchmark runs |

Reading of this table against the review:

* The reviewer's sentence on `startsWith("imp_")` and on the WARN-only paths is correct, line for line.
* Imprecise in the user's summary: a failed matrix-free setting and a failed symmetry feature do stop the case.
  For those two the gap is only that the effective state is not read back.
* Not said by the reviewer: `legacy_v1/analyze.py` 64-71 takes the method from the case name and never reads the
  `method` or `warnings` column, and `ok()` (111-112) tests only failed, killed and rows. So a WARN really would
  pass into the figures unnoticed. The reviewer's own `check_runs.py` does reject WARN lines (line 43).
* A misspelt `imp_*` name is not invisible: stdout would show the misspelt name and `cg+none,matrixfree`.
  It is invisible only to an analysis that trusts case names.

### WARN lines in the existing runs

One pass over `runs/*/stdout.txt`: **0 WARN lines in 128 files** (114 benchmark, 14 smoke). stderr.txt and
compile.txt are empty in all 128 folders. No batch.log contains a line with warning, error or fail
(`census.txt` lists every distinct non-table log line with its run count).

### Template versions actually used (`variants_summary.txt`)

| variant | runs | difference from the current template |
| --- | --- | --- |
| 2D, 12-17 | 6 smoke runs | no notch key, no mass block |
| 2D, 12-19 23:27 to 12-20 00:35 | 45: every 2D notched benchmark run, plus p_dg4_h500, p_direct_h250_dt62p5, p_direct_h125_dt31p25, 2 smoke | **no mass block** (exp_cg ran with the study-step default) |
| 2D current | 64: the other pristine runs and all 35 thread runs | - |
| 3D, 00:38 | 3 smoke runs | suggested iterative solver not removed |
| 3D current | 10 | - |

Effect: the five notched `cg1_*` runs never set the mass option. Their step sizes equal those of the pristine
runs that set `lumped` explicitly (68.025, 34.012, 17.006, 8.5031, 4.2516 ns), and the 6.4 manual states that
lumped is the default of the Explicit Dynamics step. No effect on results.

## 3. What the existing logs prove about the settings (every benchmark run)

`tables.txt` sections A to C, `runs_table.csv`.

* **Element order.** The DOF count in batch.log equals the count predicted from the mesh and the order in every
  2D run: quadratic serendipity for imp_* (for example 8010 = 2 x 4005 nodes on the 500 x 2 mesh), linear for
  exp_cg (10010 on 1000 x 4), quartic with 5 fields for dG (125000 = 1000 x 25 x 5). 3D: 76143 (h = 1 mm),
  384621 and 103212 (h = 0.5 mm, with three layers), 425250 = 378 x 125 x 9 (dG). So no order setting failed.
* **Implicit time step.** One distinct step size per run, equal to the requested dt, in all 84 implicit runs.
  The 29 runs with dt = 62.5 ns take 1601 steps and end at 100.0625 us (one step past the end; harmless).
* **Jacobian.** The Jac column is 2 at the last step of all 84 implicit runs: the matrix is built and factorized
  twice per run. Tfail and NLfail are 0 everywhere.
* **Mass option.** lumped: dt cL / h = 0.7967; consistent: 0.4600; ratio 1.7320 = sqrt(3).
  The lumped step is 0.9523 x 2/omega_max of a single square element (uniform-strain modes, lumped mass).
* **Explicit integrators.** "Verlet" in 24 logs, "Runge-Kutta" with exactly 4 residual evaluations per step in 20.
* **Matrix-free.** See table above. In 3D at 76143 DOF the peak working set is 1187 MiB (MF), 1447 (AMG),
  1747 (MUMPS), which fits a run without an assembled matrix. As the reviewer says, the logs cannot prove that
  no internal step assembles a matrix.
* **Output selection.** dg4_h250: 499000 DOF x 1601 outputs x 8 bytes = 6.4 GB if stored; peak virtual memory
  1016 MB. cg1_h31p25: 6.8 GB (13.5 GB with time derivatives); peak 1317 MB. Indirect but strong.

## 4. Physics defaults: what is set, what is default, what is evidenced

Sources for the defaults: COMSOL 6.4 help installed locally (Structural Mechanics User's Guide: "The Solid
Mechanics, Explicit Dynamics Interface", "Linear Elastic Material", "Setting Up and Solving an Explicit Dynamics
Study"; Acoustics User's Guide: "The Elastic Waves, Time Explicit Interface", "Elastic Waves, Time Explicit
Model"; Reference Manual: "Explicit Dynamics", "Advanced", API tables "Time", "FullyCoupled", "Advanced").

### 4.1 Checks made on the existing signals (`physics_checks.txt`, `lag_check.txt`)

**Plane strain and material constants.** The first arrival in the horizontal velocity is the S0 mode.
Its travel time from R1 to R2 (100 mm), fitted on the leading 8.5 to 17 us of the R1 signal:

| run | physics | lag | speed |
| --- | --- | --- | --- |
| p_dg4_h250, p_dg4_h500 | Elastic Waves, Time Explicit | 18.9125 us | 5287.5 m/s |
| p_direct_h125_dt31p25, p_direct_h250_dt31p25, p_amg_h125_dt31p25 | Solid Mechanics | 18.9150 us | 5286.8 m/s |
| p_mf_h250_dt62p5 | Solid Mechanics | 18.9250 us | 5284.0 m/s |
| p_cg1_h31p25, p_cg1_h62p5, p_cg1c_h62p5 | Solid Mechanics, Explicit Dynamics | 18.9125 us | 5287.5 m/s |

Rayleigh-Lamb theory for 200 kHz, 1 mm, E = 200 GPa, nu = 0.3, rho = 7850: plane strain 5289.0 (phase) and
5284.4 (group) m/s; plane stress 5046.4 and 5044.0 m/s. All three interfaces are in plane strain with the
intended constants (4.8 % separation, measured to 0.1 %). Together with the reviewer's A0 phase speed
(1292.8 against 1292.7 m/s) this fixes both wave speeds.

**Damping.** Amplitude of the same S0 wavelet at R2 relative to R1: 0.998 (dG), 0.997 to 0.998 (explicit linear),
0.996 (implicit dt = 31.25 ns), 0.992 (implicit dt = 62.5 ns). No physical damping is active in any interface.

**Receiver time base of the explicit runs.** The Verlet scheme keeps velocities at half steps, so a half-step
offset in the printed velocity was a possibility. The lag of the S0 arrival against the dG reference is 3.0 ns
at R1 for p_cg1_h250 (half step would be 17 ns), shrinks with h squared and grows with distance: that is
dispersion, not an output offset. No problem found.

**3D symmetry and load.** d3_dg4_h4000 (interface feature `Symmetry`) against d3_direct_h500_dt125
(`SymmetrySolid`): relative L2 5.8 % over 50 us, 2.0 % over the first 25 us. The two interfaces therefore solve
the same problem. d3_direct, d3_amg and d3_mf on the same mesh agree to 4 digits or better.
d3_cg1_h500 differs from all others by about 200 %; the 2D analogue p_cg1_h500 is 153 % off its reference, so
this is the expected coarse-mesh error of linear elements, and it means that the symmetry condition of the
explicit interface is **not** yet checked by any 3D result.

### 4.2 Solid Mechanics + Time Dependent, generalized alpha (imp_direct, imp_amg, imp_mf)

| item | set by the template | value in effect | evidence in stdout / batch.log |
| --- | --- | --- | --- |
| E, nu, rho | yes | 200 GPa, 0.3, 7850 | wave speeds (4.1) |
| 2D approximation | no | default plane strain | S0 speed (4.1) |
| displacement order | yes, "2s" | quadratic serendipity | shape-function line + DOF |
| geometric nonlinearity | no | study default off; Linear Elastic Material default "From study step" | none direct. One linear solve per step in the direct runs is consistent with a linear problem |
| reduced integration | no | default off in Solid Mechanics | none |
| damping | no node created | none | S0 amplitude ratio (4.1) |
| time integration | yes | generalized alpha, fixed dt, rho_inf 0.75, consistent init off | solver line, Stepsize column; **rho_inf not evidenced** |
| predictor, tolerances | no | linear predictor, rtol 0.01 | none |
| Newton loop | no | constant damping, Jacobian update minimal, at most 4 iterations, termination on tolerance | Jac = 2, Sol/step = 1.000 to 1.005 (direct, AMG), 1 or 2 (MF) |
| iterative tolerance | no | 1e-3 | LinErr <= 1.0e-3 in every row |
| Krylov method | default key | CG | none |
| AMG settings | only `prefun = amg` | cycle, smoothers, coarse solver, `maxcoarsedof` (documented default 5000) | none |
| direct solver | yes | MUMPS / PARDISO / cuDSS | only cuDSS has a log line |
| variable scaling | no | automatic: 0.0025 m | log line. Actual displacements are about 2e-8 m |

### 4.3 Solid Mechanics, Explicit Dynamics + Explicit Dynamics study (exp_cg, case names cg1, cg1c)

| item | set by the template | value in effect | evidence |
| --- | --- | --- | --- |
| E, nu, rho; plane strain | material yes; plane strain is the only choice in this interface | as intended | S0 speed 5287.5 m/s |
| shape order | no (only linear exists) | linear | shape-function line + DOF |
| **reduced integration** | **no** | **on**: the manual says the checkbox "is cleared, except in interfaces designed for explicit dynamic analysis, where it is always selected" and "Reduced integration is used as a default" | **none**. The step size cannot tell: the highest element frequency is the same for full and reduced integration on square elements |
| hourglass stabilization | no | "Automatic" (method chosen from interface, dimension, order and study type) | none |
| artificial (bulk) viscosity | no | none: it is a subnode that has to be added | S0 amplitude ratio 0.998 |
| mass scaling | no | none (subnode) | step size equals the element estimate |
| geometric nonlinearity | no | study default off; not forced by a linear elastic material (forced only by contact, moving mesh, hyperelastic) | none |
| mass matrix | current template only | lumped (default) or consistent | step-size ratio sqrt(3) |
| integrator | no | Verlet | read back + solver line |
| step size | no | from element expressions; constant over the run | Stepsize column: 0.7967 h/cL in 2D, 0.7013 h_min/cL in 3D |
| safety factor, update interval | no | defaults (update every 50th step per the manual) | none |

The labels "Explicit, linear + lumped mass" in `analyze.py` and "central difference" in `sweep_2d.ps1` leave
out reduced integration with hourglass stabilization. The curve is for that element, not for the textbook
fully integrated bilinear element.

### 4.4 Elastic Waves, Time Explicit + Time Dependent (exp_dg, case names dg4)

| item | set by the template | value in effect | evidence |
| --- | --- | --- | --- |
| E, nu, rho | yes | as intended (the solve would fail if the model needed cp, cs) | S0 speed 5287.5 m/s |
| 2D formulation | no | plane strain; out-of-plane components are off by default | S0 speed |
| orders | yes, 4 and 4 (also the default) | quartic velocity and strain | DOF = elements x 25 x 5 (2D), x 125 x 9 (3D) |
| numerical flux | no | Lax-Friedrichs parameter 0.2 (0 would be a central flux, 0.5 the most dissipative) | none direct; S0 amplitude ratio 0.998 |
| filter | no | inactive | none |
| damping, absorbing layers | no | none | - |
| geometry shape order | no | quadratic Lagrange | log line (straight-sided elements, so harmless) |
| integrator | no | classical Runge-Kutta, 4 stages | read back; 4.00 residuals per step |
| step size | no | from the cell wave time scale: 0.0722 h_min/cL in 2D, 0.0620 in 3D | Stepsize column |

### 4.5 What a settings dump should print

Use the generic accessors, which are in the installed Javadoc (`ParameterEntity.properties()`,
`getString`, `getStringArray`, `getValueType`; `Physics.prop()`, `Physics.feature()`, `PhysicsFeature.getType()`;
`SolverSequence.xmeshInfo()`, `getPVals()`, `getSizeMulti()`, `getWarningMessage()`;
`MeshSequence.getVertex()`, `getMinVolume()`). Then no property name has to be guessed:

```java
static void dump(String where, com.comsol.model.ParameterEntity e) {
  String[] names;
  try { names = e.properties(); } catch (Throwable t) { p("SET," + where + ",<no properties>"); return; }
  for (String k : names) {
    String v;
    try { v = String.join("|", e.getStringArray(k)); }
    catch (Throwable t1) { try { v = e.getString(k); } catch (Throwable t2) { v = "<unreadable>"; } }
    p("SET," + where + "," + k + "," + v.replace('\n', ' '));
  }
}
// physics: every property group and every feature, default ones included
com.comsol.model.physics.Physics ph = m.component("comp1").physics(ptag);
for (String t : ph.prop().tags()) dump(ptag + ".prop." + t, ph.prop(t));
for (String t : ph.feature().tags()) {
  p("SET," + ptag + ".feature," + t + "," + ph.feature(t).getType() + "," + ph.feature(t).isActive());
  dump(ptag + "." + t, ph.feature(t));
  for (String s : ph.feature(t).feature().tags()) dump(ptag + "." + t + "." + s, ph.feature(t).feature(s));
}
dump("study.st", m.study("std1").feature("st"));
// solver: recurse over m.sol("sol1").feature().tags() and each feature(tag).feature().tags(),
// printing tag, isActive() and dump(...) for every node (v1, t1, t1/fc1, t1/dDef, t1/aDef, t1/i1, t1/i1/mg1, ...)
```

Values to look for in that dump. Names marked (doc) are in the 6.4 API tables; names marked (?) are my best
recollection and must be confirmed by the dump itself.

| question | where | property |
| --- | --- | --- |
| generalized alpha | `sol1/t1` | `timemethod`, `tstepsgenalpha`, `timestepgenalpha`, `rhoinf`, `predictor`, `consistent`, `rtol` (doc) |
| explicit integrator | `sol1/t1` | `odesolvertype`, `timemethodexp`, `erkorder`, `tstepping`, `exprs`, `rktimestep`, `mlinsolver` (direct or lumped), `ntimestepsupdate`, `endtimeinterpolation` (doc) |
| geometric nonlinearity | `study.st` and `sol1/t1` | `geometricNonlinearity` (doc for the solver node) |
| Newton loop | `sol1/t1/fc1` | `dtech`, `jtech`, `maxiter`, `ntolfact`, `ntermconst`, `niter`, `linsolver` (doc) |
| matrix format, log detail | `sol1/t1/aDef` | `matrixformat`, `symmetric`, `convinfo` (set to `detailed` for one run), `logsampling` (doc) |
| iterative solver | `sol1/t1/i1` | `linsolver`, `prefuntype`, `maxlinit`, `rhob`, `errorchk` (doc); list of child tags with `isActive()` to see whether `ilDef` is still there beside `mg1` |
| AMG | `sol1/t1/i1/mg1` | `prefun`, `amgauto`, `maxcoarsedof` (doc), cycle and smoother children |
| output selection | `study.st` | `outputmap`, `outputselectionmap` (doc) |
| 2D approximation | `solid.prop.Type2D` (?) | `Type2D` (?) |
| thickness | `solid.prop.d` (?) | `d` (?) |
| shape order | `prop("ShapeProperty")` | `order_displacement`, `order_velocity`, `order_strain` (used by the template, accepted by 6.4) |
| formulation | `solid.lemm1` (?) | `geometricNonlinearity` (?) |
| reduced integration | `solid.lemm1` (?) | `reducedIntegration` (?), hourglass method (?) |
| dG flux and filter | `elte.eltem1` (?) | Lax-Friedrichs parameter (?), filter activation (?) |
| damping, viscosity nodes | feature tag list | any feature of a damping or viscosity type |

After meshing and after solving, print measured values instead of assumed ones:

* smallest element edge and the layer positions through the thickness from `mesh.getVertex()` (distinct values
  of the thickness coordinate), `getNumElem("quad" / "hex")`, `getMinVolume()`, `getMaxVolume()`;
* `m.sol("sol1").xmeshInfo().fieldNames()` and `fieldNDofs()` (this also names the "3 internal DOFs" that every
  solid run reports), `getPVals().length`, `getSizeMulti()`, `getWarningMessage()`;
* a Point Evaluation at a vertex outside the output selection: if it returns numbers, the selection was not in
  effect and the memory figure of that run is invalid.

## 5. [15g] How much damping does rho_inf = 0.75 add? (`physics_checks.txt`, part 1)

Single oscillator at 200 kHz, generalized alpha in second-order form (COMSOL's internal form may differ in detail):

| dt | steps per period | amplitude after 100 us, rho_inf 0.75 | period error, 0.75 | period error, rho_inf 1 |
| --- | --- | --- | --- | --- |
| 500 ns | 10 | 0.961 | 3.50 % | 3.21 % |
| 250 ns | 20 | 0.9945 | 0.89 % | 0.82 % |
| 125 ns | 40 | 0.9993 | 0.22 % | 0.21 % |
| 62.5 ns | 80 | 0.9999 | 0.056 % | 0.051 % |
| 31.25 ns | 160 | 1.0000 | 0.014 % | 0.013 % |

The error of the implicit runs is period elongation, which rho_inf = 0.75 raises by about 9 %. The amplitude
loss matters only on the two coarsest ladder levels (4 % and 0.5 %). rho_inf is the COMSOL default and no run
changed it (no `rhoinf` key in any runner.json), but it is not printed in META.

## 6. [16c] Smallest element against min(h, 0.5 mm)

`legacy_v1/analyze.py` 33 (`LAYER = 0.5`), 237 and 241: `ratio = dt * 1e-9 * CL / (min(h, LAYER) * 1e-3)`.

The 2D geometry is 6 columns (5, 45, 49.5, 1, 49.5, 100 mm) by 2 layers of 0.5 mm, mapped mesh with hmax = h.
The 3D geometry is 7 x 3 x 2 blocks (x: 7.5, 5, 12.5, 14.5, 1, 14.5, 15 mm; y: 2.5, 2.5, 25 mm; z: 0.5, 0.5 mm),
mapped on the bottom and swept through the lower and the upper layer separately.
Prediction "ceil(length / h) elements per edge" against the logged counts (`tables.txt` B):

| dim | h [um] | grid | elements, predicted = logged | in-plane edge [um] | thickness edge [um] | smallest edge | min(h, 500) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2D | 4000 | 66 x 2 | 132 / 131 notched: yes | 1000 to 4000 | 500 | 500 | 500 |
| 2D | 2000 | 127 x 2 | 254 / 253: yes | 1000 to 2000 | 500 | 500 | 500 |
| 2D | 1000 | 251 x 2 | 502 / 501: yes | 990 to 1000 | 500 | 500 | 500 |
| 2D | 500 | 500 x 2 | 1000 / 998: yes | 500 | 500 | 500 | 500 |
| 2D | 250 | 1000 x 4 | 4000 / 3992: yes | 250 | 250 | 250 | 250 |
| 2D | 125 | 2000 x 8 | 16000 / 15968: yes | 125 | 125 | 125 | 125 |
| 2D | 62.5 | 4000 x 16 | 64000 / 63872: yes | 62.5 | 62.5 | 62.5 | 62.5 |
| 2D | 31.25 | 8000 x 32 | 256000 / 255488: yes | 31.25 | 31.25 | 31.25 | 31.25 |
| 3D | 4000 (dG) | 21 x 9 x 2 | 378: yes | 1000 to 3750 | 500 | 500 | 500 |
| 3D | 1000 | 72 x 31 x 2 | 4464: yes | 833 to 1000 | 500 | 500 | 500 |
| 3D | **500** | 140 x 60 x **3** | predicted 16800, **logged 25200** | 500 | **250, 250, 500** | **250** | 500 |

The 2D boundary-element counts and DOF counts match the prediction as well, for all 106 2D benchmark runs.
The dG step is the same 6.162 ns for h = 4, 2, 1 and 0.5 mm and halves at 0.25 mm, which confirms that no
element is thinner than 0.5 mm on the coarse meshes.

The 3D h = 0.5 mm case, in `d3_direct_h500_dt125/batch.log` lines 82-96: "Swept 1" ends with
"Number of elements: 16800", which is two layers of the 8400 bottom quads in the lower 0.5 mm block; "Swept 2"
adds 8400. Three more quantities say the same:

* edge elements: 1040 after the mapped bottom face (4 x 140 + 8 x 60), 2144 after Swept 1
  (2 x 1040 + 32 vertical edges x 2 elements), 3216 after Swept 2 (3 x 1040 + 32 x 3). At h = 1 mm the same
  counts are 536, 1104 and 1672, that is one element per vertical edge in each layer;
* DOF: 384621 = 3 x 128207 serendipity nodes of a 140 x 60 x 3 grid; 103212 = 3 x 141 x 61 x 4 for the linear run;
* explicit step: d3_cg1_h500 runs at 29.937 ns, the 2 mm smoke mesh with 0.5 mm layers (t3_cg) at 59.875 ns,
  a factor 2.000, so the thin layers are 0.25 mm.

The layer height equals hmax exactly there (0.5 / 0.5 = 1). The first sweep put two elements on it, the second
sweep one. The 2D mapped mesher handles the same boundary case without an extra element.

So for [16c]: min(h, 0.5 mm) is the true smallest edge in every 2D benchmark case and for 3D h = 1 mm.
For the 3D h = 0.5 mm runs the true value is 0.25 mm, and `analyze.py` puts d3_amg_h500_dt125 (and
d3_mf_h500_dt125 once it has finished) at ratio 1.464 instead of 2.928.

Smaller remarks: `CL = 5856.0` against 5856.36 from the material data (0.006 %). The axis label
"about dt / explicit stable step" is loose: the measured explicit steps are 0.797 h/cL (linear, lumped),
0.460 (consistent) and 0.072 (quartic dG), and the implicit runs use quadratic elements.

## 7. [16d] Iterations per step

Definition as in `collect.py` 173: LinIt of the last table row divided by the last step number.
`iter_tables.txt`, `iterations_table.csv`, figure `fig_iterations_check.png`.

**The two numbers.** mf_h500_dt125: 34769 / 800 = 43.46. p_mf_h500_dt125: 29797 / 800 = 37.25. Confirmed.

**Merging.** `analyze.py` 235 takes every 2D run of a method from both plates, sorts by ratio and joins the
points with one line; the comment in line 232 says "the notch does not change the iteration count".
It does, for matrix-free CG:

| h, dt | DOF notched / pristine | MF notched | MF pristine | ratio | AMG notched | AMG pristine |
| --- | --- | --- | --- | --- | --- | --- |
| 250 um, 62.5 ns | 27978 / 28018 | 41.46 | 37.21 | 1.114 | 3.127 | 3.034 |
| 500 um, 125 ns | 8002 / 8010 | 43.46 | 37.25 | 1.167 | 3.402 | 3.135 |
| 1000 um, 250 ns | 4024 / 4026 | 75.66 | 60.56 | 1.249 | 3.83 | 3.38 |
| 2000 um, 500 ns | 2040 / 2042 | 175.5 | 154.5 | 1.136 | 6.05 | 6.00 |

During the first 15 us, before any wave has reached the notch, the MF counts of the two plates are identical
(45.908 and 45.908; 42.125 and 42.125; 75.85 and 75.85). The difference appears afterwards: pristine
h = 0.5 mm falls to 36.7 (15 to 50 us) and 35.0 (50 to 100 us), notched stays at 40.2 and 45.0. So the count of
unpreconditioned CG depends on the wave field present, hence on plate and on the simulated time window
(100 us in 2D, 50 us in 3D), not only on the matrix.

**All AMG and MF benchmark runs**, x axis with the true smallest edge:

| dt cL / h_min | mesh | DOF | plate | MF it/step | solves/step | AMG it/step |
| --- | --- | --- | --- | --- | --- | --- |
| 0.73 | 2D h250 | 27978 | notched | 31.78 | 1 | 3.003 |
| 1.46 | 2D h500 | 8002 / 8010 | notched / pristine | 43.46 / 37.25 | 1 | 3.402 / 3.135 |
| 1.46 | 2D h250 | 27978 / 28018 | notched / pristine | 41.46 / 37.21 | 1 | 3.127 / 3.034 |
| 1.46 | 2D h125 | 103858 / 104034 | notched / pristine | not run | - | 3.005 / 3.001 |
| 2.93 | 2D h250, dt 125 | 27978 | notched | 66.92 | 1 | 3.001 |
| 2.93 | 2D h1000 (1 x 0.5 mm elements) | 4024 / 4026 | notched / pristine | 75.66 / 60.56 | 1 | 3.83 / 3.38 |
| 2.93 | 3D h1000 | 76143 | pristine | 166.55 | 2 | 6.005 |
| 2.93 | 3D h500 (three layers) | 384621 | pristine | 134.5 (first 197 of 400 steps) | 1.93 | 5.995 |
| 5.86 | 2D h250, dt 250 | 27978 | notched | 118.46 | 1.98 | 2.95 |
| 5.86 | 2D h2000 (2 x 0.5 mm elements) | 2040 / 2042 | notched / pristine | 175.5 / 154.5 | 2 | 6.05 / 6.00 |
| 11.7 | 2D h250, dt 500 | 27978 | notched | 230.14 | 2 | 2.53 |

Reading:

* **Matrix-free CG, same mesh, different ratio** (27978 DOF): 31.8, 41.5, 66.9, 118.5, 230.1 for ratio 0.73,
  1.46, 2.93, 5.86, 11.7. Rises with the ratio and approaches proportionality. Supported.
* **Matrix-free CG, same ratio, different DOF, square elements**: 43.46 against 41.46 (notched), 37.25 against
  37.21 (pristine). Independent of DOF within 5 %, but on two sizes only (8k and 28k); MF was not run at
  h = 0.125 mm.
* **Same ratio, different element shape or dimension**: flat elements need 13 % (ratio 2.93) and 48 %
  (ratio 5.86) more than square ones; 3D needs roughly 2 to 2.7 times the 2D count at ratio 2.93. In the data the
  flat-element meshes are also the smallest ones, so DOF count and element shape cannot be separated there.
* **AMG, same mesh, different ratio**: 3.00, 3.13, 3.00, 2.95, 2.53. It does not follow the ratio at all.
  At ratio 5.86 the two AMG points are 2.95 (27978 DOF) and 6.05 (2040 DOF): the figure's own AMG series
  contradicts the title. AMG is about 3 on square 2D meshes for 8k to 104k DOF, 3.4 to 3.8 on 1 x 0.5 mm
  elements, 6 on 2 x 0.5 mm elements and 6 in 3D. The two coarsest 2D meshes (2040 and 4024 DOF) are below the
  documented default limit for the coarsest AMG level (`maxcoarsedof` 5000), so their hierarchy may be
  degenerate; the logs give no information on levels.
* AMG counts change slightly with the thread count (5007 for np = 1 to 14, 4856 for np = 20, 5008 for np = 28);
  MF counts are identical for all seven thread counts (66382).

Verdict: the sentence in the title is partly supported for matrix-free CG and contradicted for AMG. The
reviewer's request (separate plates, no causal statement in the title) is justified. I would add: plot LinIt per
step against the measured smallest edge, mark element shape and dimension, and state the time window.

## 8. Extra findings

1. **3D h = 0.5 mm mesh: three element layers instead of two** (high). See section 6. Affects
   d3_direct_h500_dt125, d3_amg_h500_dt125, d3_mf_h500_dt125, d3_cg1_h500 and, with the same block heights,
   the queued cuDSS h500 case. 36 % more DOF than a two-layer mesh (384621 against 282015; 103212 against
   77409), the explicit step is half of what a 0.5 mm layer gives, the mesh is not symmetric about the
   mid-plane, and the 3D ladder h1000, h500, h250 is not a uniform refinement. The queued h = 0.25 mm and
   0.125 mm 3D cases hit the same boundary case (0.5 / h is an integer). The comparison between direct, AMG and
   MF on this mesh stays valid, because they share it. The reviewer's check (sel_symf = 14, num_elem = num_hex)
   does not catch it. Fix: a Distribution node with a fixed number of elements on each sweep, and print the
   layer positions.
2. **The dG step is set by the 0.5 mm layers** (medium, design). 6.162 ns and 16229 steps for h = 4, 2, 1 and
   0.5 mm alike. The dG cost on coarse meshes is therefore a property of the two-layer block layout, which the
   pristine plate does not need. "h" is not the size that controls the dG run time.
3. **A failed solve is not a failed case** (medium). Section 2, row "solve". In addition the file
   `Lamb_*.class.status` that COMSOL writes says `Error` in all 127 finished run folders (`Running` in the
   active one), while runner.json has exit 0 everywhere, stderr is empty and the session log of the last
   finished batch (`batch9.log` in the COMSOL user folder) has only INFO lines. I could not determine why.
   Consequence: neither the exit code nor the status file separates good from bad runs today. The template
   should print one final `META,valid,1` only after its own checks pass, and the analysis should require it.
4. **Matrix-free solves are split** (low to medium). In no run does a step with one linear solve have more
   than 99 CG iterations. In the six runs below, every step that needs more has two linear solves and at least
   101 iterations (mf_h250_dt250: 9 one-solve steps with 91 to 99, 391 two-solve steps with 101 to 132;
   d3_mf_h500_dt125: 96 to 98 against 101 to 145; `two_solves.txt`). Runs concerned: mf_h2000_dt500,
   mf_h250_dt250, mf_h250_dt500, p_mf_h2000_dt500, d3_mf_h1000_dt250, d3_mf_h500_dt125. (Separately, every
   implicit run, direct and AMG included, has exactly one early step with two solves; that is why Sol is
   steps + 1.) The per-step totals continue the trend of the one-solve runs, so I see no sign that the work
   doubles, but "iterations per linear solve" is meaningless for these runs, and each such step carries an
   extra residual evaluation and a CG restart. The cause is not visible in the log.
5. **Direct-solver timing rests on two factorizations per run** (medium, interpretation). Jac = 2 in all
   implicit runs: with a linear problem and a fixed step, MUMPS, PARDISO and cuDSS only do back-substitutions
   after the start, and the AMG hierarchy is presumably rebuilt as rarely. The ranking "direct fastest" holds for exactly this situation.
6. **Not recorded**: rho_inf, iterative tolerance, Newton settings, AMG settings, direct solver in effect
   (except cuDSS), safety factor of the explicit step (low).
7. **Unknown keys and some values are ignored silently**: a misspelt key gives the default; `order` is ignored
   for exp_cg; `notch` is "notched" for anything except "0" (low).
8. **Variable scale**: the automatic scale of the displacement field is 0.0025 m, the displacements are about
   2e-8 m. With fixed steps this does not change the result, but absolute tolerances are meaningless; set a
   manual scale before any run with adaptive stepping (low).
9. **Log sampling**: the step table is written at most every 5 ms of wall time (`logsampling`, documented
   default 0.005), so fast runs skip rows. The last row is always there, so totals are right; per-step
   statistics need `logsampling = 0` (low).
10. **"plus 3 internal DOFs"** in all 108 solid runs (2D and 3D, implicit and explicit), none in dG. Harmless as
    far as I can tell, but not identified; `xmeshInfo().fieldNames()` would name them (low).

## 9. What this means for the existing results

* 2D results (notched, pristine, threads): usable as they are with respect to [15]. Every setting that could
  have failed silently was checked from independent log evidence and is in effect. Relabel exp_cg as
  "linear, reduced integration + hourglass stabilization (COMSOL default), lumped / consistent mass".
* Iteration figure: redo from the existing data (no rerun): true smallest edge, plates and dimensions apart,
  neutral title.
* 3D h = 0.5 mm level: keep the direct / AMG / MF comparison on that mesh, but label it as a 140 x 60 x 3 mesh
  with 0.25 mm layers, not as "h = 0.5 mm, two layers". For a ladder or a cost-at-error statement in 3D the
  level has to be rerun with a fixed layer count, and d3_cg1_h500 with it.
* 3D explicit linear: no accuracy statement yet (200 % off at this level; symmetry condition unverified).

## 10. Experiments I would add (none was run)

| case | purpose | priority | minutes (from existing timings) |
| --- | --- | --- | --- |
| settings-dump smoke runs, one per method in 2D and 3D, short end time, `convinfo = detailed`, `logsampling = 0` | effective values of every default in section 4; AMG levels; internal DOFs; status-file question | must | 10 in total |
| d3_direct / d3_amg / d3_mf h500_dt125 and d3_cg1_h500 with a fixed 1 + 1 layer distribution | the intended two-layer level | must for any 3D ladder | 4, 12, 60 to 80, 1 |
| p_mf_h125_dt31p25 | third DOF level for MF at ratio 1.46 | should | about 10 |
| p_amg and p_mf on h250 with dt 31.25, 125, 250, 500 ns | ratio sweep on the pristine plate (it exists only for the notched plate) | should | about 12 |
| mf_h250_dt250 with a fixed single Newton iteration (`ntermconst = iter`, `niter = 1`) or an explicit `maxlinit` | does the split solve cost anything | should | 1 |
| p_cg1_h125 with reduced integration switched off, if the interface allows it | what the default element formulation contributes | optional | 1 |
| p_direct_h250_dt62p5 with `rhoinf=1` | confirms section 5 | optional | 0.5 |
| p_dg4_h500 with flux parameter 0 | size of the dG flux dissipation | optional | 2 |

## 11. Files in this folder

| file | content |
| --- | --- |
| `parse_runs.py`, `cache.json` | one pass over runs/: META, WARN, runner.json, log census, step-table summaries, Java source hashes |
| `variants.py`, `variant_*.diff`, `variants_summary.txt` | template version of every run |
| `census.py`, `census.txt` | every distinct log line and META key with run counts |
| `analyze_cache.py`, `tables.txt`, `runs_table.csv` | per-run table: dispatch, mesh and DOF predicted against logged, time stepping, iterations |
| `linit_series.py`, `linit_series.json` | full step tables of the AMG and MF runs |
| `iter_table.py`, `iter_tables.txt`, `iterations_table.csv`, `fig_iterations_check.png` | section 7 |
| `two_solves.py`, `two_solves.txt` | one-solve against two-solve steps |
| `physics_checks.py`, `physics_checks.txt` | generalized alpha, S0 time of flight, 3D agreement, explicit step |
| `lag_check.py`, `lag_check.txt`, `cg1_context.py`, `cg1_context.txt` | receiver time base of explicit runs; 2D explicit errors |
| `name_check.py`, `name_check.txt` | case-name grammar against cfg and META |
