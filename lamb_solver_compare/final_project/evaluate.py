"""Offline comparison. Run python -I evaluate.py after run.ps1 finishes.
Reads original and supplementary pristine sweeps directly, never modifies them.
"""
from pathlib import Path
import csv
import hashlib
import json
import re
import numpy as np

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / 'runs'
ADD = ROOT / 'runs'
OUT = ROOT / 'tables'
REF = {2: 'p_dg4_h250', 3: 'd3_dg4_h1000'}
PLAN = re.findall(r"'((?:p|d3)_[a-z]+_h[0-9]+_dt[0-9p]+)'", (ROOT/'run.ps1').read_text())
NAME = re.compile(r'(p|d3)_(direct|amg|mf|cg|cg1c?|dg4|cudss)_h([\dp]+)(?:_dt([\dp]+))?')
SOLVERS = {'direct':'mumps', 'cg':'cg+none,sparse', 'mf':'cg+none,matrixfree',
           'amg':'cg+amg', 'cudss':'cudss'}
HEAD = {2:'HDR,t,R1vy,R1vx,R2vy,R2vx', 3:'HDR,t,R1vz,R1vx,R2vz,R2vx'}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest().upper()


def read(d):
    case=d.name
    new=d.parent==ADD
    prefix,key,tagh,tagdt=NAME.fullmatch(case).groups()
    dim=2 if prefix=='p' else 3
    run=json.loads((d/'runner.json').read_text(encoding='utf-8-sig'))
    require(not run.get('killed') and run['exit']==0 and run['peak_ws_mb']>0,case+' runner')
    if new:
        require(run['case']==case and run['status']=='completed',case+' incomplete')
        require(digest(d/('FP_'+case+'.java'))==run['source_sha256'],case+' source change')
    elif case!=run['case']:
        require((case,run['case'])==('p_dg4_h500','dg4_h500_pristine'),case+' name mismatch')
    lines=(d/'stdout.txt').read_text(encoding='utf-8-sig').splitlines()
    m=dict(l.split(',',2)[1:] for l in lines if l.startswith('META,'))
    require(m.get('phase')=='done' and 'solve_failed' not in m and
            not any(l.startswith('WARN,') for l in lines),case+' failure/warning')
    require(m['notch']=='0' and int(m.get('dim',2))==dim and m['store']=='selection' and
            all(m['sel_'+t]=='1' for t in ('src','rcv1','rcv2')),case+' geometry')
    if dim==3:
        require(m['sel_symf']=='14' and m['num_hex']==m['num_elem'] and m['symmetry'],case+' mesh')
    require(HEAD[dim] in lines, case+' channels')
    a=np.array([l.split(',')[1:] for l in lines if l.startswith('SIG,')],dtype=float)
    n=1601 if dim==2 else 801
    require(a.shape==(n,5) and int(m['rows'])==n and np.isfinite(a).all() and
            np.allclose(a[:,0],np.arange(n)*62.5e-9,rtol=0,atol=1e-15) and
            np.all(np.linalg.norm(a[:,1:],axis=0)>0),case+' signal')
    log=(d/'batch.log').read_text(encoding='utf-8-sig')
    require('Using 1 socket with 14 cores' in log and 'Total time:' in log,case+' threads/log')
    dof=int(re.findall(r'degrees of freedom solved for:\s*(\d+)',log)[-1])
    last=next(l.split() for l in reversed(log.splitlines()) if re.match(r'^\s*\d+\s+[\d.eE+-]+\s+[\d.eE+-]+\s',l))
    steps=int(last[0])
    h=float(tagh.replace('p','.'))/1000
    require(abs(h-float(m['h'])*1e3)<1e-8,case+' h mismatch')
    dt=float(tagdt.replace('p','.')) if tagdt else None
    step=float(last[2])*1e9
    if key in SOLVERS:
        require(m['linsolver']==SOLVERS[key] and m['order']=='2s' and 'Generalized alpha' in log and
                abs(step-dt)<1e-5 and abs(float(m['dt'])*1e9-dt)<1e-5,case+' implicit setting')
        if key in ('cg','mf'):
            require(m.get('precond') in ('removed','deactivated'),case+' preconditioner')
        if new:
            checks={'cg':'i1,cg,sparse','mf':'i1,cg,matrixfree','direct':'dDef,mumps,auto','amg':'i1,cg,auto'}
            require('CHECK,linear,'+checks[key] in lines,case+' readback')
            if key in ('cg','mf'):
                require(not any(l.startswith('CHECK,child,') and l.endswith(',true') for l in lines),case+' active child')
    elif key=='dg4':
        require(m['order']=='4' and m['timemethodexp']=='erk',case+' DG')
    else:
        require(m['order']=='1' and m['timemethodexp']=='verlet' and
                m['mass']==('consistent' if key=='cg1c' else 'lumped'),case+' explicit')
    sec=float(m['solve_s'])
    it=int(last[-3]) if 'LinIt' in log else None
    if key in ('amg','cg','mf'):
        require(it and it>0,case+' iteration count')
    return dict(case=case,source='new' if new else 'previous',dim=dim,method=key,
                h_mm=h,dt_ns=dt,last_step_ns=round(step,6),elements=int(m['num_elem']),dof=dof,
                rows=n,steps=steps,study_s=sec,wall_s=run['wall_s'],peak_ws_MiB=run['peak_ws_mb'],
                linear_solves=int(last[-7]) if it else None,linear_iterations=it,
                it_per_step=it/steps if it else None,ms_per_step=1000*sec/steps,
                study_ms_per_iteration=1000*sec/it if it else None,
                timing_flag='reported overlap' if case=='d3_mf_h500_dt125' else '',
                ref=REF[dim],paired_direct_rel_L2=None),a[:,1:]


