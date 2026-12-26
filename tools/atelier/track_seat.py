"""Removable W17 cockpit upholstery and black anodising for the top close-up.

The circuit geometry is linked from the hero scene. Resolve material runs by
matching all vertices and face membership of each individual source
part. A Geometry Nodes modifier changes only face material assignments. The
removable name badge is a separate, closed relief on the head restraint.
No camera-space masks, mesh duplication or sampled photo textures.
"""
from collections import defaultdict
import json

import bpy
import numpy as np

from photography import arithmetic,node,noise,tinted,wire
from microfinish import linked,ramp,vec
from track_library import vehicle


NAME='W17 • seat finish'
GROUPS={
    'Formed bucket':'Seat foam skin',
    'Bucket return':'Rolled binding',
    'Harness release':'Black oxide',
    'Release button':'Black oxide',
    'Release tab':'Black oxide',
    'Buckle':'Black anodising',
    'Detent':'Retaining ring',
    'Button bezel':'Retaining ring',
    'Harness fixing':'Drive pin',
    'Release pin':'Drive pin',
    'Adjuster cheek':'Black anodising',
    'Harness adjuster':'Black anodising',
    'Adjuster roller':'Retaining ring',
}
COLOURS={
    # Linear reflectance, metal fraction, surface roughness, dielectric level.
    'Seat foam skin':((.0043,.0044,.00475),0.,.25,.21),
    'Head surround':((.0031,.0032,.0034),.05,.272,.31),
    'Rolled binding':((.0101,.01,.0103),.05,.272,.34),
    'Black oxide':((.0034,.0036,.004),.84,.353,.122),
    'Black anodising':((.0042,.0043,.0049),.90,.316,.103),
    'Drive pin':((.0081,.0086,.0092),.88,.35,.14),
    'Retaining ring':((.0188,.0192,.0201),.83,.32,.184),
}


def finish(key):
    colour,metal,rough,level=COLOURS[key]
    material=bpy.data.materials.new(NAME+' / '+key)
    material.use_nodes=True
    material.diffuse_color=(*colour,1.)
    tree=material.node_tree
    bsdf=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
    wire(tree,bsdf,'Base Color',(*colour,1.))
    wire(tree,bsdf,'Metallic',metal)
    wire(tree,bsdf,'Roughness',rough)
    wire(tree,bsdf,'Specular IOR Level',level)
    if key=='Seat foam skin':
        # Fine moulded skin. Transverse tooling grain in the coordinate
        # system of the actual shell, below the coarser woven webbing.
        p=node(tree,'TexCoord').outputs['Object']
        grain=noise(tree,vec(tree,'MULTIPLY',p,(1.,.82,1.)),1280.,2.)
        wire(tree,bsdf,'Roughness',ramp(tree,grain,.22,.84,rough-.067,rough+.061))
        bump=node(tree,'Bump',label='Embossed skin')
        wire(tree,bump,'Distance',.000024)
        wire(tree,bump,'Strength',.21)
        wire(tree,bump,'Height',grain)
        # Transverse transition of the removable centre cushion. Constrain
        # this texture relief to the upholstery, inside the raised returns.
        x,y,z=wire(tree,node(tree,'SeparateXYZ'),0,p).outputs
        def op(k,a,b=0.):return arithmetic(tree,k,a,b)
        def eased(v,a,b):return ramp(tree,op('ABSOLUTE',v),a,b,1.,0.)
        width=eased(y,.052,.119)
        bolster=eased(op('ADD',x,.194),.0025,.060)
        fold=eased(op('ADD',x,.247),.0009,.0086)
        joined=op('SUBTRACT',op('MULTIPLY',bolster,2.2),op('MULTIPLY',fold,.67))
        press=node(tree,'Bump',label='Moulded centre pad / transverse join')
        wire(tree,press,'Normal',bump.outputs[0])
        wire(tree,press,'Height',op('MULTIPLY',joined,width))
        wire(tree,press,'Distance',.00215)
        wire(tree,press,'Strength',.95)
        wire(tree,bsdf,'Normal',press.outputs[0])
        wire(tree,bsdf,'Coat Weight',.035)
        wire(tree,bsdf,'Coat Roughness',.33)
    return material


