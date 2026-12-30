"""Extract finished W17 surfaces and the two matching nets for transferring ink."""
from pathlib import Path
import contextlib
import io
import json
import sys
import numpy as np

from forebody_mantle_fit import CODE, KIT, setup, read, verify, digest
from forebody_mantle import changes



def orient(xyz, normals, tri):
    a, b, c = xyz[tri].transpose(1,0,2)
    n = np.cross(b-a, c-a)
    length = np.linalg.norm(n, axis=1)
    mean = normals[tri].sum(1)
    dot = (mean*n).sum(1)/np.maximum(length*np.linalg.norm(mean,axis=1),1.e-20)
    # Repeated pole vertices are collapsed by the closed-edge weld.
    repeated = np.minimum.reduce([np.linalg.norm(x-y,axis=1) for x,y in ((a,b),(b,c),(c,a))])
    dot[repeated<1.e-7] = 1.
    return dot


def redivide(shape, xyz, tri, normals, tags):
    """Reproject interior chords of folded lips until all normals agree.

    Always split both incident triangles. Re-evaluate the new vertex and
    normal on the analytic STEP face. The wire boundary is never touched.
    """
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopAbs import TopAbs_FACE
    from OCP.gp import gp_Pnt, gp_Vec
    from step import shapes
    surfaces, params = [], {}
    cursor = 0
    for raw in shapes(shape, TopAbs_FACE):
        face = TopoDS.Face(raw)
        place = TopLoc_Location()
        patch = BRep_Tool.Triangulation_s(face, place)
        assert patch.HasUVNodes() and place.IsIdentity()
        surfaces.append((cursor,cursor+patch.NbNodes(),patch,BRep_Tool.Surface_s(face)))
        cursor += patch.NbNodes()
    assert cursor==len(xyz)
    def parameter(i):
        if i not in params:
            x, y, tess, s = next(row for row in surfaces if row[0]<=i<row[1])
            params[i] = (s,np.array(tess.UVNode(i-x+1).Coord()))
        return params[i]

    # A periodic B-spline has two UVs on its meridian. OCC indexes them
    # separately, so a one-sided split there would leave a T junction.
    # Pair only the coincident samples on the SAME periodic face.
    twin = {}
    for lo,hi,patch,surf in surfaces:
        if not surf.IsUPeriodic():
            continue
        _, inv, counts = np.unique(np.round(xyz[lo:hi],6),axis=0,
                                   return_inverse=True,return_counts=True)
        row = np.flatnonzero(counts[inv]==2)
        for a,b in row[np.argsort(inv[row])].reshape(-1,2):
            i,j = int(lo+a),int(lo+b)
            if abs(abs(parameter(i)[1][0]-parameter(j)[1][0])-surf.UPeriod())<1.e-6:
                twin[i],twin[j]=j,i
    initial = len(xyz)
    watch = np.arange(len(tri))
    for sweep in range(39):
        score = np.ones(len(tri))
        score[watch] = orient(xyz,normals,tri[watch])
        wrong = np.flatnonzero(score < .002)
        if not len(wrong):
            return (xyz,tri,normals,tags), len(xyz)-initial
        # Build the touching fans only, not an edge map for the car.
        touched = np.zeros(len(xyz),bool)
        touched[tri[wrong]] = True
        for p in np.flatnonzero(touched):
            if p in twin:
                touched[twin[p]]=True
        reverse = {}
        for j in np.flatnonzero(touched[tri].sum(1)>=2):
            a,b,c = map(int,tri[j])
            for p,q,r in ((a,b,c),(b,c,a),(c,a,b)):
                reverse[(p,q)] = j,r
        added, directions, extra, extra_tags = [], [], [], []
        done = set()
        for j in wrong[np.argsort(score[wrong])]:
            if j in done:
                continue
            a,b,c = map(int,tri[j])
            valid = []
            for p,q,r in ((a,b,c),(b,c,a),(c,a,b)):
                other = reverse.get((q,p))
                if other is None and p in twin and q in twin:
                    other = reverse.get((twin[q],twin[p]))
                if other is None or other[0] in done:
                    continue
                valid.append((np.linalg.norm(xyz[q]-xyz[p]),p,q,r,*other))
            if not valid:
                continue
            # Where a long diagonal straddles the bottom of the mould
            # rebate, switch it to the other two existing surface samples.
            # Reject edges that reach an untrimmed neighbour or cross a lip.
            flipped = False
            for _,p,q,r,k,t in sorted(valid,reverse=True) if xyz[a,0]<1100. else ():
                if (q,p) not in reverse:
                    continue
                if r==t or np.linalg.norm(xyz[r]-xyz[t])<1.e-5:
                    continue
                if np.any(np.any(tri==r,axis=1)&np.any(tri==t,axis=1)):
                    continue
                candidate = np.array(((r,p,t),(t,q,r)),'i')
                if orient(xyz,normals,candidate).min()<.75:
                    continue
                owner, one = parameter(r)
                end, two = parameter(t)
                assert owner is end
                middle = np.array(owner.Value(*(.5*(one+two))).Coord())
                if np.linalg.norm(middle-.5*(xyz[r]+xyz[t]))>.15:
                    continue
                tri[j],tri[k] = candidate
                done.update((j,k))
                flipped = True
                break
            if flipped:
                continue
            _,p,q,r,k,t = max(valid)
            face,first = parameter(p)
            second = parameter(q)
            assert second[0] is face
            uv = .5*(first+second[1])
            centre,u,v = gp_Pnt(),gp_Vec(),gp_Vec()
            face.D1(*uv,centre,u,v)
            hit = np.array(centre.Coord())
            assert np.linalg.norm(hit-.5*(xyz[p]+xyz[q]))<.9
            direction = np.array(u.Crossed(v).Normalized().Coord())
            if direction@(normals[p]+normals[q]) < 0.:
                direction *= -1.
            m = len(xyz)+len(added)
            params[m] = face,uv
            added.append(hit)
            directions.append(direction)
            tri[j] = (p,m,r)
            extra.append((m,q,r))
            if (q,p) not in reverse:
                assert reverse[twin[q],twin[p]]==(k,t)
                q,p = twin[q],twin[p]
                uv2 = .5*(parameter(p)[1]+parameter(q)[1])
                assert np.linalg.norm(np.array(face.Value(*uv2).Coord())-hit)<1.e-6
                twin[m],twin[m+1] = m+1,m
                m += 1
                added.append(hit)
                directions.append(direction)
                params[m] = face,uv2
            tri[k] = (q,m,t)
            extra.append((m,p,t))
            extra_tags.extend([tags[j],tags[k]])
            done.update((j,k))
        if not done:
            raise ValueError(('No free edge',sweep,len(wrong),xyz[tri[wrong[0]]]))
        watch=np.r_[wrong, np.array(sorted(done)), np.arange(len(tri),len(tri)+len(extra))]
        if not added:
            continue
        xyz=np.vstack((xyz,added))
        normals=np.vstack((normals,directions))
        tri=np.vstack((tri,np.array(extra,'i')))
        tags=np.r_[tags,np.array(extra_tags,tags.dtype)]
    raise ValueError(('Nonconvergent lip',len(wrong),xyz[tri[wrong[0]]]))


