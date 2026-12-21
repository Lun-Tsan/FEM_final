"""Create presentation-sized figures from the verified tables, no COMSOL required."""
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, FuncFormatter
import numpy as np

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'figures'
OUT.mkdir(exist_ok=True)
NAVY='#112946'
MUTED='#435b71'
GRID='#dfe7ed'
BLUE='#2265b5'
TEAL='#008479'
ORANGE='#cb551a'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':12,'text.color':NAVY,
                     'axes.labelcolor':MUTED,'xtick.color':MUTED,'ytick.color':NAVY,
                     'axes.spines.top':False,'axes.spines.right':False,
                     'axes.spines.left':False,'axes.spines.bottom':False,
                     'xtick.major.size':0,'ytick.major.size':0,'axes.axisbelow':True,
                     'grid.color':GRID, 'axes.titleweight':'bold','axes.titlelocation':'left'})

def table(name):
    with (ROOT/'tables'/name).open(encoding='utf-8') as f:
        return list(csv.DictReader(f))

def header(f,section,title,subtitle):
    f.text(.045,.93,'LAMB WAVES     /     '+section,fontsize=11,weight='bold',color=TEAL)
    f.text(.045,.84,title,fontsize=23,weight='bold')
    f.text(.045,.78,subtitle,fontsize=12.4,color=MUTED)

def save(f,name,foot):
    f.text(.045,.045,foot,fontsize=10.2,color=MUTED,linespacing=1.5)
    f.savefig(OUT/(name+'.png'),dpi=155,facecolor='white')
    f.savefig(OUT/(name+'.svg'),facecolor='white')
    plt.close(f)

def controls():
    pairs=table('matrix_free.csv')
    rows={r['case']:r for r in table('pristine.csv')}
    f,axs=plt.subplots(1,3,figsize=(14.4,8.1))
    f.subplots_adjust(left=.194,right=.97,bottom=.19,top=.655,wspace=.26)
    header(f,'01    SOLVER CONTROL','Assembled and matrix-free CG on matched meshes',
           'Generalized-α    /    quadratic serendipity elements    /    no preconditioner    /    14 CPU threads')
    labs=[]
    for pair in pairs:
        r=rows[pair['assembled']]
        labs.append('%sD   ·   %s DOF\n%s mm   /   %g ns'%(r['dim'],format(int(r['dof']),','),r['h_mm'],float(r['dt_ns'])))
    for i,(ax,(title,a,b)) in enumerate(zip(axs,[('Study time (s)','cg_study_s','mf_study_s'),
                                          ('Iterations per step','cg_it_step','mf_it_step'),
                                          ('Peak working set (MiB)','cg_peak_MiB','mf_peak_MiB')])):
        ax.set_title(title,pad=14,fontsize=13)
        for j,p in enumerate(pairs):
            ax.axhline(j+.5,color=GRID,lw=.9)
            for key,dy,col in [(a,-.14,BLUE),(b,.14,ORANGE)]:
                val=float(p[key])
                ax.text(.005,j+dy,f'{val:,.1f}' if i==2 else f'{val:,.2f}',va='center',ha='left',color=col,weight='bold',fontsize=13)
            ratio=float(p[b])/float(p[a])
            ax.text(.97,j,f'{ratio:.2f}×' if i!=2 else f'{100*(ratio-1):+.1f}%',ha='right',va='center',fontsize=14,weight='bold')
        ax.set(xlim=(0,1),ylim=(3.54,-.54),xticks=[],yticks=range(4),yticklabels=labs if i==0 else ['']*4)
        ax.tick_params(axis='y',pad=16,labelsize=11.5)
    f.text(.045,.71,'Assembled CG',color=BLUE,weight='bold')
    f.text(.045,.675,'Matrix-free CG',color=ORANGE,weight='bold')
    save(f,'01_CG_comparison','Ratios divide matrix-free by assembled CG. Memory changes use the assembled run as baseline. Peaks cover the COMSOL parent process.\nSingle runs across two sessions. The two 0.25 mm rows use different time steps. The 3D run covers 50 µs, the 2D runs cover 100 µs.')

