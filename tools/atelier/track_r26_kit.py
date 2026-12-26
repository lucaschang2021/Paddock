"""Reversible Bahrain sidebox option for the R26 photographic studies.

The primary mould and the historic comparison fits stay frozen. Only the port
and starboard covers and their attached fixings change between configurations.
The checkbox in Scene > Custom Properties drives a single shared node tree. It
is a switch, not interpolation: the two end states use their analytic normals.
"""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import numpy as np


# Longitudinal pole (mm) and outward correction at the top return, the
# wordmark, the hollow and the sill. The paired inlet and tail stay put.
# These are constrained estimates from two cameras, not factory dimensions.
FORM=(
    (-434,0,0,0,0),
    (-344,0,0,0,0),
    (-253,27,99,153,28),
    (-126,13,95,146,33),
    (-23,-12,64,120,34),
    (55,-37,59,89,25),
    (163,-43,54,72,21),
    (264,-42,53,69,28),
    (377,-22,56,65,31),
    (460,9,56,62,42),
    (664,66,87,104,102),
    (871,105,127,145,159),
    (1043,92,100,110,128),
    (1144,58,59,65,86),
    (1284,27,29,28,30),
    (1491,0,0,0,0),
)
SWITCH='R26 • Bahrain sideboxes'
POINT='Bahrain • position'
NORMAL='Bahrain • normal'


def spec(code,view):
    if code=='R26' and view in ('angle','survey'):
        return dict(fitting='R26-Bahrain',switch=SWITCH,active=True,
                    source=sha256(Path(__file__).read_bytes()).hexdigest())


def section_table(car,s,active=True):
    from track_sections import stations
    rows=np.array(stations(car,s),float)
    if car.id!='audi' or s not in (-1,1):raise ValueError('R26 side required')
    x,top,shoulder,valley,sill=np.array(FORM,float).T
    if rows.shape!=(len(x),24,3) or not np.all(rows[:,:,0]==x[:,None]):
        raise ValueError('Unexpected station layout')
    if active:
        d=np.zeros(rows.shape[:2])
        d[:,:10]=top[:,None]*[1.,1.,1.,1.,.794,.639,.526,.392,.259,.118]
        d[:,13:19]=sill[:,None]*[.139,.49,1.,1.,1.,1.]
        d[:,19]=.30*sill+.70*valley
        d[:,20]=valley
        d[:,21]=.37*shoulder+.63*valley
        d[:,22]=shoulder
        d[:,23]=.40*shoulder+.60*top
        rows[:,:,2]+=s*d
    return list(rows)


def assembly(car,s,active=True):
    from geometry import Assembly
    from track_radiators import pod
    from track_sills import join
    a=Assembly()
    skin=pod(a,car,s,section_table(car,s,active))
    join(a,car,s,skin)
    if active:
        # This crown turns more tightly under the upper Dzus fitting.
        # Seat the complete cup on a 0.45 mm raised land. A tangential
        # move would shift the slot relative to the service seam.
        i=next(i for i,p in enumerate(a.pieces) if p.name=='Sidebox latch cup')
        rows=a.pieces[i].data[0]
        axis=(rows[1]-rows[0]).mean(axis=0)
        axis/=np.linalg.norm(axis)
        stack=a.pieces[i:i+4]
        assert [p.name for p in stack]==['Sidebox latch '+label for label in
                    ('cup','retaining ring','screw land','screw land')]
        for p in stack:p.data[0][:]+=.45*axis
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
    # Indexed GLB charts split both caps and the periodic paint UV seam.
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
        if offset(car,new.group):raise ValueError('Unexpected pod translation')
        parts[new.name]+=1
        a,b=convert(a),convert(b)
        for u,v in zip(a,b):
            if np.array_equal(u,v):continue
            key=u[:3].tobytes()
            points.setdefault(key,[]).append((u[3:],v))
    return points,dict(parts)


def node_tree():
    import bpy
    group=bpy.data.node_groups.new('R26 • Removable clamshells','GeometryNodeTree')
    group.is_modifier=True
    for io in ('INPUT','OUTPUT'):
        group.interface.new_socket(name='Geometry',in_out=io,socket_type='NodeSocketGeometry')
    def add(kind,x,y):
        n=group.nodes.new(kind)
        n.location=(x,y)
        n.width=182
        return n
    inlet=add('NodeGroupInput',-560,160)
    place=add('GeometryNodeSetPosition',-276,160)
    frame=add('GeometryNodeSetMeshNormal',-20,160)
    frame.mode='FREE'
    outlet=add('NodeGroupOutput',238,160)
    group.links.new(inlet.outputs[0],place.inputs['Geometry'])
    group.links.new(place.outputs[0],frame.inputs['Mesh'])
    group.links.new(frame.outputs[0],outlet.inputs[0])
    for x,name,pin in ((-561,POINT,place.inputs['Position']),
                       (-296,NORMAL,frame.inputs['Custom Normal'])):
        node=add('GeometryNodeInputNamedAttribute',x,-156)
        node.data_type='FLOAT_VECTOR'
        node.inputs['Name'].default_value=name
        group.links.new(node.outputs['Attribute'],pin)
    return group


