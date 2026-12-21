"""Check archived COMSOL fields and their correspondence to original receiver histories."""
from pathlib import Path
import numpy as np
import base64, json, zipfile

ROOT=Path(__file__).resolve().parent
FILES={'Notched':('direct_h250_dt62p5',(401,9,2001)),
       'Pristine':('p_direct_h250_dt62p5',(401,9,2001)),
       'Plate3D':('d3_direct_h1000_dt250',(201,61,141))}

def signals(lines):
    return np.array([line.split(',')[1:] for line in lines if line.startswith('SIG,')],float)

def check(name):
    case,shape=FILES[name]
    path=ROOT/name
    with zipfile.ZipFile(path/(name+'.mph')) as z:
        assert z.testzip() is None
        assert any('sol' in f and f.endswith('.mphbin') for f in z.namelist())
        xml=z.read('dmodel.xml')
        assert b'wave' in xml and b'surf' in xml
    lines=(path/'out.txt').read_text(encoding='utf8').splitlines()
    assert 'META,phase,done' in lines and 'VIEW,saved,1' in lines
    assert not any(l.startswith('WARN,') for l in lines)
    raw=[l.split(',',2) for l in lines if l.startswith('FIELD,')]
    assert [int(r[1]) for r in raw]==list(range(shape[0]))
    field=np.array([np.frombuffer(base64.b64decode(r[2],validate=True),dtype='>f4') for r in raw],dtype=np.float32).reshape(shape)
    assert np.isfinite(field).all()
    sig=signals(lines)
    old=signals((ROOT.parent.parent/'runs'/case/'stdout.txt').read_text(encoding='utf8').splitlines())[::4]
    assert sig.shape==old.shape==(shape[0],5) and np.allclose(sig[:,0],old[:,0],rtol=0,atol=1e-14)
    receiver=field[:,0,[50,110]] if name=='Plate3D' else field[:,8,[400,1200]]
    def diff(a,b):return float(np.linalg.norm(a-b)/np.linalg.norm(b))
    rep=dict(source_case=case,output_us=0.25,frames=len(sig),
             relative_L2_all_channels_vs_original=diff(sig[:,1:],old[:,1:]),
             relative_L2_vertical_grid_vs_receivers=diff(receiver,sig[:,[1,3]]),
             max_abs_mm_s=float(np.max(abs(field))*1000))
    print(name,rep,flush=True)
    assert rep['relative_L2_all_channels_vs_original']<1e-4
    assert rep['relative_L2_vertical_grid_vs_receivers']<1e-5
    if name=='Notched':field[:,5:,797:804]=np.nan
    np.savez_compressed(path/'velocity.npz',field=field*1000,sig=sig[:,1:]*1000,us=sig[:,0]*1e6)
    return rep

if __name__=='__main__':
    report={name:check(name) for name in FILES}
    (ROOT/'verification.json').write_text(json.dumps(report,indent=2),encoding='utf8')
