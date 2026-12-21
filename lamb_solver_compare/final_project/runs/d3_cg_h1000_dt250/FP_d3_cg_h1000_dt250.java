import com.comsol.model.*;
import com.comsol.model.util.*;
import java.io.*;
import java.util.*;

/**
 * 3D Lamb-wave plate, half model with a symmetry plane at y = 0, part-through notch,
 * for comparing explicit, implicit and matrix-free time integration in COMSOL 6.4.
 * Same physics and solver settings as LambPlate2D.java.tmpl; see that file for the
 * COMSOL batch restrictions (no getenv, no java.io writes, single class).
 *
 * Plate 70 x 30 (half width) x 1 mm, steel. A 5 x 5 mm square on the top face, centred
 * on the symmetry line at x = 10 mm, carries the 200 kHz 5-cycle Hann burst (normal load).
 * Notch 1 mm wide, 10 mm long (5 mm in the half model), 0.5 mm deep at x = 40 mm.
 * Receivers on the symmetry line, top face: R1 x = 25 mm, R2 x = 55 mm.
 * The geometry is a union of blocks on a tensor grid, so the bottom faces get a mapped
 * quad mesh and every block is swept: an all-hex mesh, as close as possible to the 2D one.
 *
 * CFG keys as in 2D (method, h, order, dt, rhoinf, direct, krylov, mg, dtout, store, save,
 * runmode, notch, diag, outdir) plus:
 *   lx, w   plate length and half width [m]     default 0.07, 0.03
 *   tend    end time [s]                        default 50e-6
 *
 * stdout:  META,...  WARN,...  HDR,t,R1vz,R1vx,R2vz,R2vx  SIG,...   (vz = out of plane)
 */
public class FP_d3_cg_h1000_dt250 {
  static final String CFG = "method=imp_cg;h=1000e-6;dt=250e-9;tend=50e-6;notch=0";
  static Map<String, String> cfg = new HashMap<String, String>();

  static void p(String s) { System.out.println(s); }
  static String trace(Throwable e) { StringWriter sw = new StringWriter(); e.printStackTrace(new PrintWriter(sw)); return sw.toString(); }
  static String g(String k, String def) { String v = cfg.get(k); return (v == null || v.length() == 0) ? def : v; }
  static double gd(String k, double def) { String v = cfg.get(k); return (v == null || v.length() == 0) ? def : Double.parseDouble(v); }
  static String num(double v) { return String.format(Locale.ROOT, "%.10g", v); }
  static String msg(Throwable e) { String s = String.valueOf(e.getMessage()).replace('\n', ' ').replace('\r', ' '); return s.substring(0, Math.min(200, s.length())); }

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
    double h = gd("h", 1e-3);
    String order = expcg ? "1" : g("order", dg ? "4" : "2s");
    double dt = gd("dt", 0.25e-6);
    double tend = gd("tend", 50e-6);
    double dtout = gd("dtout", 0.0625e-6);
    String outdir = g("outdir", "");
    boolean notch = !g("notch", "1").equals("0");

    double Lx = gd("lx", 0.07), W = gd("w", 0.03), d = 1e-3;
    double xs0 = 0.010, a = 5e-3;
    double xR1 = 0.025, xn = 0.040, wn = 1e-3, hn = 0.5e-3, ln = 10e-3, xR2 = 0.055;

    p("META,dim,3");
    p("META,method," + method);
    p("META,physics," + phys);
    p("META,notch," + (notch ? "1" : "0"));
    p("META,h," + num(h));
    p("META,order," + order);
    if (implicit) p("META,dt," + num(dt));
    p("META,tend," + num(tend));
    p("META,dtout," + num(dtout));

    Model m = ModelUtil.create("Model");
    m.param().set("Lx", num(Lx) + "[m]", "Plate length");
    m.param().set("W", num(W) + "[m]", "Half width (symmetry plane at y = 0)");
    m.param().set("d", num(d) + "[m]", "Plate thickness");
    m.param().set("f0", "200[kHz]", "Center frequency of the tone burst");
    m.param().set("Nc", "5", "Number of cycles in the burst");
    m.param().set("P0", "1[MPa]", "Load amplitude");
    m.param().set("h_el", num(h) + "[m]", "Target element size");

