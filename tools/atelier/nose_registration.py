"""Compare the moulded nose alone with the photographed edges.

Points at 768x432 come from the same oblique photographs as oblique.json.
Each row follows one visible edge, then the other. The fixed projection is
calibrated to the wheels. These are fitting residuals, not manufacturing
tolerances. Occlusion by arms and the inner front wing limits their accuracy.
"""
import argparse,json
from hashlib import sha256
from pathlib import Path
import numpy as np
from grid import GRID
from geometry import axial,periodic,section
from track_projection import project
from track_setup import PROFILES
from track_monocoque import frames,tip_profile
from track_body import nose_rows

HERE=Path(__file__).parent
POINTS={r['id']:r for r in json.loads((HERE/'nose_points.json').read_text())}
CAMERA={r['id']:r for r in json.loads((HERE/'oblique.json').read_text(encoding='utf8'))}


class Fit:
    def __init__(self,c):
        self.car=c
        self.rows=nose_rows(c,PROFILES[c.id])
        self.pose=CAMERA[c.id]['lens']
        record=POINTS[c.id]
        self.p=np.asarray(record['uv'])
        self.cut=record['first']
        paths=np.split(self.p,[self.cut])
        tangent=np.concatenate([np.gradient(g,axis=0) for g in paths])
        self.tangent=tangent/np.linalg.norm(tangent,axis=1)[:,None]
        self.normal=np.column_stack([self.tangent[:,1],-self.tangent[:,0]])
        self.a=axial(len(self.rows),8)[0]
        self.a=self.a[(self.a@np.array(self.rows)[:,0])<c.front+107]
        self.b=periodic(32,2)[0]

    def errors(self,poles,*,contacts=False):
        """Optionally retain the chosen hit and whether it is on the last ring.

        The signed displacement is measured in the image. The XF estimate
        uses perspective correction between the two endpoints of the hit
        edge. No sample is discarded on the basis of visibility.
        """
        a=self.a
        if len(poles)!=len(self.rows):
            a=axial(len(poles),8)[0]
            a=a[(a@poles[:,0,0])<self.car.front+107]
        rings=(a@poles.reshape(len(poles),-1)).reshape(len(a),-1,3)
        u=project(self.pose,(self.b@rings).reshape(-1,3)).reshape(len(rings),-1,2)
        errs=[]
        if contacts:
            from track_projection import lens
            centre,_,back,dist,_,_=lens(self.pose)
            world=self.b@rings
            depth3d=dist-((world-centre)@back)
            observations=[]
        # Intersect both families of grid lines with a normal through each
        # measured mark. Use only the two outer contours along the normal.
        depth=(u.reshape(-1,2)@self.tangent.T).reshape(*u.shape[:2],-1)
        depth-=np.einsum('ij,ij->i',self.p,self.tangent)
        for j,(point,normal) in enumerate(zip(self.p,self.normal)):
            d=depth[...,j]
            cross=d>=0
            v,k=np.nonzero(cross[:-1]!=cross[1:])
            a,b=np.nonzero(cross!=np.roll(cross,-1,axis=1))
            i=np.r_[v,a];q=np.r_[k,b]
            ii=np.r_[v+1,a];qq=np.r_[k,(b+1)%len(self.b)]
            r=d[i,q]/(d[i,q]-d[ii,qq])
            hits=u[i,q]*(1-r[:,None])+u[ii,qq]*r[:,None]
            if not len(hits):raise ValueError((self.car.id,j,point))
            station=(hits-point)@normal
            ends=np.array([station.min(),station.max()])
            pick=int(np.argmin(abs(ends)))
            errs.append(ends[pick])
            if contacts:
                k=(np.argmin(station) if pick==0 else np.argmax(station))
                a0,b0=(i[k],q[k]),(ii[k],qq[k])
                w=(1.-r[k])/depth3d[a0]
                z=r[k]/depth3d[b0]
                xyz=(world[a0]*w+world[b0]*z)/(w+z)
                observations.append(dict(offset=round(float(ends[pick]),6),
                    hit=hits[k].round(5).tolist(), xf=round(float(xyz[0]-self.car.front),3),
                    limit=bool(i[k]==ii[k]==len(rings)-1)))
        if contacts:
            return observations
        return np.asarray(errs)

    def original(self):
        return np.array([section(*v,power=.53,n=32) for v in self.rows])

    def baseline(self):
        return self.errors(self.original())

    def measure(self,offsets=None):
        return self.errors(tip_profile(self.car,frames(self.car,self.rows,offsets)))


