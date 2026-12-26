"""Removable AMR26 Bahrain cooling shoulders. Coordinates in millimetres.

The lower tub, mirror bridges and the first six inlet hoops are datum
features. The eight spanwise shutters curl over the engine bay, with a
separate dark tray below them. Their hidden mountings are estimates.
"""
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np

SWITCH='AMR26 • Bahrain vents'


def spec(code,view):
    if code=='AMR26' and view in ('survey',):
        return dict(fitting='AMR26-Vents',switch=SWITCH,active=True,
                    source=sha256(Path(__file__).read_bytes()).hexdigest())


def profile(x,t):
    # A broad crown and a wrap towards the nearly vertical outer lip.
    # t is material span, not horizontal distance. Both returns follow
    # the same profile and the side of the chassis is applied separately.
    u=(x-680.)/310.
    top=709.-13.*u*u
    edge=351.+6.*u-7.*u*u+14.*max(u,0.)**2
    low=466.+5.*u*u+35.*max(0.,-u)**3-7.*max(u,0.)**2
    inner=131.+8.*u
    rise=top-low
    run=edge-inner
    h=top-rise*t*t
    w=inner+run*t*(2.-t)
    dy,dz=run*(1.-t),rise*t
    n=(dy*dy+dz*dz)**.5
    return np.array([h,w]),np.array([dy/n,dz/n])


def bed_point(x,t,depth):
    p,n=profile(x,t)
    return p+depth*n


def shoulder(x,recess):
    h,inside=bed_point(x,0.,0.)
    b,outer=bed_point(x,1.,0.)
    heel=394.+.00014*(x-574.)**2
    row=[(b-29.,outer-4.),(b-4.,outer+1.),(b+5.,outer+2.),
         bed_point(x,.978,3.),bed_point(x,.873,-recess+3.),
         bed_point(x,.624,-recess+5.),bed_point(x,.358,-recess+5.),
         bed_point(x,.121,-recess+2.),(h-5.,inside-11.),
         (h-61.,inside-27.),(heel+74.,inside-36.),
         (heel+14.,inside-24.),(heel,inside+12.),
         (heel+5.,outer-102.),(heel+22.,outer-43.),
         (heel+.46*(b-heel),outer-11.)]
    return np.asarray(row)


def rebuild_shell(points,s):
    assert points.shape==(37,16,3)
    # Roll off the open grille at each end. At both end caps the
    # original straight cross section is retained point for point.
    depths=(0,0,8,21,24,24,24,24,24,24,22,15,6,2)
    for row,d in zip(points[7:21],depths,strict=True):
        row[:,1:]=shoulder(row[0,0],d)*(1,s)
    # The fire decal sits on the high forward landing, not on the
    # recessed returns farther back. Ease into the first short louvre.
    landing=np.array(((0,19),(2,25),(6,36),(35,56),(69,65),(68,51),
                      (43,18),(16,5),(0,0)))
    for row,gain in zip(points[7:11],(1.05,.99,.59,.06),strict=True):
        row[:9,1:]+=landing*(1,s)*gain
    start=points[20,:,1:].copy()
    end=points[29,:,1:]
    for row,t in zip(points[21:29],(.028,.078,.154,.302,.51,.721,.892,.969),strict=True):
        row[:,1:]=start+t*(end-start)


def shutter(net,s,station,pitch,inboard):
    # Define each of the eight sections by a straight chord and a physical
    # normal. Both end loops are therefore planar, including the swept tip.
    period=pitch*.968
    for loop,u in zip(net,(0.,.01,.066,.359,.716,.95,.99,1.),strict=True):
        t=inboard+u*(.949-inboard)
        x0=station+6.*(1.-u)
        x=x0+(6.+4.*(station-383.)/476.)*u
        p=profile(x,t)[0]
        q=profile(x+period,t)[0]
        n=profile(x+period*.5,t)[1]
        from track_vents import amr_surface
        h0=amr_surface(x0,t)[0]
        h1=amr_surface(x0+period,t)[0]
        f=(loop[:,0]-x0)/period
        relief=loop[:,1]-h0-f*(h1-h0)
        loop[:,0]+=x-x0
        loop[:,1:]=(p+(q-p)*f[:,None]+n*(relief*1.14)[:,None])*(1,s)


