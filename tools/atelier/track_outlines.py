"""Visible boundaries of the installed Track meshes in the three photo frames.

Use locked cameras with the installed mesh. Replay the preceding nose from
its original stations to compare it with the new part. The drawing contains
no reference photographs or pixel-derived colours. Omit the floor catcher.
Shoot at pixel centres, keep the first surface, join subpixel edges, and
retain separate outlines for the projected silhouette and internal parts.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path

os.environ.setdefault('ATELIER_SERIES','track')

import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from grid import GRID
from ray_tree import read_block
from track_projection import STEER, lens, side_lens, steered

HERE = Path(__file__).resolve().parent
VIEWS = {'side':'bahrain.json','angle':'oblique.json','survey':'support_views.json'}
SCALE = 3


def exposures(raw, car, shell, parts):
    # The common block is followed by one block per team. Retain the same
    # installation, group numbering and 1/8 mm decoding as the phone viewer.
    base, common = read_block(raw, 0)
    special, faces = read_block(raw, GRID.index(car)+1)
    v = np.vstack((base, special))
    tri = np.vstack((common, faces + np.int64(len(base)))).astype('i')
    group, material = divmod(v[:,6], 32)
    xyz = v[:,:3].astype(float)*.125
    xyz[(group==8) | (group==9),0] += 3390-car.wheelbase
    tri = tri[material[tri[:,0]]!=16]
    labels = group[tri[:,0]].astype('B')+1
    # Read the two flanks as one assembly. Separate the nose shell and Halo
    # from the suspension passing across it. Do not outline printed marks.
    labels[labels == 5] = 4
    labels[material[tri[:,0]]==1] = 13
    assert np.all((labels >= 1) & (labels <= 13))
    first,stop = np.asarray(shell)+len(base)
    nose = (tri[:,0]>=first)&(tri[:,0]<stop)
    if not (np.all(np.isin(labels[nose],(1,13))) and np.count_nonzero(labels[nose]==13)>4500):
        raise ValueError('Nose material or group mismatch '+car.code)
    labels[nose] += 16
    from track_root_check import HALO
    hoop = np.fromiter((name in HALO for name in parts),dtype=bool)[tri[:,0]]
    if np.any(hoop & nose) or hoop.sum()<500:
        raise ValueError('Missing installed Halo '+car.code)
    labels[hoop] += 32
    if len(parts)!=len(xyz):
        raise ValueError('Part map disagrees with mobile mesh on '+car.code)
    for view in VIEWS:
        vertices = xyz.copy()
        if view=='angle':
            for wheel, side in ((8,-1), (9,1)):
                pivot, turn, _ = steered(car, side)
                use = group==wheel
                vertices[use] = (xyz[use]-pivot)@turn.T + pivot
        scene = EmbreeScene()
        handle = TriangleMesh(scene, (vertices*.001).astype('f'), tri)
        yield view, scene, np.r_[labels, np.uint8(0)], vertices, tri
        del handle, scene


def labels_at(car, camera, side, scene, labels):
    width, height = camera.get('frame', [768,432])
    if side:
        axes, anchor, normal, ratio = side_lens(car, camera)
        rows = axes/ratio**2
    else:
        centre, rows, normal, distance, ratio, anchor = lens(camera['lens'])
    field = np.empty((height*SCALE,width*SCALE),dtype='B')
    for start in range(0,len(field),80):
        block = field[start:start+80]
        j,i = np.indices(block.shape).reshape(2,-1)
        offsets = (np.column_stack((i,j+start))+.5)/SCALE-anchor
        if side:
            pos = offsets@rows + normal*4700.
            direction = np.broadcast_to(-normal,pos.shape)
        else:
            pos = np.broadcast_to(centre+normal*distance,offsets.shape[:1]+(3,))
            direction = offsets@rows/ratio-normal*distance
        hit = scene.run((pos*.001).astype('f'),direction.astype('f'))
        if hit.min() < -1 or hit.max() >= len(labels)-1:
            raise ValueError('Invalid projected triangle')
        block[:] = labels[hit].reshape(block.shape)
    return field


def simplify(points):
    """At most .82 of a subpixel of chord error. Preserve junctions."""
    stack = [(0,len(points)-1)]
    p = np.array(points, dtype=float)
    kept = {0, len(p)-1}
    while stack:
        a,b = stack.pop()
        if b<=a+1:
            continue
        u = p[b]-p[a]
        w = p[a+1:b]-p[a]
        t = np.clip((w[:,0]*u[0]+w[:,1]*u[1])/max(1., float(u@u)), 0., 1.)
        d = (w[:,0]-t*u[0])**2+(w[:,1]-t*u[1])**2
        i = int(np.argmax(d))
        if d[i]>.82**2:
            mid = a+i+1
            kept.add(mid)
            stack.extend(((a, mid), (mid, b)))
    return [points[i] for i in sorted(kept)]


def polylines(field, exterior):
    # At a T-junction stop the path. Do not invent a diagonal between two
    # unrelated panels. The image boundary itself is not a body contour.
    graph = {}
    for vertical in (False,True):
        p = field if vertical else field.T
        change = p[:,1:]!=p[:,:-1]
        if exterior:
            change &= (p[:,1:]==0)|(p[:,:-1]==0)
        else:
            change &= (p[:,1:]!=0)&(p[:,:-1]!=0)
        for y,x0 in np.argwhere(change).tolist():
            x = x0+1
            a,b = ((x,y),(x,y+1)) if vertical else ((y,x),(y+1,x))
            graph.setdefault(a,[]).append(b)
            graph.setdefault(b,[]).append(a)
    path = chains(graph,(4 if exterior else 8)*SCALE)
    if not path:
        raise ValueError('Empty projected outlines')
    return path


def chains(graph, minimum):
    junctions = {k for k,v in graph.items() if len(v)!=2}
    pieces=[]
    for initial in sorted(junctions) + list(graph):
        while graph[initial]:
            path = [initial]
            while graph[path[-1]]:
                here = path[-1]
                nxt = graph[here].pop()
                graph[nxt].remove(here)
                path.append(nxt)
                if nxt in junctions or nxt==initial:
                    break
            if len(path)<minimum:
                continue
            reduced = simplify(path)
            if len(reduced)>1 and (path[0]!=path[-1] or len(reduced)>3):
                pieces.append('M'+' '.join(f'{x},{y}' for x,y in reduced))
    return ''.join(pieces)


def shell_paths(car, source, side, field, facets, *, hoop=False):
    """Follow the outer skin. Split only at actual first-hit occlusions.

    A short overlap beyond XF prevents a false line across the base. Trace
    just the forward section in isolation. In a head-on view the wider tub
    behind it would otherwise swamp both narrow visible sides of the nose.
    """
    xyz, faces = facets
    if hoop:
        labels = np.r_[np.ones(len(faces),dtype='B'),np.uint8(0)]
    else:
        at = np.max(xyz[faces,0],axis=1)-car.front
        keep = at<=107.
        faces = faces[keep]
        front = at[keep] < 35.
        labels = np.r_[2-front.astype('B'),np.uint8(0)]
    scene = EmbreeScene()
    handle = TriangleMesh(scene,(xyz*.001).astype('f'),faces.astype('i'))
    skin = labels_at(car,source,side,scene,labels)
    del handle, scene
    # Open, occluded, or the prior outline without other parts installed.
    result = {}
    counts = {}
    for vertical in (False,True):
        p = skin if vertical else skin.T
        hit = (p[:,1:]==1)&(p[:,:-1]==0)
        other = (p[:,1:]==0)&(p[:,:-1]==1)
        y,x0 = np.nonzero(hit|other)
        at = x0+hit[y,x0]
        if field is not None:
            surface = (field if vertical else field.T)[y,at]
            # In both cases consult the inner sample. A background hit
            # cannot be treated as occlusion by another mechanical part.
            visible = ((surface>>4)==(2 if hoop else 1))|(surface==0)
        for i,(row,col) in enumerate(zip(y.tolist(),x0.tolist())):
            tag = 'prior' if field is None else 'clear' if visible[i] else 'behind'
            counts[tag] = counts.get(tag,0)+1
            graph = result.setdefault(tag,{})
            x = col+1
            a,b = ((x,row),(x,row+1)) if vertical else ((row,x),(row+1,x))
            graph.setdefault(a,[]).append(b)
            graph.setdefault(b,[]).append(a)
    return {key:chains(graph,3) for key,graph in result.items()},counts


def installed_shell(raw,car):
    from track_nose_check import previous
    from track_bridge_check import NOSE
    from sculpt import part_mesh
    base = next(p for p in previous(car) if p.name==NOSE)
    vertices,indices = part_mesh(base)
    old = (np.rint(vertices[:,:3].astype(np.float32)*8.).astype(float)*.125, indices)
    from sculpt import specific, shared
    names = []
    for part in shared():
        nodes,_ = part_mesh(part)
        names.extend([part.name]*len(nodes))
    names.extend(['Floor catcher']*4)
    if len(names)!=len(read_block(raw,0)[0]):
        raise ValueError('Shared part map differs')
    offset = len(names)
    start = vert = faces = None
    for piece in specific(car):
        nodes,polygons = part_mesh(piece)
        if piece.name==NOSE:
            if start is not None:
                raise ValueError('Duplicate survival cell in '+car.code)
            start = len(names)-offset
            vert,faces = nodes,polygons
        names.extend([piece.name]*len(nodes))
    v,f = read_block(raw,1+GRID.index(car))
    if start is None:
        raise ValueError('No nose assembly for '+car.code)
    last = start+len(vert)
    tri = f[(f[:,0]>=start)&(f[:,0]<last)].astype('i')-start
    points = v[start:last,:3].astype(float)*.125
    # The RB22 has twice as many samples around each ring under its
    # service seal. Compare its current faces and all packed positions
    # with the actual mesh, independent of the historical triangulation.
    factor = 2 if car.id=='redbull' else 1
    packed = np.rint(vert[:,:3].astype(np.float32)*8.)
    if (len(tri)<4500 or tri.min()<0 or tri.max()>=len(points)
            or len(points)!=factor*len(vertices) or len(v)!=len(names)-offset
            or not np.array_equal(tri,faces)
            or not np.array_equal(v[start:last,:3],packed)
            or np.max(abs(points-vert[:,:3]))>.063):
        raise ValueError('Unexpected survival cell in '+car.code)
    # The original nose and the more recent section immediately before
    # the forebody revision are distinct baselines. Preserve both.
    from track_root_check import before, HALO
    prior = before(car)
    def replay(chosen):
        vv,ff = [],[]
        start_at = 0
        for part in prior:
            if part.name not in chosen:
                continue
            coords,cells = part_mesh(part)
            vv.append(np.rint(coords[:,:3].astype(np.float32)*8.).astype(float)*.125)
            ff.append(cells.astype('i')+start_at)
            start_at += len(coords)
        if len(vv)!=len(chosen):
            raise ValueError('Missing prior part '+car.code)
        return np.vstack(vv),np.vstack(ff)
    on_hoop = np.fromiter((name in HALO for name in names[offset:]),dtype=bool)
    lookup = np.flatnonzero(on_hoop)
    ring = f[on_hoop[f[:,0]]]
    if not np.all(on_hoop[ring]) or len(ring)<500:
        raise ValueError('Mixed Halo faces '+car.code)
    assembled = v[lookup,:3].astype(float)*.125,np.searchsorted(lookup,ring).astype('i')
    return ((old,(points,tri)),replay({NOSE}),(replay(HALO),assembled)),(start,last),names


def nose_edges(car,source,side,field,models,*,hoop=False):
    solo,assembly = models
    earlier,_ = shell_paths(car,source,side,None,solo,hoop=hoop)
    current,count = shell_paths(car,source,side,field,assembly,hoop=hoop)
    if not earlier.get('prior') or not current.get('clear'):
        raise ValueError('Missing nose contours on '+car.code)
    # No stroke for an assembly with no obstruction from this camera.
    return dict(prior=earlier['prior'],clear=current['clear'],behind=current.get('behind',''),
                visible=count['clear'],occluded=count.get('behind',0))


def pick_sights(car, camera, scene, xyz, tri, parts):
    """Compare isolated marks with first intersections on the mounted car.

    Intersect a ray through the mark itself and one pixel to either side of
    the measured intersection, along the local normal. Other parts can mask
    the edge. The same shell can also continue beyond the isolated section.
    """
    from nose_registration import Fit
    from track_body import nose_rows
    from track_monocoque import frames, tip_profile
    from track_setup import PROFILES
    from track_bridge_check import NOSE
    fit = Fit(car)
    if camera['lens'] != fit.pose:
        raise ValueError('Changed projection '+car.code)
    def sample(before):
        poles = frames(car,nose_rows(car,PROFILES[car.id]),prior_nose=before)
        return fit.errors(tip_profile(car,poles),contacts=True)
    current, prior = sample(False), sample(True)
    end = np.array([row['hit'] for row in current])
    marks = np.stack([fit.p,end-fit.normal,end+fit.normal],axis=1)
    centre, axes, back, distance, scale, principal = lens(fit.pose)
    origin = centre+back*distance
    rays = (marks-principal)@axes/scale-back*distance
    cast = rays.reshape(-1,3)
    idx = scene.run(np.broadcast_to(origin*.001,cast.shape).astype('f'),cast.astype('f'))
    if idx.min()<-1 or idx.max()>=len(tri):
        raise ValueError('Bad first-hit index')
    result = []
    for i,(item,indices) in enumerate(zip(current,idx.reshape(-1,3),strict=True)):
        names = []
        xf = None
        for pos,k in enumerate(indices):
            if k<0:
                names.append('Air')
                continue
            u,v,w = xyz[tri[k]]
            names.append(parts[tri[k,0]])
            if pos==0:
                plane = np.cross(v-u,w-u)
                ray = rays[i,pos]
                ratio = (plane@(u-origin))/(plane@ray)
                if not (.35<ratio<1.65):
                    raise ValueError('Unexpected intersection depth')
                xf = round(float(origin[0]+ratio*ray[0]-car.front),2)
        count = names[1:].count(NOSE)
        state = 'limit' if item['limit'] else ('masked','edge','continues')[count]
        result.append(dict(**item,prior=prior[i]['offset'],first=names[0],
                           firstXF=xf,sides=names[1:],reading=state))
    return result


def render(raw, car, cameras):
    rows = {}
    (models, seated, halo), span, parts = installed_shell(raw,car)
    for view, scene, labels, xyz, tri in exposures(raw,car,span,parts):
        source = cameras[view][car.id]
        field = labels_at(car,source,view=='side',scene,labels)
        # The third view is qualitative only. Do not report a body
        # measurement from the landmarks of a wheel-calibrated camera.
        side = view=='side'
        tip = nose_edges(car,source,side,field,(seated,models[1]) if view=='survey' else models)
        if view!='survey':
            prior,_ = shell_paths(car,source,side,None,seated)
            tip['seated'] = prior['prior']
        hoop = nose_edges(car,source,side,field,halo,hoop=True)
        if view=='angle':
            tip['sights'] = pick_sights(car,source,scene,xyz,tri,parts)
        field &= 15
        area = np.count_nonzero(field)
        if not field.size*.018 < area < field.size*.92:
            raise ValueError((car.code,view,'unexpected coverage',area))
        rows[view] = dict(frame=source.get('frame',[768,432]), hits=int(area),
                          turn=STEER.get(car.id,0.) if view=='angle' else 0.,
                          outside=polylines(field,True), inside=polylines(field,False))
        rows[view].update(tip=tip,hoop=hoop)
    return rows


def cameras():
    photos, digests = {}, {}
    for view, path in VIEWS.items():
        raw = (HERE/path).read_bytes()
        digests[path] = sha256(raw).hexdigest()
        data = json.loads(raw)
        if view == 'side':
            data = data['studies']
        photos[view] = {d['id']:d for d in data}
    for name in ('track_projection.py','track_outlines.py','nose_points.json','track_nose_check.py',
                 'nose_registration.py','track_root_check.py','track_root.py','track_halo.py'):
        digests[name] = sha256((HERE/name).read_bytes()).hexdigest()
    return photos, digests


def survey_tyres(raw,car,observation):
    """Wheel coordinates only, not a body score for the third camera."""
    from track_projection import project
    v,_ = read_block(raw,0)
    limits = []
    for group in range(8,12):
        p = v[v[:,6]==group*32+5,:3].astype(float)*.125
        if group<10:
            p[:,0] += 3390-car.wheelbase
        uv = project(observation['lens'],p)
        limits.append(np.r_[uv.min(axis=0),uv.max(axis=0)])
    errors = np.abs(np.asarray(limits)-np.array(observation['tyres'],float))
    return [int(np.isfinite(errors).sum()),round(float(np.nanmean(errors)),3)]


def write(folder, mesh):
    raw = mesh.read_bytes()
    photos, digests = cameras()
    result = dict(mesh=sha256(raw).hexdigest(), inputs=digests, scale=SCALE, cars={})
    surveys = {}
    for view,name in (('side','Side.json'),('angle','Angles.json')):
        binary = (folder/'Checks'/name).read_bytes()
        study = json.loads(binary)
        if study['mesh'] != result['mesh']:
            raise ValueError('Stale geometry record '+name)
        result.setdefault('records',{})[name]=sha256(binary).hexdigest()
        surveys[view] = {d['id']:d for d in study['cars']}
    detail = (folder/'Checks'/'NoseVolume.json').read_bytes()
    volumes = json.loads(detail)
    if volumes['mesh']!=result['mesh'] or volumes['inspection']!=digests['track_nose_check.py']:
        raise ValueError('Repeat measurements on the current nose')
    result['records']['NoseVolume.json']=sha256(detail).hexdigest()
    marks = {p['id']:p['uv'] for p in json.loads((HERE/'nose_points.json').read_bytes())}
    from registration import GROUPS
    for car in GRID:
        row = render(raw,car,photos)
        nose=volumes['cars'][car.code.replace(' ','-')]['observed']
        for view,table in surveys.items():
            study = table[car.id]
            points = study['matched'] if view=='side' else study['points']
            row[view]['reading'] = [len(points),study['meanPixels']]
            pts = ([p for p,group in zip(photos['side'][car.id]['points'],GROUPS,strict=True) if group=='nose']
                   if view=='side' else marks[car.id])
            key = 'sidePx' if view=='side' else 'obliquePx'
            row[view]['tip'].update(points=pts,errors=[nose[v][key] for v in ('prior','current')])
        row['survey']['reading'] = survey_tyres(raw,car,photos['survey'][car.id])
        result['cars'][car.id] = row
        print(car.code,[r['hits'] for r in row.values()],flush=True)
    path = folder/'Checks'/'Outlines.json'
    path.write_text(json.dumps(result,separators=(',',':'))+'\n',encoding='utf8')
    print(path.name, path.stat().st_size)


if __name__ == '__main__':
    cli = ArgumentParser()
    cli.add_argument('track',type=Path)
    cli.add_argument('--mesh',type=Path,default=HERE.parents[1]/'Paddock/Resources/Track/Atelier.mesh')
    args = cli.parse_args()
    write(args.track,args.mesh)