def arrays(mesh):
    v=np.empty((len(mesh.vertices),3),np.float32)
    f=np.empty((len(mesh.polygons),3),np.int32)
    assert len(mesh.loops)==f.size
    mesh.vertices.foreach_get('co',v.ravel())
    mesh.loops.foreach_get('vertex_index',f.ravel())
    return v,f


def same_patch(vertices,current,expected):
    if np.array_equal(current,expected):return True
    # Ear clipping a planar end cap can choose other diagonals on the
    # authoring and Blender NumPy builds. Verify its oriented boundary,
    # vertex set and area without changing a single imported face.
    different=np.any(current!=expected,axis=1)
    a,b=current[different],expected[different]
    if not np.array_equal(np.unique(a),np.unique(b)):return False
    def surface(f):
        from collections import Counter
        edges=Counter((int(i),int(j)) for t in f for i,j in zip(t,np.roll(t,-1)))
        boundary=edges-Counter({(j,i):n for (i,j),n in edges.items()})
        p=vertices[f].astype(float)
        area=np.linalg.norm(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]),axis=1).sum()
        return boundary,area
    ea,aa=surface(a)
    eb,ab=surface(b)
    return bool(ea and ea==eb and np.isclose(aa,ab,rtol=1.e-5,atol=1.e-11))


def locate(scene, include_head=True):
    from geometry import Assembly
    from sculpt import part_mesh
    from track_restraints import restraints
    from track_straps import blender_xyz
    donor=Assembly()
    restraints(donor)
    groups=dict(GROUPS)
    if include_head:
        from running_gear import cockpit
        cockpit(donor,studio_harness=False)
        groups['Head restraint']='Head surround'
    data={ob:arrays(ob.data) for ob in vehicle(scene) if ob.name.startswith('Chassis • ')}
    found=defaultdict(list)
    for piece in donor.pieces:
        if piece.name not in groups:continue
        v,t=part_mesh(piece)
        target=blender_xyz(v[:,:3])
        matches=[]
        for ob,(xyz,f) in data.items():
            starts=np.flatnonzero(np.amax(abs(xyz-target[0]),axis=1)<2.e-7)
            for first in starts:
                stop=first+len(v)
                if stop>len(xyz) or np.amax(abs(xyz[first:stop]-target))>=2.e-7:continue
                ids=np.flatnonzero((f[:,0]>=first)&(f[:,0]<stop))
                if len(ids)!=len(t) or np.any(f[ids]<first) or np.any(f[ids]>=stop):continue
                if not same_patch(target,f[ids]-first,t):continue
                if int(ids[-1])+1-int(ids[0])!=len(ids):continue
                matches.append((ob,int(ids[0]),int(ids[-1])+1))
        if len(matches)!=1:raise ValueError((piece.name,'face correspondence',len(matches)))
        obj,a,b=matches[0]
        found[obj].append((a,b,groups[piece.name],piece.name))
    if {piece for runs in found.values() for _,_,_,piece in runs}!=set(groups):
        raise ValueError('Incomplete seat')
    for runs in found.values():
        runs.sort()
        if not all(a[1]<=b[0] for a,b in zip(runs,runs[1:])):
            raise ValueError('Overlapping material assignments')
    return found