def write(file,rows):
    with (OUT/file).open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def rel(a,b):
    return np.linalg.norm(a-b)/np.linalg.norm(b)


def evaluate():
    require(len(PLAN)==len(set(PLAN))==11,'bad plan')
    paths=[d for d in sorted(BASE.iterdir()) if NAME.fullmatch(d.name) and
           not json.loads((d/'runner.json').read_text(encoding='utf-8-sig')).get('killed')]
    paths += [ADD/c for c in PLAN]
    require(len(set(d.name for d in paths))==len(paths),'duplicate case')
    rows={}; signals={}
    for d in paths:
        rows[d.name],signals[d.name]=read(d)
    OUT.mkdir(exist_ok=True)
    for case,r in rows.items():
        a=signals[case]
        b=signals[r['ref']]
        per=np.linalg.norm(a-b,axis=0)/np.linalg.norm(b,axis=0)
        r.update(global_pct=100*rel(a,b),mean_pct=100*per.mean(),worst_pct=100*per.max(),
                 **dict(zip(('r1_vert_pct','r1_x_pct','r2_vert_pct','r2_x_pct'),per*100)))
        if r['method'] in ('cg','mf','amg','cudss'):
            target=case.replace('_'+r['method']+'_','_direct_')
            require(all(r[k]==rows[target][k] for k in ('dim','elements','dof','dt_ns','steps','h_mm')),case+' paired mesh')
            r['paired_direct_rel_L2']=rel(a,signals[target])
    write('pristine.csv',list(rows.values()))
    write('new_runs.csv',[rows[c] for c in PLAN])
    pairs=[]
    for c in PLAN:
        if '_cg_' not in c: continue
        x=rows[c]; y=rows[c.replace('_cg_','_mf_')]
        pairs.append(dict(assembled=c,matrix_free=y['case'],dof=x['dof'],steps=x['steps'],
                          cg_study_s=x['study_s'],mf_study_s=y['study_s'],mf_over_cg_time=y['study_s']/x['study_s'],
                          cg_peak_MiB=x['peak_ws_MiB'],mf_peak_MiB=y['peak_ws_MiB'],
                          mf_ws_reduction_pct=100*(1-y['peak_ws_MiB']/x['peak_ws_MiB']),
                          cg_it_step=x['it_per_step'],mf_it_step=y['it_per_step'],
                          mf_over_cg_it=y['it_per_step']/x['it_per_step'],
                          mf_over_cg_amortized_cost=y['study_ms_per_iteration']/x['study_ms_per_iteration'],
                          rel_L2=rel(signals[c],signals[y['case']])))
    write('matrix_free.csv',pairs)
    bench=[r for r in rows.values() if r['dim']==2 and r['case']!=r['ref']]
    hits=[]
    for metric in ('global_pct','mean_pct','worst_pct'):
        for key in sorted(set(r['method'] for r in bench)):
            candidates=[r for r in bench if r['method']==key]
            for target in (10,5,1):
                eligible=[r for r in candidates if r[metric]<=target]
                best=min(eligible,key=lambda r:r['study_s'],default={})
                mem=min(eligible,key=lambda r:r['peak_ws_MiB'],default={})
                hits.append(dict(metric=metric,target_pct=target,method=key,n_tested=len(candidates),
                                 n_met=len(eligible),fastest=best.get('case'),study_s=best.get('study_s'),
                                 wall_s=best.get('wall_s'),error_pct=best.get(metric),peak_ws_MiB=best.get('peak_ws_MiB'),
                                 min_ws_case=mem.get('case'),min_ws_MiB=mem.get('peak_ws_MiB')))
    write('accuracy_2d.csv',hits)
    conv=[]
    for h,t in [(250,125),(250,62.5)]:
        c=['p_direct_h%d_dt%s'%(h,('%g'%(t/k)).replace('.','p')) for k in (1,2,4)]
        a,b,f=[signals[z] for z in c]
        p=np.log2(np.linalg.norm(a-b)/np.linalg.norm(b-f))
        conv.append(dict(coarse=c[0],middle=c[1],fine=c[2],observed_order=p,
                         extrapolated_global_pct=100*rel(f+(f-b)/3,signals[REF[2]])))
    write('time_order.csv',conv)
    return rows


if __name__=='__main__':
    results=evaluate()
    print('Verified',len(PLAN),'new runs and',len(results)-len(PLAN),'previous pristine runs.')
    for c in PLAN:
        r=results[c]
        print('%-28s %7.2f s %7.1f MiB %9.5f %%'%(c,r['study_s'],r['peak_ws_MiB'],r['global_pct']))
