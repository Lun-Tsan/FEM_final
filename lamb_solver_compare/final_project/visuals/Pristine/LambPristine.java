import com.comsol.model.*;
import com.comsol.model.util.*;
import java.io.*;
import java.util.*;

/**
 * 2D plane-strain Lamb-wave plate with a surface notch, for comparing explicit,
 * implicit and matrix-free time integration in COMSOL 6.4.
 *
 * run_case.ps1 makes one copy per case and replaces LambPristine and method=imp_direct;h=250e-6;dt=62.5e-9;tend=100e-6;dtout=250e-9;notch=0;store=all;outdir=C:\\Users\\<user>\\OneDrive\\Desktop\\tmp\\lamb_solver_compare\\final_project\\visuals\\Pristine.
 * COMSOL's default security preferences block System.getenv and java.io file
 * writes, and comsolcompile keeps a single class (no inner classes), so the
 * case settings are baked in and all output goes through System.out.println.
 *
 * CFG keys (';'-separated key=value, all optional):
 *   method  imp_direct | imp_amg | imp_mf | exp_cg | exp_dg
 *   h       target element size [m]                        default 0.5e-3
 *   order   solid: 1|2|2s|3|3s|4|4s|5   elte: 1..4          default 2s / 4 (exp_cg is always 1)
 *   dt      implicit time step [s]                          default 0.125e-6
 *   rhoinf  generalized-alpha high-frequency damping        default 0.75 (COMSOL default)
 *   direct  mumps | pardiso | cudss (NVIDIA GPU)            imp_direct
 *   notch   1 | 0   0 = pristine plate, same mesh blocks     default 1
 *   mass    lumped | consistent                             exp_cg (default lumped)
 *   krylov  cg | gmres | fgmres | bicgstab                  imp_amg, imp_mf (default cg)
 *   mg      amg | saamg | gmg                               imp_amg (default amg)
 *   tend    end time [s]                                    default 100e-6
 *   dtout   probe / output interval [s]                     default 0.0625e-6
 *   store   selection | all   fields kept in the solution   default selection (the two receiver points)
 *   save    0 | 1  save model.mph (probe table, no fields)  default 0
 *   runmode study | sol   study.run() (fills probes) or sol.runAll()   default study
 *   outdir  run folder, set by the runner
 *
 * stdout lines:  META,key,value   WARN,where,msg   HDR,...   SIG,t,R1vy,R1vx,R2vy,R2vx
 */
public class LambPristine {
  static final String CFG = "method=imp_direct;h=250e-6;dt=62.5e-9;tend=100e-6;dtout=250e-9;notch=0;store=all;outdir=C:\\Users\\<user>\\OneDrive\\Desktop\\tmp\\lamb_solver_compare\\final_project\\visuals\\Pristine";
  static Map<String, String> cfg = new HashMap<String, String>();

  static void p(String s) { System.out.println(s); }
  static String trace(Throwable e) { StringWriter sw = new StringWriter(); e.printStackTrace(new PrintWriter(sw)); return sw.toString(); }
  static String g(String k, String def) { String v = cfg.get(k); return (v == null || v.length() == 0) ? def : v; }
  static double gd(String k, double def) { String v = cfg.get(k); return (v == null || v.length() == 0) ? def : Double.parseDouble(v); }
  static String num(double v) { return String.format(Locale.ROOT, "%.10g", v); }

  public static void main(String[] args) { run(); }

