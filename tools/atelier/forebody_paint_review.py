"""Fixed-region paint readings from track plates, independent composite renders.

Use the same inner sample bands for all stages. Never apply photograph colours
to the image. Values are relative sRGB observations, not spectrophotometry.
"""
from pathlib import Path
import os,json
from hashlib import sha256
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion

src=Path(__file__).resolve().parent
root=Path(os.environ['ATELIER_WORK_ROOT'])
ref=root/'shared'/'reference'
current=root/'latest'
study=current/'checks'
profile=current/'profile'
audit=current/'audit'
read=lambda p:json.loads(p.read_bytes())
digest=lambda p:sha256(p.read_bytes()).hexdigest()
entries=read(src.parents[1]/'assets_ref'/'index.json')['teams']
grid={r['model']:k for k,r in entries.items()}
camera={q['id']:q for q in read(src/'bahrain.json')['studies']}
FIELDS=('nose','tub','halo','hood','pod','front','floor','rear','tyre','wheel')
def images(code):
    team=grid[code]
    d=entries[team]['profile']
    path=ref/d['file']
    assert digest(path)==d['sha256']
    w,h=d['frame']
    assert [w,h]==camera[team]['frame']
    with Image.open(path)as im:
        y=h*(d['row']-1)
        raw=im.crop((0,y,w,y+h)).convert('RGB')
    receipt=study/(code+'-front-road.json')
    row=read(receipt if receipt.exists()else study/(code+'-plate-side.json'))
    file=audit/row['file']
    assert digest(file)==row['sha256']
    with Image.open(file)as frame:
        assert frame.size==(3*w,6*h)
        art=frame.crop((0,0,w*3,h*3)).convert('RGB')
    return raw,art,dict(photo=d['sha256'],shot=row['sha256'],file=row['file'])


def lab(rgb):
    q=rgb/255.
    lin=np.where(q<=.04045,q/12.92,((q+.055)/1.055)**2.4)
    v=lin@np.array([[.4124564,.3575761,.1804375],[.2126729,.7151522,.072175],
                    [.0193339,.119192,.9503041]]).T
    v/=np.array([.95047,1.,1.08883])
    f=np.where(v>(6/29)**3,np.cbrt(v),v*(29/6)**2/3+4/29)
    a,b,c=f.T
    return np.array([116.*b-16.,500*(a-b),200*(b-c)]).T


def measure(im,roi):
    rgb=np.array(im).reshape(-1,3).astype('f')
    vals={}
    for mask,v in roi.items():
        zone=rgb[v]
        d=lab(zone)
        mean=np.median(zone,axis=0)
        l=d[:,0]
        tint=np.linalg.norm(d[:,1:],axis=1)
        bright=tint>=np.percentile(tint,72.)
        paint=np.median(zone[bright],axis=0)
        body=np.percentile(l,[12.,38.,68.,91.,98.])
        chroma=np.median(d[bright],axis=0)
        vals[mask]=dict(n=len(v),rgb=mean.round(1).tolist(),dye=paint.round(1).tolist(),
                        light=body.round(2).tolist(),pigment=chroma.round(2).tolist(),
                        highlight=float((l>95.).mean()),shade=float((l<5.).mean()))
    return vals


def delta(a,b):
    score={}
    for k,p in a.items():
        q=b[k]
        shift=np.subtract(q['light'],p['light'])
        dye=np.subtract(q['pigment'],p['pigment'])
        dl=np.mean(abs(shift[:3]))
        dc=np.linalg.norm(dye[1:])
        dh=np.mean(abs(shift[3:]))
        score[k]=[round(float(v),3)for v in [dl,dc,dh,.45*dl+.35*dc+.2*dh]]
    return score


def review(code,edits=()):
    real,model,source=images(code)
    mask=profile/(code+'-course-index.npz')
    source['mask']=digest(mask)
    with np.load(mask,allow_pickle=False)as d:
        bands={k:d[k].astype('i')for k in FIELDS}
    size=real.size
    states={'photo':measure(real,bands),'base':measure(model.resize(size,Image.Resampling.LANCZOS),bands)}
    for name,p in edits:
        source[name]=digest(p)
        with Image.open(p)as im:
            assert abs(im.width/im.height-size[0]/size[1])<.01
            states[name]=measure(im.convert('RGB').resize(size,Image.Resampling.LANCZOS),bands)
    error={name:delta(states['photo'],row)for name,row in states.items()if name!='photo'}
    return dict(files=source,states=states,error=error)


def show(code,r):
    q=r['error']['base']
    print(code,'  '.join('%s %.1f'%(k,v[3])for k,v in q.items()) )
    for k in ('nose','halo','tub','pod'):
        a,b=[r['states'][name][k]for name in ('photo','base')]
        print(' ',k,*[list(map(round,o['dye']))for o in (a,b)],
              'light',np.rint(np.subtract(b['light'],a['light'])).astype(int).tolist())

if __name__=='__main__':
    import sys
    for c in sys.argv[1:]or grid:show(c,review(c))