    m.component().create("comp1", true);
    m.component("comp1").geom().create("geom1", 3);
    double[] xs = {0, xs0 - a / 2, xs0 + a / 2, xR1, xn - wn / 2, xn + wn / 2, xR2, Lx};
    double[] ys = {0, a / 2, ln / 2, W};
    double[] zs = {0, d - hn, d};
    int k = 0;
    for (int i = 0; i < xs.length - 1; i++) {
      for (int j = 0; j < ys.length - 1; j++) {
        for (int l = 0; l < zs.length - 1; l++) {
          if (notch && i == 4 && j <= 1 && l == 1) continue; // notch: x 39.5-40.5 mm, y 0-5 mm, z 0.5-1 mm
          k++;
          String b = "b" + k;
          m.component("comp1").geom("geom1").create(b, "Block");
          m.component("comp1").geom("geom1").feature(b).set("pos", new String[]{num(xs[i]), num(ys[j]), num(zs[l])});
          m.component("comp1").geom("geom1").feature(b).set("size", new String[]{num(xs[i + 1] - xs[i]), num(ys[j + 1] - ys[j]), num(zs[l + 1] - zs[l])});
        }
      }
    }
    m.component("comp1").geom("geom1").run();
    p("META,blocks," + k);

    double eps = 1e-7;
    box(m, "src", 2, xs0 - a / 2 - eps, xs0 + a / 2 + eps, -eps, a / 2 + eps, d - eps, d + eps);
    box(m, "rcv1", 0, xR1 - eps, xR1 + eps, -eps, eps, d - eps, d + eps);
    box(m, "rcv2", 0, xR2 - eps, xR2 + eps, -eps, eps, d - eps, d + eps);
    box(m, "symf", 2, -eps, Lx + eps, -eps, eps, -eps, d + eps);
    box(m, "bot", 2, -eps, Lx + eps, -eps, W + eps, -eps, eps);
    box(m, "lay1", 3, -eps, Lx + eps, -eps, W + eps, -eps, d - hn + eps);
    box(m, "lay2", 3, -eps, Lx + eps, -eps, W + eps, d - hn - eps, d + eps);
    for (String s : new String[]{"src", "rcv1", "rcv2", "symf", "bot", "lay1", "lay2"}) {
      try { p("META,sel_" + s + "," + m.component("comp1").selection(s).entities().length); }
      catch (Throwable e) { p("WARN,sel_" + s + "," + msg(e)); }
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
    } catch (Throwable e) { p("WARN,order," + msg(e)); }
    m.component("comp1").physics(ptag).create("bndl1", "BoundaryLoad", 2);
    m.component("comp1").physics(ptag).feature("bndl1").selection().named("src");
    String pulse = "-P0*sin(2*pi*f0*t)*0.5*(1-cos(2*pi*f0*t/Nc))*(t<Nc/f0)";
    m.component("comp1").physics(ptag).feature("bndl1").set("forceType", "ForceArea");
    m.component("comp1").physics(ptag).feature("bndl1").set("forceReferenceArea", new String[]{"0", "0", pulse});

    // Symmetry plane y = 0: normal velocity / displacement zero, free in the plane.
    String[] symTypes = dg ? new String[]{"Symmetry", "SymmetrySolid"} : new String[]{"SymmetrySolid", "Symmetry", "Roller"};
    String symUsed = null;
    for (String st : symTypes) {
      try {
        m.component("comp1").physics(ptag).create("sym1", st, 2);
        m.component("comp1").physics(ptag).feature("sym1").selection().named("symf");
        symUsed = st;
        break;
      } catch (Throwable e) {
        p("WARN,sym_" + st + "," + msg(e));
        try { m.component("comp1").physics(ptag).feature().remove("sym1"); } catch (Throwable e2) { }
      }
    }
    if (symUsed == null) throw new RuntimeException("no symmetry boundary condition could be created");
    p("META,symmetry," + symUsed);