def accuracy():
    d=table('accuracy_2d.csv')
    names={'direct':'MUMPS','cg':'Assembled CG','amg':'CG + AMG','mf':'Matrix-free CG','dg4':'Explicit dG4',
           'cg1':'Explicit CG1, lumped','cg1c':'Explicit CG1, consistent'}
    f,axs=plt.subplots(1,3,figsize=(14.4,8.1))
    f.subplots_adjust(left=.216,right=.96,bottom=.205,top=.655,wspace=.2)
    header(f,'02    TIME TO ACCURACY','Fastest tested runs at each error threshold',
           '2D pristine plate    /    100 µs simulated    /    pooled relative L2 across four velocity signals    /    study time in seconds')
    for i,(ax,t) in enumerate(zip(axs,[10,5,1])):
        ax.set_title('≤ %g%% error'%t,pad=15,fontsize=14)
        ax.set_xscale('log')
        ax.minorticks_off()
        ax.set(xlim=(2,1700),ylim=(6.55,-.55),yticks=range(7),yticklabels=list(names.values()) if i==0 else ['']*7)
        ax.xaxis.set_major_locator(FixedLocator([3,10,30,100,300,1000]))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_:'%g'%x))
        ax.tick_params(axis='x',pad=7,labelsize=10)
        ax.tick_params(axis='y',pad=12,labelsize=11.8)
        ax.grid(axis='x')
        for j,k in enumerate(names):
            row=next(r for r in d if r['metric']=='global_pct' and r['method']==k and int(r['target_pct'])==t)
            if row['study_s']:
                sec=float(row['study_s'])
                color=BLUE if j<4 else TEAL
                ax.hlines(j,2,sec,lw=3,color=color)
                ax.plot(sec,j,'o',ms=8,color=color)
                ax.text(sec*1.24,j,('%.2f'%sec if sec<100 else '%.1f'%sec),va='center',fontsize=11.5,color=color,weight='bold')
            else:
                ax.text(3,j,'Not reached',va='center',color=MUTED,fontsize=11.5)
        ax.axhline(3.5,color=GRID)
    save(f,'02_accuracy','Blue = implicit. Green = explicit. Time axes are logarithmic. The dG4 reference at h = 0.25 mm is excluded from the candidates.\nEach method covers a different set of meshes and steps. Values are single measurements. Small timing differences do not establish a ranking.')

def convergence():
    f,axs=plt.subplots(1,2,figsize=(14.4,8.1))
    f.subplots_adjust(left=.095,right=.95,top=.65,bottom=.22,wspace=.28)
    header(f,'03    TEMPORAL REFINEMENT','Time-step refinement on the pristine plate',
           'MUMPS    /    generalized-α    /    100 µs simulated    /    identical output times at both receivers')
    ax=axs[0]
    rs=[r for r in table('pristine.csv') if r['dim']=='2' and r['method']=='direct']
    for h,col,mk in [(0.5,TEAL,'s'),(0.25,BLUE,'o'),(0.125,ORANGE,'^')]:
        xy=sorted([(float(r['dt_ns']),float(r['global_pct'])) for r in rs if float(r['h_mm'])==h and float(r['dt_ns'])<=125])
        ax.plot(*zip(*xy),marker=mk,lw=2.2,ms=8,label='h = %g mm'%h,color=col)
    ax.set_title('Difference from dG4 reference',pad=18,fontsize=14)
    ax.set_yscale('log')
    ax.minorticks_off()
    ax.set_yticks([.2,.5,1,2,5,10],labels=['0.2','0.5','1','2','5','10'])
    ax.set_ylabel('Pooled relative L2 (%)',labelpad=8)
    ax.legend(frameon=False,loc='upper left',fontsize=11)
    ax=axs[1]
    c=table('time_order.csv')
    ax.set_title('Time self-convergence at h = 0.25 mm',pad=18,fontsize=14)
    ds=[float(r['observed_order']) for r in c]
    ax.bar([0,1],ds,width=.45,color=[BLUE,TEAL])
    ax.axhline(2,color=NAVY,ls='--',lw=1.5)
    ax.set_xticks([0,1],labels=['125 → 62.5 → 31.25','62.5 → 31.25 → 15.625'],fontsize=11)
    ax.set(ylabel='Observed order',xlabel='Successive time steps (ns)',ylim=(0,2.45))
    for i,v in enumerate(ds):
        ax.text(i,v+.095,f'{v:.4f}',ha='center',weight='bold',fontsize=14)
    ax.grid(axis='y')
    ax=axs[0]
    ax.set_xscale('log',base=2)
    ax.set_xticks([15.625,31.25,62.5,125],labels=['15.625','31.25','62.5','125'])
    ax.set_xlabel('Time step (ns)')
    ax.grid()
    for ax in axs: ax.tick_params(axis='both',pad=8)
    save(f,'03_time_step','Left: each point includes both spatial and temporal error. Right: order is calculated from differences of adjacent time-step solutions on one mesh.\nThe dashed line marks order 2. The self-convergence calculation uses no dG4 reference.')

if __name__=='__main__':
    controls()
    accuracy()
    convergence()