def coords(m):
    a=np.zeros((len(m.vertices),3),'f')
    m.vertices.foreach_get('co',a.ravel())
    return a


def normals(m):
    a=np.zeros((len(m.loops),3),'f')
    m.corner_normals.foreach_get('vector',a.ravel())
    ids=np.zeros(len(a),'i')
    m.loops.foreach_get('vertex_index',ids)
    flat=np.zeros((len(m.vertices),3),'f')
    flat[ids]=a
    if np.max(np.abs(flat[ids]-a))>.0004:
        raise ValueError('Unexpected split normals on a welded chart')
    return flat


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
        # The planar tail cap shares the final ring with the paint strip.
        # Its normal is axial and its vertices have not moved.
        if dot<.999 and abs(v[i,0]-1.491)<1e-6 and abs(incoming[i,0])>.999:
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
    obj=ob.modifiers.new('R26 • Bahrain','NODES')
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
    scene[SWITCH]=True
    scene.id_properties_ui(SWITCH).update(default=True,
        description='Swap both sidebox skins and their fasteners. Off restores the comparison mould.')
    amended=Counter()
    for s,index in ((-1,3),(1,4)):
        mapping,parts=data(car,s)
        used=set()
        for ob in group.children[index].objects:
            if ob.type!='MESH':continue
            hit=samples(ob.data,mapping,used)
            if hit is None:continue
            if ob.data.uv_layers and ob.material_slots[0].material.name.startswith('Livery.'):
                ob['R26 transfer vertices']=dress(ob.data)
                amended['transfer']+=ob['R26 transfer vertices']
            attach(scene,ob,graph,hit)
            amended['vertices']+=hit[-1]
            amended['meshes']+=1
        required=sum(map(len,mapping.values()))
        if len(used)!=required:
            raise ValueError(f'{s}: covered {len(used)}/{required} CAD points')
        amended['pieces']+=sum(parts.values())
    bpy.context.view_layer.update()
    return dict(amended)


def transfer(vertices,uv):
    """Re-lay the registered flank film along a rising mould line.

    Move existing atlas coordinates in material space, in metres. Both hands
    use the same rise. Use a compact envelope to keep the service seam, upper
    return, cockpit carbon and floor graphics in their original positions.
    """
    result=uv.copy()
    # The two inner strips end with an 11 x 73 colour chart before this one.
    j0=11*73
    rows=np.arange(j0,j0+122*73).reshape(-1,73)
    if len(vertices)<j0+rows.size:raise ValueError('Missing R26 paint chart')
    if np.max(np.linalg.norm(vertices[rows[:,0]]-vertices[rows[:,-1]],axis=1))>.000001:
        raise ValueError('Periodic paint seam changed')
    for row in rows:
        col=row[49:]
        x=float(vertices[col[0],0])
        if not -.284<x<.445:continue
        rise=(.114-x)*.149*min(1.,(x+.284)/.077,(.445-x)/.039)
        h=vertices[col,2].astype(float)
        # Fix both endpoints of the stock. The shape/UV seam is untouched.
        weight=np.minimum(1.,np.minimum((h-h[0])/.144,(h[-1]-h)/.076))
        bound=h+weight*rise
        if min(np.diff(h))<=0 or min(np.diff(bound))<=0:
            raise ValueError(('Folded transfer',x))
        for dim in range(2):
            result[col,dim]=np.interp(h,bound,uv[col,dim])
    return result


def dress(mesh):
    """Apply the film once on the local mould, retaining all PBR channels."""
    indices=np.empty(len(mesh.loops),'i')
    mesh.loops.foreach_get('vertex_index',indices)
    layer=mesh.uv_layers.active.data
    loops=np.empty((len(indices),2),'f')
    layer.foreach_get('uv',loops.ravel())
    uv=np.zeros((len(mesh.vertices),2),'f')
    uv[indices]=loops
    if not np.array_equal(uv[indices],loops):raise ValueError('Welded UV seam')
    updated=transfer(coords(mesh),uv)
    changed=int(np.any(updated!=uv,axis=1).sum())
    if not 100<changed<2000:raise ValueError('Unexpected R26 film extent')
    layer.foreach_set('uv',updated[indices].ravel())
    mesh.update()
    return changed