    m.component("comp1").mesh().create("mesh1");
    m.component("comp1").mesh("mesh1").feature("size").set("custom", "on");
    m.component("comp1").mesh("mesh1").feature("size").set("hmax", num(h));
    m.component("comp1").mesh("mesh1").feature("size").set("hmin", num(h / 10));
    m.component("comp1").mesh("mesh1").create("map1", "Map");
    m.component("comp1").mesh("mesh1").feature("map1").selection().geom("geom1", 2);
    m.component("comp1").mesh("mesh1").feature("map1").selection().named("bot");
    m.component("comp1").mesh("mesh1").create("swe1", "Sweep");
    m.component("comp1").mesh("mesh1").feature("swe1").selection().geom("geom1", 3);
    m.component("comp1").mesh("mesh1").feature("swe1").selection().named("lay1");
    m.component("comp1").mesh("mesh1").create("swe2", "Sweep");
    m.component("comp1").mesh("mesh1").feature("swe2").selection().geom("geom1", 3);
    m.component("comp1").mesh("mesh1").feature("swe2").selection().named("lay2");
    m.component("comp1").mesh("mesh1").run();
    try { p("META,num_elem," + m.component("comp1").mesh("mesh1").getNumElem()); }
    catch (Throwable e) { p("WARN,num_elem," + msg(e)); }
    try { p("META,num_hex," + m.component("comp1").mesh("mesh1").getNumElem("hex")); }
    catch (Throwable e) { p("WARN,num_hex," + msg(e)); }

