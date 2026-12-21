    // Keep the full time-dependent solution for the interactive Desktop model.
    m.label("@@NAME@@.mph");
    m.title("Lamb waves | @@NAME@@ | 200 kHz");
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
    try { m.save(outdir+"\\@@NAME@@.mph"); p("VIEW,saved,1"); } catch (Exception e) {p("VIEW,save,"+trace(e));}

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