def body_mesh(shape, index):
    from OCP.BRepTools import BRepTools
    from forebody_joint_mesh import IMeshTools_Parameters, weld, nodes
    settings = IMeshTools_Parameters()
    settings.Angle=.245
    settings.AngleInterior=.37
    settings.Deflection=.102 if index==171 else .083
    settings.DeflectionInterior=.16 if index==171 else .13
    settings.MinSize=.071
    BRepTools.Clean_s(shape)
    samples = nodes(shape,'Casing',settings)
    fixed, count = redivide(shape,*samples)
    stats, arrays = weld(fixed,shape)
    stats['interiorSplits']=count
    assert not stats['fallbackCount']
    x, f, normal, _ = arrays
    a,b,c=x.astype('d')[f].transpose(1,0,2)
    dot=np.einsum('ni,ni->n',np.cross(b-a,c-a),normal.astype('d').sum(1))
    assert dot.min() > 0., (index, int((dot<=0.).sum()), dot.min())
    return stats, arrays


def packet(root):
    setup(root)
    from forebody_rear_package import reimport, CARS
    from forebody_front_package import fingerprint
    from assembly import specific
    from sculpt import part_mesh
    car = CARS[CODE]
    source = root/'Checks/W17-Mantle.json'
    step = read(source)
    verify(root, step)
    stock = specific(car)
    updates = changes(stock)
    solids = reimport(root/step['file'], car, step['items'], **KIT)
    arrays, jobs = {}, []
    for row in step['items']:
        i = str(row['id'])
        j = row['local']
        assert fingerprint(stock[j].data[0]) == row['baseline']
        assert fingerprint(updates[j].data[0]) == row['net']
        info, data = body_mesh(solids[j], j)
        assert abs(info['exact']/row['volume']-1.) < .000002
        assert info['error'] < .0032 and not info['section']
        assert info['fallbackMM2'] < .01
        for key, a in zip('vfn', data[:3], strict=True):
            arrays[i+key] = a
        # Displacements are evaluated on a refined pair of corresponding
        # surfaces. The folded end faces are classified with the same knots.
        from dataclasses import replace
        def samples(item):
            net, steps, across = item.data
            item = replace(item, data=(net, 3*steps, 3*across))
            v, f = part_mesh(item)
            return v[:, [0, 2, 1]]*[1., -1., 1.], f
        first, f = samples(stock[j])
        second, g = samples(updates[j])
        assert first.shape == second.shape and f.shape == g.shape
        arrays[i+'old'] = first.astype('f')
        arrays[i+'new'] = second.astype('f')
        arrays[i+'index'] = g.astype('i')
        jobs.append(dict(info, **{key:row[key] for key in ('id','local','part','net','group')}))
        print('Re-cut', i, info['triangles'], info['error'], info['fallbackCount'], flush=True)
    plan = dict(code=CODE, source=step['sha256'], checks=digest(source), jobs=jobs,
                script=digest(Path(__file__)))
    arrays['manifest'] = np.frombuffer(json.dumps(plan,allow_nan=False).encode('utf8'), 'u1')
    return arrays


if __name__ == '__main__':
    folder, = sys.argv[1:]
    assert __debug__
    stream = io.BytesIO()
    with contextlib.redirect_stdout(sys.stderr):
        np.savez(stream, **packet(Path(folder).resolve()))
    sys.stdout.buffer.write(stream.getvalue())