  public static Model run() {
    for (String kv : CFG.split(";")) {
      int i = kv.indexOf('=');
      if (i > 0) cfg.put(kv.substring(0, i).trim(), kv.substring(i + 1).trim());
    }
    String method = g("method", "imp_direct");
    boolean implicit = method.startsWith("imp_");
    boolean dg = method.equals("exp_dg");
    boolean expcg = method.equals("exp_cg");
    if (!(implicit || dg || expcg)) throw new RuntimeException("unknown method " + method);
    String ptag = dg ? "elte" : "solid";
    String phys = dg ? "ElasticWavesTimeExplicit" : (expcg ? "SolidMechanicsExplicit" : "SolidMechanics");
    String step = expcg ? "ExplicitDynamics" : "Transient";
    double h = gd("h", 0.5e-3);
    String order = expcg ? "1" : g("order", dg ? "4" : "2s");
    double dt = gd("dt", 0.125e-6);
    double tend = gd("tend", 100e-6);
    double dtout = gd("dtout", 0.0625e-6);
    String outdir = g("outdir", "");

    // Plate, notch and receivers [m]. Columns are split at every feature so each
    // block is a rectangle and the mapped mesher gives a structured quad mesh.
    double L = 0.25, d = 1e-3, asrc = 5e-3, xR1 = 0.05, xn = 0.10, wn = 1e-3, hn = 0.5e-3, xR2 = 0.15;

    boolean notch = !g("notch", "1").equals("0");

    p("META,method," + method);
    p("META,physics," + phys);
    p("META,notch," + (notch ? "1" : "0"));
    p("META,h," + num(h));
    p("META,order," + order);
    if (implicit) p("META,dt," + num(dt));
    p("META,tend," + num(tend));
    p("META,dtout," + num(dtout));

    Model m = ModelUtil.create("Model");
    m.param().set("L", num(L) + "[m]", "Plate length");
    m.param().set("d", num(d) + "[m]", "Plate thickness");
    m.param().set("f0", "200[kHz]", "Center frequency of the tone burst");
    m.param().set("Nc", "5", "Number of cycles in the burst");
    m.param().set("P0", "1[MPa]", "Load amplitude");
    m.param().set("h_el", num(h) + "[m]", "Target element size");

    m.component().create("comp1", true);
    m.component("comp1").geom().create("geom1", 2);
    double[] xs = {0, asrc, xR1, xn - wn / 2, xn + wn / 2, xR2, L};
    double[] ys = {0, d - hn, d};
    int k = 0;
    for (int i = 0; i < xs.length - 1; i++) {
      for (int j = 0; j < ys.length - 1; j++) {
        if (notch && i == 3 && j == 1) continue; // the notch: 1 mm wide, 0.5 mm deep, open to the top surface
        k++;
        String r = "r" + k;
        m.component("comp1").geom("geom1").create(r, "Rectangle");
        m.component("comp1").geom("geom1").feature(r).set("pos", new String[]{num(xs[i]), num(ys[j])});
        m.component("comp1").geom("geom1").feature(r).set("size", new String[]{num(xs[i + 1] - xs[i]), num(ys[j + 1] - ys[j])});
      }
    }
    m.component("comp1").geom("geom1").run();

    double eps = 1e-7;
    box(m, "src", 1, -eps, asrc + eps, d - eps, d + eps);   // loaded strip on the top surface
    box(m, "rcv1", 0, xR1 - eps, xR1 + eps, d - eps, d + eps);
    box(m, "rcv2", 0, xR2 - eps, xR2 + eps, d - eps, d + eps);
    for (String s : new String[]{"src", "rcv1", "rcv2"}) {
      try { p("META,sel_" + s + "," + m.component("comp1").selection(s).entities().length); }
      catch (Throwable e) { p("WARN,sel_" + s + "," + e); }
    }

    m.component("comp1").material().create("mat1", "Common");
    m.component("comp1").material("mat1").label("Steel");
    m.component("comp1").material("mat1").propertyGroup("def").set("youngsmodulus", "200e9[Pa]");
    m.component("comp1").material("mat1").propertyGroup("def").set("poissonsratio", "0.3");
    m.component("comp1").material("mat1").propertyGroup("def").set("density", "7850[kg/m^3]");

    m.component("comp1").physics().create(ptag, phys, "geom1");
    try {
      if (dg) {
        m.component("comp1").physics(ptag).prop("ShapeProperty").set("order_velocity", order);
        m.component("comp1").physics(ptag).prop("ShapeProperty").set("order_strain", order);
      } else if (!expcg) {
        m.component("comp1").physics(ptag).prop("ShapeProperty").set("order_displacement", order);
      }
    } catch (Throwable e) { p("WARN,order," + e); }
    m.component("comp1").physics(ptag).create("bndl1", "BoundaryLoad", 1);
    m.component("comp1").physics(ptag).feature("bndl1").selection().named("src");
    String pulse = "-P0*sin(2*pi*f0*t)*0.5*(1-cos(2*pi*f0*t/Nc))*(t<Nc/f0)"; // 5-cycle Hann burst
    // In 6.4 the traction vector for forceType=ForceArea is forceReferenceArea ('force' is the total-force input).
    m.component("comp1").physics(ptag).feature("bndl1").set("forceType", "ForceArea");
    m.component("comp1").physics(ptag).feature("bndl1").set("forceReferenceArea", new String[]{"0", pulse, "0"});

    m.component("comp1").mesh().create("mesh1");
    m.component("comp1").mesh("mesh1").feature("size").set("custom", "on");
    m.component("comp1").mesh("mesh1").feature("size").set("hmax", num(h));
    m.component("comp1").mesh("mesh1").feature("size").set("hmin", num(h / 10));
    m.component("comp1").mesh("mesh1").create("map1", "Map");
    m.component("comp1").mesh("mesh1").run();
    try { p("META,num_elem," + m.component("comp1").mesh("mesh1").getNumElem()); }
    catch (Throwable e) { p("WARN,num_elem," + e); }

    // Receivers: vertical and horizontal velocity on the top surface. Probe tables stay
    // empty in batch mode, so the fields are stored only at the two receiver points and
    // read back with Point Evaluation after the solve.
    String vy = dg ? "vy" : "vt";   // in results, d(v)/dt of the solid displacement is 'vt', not 'v_t'
    String vx = dg ? "vx" : "ut";

    m.study().create("std1");
    m.study("std1").create("st", step);
    m.study("std1").feature("st").set("tlist", "range(0," + num(dtout) + "," + num(tend) + ")");
    String store = g("store", "selection");
    if (!store.equals("all")) {
      try {
        m.study("std1").feature("st").setEntry("outputmap", ptag, store);
        if (store.equals("selection")) m.study("std1").feature("st").setEntry("outputselectionmap", ptag, "rcv1;rcv2");
        p("META,store," + store);
      } catch (Throwable e) { p("WARN,outputmap," + e); }
    }
    if (expcg) {
      // Explicit Dynamics mass matrix: lumped (default, diagonal) or consistent (a linear solve every step)
      String mass = g("mass", "lumped");
      try { m.study("std1").feature("st").set("mlinsolver", mass); p("META,mass," + mass); }
      catch (Throwable e) { p("WARN,mass," + e); }
    }
    m.study("std1").createAutoSequences("sol");

    String sol = "sol1";
    m.sol(sol).feature("t1").set("tout", "tlist");
    m.sol(sol).feature("t1").set("probefreq", "tout");
    if (implicit) {
      m.sol(sol).feature("t1").set("timemethod", "genalpha");
      m.sol(sol).feature("t1").set("tstepsgenalpha", "manual");
      m.sol(sol).feature("t1").set("timestepgenalpha", num(dt));
      m.sol(sol).feature("t1").set("rhoinf", g("rhoinf", "0.75"));
      m.sol(sol).feature("t1").set("consistent", "off"); // zero initial state, load starts at zero
      if (method.equals("imp_direct")) {
        m.sol(sol).feature("t1").feature("dDef").set("linsolver", g("direct", "mumps"));
        m.sol(sol).feature("t1").feature("fc1").set("linsolver", "dDef");
        p("META,linsolver," + g("direct", "mumps"));
      } else {
        m.sol(sol).feature("t1").create("i1", "Iterative");
        m.sol(sol).feature("t1").feature("i1").set("linsolver", g("krylov", "cg"));
        if (method.equals("imp_amg")) {
          m.sol(sol).feature("t1").feature("i1").create("mg1", "Multigrid");
          m.sol(sol).feature("t1").feature("i1").feature("mg1").set("prefun", g("mg", "amg"));
          p("META,linsolver," + g("krylov", "cg") + "+" + g("mg", "amg"));
        } else {
          // matrix-free: only stays matrix-free for an iterative solver without preconditioner
          m.sol(sol).feature("t1").feature("aDef").set("matrixformat", "matrixfree");
          try {
            m.sol(sol).feature("t1").feature("i1").feature().remove("ilDef");
            p("META,precond,removed");
          } catch (Throwable e) {
            try { m.sol(sol).feature("t1").feature("i1").feature("ilDef").active(false); p("META,precond,deactivated"); }
            catch (Throwable e2) { p("WARN,precond," + e2); }
          }
          p("META,linsolver," + g("krylov", "cg") + "+none,matrixfree");
        }
        m.sol(sol).feature("t1").feature("fc1").set("linsolver", "i1");
      }
    } else {
      p("META,timemethodexp," + m.sol(sol).feature("t1").getString("timemethodexp"));
      p("META,tstepping," + m.sol(sol).feature("t1").getString("tstepping"));
    }

    // study.run() goes through the study's "results while solving" handling, which is what
    // fills probe tables; sol.runAll() solves the same sequence but leaves the probe table empty.
    String runmode = g("runmode", "study");
    p("META,runmode," + runmode);
    p("META,phase,solve_start");
    long t0 = System.nanoTime();
    try {
      if (runmode.equals("sol")) m.sol(sol).runAll();
      else m.study("std1").run();
    } catch (Throwable e) {
      p("META,solve_failed,1");
      p("WARN,solve," + e);
      p(trace(e));
    }
    double solveSec = (System.nanoTime() - t0) / 1e9;
    p("META,solve_s," + num(solveSec));

    if (g("diag", "0").equals("1")) {
      try { p("DIAG,sols," + String.join(",", m.sol().tags())); } catch (Throwable e) { p("DIAG,sols," + e); }
      try { p("DIAG,dsets," + String.join(",", m.result().dataset().tags())); } catch (Throwable e) { p("DIAG,dsets," + e); }
      String[] cands = dg ? new String[]{"vy", "vx", "elte.vy"} : new String[]{"v", "vt", "ut", "solid.u_tY"};
      int q = 0;
      for (String ex : cands) {
        q++;
        try {
          double[][] r = evalPoint(m, "dg" + q, "rcv1", new String[]{ex});
          double mx = 0;
          for (double[] row : r) for (double v : row) mx = Math.max(mx, Math.abs(v));
          p("DIAG,expr_ok," + ex + ",max=" + mx);
        } catch (Throwable e) {
          String msg = String.valueOf(e.getMessage()).replace('\n', ' ').replace('\r', ' ');
          p("DIAG,expr_fail," + ex + "," + msg.substring(0, Math.min(160, msg.length())));
        }
      }
    }

    // Receiver time histories -> stdout as SIG,t,R1vy,R1vx,R2vy,R2vx
    try {
      double[][] a = cols(evalPoint(m, "pev1", "rcv1", new String[]{"t", vy, vx}), 3);
      double[][] b = cols(evalPoint(m, "pev2", "rcv2", new String[]{vy, vx}), 2);
      p("META,rows," + a[0].length);
      p("HDR,t,R1vy,R1vx,R2vy,R2vx");
      StringBuilder sb = new StringBuilder();
      for (int i = 0; i < a[0].length; i++) {
        sb.setLength(0);
        sb.append("SIG");
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", a[0][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", a[1][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", a[2][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", b[0][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", b[1][i]));
        p(sb.toString());
      }
    } catch (Throwable e) { p("WARN,eval," + e); p(trace(e)); }

    // Keep the full time-dependent solution for the interactive Desktop model.
    m.label("Pristine.mph");
    m.title("Lamb waves | Pristine | 200 kHz");
    m.result().create("wave", "PlotGroup2D");
    m.result("wave").label("Vertical velocity  |  vt  |  0-100 us");
    m.result("wave").set("data", "dset1");
    m.result("wave").create("surf", "Surface");
    m.result("wave").feature("surf").set("expr","vt");
    m.result("wave").feature("surf").set("unit","mm/s");
    try {
      m.result("wave").feature("surf").set("colortable", "Wave");
      m.result("wave").set("looplevel",new int[]{241});
    } catch (Exception e) {p("VIEW,style,"+e);}
    try {
      m.result("wave").feature("surf").create("stretch", "Deform");
      m.result("wave").feature("surf").feature("stretch").set("expr",new String[]{"0","19*y"});
      m.result("wave").feature("surf").feature("stretch").set("scaleactive",true);
      m.result("wave").feature("surf").feature("stretch").set("scale",1);
      m.result("wave").label("Vertical velocity | thickness x20 for display");
    } catch (Exception e) {
      p("VIEW,stretch,"+e);
      try {m.result("wave").feature("surf").feature().remove("stretch");} catch (Exception ignored) {}
    }
    try {
      m.result().create("trace", "PlotGroup1D");
      m.result("trace").label("R1 and R2  |  vertical velocity");
      m.result("trace").set("data","dset1");
      for (int q=1;q<=2;q++) {
        String id="pt"+q;
        m.result("trace").create(id,"PointGraph");
        m.result("trace").feature(id).selection().named("rcv"+q);
        m.result("trace").feature(id).set("expr","vt");
        m.result("trace").feature(id).set("unit","mm/s");
        m.result("trace").feature(id).label(q==1 ? "R1  (50 mm)" : "R2  (150 mm)");
      }
      m.result("trace").run();
    } catch (Exception e) {p("VIEW,trace,"+trace(e));}
    try { m.result("wave").run(); } catch (Exception e) {p("VIEW,plot,"+trace(e));}
    try { m.save(outdir+"\\Pristine.mph"); p("VIEW,saved,1"); } catch (Exception e) {p("VIEW,save,"+trace(e));}

    // Sample Eulerian coordinates on the reference rectangle. The void is masked at rendering.
    int nx=2001, ny=9;
    double[][] xy=new double[2][nx*ny];
    for(int j=0;j<ny;j++) for(int i=0;i<nx;i++){
      int sampleIndex=j*nx+i;
      xy[0][sampleIndex]=i*0.000125;
      xy[1][sampleIndex]=j*0.000125;
      if(notch && i>796 && i<804 && j>4) xy[1][sampleIndex]=0.0005;
    }
    m.result().numerical().create("field","Interp");
    m.result().numerical("field").set("data","dset1");
    m.result().numerical("field").set("expr",new String[]{"vt"});
    m.result().numerical("field").setInterpolationCoordinates(xy);
    double[][] vals = m.result().numerical("field").getData(0);
    p("VIEW,shape,"+vals.length+","+vals[0].length);
    for(int sampleIndex=0;sampleIndex<vals.length;sampleIndex++){
      java.nio.ByteBuffer vbuf=java.nio.ByteBuffer.allocate(vals[sampleIndex].length*4);
      for(double v0:vals[sampleIndex]) vbuf.putFloat((float)v0);
      p("FIELD,"+sampleIndex+","+java.util.Base64.getEncoder().encodeToString(vbuf.array()));
    }
    m.result().numerical().remove("field");

    p("META,phase,done");
    return m;
  }

  static void box(Model m, String tag, int dim, double x0, double x1, double y0, double y1) {
    m.component("comp1").selection().create(tag, "Box");
    m.component("comp1").selection(tag).set("entitydim", dim);
    m.component("comp1").selection(tag).set("xmin", x0);
    m.component("comp1").selection(tag).set("xmax", x1);
    m.component("comp1").selection(tag).set("ymin", y0);
    m.component("comp1").selection(tag).set("ymax", y1);
    m.component("comp1").selection(tag).set("condition", "inside");
  }

  static double[][] evalPoint(Model m, String tag, String sel, String[] exprs) {
    m.result().numerical().create(tag, "EvalPoint");
    m.result().numerical(tag).selection().named(sel);
    m.result().numerical(tag).set("expr", exprs);
    double[][] r = m.result().numerical(tag).getReal();
    p("META,shape_" + tag + "," + r.length + "x" + (r.length > 0 ? r[0].length : 0));
    return r;
  }

  /** Return the data as [expression][time]; Point Evaluation may hand it back either way round. */
  static double[][] cols(double[][] r, int nExpr) {
    if (r.length == nExpr) return r;
    double[][] t = new double[nExpr][r.length];
    for (int i = 0; i < r.length; i++) for (int j = 0; j < nExpr; j++) t[j][i] = r[i][j];
    return t;
  }
}
