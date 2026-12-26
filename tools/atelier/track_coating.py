"""Integrate the circuit paint schedule under unit radiance in Cycles.

Twenty binder/flake combinations share the actual GLSL coating definitions.
Each has its own control, measured over a nonreflecting black substrate. Store
24 albedos per recipe, then 20 lacquer controls and 16 bare surface profiles.
The second measurement uses unsampled RGB colours, angles and lacquer widths.
"""
from pathlib import Path
from hashlib import sha256
from argparse import ArgumentParser
import sys
import re
import json

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
import coating as lab
from photography import wire,material,node

HERE=Path(__file__).parent
ROWS=20
DYES=lab.LEVELS*ROWS
HEIGHT=DYES+ROWS+lab.SURFACE_LEVELS
SCHEDULE=HERE/'track.glsl'


def paints():
    shader=SCHEDULE.read_text(encoding='utf-8')
    entries=re.findall(r'if\(finishIndex==(\d+)\.\)return vec3\(([0-9.,]+)\); // ([^\n]+)',shader)
    if [int(t[0]) for t in entries]!=list(range(ROWS)):raise ValueError('Paint schedule')
    result=[]
    for i,values,name in entries:
        coverage,roughness,metal=[round(float(c)*255)/255 for c in values.split(',')]
        thickness,ior={'pearl':(276,1.5+(1.38-1.5)*.43),
                       'flip':(380,1.5+(1.34-1.5)*.89)}.get(name,(0,1.5))
        result.append(dict(name=name,coat=coverage,metallic=metal,roughness=roughness,
                           widthNm=thickness,ior=ior,specular=.108 if i=='9' else .235))
    return result


def surface(gloss,entry,control):
    m,t,b=material(entry['name']+(' • control' if control else ''))
    if control:
        wire(t,b,'Base Color',(0.,0.,0.,1.))
        wire(t,b,'Specular IOR Level',0.)
    else:
        colour=node(t,'VertexColor',layer_name='Dye')
        wire(t,b,'Base Color',colour.outputs['Color'])
        wire(t,b,'Specular IOR Level',entry['specular'])
        wire(t,b,'Metallic',entry['metallic'])
        wire(t,b,'Roughness',entry['roughness'])
        wire(t,b,'Thin Film Thickness',entry['widthNm'])
        wire(t,b,'Thin Film IOR',entry['ior'])
    wire(t,b,'Coat IOR',1.48)
    wire(t,b,'Coat Weight',entry['coat'])
    wire(t,b,'Coat Roughness',entry['roughness']*(.318+.417*(1-gloss)))
    return m


def integrate(patches,mu,gloss,samples,threads,work,control=False):
    schedule=paints()
    return lab.measure(patches,mu,samples,threads,work,
                       cell_filter=True,materials=lambda:[surface(gloss,p,control) for p in schedule])


def pack(chart,controls):
    if not np.all(np.isfinite(chart)) or chart.min()<0 or chart.max()>1.13 or (chart.sum(0)>1.01).mean()>.01:
        raise ValueError('Unbounded radiance')
    if controls[1].max()>1e-5:raise ValueError('Diffuse control')
    if np.max(np.ptp(chart[1],axis=-1))>.001:raise ValueError('Non-neutral diffuse')
    top=controls[0].mean(axis=(1,3))
    chart=chart/np.maximum(1.,chart.sum(axis=0))[None,...]
    # Isolate the transmission through the lacquer from the front surface
    # lobe. The total of both lobes and diffuse cannot exceed unit energy.
    diffuse=chart[1].mean(axis=-1,keepdims=True)
    diffuse=np.minimum(diffuse,1.-top[:,None,:,None])
    glossy=np.maximum(0.,chart[0]-top[:,None,:,None])
    rows=np.concatenate((glossy,diffuse),axis=-1).reshape(-1,lab.STEPS,4)
    coating=np.zeros((ROWS,lab.STEPS,4),'f')
    coating[:,:,0]=top
    return np.concatenate((rows,coating)).astype('<f2')


def unpack(sheet):
    data=sheet[:DYES].reshape(ROWS,lab.LEVELS,lab.STEPS,4)
    front=sheet[DYES:DYES+ROWS,:,0][:,None,:,None]
    return data[...,:3]+front,np.broadcast_to(data[...,3:],data[...,:3].shape)


def evaluate(table,colours,mu,gloss,reference):
    u=gloss*(lab.FINISHES-1)
    i=min(int(u),lab.FINISHES-2)
    block=(1.-(u-i))*table[i].astype('f')+(u-i)*table[i+1].astype('f')
    result=lab.predict(mu,colours,np.stack(unpack(block)))
    delta=result-reference
    record=dict(gloss=gloss)
    for name,error in zip(('glossy','diffuse','total'),(delta[0],delta[1],delta.sum(axis=0))):
        err=np.abs(error)
        record[name]=dict(mean=float(err.mean()),p99=float(np.percentile(err,99)),max=float(err.max()))
    return record


def bare():
    return lab.unpainted(track=True)


def measure_bare(work,n,mu,threads,holdout):
    u=(np.arange(n)+.5)/n if holdout else np.linspace(.0,1.,n)
    return lab.measure(np.tile(u[:,None],(1,3)),mu,4096 if holdout else 8192,
                       threads,work,materials=bare,cell_filter=True)