def modifier(ob,runs,palette):
    group=bpy.data.node_groups.new(NAME+' / '+ob.name,'GeometryNodeTree')
    group.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    group.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    def make(kind,x,y,title=''):
        n=group.nodes.new(kind)
        n.location=(x,y)
        n.label=title
        return n
    wire_to=group.links.new
    geometry=make('NodeGroupInput',0,0).outputs[0]
    # Coalesce touching material runs, keeping their face domain exact.
    jobs=[]
    for lo,hi,key,_ in runs:
        if jobs and jobs[-1][1]==lo and jobs[-1][2]==key:jobs[-1]=(jobs[-1][0],hi,key)
        else:jobs.append((lo,hi,key))
    for i,(a,b,key) in enumerate(jobs):
        x=270+i*740
        index=make('GeometryNodeInputIndex',x-140,-350)
        both=make('FunctionNodeBooleanMath',x+228,-218)
        both.operation='AND'
        for j,(op,bound) in enumerate((('GREATER_EQUAL',a),('LESS_THAN',b))):
            comp=make('FunctionNodeCompare',x+38,-190-221*j)
            comp.data_type='INT'
            comp.operation=op
            lhs,rhs=[s for s in comp.inputs if s.enabled and s.type=='INT']
            rhs.default_value=bound
            wire_to(index.outputs[0],lhs)
            wire_to(comp.outputs[0],both.inputs[j])
        assign=make('GeometryNodeSetMaterial',x+422,0,key)
        assign.inputs['Material'].default_value=palette[key]
        wire_to(both.outputs[0],assign.inputs['Selection'])
        wire_to(geometry,assign.inputs['Geometry'])
        geometry=assign.outputs['Geometry']
    wire_to(geometry,make('NodeGroupOutput',700+740*len(jobs),0).inputs[0])
    ob.modifiers.new(NAME,'NODES').node_group=group


def verify(scene):
    table=json.loads(scene[NAME])
    graph=bpy.context.evaluated_depsgraph_get()
    objects={ob.name:ob for ob in scene.objects}
    count=0
    for name,runs in table.items():
        ob=objects[name]
        assert ob.modifiers[NAME].show_render
        result=ob.evaluated_get(graph).data
        assert all(np.array_equal(a,b) for a,b in zip(arrays(result),arrays(ob.data)))
        idx=np.empty(len(result.polygons),np.int32)
        result.polygons.foreach_get('material_index',idx)
        expect=np.zeros_like(idx)
        for lo,hi,key,_ in runs:
            slots=[i for i,m in enumerate(result.materials) if m and m.name==NAME+' / '+key]
            assert len(slots)==1 and slots[0]!=0
            expect[lo:hi]=slots[0]
            count+=hi-lo
        assert np.array_equal(idx,expect),name
    if scene.get('Fitted head pad'):
        check_label(scene)
    return count


def webbing(scene):
    ob,=[ob for ob in vehicle(scene) if ob.name=='Chassis • Harness']
    m=ob.material_slots[0].material.copy()
    m.name=NAME+' / Woven tape'
    ob.material_slots[0].link='OBJECT'
    ob.material_slots[0].material=m
    t=m.node_tree
    bsdf=t.nodes.get('Principled BSDF')
    def op(k,a,b=0.):return arithmetic(t,k,a,b)
    x,y,z=wire(t,node(t,'SeparateXYZ'),0,node(t,'TexCoord').outputs['Object']).outputs
    run=op('ADD',x,op('MULTIPLY',z,.28))
    u=op('MULTIPLY',run,2435.)
    v=op('MULTIPLY',y,3180.)
    warp=op('COSINE',u)
    weft=op('SINE',op('ADD',v,op('MULTIPLY',warp,1.03)))
    rise=op('MULTIPLY',warp,weft)
    yarn=ramp(t,rise,-.85,.8,.31,2.7)
    wire(t,bsdf,'Base Color',tinted(t,linked(bsdf,'Base Color'),yarn))
    rib=node(t,'Bump',label='Webbing / raised yarn pairs')
    wire(t,rib,'Normal',linked(bsdf,'Normal'))
    wire(t,rib,'Height',rise)
    wire(t,rib,'Distance',.00019)
    wire(t,rib,'Strength',.72)
    wire(t,bsdf,'Normal',rib.outputs[0])
    wire(t,bsdf,'Roughness',ramp(t,rise,-.81,.8,.67,.43))
    wire(t,bsdf,'Sheen Weight',.094)
    wire(t,bsdf,'Specular IOR Level',.255)