def tray(net,s,stops):
    for j,row in enumerate(net):
        start=stops[min(j//2,len(stops)-1)]
        for point,(u,d) in zip(row,((0.,-13.),(.004,-9.),(.052,-8.4),(.324,-8.2),
                (.677,-8.2),(.95,-8.2),(.998,-9.2),(1.,-14.),(.986,-29.),
                (.673,-36.),(.31,-37.),(.014,-29.)),strict=True):
            t=start+u*(.949-start)
            # Restore a narrow seating land below the trailing tip.
            inset=5.-1.6*max(0.,min(1.,(point[0]-806.)/48.))
            p=bed_point(point[0],t,d-inset)
            # End with a raked, flat diaphragm under the trailing lip.
            # Span depth grows inboard. Both existing cap tessellations
            # stay inside the seal, so no new cuts in the paint mesh.
            f=(.0,.20,.48,.84,1.)[max(0,j-len(net)+5)]
            if f:
                a,b=(profile(point[0],q)[0] for q in (start,.949))
                unit=(b-a)/np.linalg.norm(b-a)
                q=a+(b-a)*u+(d-inset)*np.array([unit[1],-unit[0]])
                p=p+(q-p)*f
            point[1:]=p*(1,s)


def fittings(pieces,s,shell):
    from geometry import sample
    # Three pairs are installed in the centre cowling, which does not
    # move with this service kit. Four pairs are on the detachable cover.
    p,n,_=sample(shell)
    for i,v,u in ((0,38,11),(4,29,8),(5,46,4),(6,58,4)):
        axis=n[v,u].copy()
        if axis[2]*s<0:axis*=-1.
        c=p[v,u]
        for piece,start,end in zip(pieces[2*i:2*i+2],(-6.,-1.),(.37,1.16),strict=True):
            piece.data[0][:]=c+start*axis
            piece.data[1][:]=c+end*axis


SKIRT={435:(20.,-8.,-4.),694:(106.,-12.,33.),905:(145.,-22.,53.),1110:(77.,-18.,37.),1270:(-6.,-14.,5.)}


def assembly(car,s,active=True):
    from geometry import Assembly
    from track_sections import saddle
    from track_vents import vents,BLADES
    if car.id!='aston_martin' or s not in (-1,1):raise ValueError('AMR26 side required')
    a=Assembly()
    a.group=3 if s<0 else 4
    saddle(a,s)
    vents(a,car,s)
    if active:
        parts=a.pieces
        first,pitch,stops,_=BLADES[car.id]
        stops=(.616,.496,.349,.198,.149,.126,.119,.117)
        assert len(parts)==28 and parts[13].name=='Louvre bed'
        rebuild_shell(parts[0].data[0],s)
        for k,t in enumerate(stops):
            shutter(parts[5+k].data[0],s,first+k*pitch,pitch,t)
        tray(parts[13].data[0],s,stops)
        fittings(parts[14:],s,parts[0])
    # The skirt below the bank runs outboard over the rear half of the
    # undercut. Keep the inlet, its fasteners and the last hoop fixed.
    from track_radiators import pod
    from track_sills import join
    from track_sections import stations
    rows=np.asarray(stations(car,s),float)
    if active:
        for row in rows:
            x=row[0,0]
            if x not in SKIRT:continue
            dw,dh,drop=SKIRT[x]
            # Leave the inboard rib on its mould line. Coordinates here
            # correspond to the 24 poles of the wrap rather than UV.
            row[:,2]+=s*dw*np.asarray((1.,1.,.985,.932,.826,.684,.55,.434,.293,.125,
                                        .02,0.,0.,0.,0.,.008,.035,.108,.277,.434,.687,.824,.96,.999))
            row[:,1]+=dh*np.asarray((.993,1.,1.,.99,.961,.827,.702,.474,.148,.052,
                                      .0,.0,.0,.0,.0,.0,.0,.0,.039,.167,.474,.749,.942,.99))
            row[:,1]-=drop*np.asarray((0.,0.,0.,0.,0.,0.,0.,0.,0.,0.,
                                     0.,0.,.14,.36,.57,.75,.866,.968,1.,1.,.92,.62,.363,.14))
    join(a,car,s,pod(a,car,s,rows))
    return a.pieces


def changes(car,s):
    from sculpt import part_mesh
    for p,q in zip(assembly(car,s,False),assembly(car,s),strict=True):
        if (p.name,p.group,p.material)!=(q.name,q.group,q.material):
            raise ValueError('Fitting order changed')
        a,f=part_mesh(p)
        b,g=part_mesh(q)
        if np.array_equal(a,b):continue
        if a.shape!=b.shape or f.shape!=g.shape or not np.array_equal(a[:,6],b[:,6]):
            raise ValueError(p.name+' changed topology')
        # Ear triangulation of planar end caps can differ after rotation.
        # Check the actual triangles reused by Blender, not just the new fan.
        u,v,w=(b[f,:3]-b[0,:3]).transpose(1,0,2)
        cross=np.cross(v-u,w-u)
        if (np.sum(np.cross(u,v)*w)<=0 or
                np.min(np.linalg.norm(cross,axis=1))<1e-9 or
                np.min(np.sum(cross*b[f,3:6].mean(1),axis=1))<=0):
            raise ValueError(p.name+' inverted triangles')
        yield p,q,a,b


def data(car,s):
    # Indexed GLB charts split caps and the periodic paint UV seam.
    # Join by source positions in local coordinates, never by object names
    # or loose nearest-neighbour search. The two sides cannot cross-match.
    from assembly import offset
    points={}
    parts=Counter()
    def convert(v):
        p=v[:,[0,2,1,3,5,4]].astype('f')
        p[:,[1,4]]*=-1
        p[:,:3]/=1000.
        return p
    for old,new,a,b in changes(car,s):
        if offset(car,new.group):raise ValueError('Unexpected shoulder translation')
        parts[new.name]+=1
        a,b=convert(a),convert(b)
        for u,v in zip(a,b):
            if np.array_equal(u,v):continue
            key=u[:3].tobytes()
            points.setdefault(key,[]).append((u[3:],v))
    return points,dict(parts)


# The service kits use the same Blender attribute layout. No wheel,
# brake or moving-wing settings are installed by this switch.
from track_r26_kit import coords,normals,node_tree,POINT,NORMAL


def samples(mesh,table,seen):
    v=coords(mesh)
    dest=v.copy()
    hits=[(i,p.tobytes()) for i,p in enumerate(v) if p.tobytes() in table]
    if not hits:return
    incoming=normals(mesh)
    outward=incoming.copy()
    updated=0
    for i,k in hits:
        options=table[k]
        dot,j=max((u@incoming[i],j) for j,(u,_) in enumerate(options))
        # The planar closure and outer skin share an unchanged end
        # ring. Only the skin has a new tangent. Do not rotate the cap.
        if (dot<.999 and abs(v[i,0]-1.541)<1.e-6 and abs(incoming[i,0])>.99999
                and all(np.array_equal(p[:3],v[i]) for _,p in options)):
            continue
        if dot<.999:
            raise ValueError(f'Not the intended fixing in {mesh.name} ({i}, {dot})')
        updated+=1
        seen.add((k,j))
        _,w=options[j]
        dest[i],outward[i]=w[:3],w[3:]
    return dest,outward,updated


def attach(scene,ob,graph,target):
    m=ob.data
    for key,values in zip((POINT,NORMAL),target):
        attr=m.attributes.new(name=key,type='FLOAT_VECTOR',domain='POINT')
        attr.data.foreach_set('vector',np.ascontiguousarray(values).ravel())
    # Expose the changed points to artists. Their object-local attributes
    # and group keep these meshes separate from the linked studio master.
    changed=np.flatnonzero(np.any(target[0]!=coords(m),axis=1))
    mask=ob.vertex_groups.new(name='Bahrain • relocated')
    if len(changed):mask.add(changed.tolist(),1.0,'REPLACE')
    obj=ob.modifiers.new('AMR26 • Bahrain','NODES')
    obj.node_group=graph
    for name in ('show_viewport','show_render'):
        drv=obj.driver_add(name).driver
        drv.type='AVERAGE'
        var=drv.variables.new()
        var.type='SINGLE_PROP'
        ref=var.targets[0]
        ref.id_type='SCENE'
        ref.id=scene
        ref.data_path='["'+SWITCH+'"]'


def install(scene,car):
    import bpy
    group=next(g for g in scene.collection.children if g.name.endswith(' • Vehicle'))
    graph=node_tree()
    graph.name='AMR26 • Removable louvres'
    scene[SWITCH]=True
    scene.id_properties_ui(SWITCH).update(default=True,
        description='Switch the two curved banks of cooling louvres, trays, shells and fittings.')
    amended=Counter()
    for s,index in ((-1,3),(1,4)):
        mapping,parts=data(car,s)
        used=set()
        for ob in group.children[index].objects:
            if ob.type!='MESH':continue
            hit=samples(ob.data,mapping,used)
            if hit is None:continue
            attach(scene,ob,graph,hit)
            amended['vertices']+=hit[-1]
            amended['meshes']+=1
        required=sum(map(len,mapping.values()))
        if len(used)!=required:
            raise ValueError(f'{s}: covered {len(used)}/{required} CAD points')
        amended['pieces']+=sum(parts.values())
    bpy.context.view_layer.update()
    return dict(amended)