def main(argv):
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('target',type=Path)
    ap.add_argument('--report',type=Path)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--threads',type=int,default=3)
    ap.add_argument('--probe',action='store_true',help='Check a small patch without installing a table')
    opts=ap.parse_args(argv)
    version=dict(engine=bpy.app.version_string,layers=paints(),integrator='cycles',format='rgba16Float')
    inputs=[Path(__file__),HERE/'coating.py']
    stamp=sha256(json.dumps(version,sort_keys=True).encode()+b''.join(p.read_bytes() for p in inputs)).hexdigest()
    # One resumable bank instead of one directory per shader revision.
    # Only the dedicated, stamped working bank may be reused or cleared.
    work=opts.work.absolute()/'coating'
    work.mkdir(parents=True,exist_ok=True)
    token=work/'source.sha256'
    names={'bare','bareCheck'}|{f'chart{i}' for i in range(5)}|{f'probe{i}' for i in range(len(lab.HOLDOUTS))}
    files={work/(name+'.npy') for name in names}
    if work.resolve()!=work or any(p not in files|{token} or not p.is_file() or p.is_symlink()
                                         for p in work.iterdir()):
        raise ValueError('Unexpected file or link in the coating bank')
    if not token.is_file() and any(work.iterdir()):
        raise ValueError('Coating bank is missing its receipt')
    def clear_bank():
        for path in files:
            if path.is_file() and not path.is_symlink():path.unlink()
        if token.is_file() and not token.is_symlink():token.unlink()
    if not opts.probe:
        if token.is_file() and token.read_text(encoding='ascii')!=stamp:
            clear_bank()
        token.write_text(stamp,encoding='ascii')
    steps=lab.STEPS
    levels=lab.LEVELS
    grey=np.tile((np.linspace(0,1,levels)**2)[:,None],(1,3))
    black=np.zeros((4,3))
    mu=np.linspace(.01,1,steps)
    def chart(g,spp):
        colour=integrate(grey,mu,g,spp,opts.threads,work)
        control=integrate(black,mu,g,spp,opts.threads,work,True)
        return pack(colour,control)
    if opts.probe:
        plate=chart(.75,512)
        assert np.isfinite(plate).all()
        print('Control plate',plate.shape,plate.dtype,'bounded',sum(unpack(plate.astype('f'))).max(),flush=True)
        return
    def result(name,make):
        path=work/(name+'.npy')
        if path.exists():
            return np.load(path,allow_pickle=False)
        array=make()
        np.save(path,array,allow_pickle=False)
        print('Measured',name,array.shape,flush=True)
        return array
    packed=np.stack([result('chart'+str(i),lambda:chart(g,8192)) for i,g in enumerate(np.linspace(0,1,5))])
    energy=np.stack([sum(unpack(block.astype('f'))) for block in packed])
    assert energy.min()>=0 and energy.max()<=1.001
    samples,angles=lab.probes()
    tests=[]
    for i,g in enumerate(lab.HOLDOUTS):
        truth=result('probe'+str(i),lambda:integrate(samples,angles,g,4096,opts.threads,work))
        stats=evaluate(packed,samples,angles,g,truth)
        print('Withheld',stats,flush=True)
        tests.append(stats)
    n=lab.SURFACE_LEVELS
    raw=result('bare',lambda:measure_bare(work,n,mu,opts.threads,False))
    bank=lab.encode_surfaces(raw)
    v=np.linspace(.013,.993,48)
    truth=result('bareCheck',lambda:measure_bare(work,13,v,opts.threads,True))
    checks=lab.surface_check(bank,truth,v)
    secondary=lab.reconstructed_surfaces(bank.astype('f')).sum(axis=0)
    assert secondary.min()>=0 and secondary.max()<=1.001
    for test in tests:
        for name in ('glossy','diffuse','total'):
            row=test[name]
            if not(row['mean']<.004 and row['p99']<.02 and row['max']<.09):raise ValueError(test)
    for row in checks:
        if not(row['mean']<.002 and row['p99']<.01 and row['max']<.04):raise ValueError(row)
    data=np.concatenate((packed,bank),axis=1)
    assert data.shape==(lab.FINISHES,HEIGHT,steps,4) and data.dtype==np.dtype('<f2')
    binary=data.tobytes()
    opts.target.parent.mkdir(parents=True,exist_ok=True)
    opts.target.write_bytes(binary)
    report=dict(**version,sha256=sha256(binary).hexdigest(),size=[steps,HEIGHT,lab.FINISHES],
                chartSamples=8192,probeSamples=4096,incidenceSamples=steps,linearAlbedos=levels,
                holdoutColours=len(samples),holdoutAngles=len(angles),glossLevels=lab.FINISHES,
                holdoutResponse=tests,maxUnitResponse=float(max(energy.max(),secondary.max())),
                unpainted=dict(profileLevels=n,holdoutProfiles=13,tests=checks),
                units='unit incident radiance',passes=['Glossy','Diffuse'],coatIOR=1.48)
    if opts.report:
        opts.report.parent.mkdir(parents=True,exist_ok=True)
        opts.report.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    if sha256(opts.target.read_bytes()).hexdigest()!=report['sha256']:
        raise ValueError('The installed coating table did not verify')
    clear_bank()
    print(opts.target,len(binary),'bytes',flush=True)


if __name__=='__main__':
    main(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:])