def head_pad(scene):
    # Only the upper surface of the head pad lies inside this box. Work in
    # vehicle space, with the baseline transverse and centred on the car.
    tiles=[]
    for name,runs in json.loads(scene[NAME]).items():
        rows=[(lo,hi) for lo,hi,_,k in runs if k=='Head restraint']
        if not rows:
            continue
        (lo,hi),=rows
        xyz,faces=arrays(scene.objects[name].data)
        q=xyz[faces[lo:hi]].astype(float)
        triangles=q[(q[:,:,0].max(1)>.064)&(q[:,:,0].min(1)<.117)&
                    (q[:,:,1].max(1)>-.053)&(q[:,:,1].min(1)<.053)&
                    (q[:,:,2].min(1)>.650)&(q[:,:,2].max(1)<.750)]
        for tri in triangles:
            normal=np.cross(tri[1]-tri[0],tri[2]-tri[0])
            if normal[2] <= np.linalg.norm(normal)*.72:
                continue
            plane=np.linalg.solve(np.column_stack((tri[:,:2],np.ones(3))),tri[:,2])
            box=tri[:,:2]
            tiles.append((box.min(0),box.max(0),box,plane))
    if not tiles:
        raise ValueError('No installed head pad under the label')

    return tiles


def check_label(scene):
    """Reject missing or lifted print, inverted shells and open letter counters."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    import math
    tiles = head_pad(scene)
    verts = [(x, y, p[0]*x+p[1]*y+p[2]) for a,b,t,p in tiles for x,y in t]
    bvh = BVHTree.FromPolygons(verts, [list(range(i,i+3)) for i in range(0,len(verts),3)],
                               all_triangles=True)
    for label in ('cloth','George','silver','green'):
        obj = scene.objects['Harness • Head pad / '+label]
        assert obj.type == 'MESH' and not obj.data.library and not obj.modifiers
        assert len(obj.data.materials) == 1 and obj.data.materials[0].name == obj.name
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.transform(obj.matrix_world)
        bm.normal_update()
        assert len(bm.faces)>3 and all(e.is_contiguous for e in bm.edges)
        volume = bm.calc_volume(signed=True)
        assert volume>0 and math.isfinite(volume)
        levels = (0.,.00063) if label == 'cloth' else (.00063,.00076)
        if label == 'cloth':
            assert .00350 < volume/.00063 < .00420
        if label == 'George':
            assert .00021 < volume/.00013 < .00053
        for v in bm.verts:
            x,y,z = v.co
            hit,_,_,_ = bvh.ray_cast((x,y,.752),(0.,0.,-1.),.115)
            if hit is None or min(abs(z-hit.z-level) for level in levels)>3.e-7:
                raise ValueError((label,'misfit', v.co[:],hit))
        bm.free()


def pad_trim(material):
    """Covered foam with a rolled longitudinal welt and folded front edge."""
    t=material.node_tree
    b=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
    p=node(t, 'TexCoord').outputs['Object']
    x, y, z = wire(t, node(t, 'SeparateXYZ'), 0, p).outputs
    def op(k,a,b=0.):
        return arithmetic(t,k,a,b)
    roll=node(t,'Bevel',samples=8,label='Soft return of head pad')
    wire(t,roll,'Radius',.0092)
    grain=noise(t,vec(t,'MULTIPLY',p,(1.3,1.,.84)),1696.,2.)
    wire(t,b,'Roughness',ramp(t,grain,.23,.77,.222,.324))
    wire(t,b,'Base Color',tinted(t,(.0031,.0032,.0034,1.),ramp(t,grain,.33,.77,.68,1.16)))
    wire(t,b,'Specular IOR Level',.314)
    lip=op('ADD',x,op('MULTIPLY',op('MULTIPLY',y,y),.44))
    fold=ramp(t,op('ABSOLUTE',op('SUBTRACT',lip,.0565)),.00048,.0061,0.,1.)
    bump=node(t,'Bump',label='Binding behind the seat')
    wire(t,bump,'Height',op('ADD',fold,op('MULTIPLY',grain,.013)))
    wire(t,bump,'Normal',roll.outputs[0])
    wire(t,bump,'Distance',.00184)
    wire(t,b,'Normal',bump.outputs[0])


def head_badge(scene):
    """Fit a removable woven driver label directly to the installed foam triangles.

    Clip the outline and each glyph against the support triangulation. The
    sections follow even the small changes of slope under a letter. All sizes
    in this function are in metres. Bfont is an editable reconstruction of the
    lettering in the overhead reference, not a sampled photograph.
    """
    import bmesh
    import math
    tiles = head_pad(scene)

    def surface(poly):
        poly=np.asarray(poly,float).reshape(-1,2)
        lo,hi=poly.min(0),poly.max(0)
        for a,b,tri,plane in tiles:
            if np.any(lo>b) or np.any(hi<a):
                continue
            part=poly
            for u,v in zip(tri,np.roll(tri,-1,axis=0)):
                axis=np.array([u[1]-v[1],v[0]-u[0]])
                h=(part-u)@axis
                if h.max()<=0:
                    break
                if h.min()>=0:
                    continue
                keep=[]
                for i,p in enumerate(part):
                    if (h[i-1]<0)!=(h[i]<0):
                        keep.append(p+(part[i-1]-p)*h[i]/(h[i]-h[i-1]))
                    if h[i]>=0:
                        keep.append(p)
                part=np.asarray(keep)
            else:
                yield np.column_stack((part,part@plane[:2]+plane[2]))

    def fitted(name,shapes,low,high,colour,rough):
        mesh=bpy.data.meshes.new('Harness • '+name)
        bm=bmesh.new()
        for outline in shapes:
            for patch in surface(outline):
                vs=[bm.verts.new((x,y,z+high)) for x,y,z in patch]
                bm.faces.new(vs)
        bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=1.e-7)
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
        for f in bm.faces:
            if f.normal.z<0:
                f.normal_flip()
        # Front faces form one or more open reliefs. Close each at its
        # underside, including the counters in the lettering.
        upper=list(bm.faces)
        back={v:bm.verts.new((v.co.x,v.co.y,v.co.z+low-high)) for v in list(bm.verts)}
        rim=[e.link_loops[0] for e in bm.edges if e.is_boundary]
        for f in upper:
            bm.faces.new([back[v] for v in reversed(list(f.verts))])
        for edge in rim:
            a,b=edge.vert,edge.link_loop_next.vert
            bm.faces.new([b,a,back[a],back[b]])
        bm.normal_update()
        if not bm.faces or any(not e.is_contiguous for e in bm.edges) or bm.calc_volume(signed=True)<=0:
            raise ValueError((name,'invalid fitted label'))
        bm.to_mesh(mesh)
        bm.free()
        ob=bpy.data.objects.new(mesh.name,mesh)
        scene.collection.objects.link(ob)
        m=bpy.data.materials.new(mesh.name)
        m.use_nodes=True
        m.diffuse_color=(*colour,1.)
        t=m.node_tree
        shader=next(n for n in t.nodes if n.type=='BSDF_PRINCIPLED')
        wire(t,shader,'Base Color',(*colour,1.))
        wire(t,shader,'Roughness',rough)
        wire(t,shader,'Specular IOR Level',.19)
        mesh.materials.append(m)
        return t,shader

    def local(u,v):
        return (.0945+v,-u)

    corners=[]
    for i in range(4):
        for a in np.linspace(i*math.pi/2,(i+1)*math.pi/2,8):
            u=(1 if i in (0,3) else -1)*.042+.006*math.cos(a)
            v=(1 if i in (0,1) else -1)*.0145+.006*math.sin(a)
            corners.append(local(u*(1+v*3.65),v))
    t,shader=fitted('Head pad / cloth',[corners],0.,.00063,(.0017,.0019,.0021),.49)
    p=node(t,'TexCoord').outputs['Object']
    grain=noise(t,vec(t,'MULTIPLY',p,(1.8,.73,1.)),1590.,2.)
    wire(t,shader,'Base Color',tinted(t,(.004,.0045,.005,1.),ramp(t,grain,.24,.78,.14,1.35)))
    bump=node(t,'Bump',label='Woven driver label')
    wire(t,bump,'Distance',.00014)
    wire(t,bump,'Height',grain)
    wire(t,shader,'Normal',bump.outputs[0])
    wire(t,shader,'Sheen Weight',.038)
    curve=bpy.data.curves.new('Number 63',type='FONT')
    curve.body='George'
    curve.resolution_u=7
    curve.offset=.008
    letters=bpy.data.objects.new('Stamp',curve)
    scene.collection.objects.link(letters)
    bpy.context.view_layer.update()
    mesh=bpy.data.meshes.new_from_object(letters.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    coords=np.array([v.co[:2] for v in mesh.vertices])
    lo,hi=coords.min(0),coords.max(0)
    xy=((coords-lo)/(hi-lo)-.5)*(.0675,.0176)+(-.002,-.0011)
    points=[local(*p) for p in xy]
    text=[[points[i] for i in face.vertices] for face in mesh.polygons]
    bpy.data.objects.remove(letters,do_unlink=True)
    bpy.data.curves.remove(curve)
    bpy.data.meshes.remove(mesh)
    fitted('Head pad / George',text,.00063,.00076,(.91,.917,.88),.38)
    slash=[local(.029,.005),local(.031,.005),local(.033,.0147),local(.0317,.0147)]
    fitted('Head pad / silver',[slash],.00063,.00076,(.73,.75,.73),.33)
    stroke=[local(.036,-.018),local(.039,-.017),local(.043,-.010),
            local(.044,.001),local(.042,-.001),local(.040,-.010)]
    fitted('Head pad / green',[stroke],.00063,.00076,(.002,.36,.29),.32)


def trim_detail(scene):
    """Scuffed anodising, pressed upholstery and selvedge on the fitted webbing.

    Coordinates follow the actual web in metres. Confine the second weave
    to the straight portion between the lap anchor and adjuster.
    """
    for key, radius in (('Retaining ring',.00024), ('Black oxide',.00061),
                        ('Black anodising',.00043), ('Drive pin',.00019)):
        t = bpy.data.materials[NAME+' / '+key].node_tree
        b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')
        coords = node(t, 'TexCoord').outputs['Object']
        grain = noise(t, vec(t, 'MULTIPLY', coords, (.37, 2.17, 1.)), 1713., 2.)
        radius_node = node(t, 'Bevel', samples=4, label='Tool radius')
        wire(t, radius_node, 'Radius', radius)
        wire(t, b, 'Normal', radius_node.outputs[0])
        polish = .202 if key == 'Retaining ring' else .245
        wire(t, b, 'Roughness', ramp(t, grain, .26, .71, polish, polish+.082))
        if key == 'Black anodising':
            wire(t, b, 'Specular IOR Level', .19)
        if key == 'Retaining ring':
            wire(t, b, 'Base Color', (.0046, .0049, .0053, 1.))

        if key in ('Black oxide', 'Black anodising'):
            wire(t, b, 'Base Color', (.002, .0023, .0026, 1.))

    t = bpy.data.materials[NAME+' / Seat foam skin'].node_tree
    b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')
    # The softer contact pad catches a narrower ribbon of reflected light
    # than the surrounding rolled edge.
    wire(t, b, 'Roughness', arithmetic(t, 'MULTIPLY', linked(b, 'Roughness'), .77))
    wire(t, b, 'Specular IOR Level', .155)
    p = node(t, 'TexCoord').outputs['Object']
    x, y, z = wire(t, node(t, 'SeparateXYZ'), 0, p).outputs
    def op(k, a, b=0.):
        return arithmetic(t, k, a, b)
    waist = op('ABSOLUTE', y)
    lip = op('ADD', x, op('MULTIPLY', waist, .178))
    crease = ramp(t, op('ABSOLUTE', op('ADD', lip, .105)), .0014, .013, 0., 1.)
    fold = node(t, 'Bump', label='Moulded transverse crease')
    wire(t, fold, 'Normal', linked(b, 'Normal'))
    wire(t, fold, 'Height', op('MULTIPLY', crease, ramp(t, waist, .098, .124, 1., 0.)))
    wire(t, fold, 'Distance', .00135)
    wire(t, fold, 'Strength', .61)
    shoulder = op('ADD', x, op('MULTIPLY', op('MULTIPLY', waist, waist), 1.7))
    rolled = ramp(t, op('ABSOLUTE', op('SUBTRACT', shoulder, .024)), .0003, .024, 1., 0.)
    bead = node(t, 'Bump', label='Top roll of shoulder pad')
    wire(t, bead, 'Normal', fold.outputs[0])
    wire(t, bead, 'Height', op('MULTIPLY', rolled, ramp(t, waist, .088, .125, 1., 0.)))
    wire(t, bead, 'Distance', .0166)
    wire(t, bead, 'Strength', .98)
    bead_seam = node(t, 'Bump', label='Bound return of pad')
    wire(t, bead_seam, 'Normal', bead.outputs[0])
    piping = ramp(t, op('ABSOLUTE', op('SUBTRACT', shoulder, .0185)), .00035, .0037, 1., 0.)
    wire(t, bead_seam, 'Height', op('MULTIPLY', piping, ramp(t, waist, .088, .125, 1., 0.)))
    wire(t, bead_seam, 'Distance', .00285)
    wire(t, b, 'Normal', bead_seam.outputs[0])
    across = ramp(t, x, -.016, .014)
    wire(t, b, 'Specular IOR Level', op('ADD', .17, op('MULTIPLY', .47, across)))
    wire(t, b, 'Roughness', op('ADD', linked(b, 'Roughness'), op('MULTIPLY', .036, across)))

    t = bpy.data.materials[NAME+' / Woven tape'].node_tree
    b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED')
    x, y, z = wire(t, node(t, 'SeparateXYZ'), 0, node(t, 'TexCoord').outputs['Object']).outputs
    path = op('ADD', .0666, op('MULTIPLY', op('ADD', x, .060), .13))
    transverse = op('ABSOLUTE', op('SUBTRACT', op('ABSOLUTE', y), path))
    edges = ramp(t, op('ABSOLUTE', op('SUBTRACT', transverse, .0149)), .00037, .00099, 1., 0.)
    span = op('MULTIPLY', ramp(t, x, -.312, -.298), ramp(t, x, -.112, -.096, 1., 0.))
    wide = ramp(t, transverse, .012, .0178)
    seam = op('MULTIPLY', span, edges)
    phase = op('COSINE', op('MULTIPLY', x, 1636.25))
    thread = op('MULTIPLY', seam, ramp(t, phase, -.84, -.24))
    border = node(t, 'Bump', label='Lock stitch / 3.84 mm pitch')
    wire(t, border, 'Normal', linked(b, 'Normal'))
    wire(t, border, 'Height', thread)
    wire(t, border, 'Strength', .82)
    wire(t, border, 'Distance', .00027)
    wire(t, b, 'Normal', border.outputs[0])
    edging = op('SUBTRACT', 1., op('MULTIPLY', op('MULTIPLY', span, wide), .47))
    tint = op('ADD', edging, op('MULTIPLY', 1.18, thread))
    wire(t, b, 'Base Color', tinted(t, linked(b, 'Base Color'), tint))
    wire(t, b, 'Sheen Weight', .102)


    pad_trim(bpy.data.materials[NAME+' / Head surround'])
    head_badge(scene)


def apply(scene, *, detail=True):
    if scene.get('Atelier model')!='W17' or scene.get('Atelier view')!='cockpit':
        raise ValueError('The fitted seat is for the W17 cockpit insert')
    if scene.get(NAME):return verify(scene)
    runs=locate(scene,detail)
    palette={k:finish(k) for k in COLOURS}
    for obj,assignments in runs.items():modifier(obj,assignments,palette)
    # Both original retaining rings are separate objects outside the car library.
    rings=[ob for ob in scene.objects if ob.name.startswith('Harness • Release collar / ')]
    assert len(rings)==2
    for ob in rings:
        ob.material_slots[0].link='OBJECT'
        ob.material_slots[0].material=palette['Retaining ring']
    webbing(scene)
    scene[NAME]=json.dumps({ob.name:spans for ob,spans in runs.items()},ensure_ascii=False)
    scene['Fitted head pad']=detail
    if detail:
        trim_detail(scene)
    bpy.context.view_layer.update()
    return verify(scene)
