    m.label("Plate3D.mph");
    m.title("3D Lamb waves | symmetry half-model | 200 kHz");
    m.result().create("wave", "PlotGroup3D");
    m.result("wave").label("Vertical velocity | wt | 0-50 us");
    m.result("wave").set("data","dset1");
    m.result("wave").create("surf","Surface");
    m.result("wave").feature("surf").set("expr","wt");
    m.result("wave").feature("surf").set("unit","mm/s");
    try {
      m.result("wave").feature("surf").set("colortable","Wave");
      m.result("wave").set("looplevel",new int[]{97});
      m.result("wave").run();
    } catch (Exception e) {p("VIEW,plot,"+trace(e));}
    try {m.save(outdir+"\\Plate3D.mph");} catch (IOException exc) {throw new RuntimeException(exc);}
    p("VIEW,saved,1");
    int nx=141, ny=61;
    double[][] xy=new double[3][nx*ny];
    for(int j=0;j<ny;j++) for(int i=0;i<nx;i++){
      int idx=j*nx+i;
      xy[0][idx]=i*0.0005;
      xy[1][idx]=j*0.0005;
      xy[2][idx]=0.001;
    }
    m.result().numerical().create("field","Interp");
    m.result().numerical("field").set("data","dset1");
    m.result().numerical("field").set("expr",new String[]{"wt"});
    m.result().numerical("field").setInterpolationCoordinates(xy);
    double[][] vals=m.result().numerical("field").getData(0);
    p("VIEW,shape,"+vals.length+","+vals[0].length);
    for(int frame=0;frame<vals.length;frame++){
      java.nio.ByteBuffer buf=java.nio.ByteBuffer.allocate(vals[frame].length*4);
      for(double zval:vals[frame]) buf.putFloat((float)zval);
      p("FIELD,"+frame+","+java.util.Base64.getEncoder().encodeToString(buf.array()));
    }
    m.result().numerical().remove("field");