def side_errors(c,test,poles):
    # Only the isolated nose in the axle-fitted side camera. The fifth
    # mark is over the footwell, not the last mark on the nose tip.
    from registration import lens,nearest,EmbreeScene,TriangleMesh,GROUPS
    from geometry import Piece
    from sculpt import part_mesh
    pose=lens(c,test)
    part=Piece('Body',0,1,'skin',(poles,6,2),())
    verts,idx=part_mesh(part)
    scene=EmbreeScene()
    mesh=TriangleMesh(scene,verts[:,:3].astype('f'),idx.astype('i'))
    targets=[np.array(k,dtype=float) for k,n in zip(test['points'],GROUPS) if n=='nose']
    return np.array([np.linalg.norm(nearest(scene,pose,r)-r) for r in targets])


def audit(out):
    from track_root import shoulder
    from track_crest import diagnostic, SOURCE, column_offset
    tests=json.loads((HERE/'bahrain.json').read_text(encoding='utf8'))['studies']
    rows=[]
    for c in GRID:
        camera=Fit(c)
        old,new=camera.baseline(),camera.measure()
        test=next(a for a in tests if a['id']==c.id)
        prior=side_errors(c,test,camera.original())
        current=tip_profile(c,frames(c,camera.rows))
        trial=side_errors(c,test,current)
        # Preserve the original five-point gate for the root-only edit.
        # Those three intermediate marks lie on paint for some chassis.
        # The crown must additionally agree with all three sets of upper
        # edges and the other camera, including the 104 colour transitions.
        net=frames(c,camera.rows,prior_root=True)
        early=side_errors(c,test,tip_profile(c,net))
        stage=tip_profile(c,shoulder(c,net))
        first=side_errors(c,test,stage)
        angle=float(np.mean(abs(camera.errors(stage))))
        layers=diagnostic(c.code.replace(' ','-'),test,tip_profile(c,net),stage,current)
        points=int(len(old))
        # A larger five-point error is explicable only up to the measured
        # disagreement between its mid marks and the photograph.
        spacing=column_offset(c.code.replace(' ','-'))
        info=dict(id=c.id,code=c.code,reference=CAMERA[c.id]['url'],points=points,
                  previousPx=round(float(abs(old).mean()),4),currentPx=round(float(abs(new).mean()),4),
                  offsetsPx=np.round(new,4).tolist(),sidePoints=len(trial),
                  sidePreviousPx=round(float(prior.mean()),4),sideCurrentPx=round(float(trial.mean()),4),
                  sideOffsetsPx=np.round(trial,4).tolist(),
                  earlySideOffsetsPx=np.round(early,4).tolist(),
                  rootSideOffsetsPx=np.round(first,4).tolist(), rootAnglePx=round(angle,5),
                  sideIncreased=bool(trial.mean() > prior.mean()), columnGapPx=round(spacing,5), edges=layers)
        rows.append(info)
        print(c.code,info['previousPx'],'->',info['currentPx'],'side',info['sidePreviousPx'],'->',info['sideCurrentPx'])
        if (not np.isfinite(np.r_[trial,new,first,angle]).all()
                or abs(new).mean()>=abs(old).mean() or first.mean()>=prior.mean()
                or trial.mean()-prior.mean()>spacing or abs(new).mean()>angle+1.e-7):
            raise ValueError(f'Review the projected nose contours on {c.code}')
    count=sum(r['points'] for r in rows)
    def mean(key):return sum(r[key]*r['points'] for r in rows)/count
    result=dict(projection=[768,432],measure='absolute projected error along the local image normal',
        scope='Fixed survey marks, including occlusion and paint. Calibration residuals, not fabrication tolerances.',
        edgeScope='Vertical residual in original pixels. Three separate groups: hand trace, '
                  'interleaved colour changes, colour changes at the three older mid-nose columns. '
                  'The original five-point results are unchanged in definition and can increase.',
        edgeSources={p.name:sha256(p.read_bytes()).hexdigest() for p in
                     (SOURCE,HERE/'track_crest.py',HERE/'forebody_points.json',HERE/'track_root.py')},
        sidePoints=sum(r['sidePoints'] for r in rows),
        sidePreviousPx=float(np.mean([r['sidePreviousPx'] for r in rows])),
        sideCurrentPx=float(np.mean([r['sideCurrentPx'] for r in rows])),
        points=count,previousPx=mean('previousPx'),currentPx=mean('currentPx'),cars=rows)
    print('GRID',count,'points',round(result['previousPx'],3),'->',round(result['currentPx'],3))
    if out:
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('out',nargs='?',type=Path)
    audit(ap.parse_args().out)