    String vz = dg ? "vz" : "wt";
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
      } catch (Throwable e) { p("WARN,outputmap," + msg(e)); }
    }
    if (expcg) {
      // Explicit Dynamics mass matrix: lumped (default, diagonal) or consistent (a linear solve every step)
      String mass = g("mass", "lumped");
      try { m.study("std1").feature("st").set("mlinsolver", mass); p("META,mass," + mass); }
      catch (Throwable e) { p("WARN,mass," + msg(e)); }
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
      m.sol(sol).feature("t1").set("consistent", "off");
      if (method.equals("imp_direct")) {
        m.sol(sol).feature("t1").feature("dDef").set("linsolver", g("direct", "mumps"));
        m.sol(sol).feature("t1").feature("fc1").set("linsolver", "dDef");
        p("META,linsolver," + g("direct", "mumps"));
      } else {
        // 3D auto-sequences already hold a suggested iterative solver "i1" (2D ones do not):
        // drop it so both dimensions start from the same fresh Iterative node
        try { m.sol(sol).feature("t1").feature().remove("i1"); p("META,i1,default_removed"); } catch (Throwable e) { }
        m.sol(sol).feature("t1").create("i1", "Iterative");
        m.sol(sol).feature("t1").feature("i1").set("linsolver", g("krylov", "cg"));
        if (method.equals("imp_amg")) {
          m.sol(sol).feature("t1").feature("i1").create("mg1", "Multigrid");
          m.sol(sol).feature("t1").feature("i1").feature("mg1").set("prefun", g("mg", "amg"));
          p("META,linsolver," + g("krylov", "cg") + "+" + g("mg", "amg"));
        } else {
          m.sol(sol).feature("t1").feature("aDef").set("matrixformat", method.equals("imp_cg") ? "sparse" : "matrixfree");
          try {
            m.sol(sol).feature("t1").feature("i1").feature().remove("ilDef");
            p("META,precond,removed");
          } catch (Throwable e) {
            try { m.sol(sol).feature("t1").feature("i1").feature("ilDef").active(false); p("META,precond,deactivated"); }
            catch (Throwable e2) { p("WARN,precond," + msg(e2)); }
          }
          p("META,linsolver," + g("krylov", "cg") + (method.equals("imp_cg") ? "+none,sparse" : "+none,matrixfree"));
        }
        m.sol(sol).feature("t1").feature("fc1").set("linsolver", "i1");
      }
    } else {
      p("META,timemethodexp," + m.sol(sol).feature("t1").getString("timemethodexp"));
      p("META,tstepping," + m.sol(sol).feature("t1").getString("tstepping"));
    }

    SolverFeature solverNode = m.sol(sol).feature("t1");
    String chosen = solverNode.feature("fc1").getString("linsolver");
    String fmt = solverNode.feature("aDef").getString("matrixformat");
    p("CHECK,linear,"+chosen+","+solverNode.feature(chosen).getString("linsolver")+","+fmt);
    if (!method.equals("imp_direct")) {
      SolverFeature it = solverNode.feature("i1");
      if (!chosen.equals("i1") || !"cg".equals(it.getString("linsolver"))) throw new RuntimeException("wrong solver");
      for (String tag: it.feature().tags()) {
        boolean on = it.feature(tag).isActive();
        p("CHECK,child,"+tag+","+on);
        if (on && !method.equals("imp_amg")) throw new RuntimeException("active preconditioner "+tag);
      }
      for (String key: new String[]{"maxlinit","linsolver","rhob","tol","rtol","itrestart","prefuntype","errorchk"}) {
        try {p("CHECK,param,"+key+","+it.getString(key));} catch(Exception ignored) {}
      }
      if (method.equals("imp_amg")) {
        if (!it.feature("mg1").isActive() || !"amg".equals(it.feature("mg1").getString("prefun"))) throw new RuntimeException("AMG not active");
      } else if (!fmt.equals(method.equals("imp_cg") ? "sparse" : "matrixfree")) throw new RuntimeException("wrong format");
    } else if (!chosen.equals("dDef") || !"mumps".equals(solverNode.feature(chosen).getString("linsolver"))) throw new RuntimeException("wrong direct solver");
    String runmode = g("runmode", "study");
    p("META,runmode," + runmode);
    p("META,phase,solve_start");
    long t0 = System.nanoTime();
    try {
      if (runmode.equals("sol")) m.sol(sol).runAll();
      else m.study("std1").run();
    } catch (Throwable e) {
      p("META,solve_failed,1");
      p("WARN,solve," + msg(e));
      p(trace(e));
    }
    double solveSec = (System.nanoTime() - t0) / 1e9;
    p("META,solve_s," + num(solveSec));

    if (g("diag", "0").equals("1")) {
      String[] cands = dg ? new String[]{"vz", "vx", "elte.vz"} : new String[]{"wt", "ut", "solid.u_tZ"};
      int q = 0;
      for (String ex : cands) {
        q++;
        try {
          double[][] r = evalPoint(m, "dg" + q, "rcv1", new String[]{ex});
          double mx = 0;
          for (double[] row : r) for (double v : row) mx = Math.max(mx, Math.abs(v));
          p("DIAG,expr_ok," + ex + ",max=" + mx);
        } catch (Throwable e) { p("DIAG,expr_fail," + ex + "," + msg(e)); }
      }
    }

    try {
      double[][] ra = cols(evalPoint(m, "pev1", "rcv1", new String[]{"t", vz, vx}), 3);
      double[][] rb = cols(evalPoint(m, "pev2", "rcv2", new String[]{vz, vx}), 2);
      p("META,rows," + ra[0].length);
      p("HDR,t,R1vz,R1vx,R2vz,R2vx");
      StringBuilder sb = new StringBuilder();
      for (int i = 0; i < ra[0].length; i++) {
        sb.setLength(0);
        sb.append("SIG");
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", ra[0][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", ra[1][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", ra[2][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", rb[0][i]));
        sb.append(',').append(String.format(Locale.ROOT, "%.9e", rb[1][i]));
        p(sb.toString());
      }
    } catch (Throwable e) { p("WARN,eval," + msg(e)); p(trace(e)); }

    if (outdir.length() > 0 && g("save", "0").equals("1")) {
      try { m.sol(sol).clearSolutionData(); } catch (Throwable e) { p("WARN,clear," + msg(e)); }
      try { m.save(outdir + "\\model.mph"); p("META,saved,1"); } catch (Throwable e) { p("WARN,save," + msg(e)); }
    }
    p("META,phase,done");
    return m;
  }

  static void box(Model m, String tag, int dim, double x0, double x1, double y0, double y1, double z0, double z1) {
    m.component("comp1").selection().create(tag, "Box");
    m.component("comp1").selection(tag).set("entitydim", dim);
    m.component("comp1").selection(tag).set("xmin", x0);
    m.component("comp1").selection(tag).set("xmax", x1);
    m.component("comp1").selection(tag).set("ymin", y0);
    m.component("comp1").selection(tag).set("ymax", y1);
    m.component("comp1").selection(tag).set("zmin", z0);
    m.component("comp1").selection(tag).set("zmax", z1);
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

  static double[][] cols(double[][] r, int nExpr) {
    if (r.length == nExpr) return r;
    double[][] t = new double[nExpr][r.length];
    for (int i = 0; i < r.length; i++) for (int j = 0; j < nExpr; j++) t[j][i] = r[i][j];
    return t;
  }
}
