"""SF-26 airbox lettering, revised on the original UVs and the printed finish.

O and P are different sides of a curved panel. The endplate, blade,
mounting pad, gloss response and all geometry stay fixed. An inverse
affine registration samples each word from the linked team's own sheet.
Only the previously printed area is returned to unprinted white. No atlas
or painted shell is copied. Measurement units are original camera pixels.
"""
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from forebody_surface import args
from assemble import replace
from forebody_front_field import digest


CODE = 'SF-26'
TAG = 'Inlet lettering'
PREFIX = 'Ferrari'
FACTORS = {'O': (2,5), 'P': (2,4)}
REFERENCE = dict(atlas='Paint')
SHEET = 8192
DETAILS = [(6060.,6121.,6063.,6022.),(6089.,6235.,6082.,6339.)]
INK = np.array([[6265.,6065.5],[6277.,6292.5]])
REVISED = [[.877,1.154,-.079,6135.,6093.,.408],
           [.897,1.129,-.065,6156.,6096.5,.365]]
# Four corners and a crossbar on Z, five endpoints on C, four on G.
# Coordinates on (a) the car's own film, (b) the reference. The latter
# are training landmarks, not independent ground truth.
BOUNDS = [(6195,6025,1952,357),(6207,6251,1165,153)]
STROKES = [
    [[2,56,1,18],[35,61,9,13],[2,3,18,43],[36,11,25,37],[20,33,16,26],
     [63,68,16,9],[46,40,19,20],[67,17,31,35],[83,55,25,11],[83,39,34,21],
     [113,76,27,2],[136,63,37,5],[113,32,42,27],[117,51,39,14]],
    [[138,3,29,2],[104,10,49,2],[138,43,3,45],[103,52,20,45],[119,28,25,21],
     [74,14,66,3],[54,32,67,13],[73,61,39,47],[53,54,56,32],[90,42,37,24],
     [23,22,101,4],[26,79,71,47],[16,49,81,25],[3,39,99,13]]
]


def registration(j):
    x,y,k,u,v,t = REVISED[j]
    sign = 1-2*j
    a = np.asarray([[x,sign*t],[sign*k,y]])
    assert np.linalg.det(a) > .83
    return a, np.asarray([u,v if not j else 12360.-v])


def painted(sc):
    (obj,k,mat), = ((o,i,s.material) for o in sc.objects
        if o.type == 'MESH' and not o.hide_render and 'Engine cover' in o.name
        for i,s in enumerate(o.material_slots)
        if s.material and s.material.get('Finish') == 'Cover')
    assert k == 0 and obj.data.library and obj.data.uv_layers.active.name == 'Paint'
    return obj,k,mat


def inputs(mat):
    ink = [n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE']
    assert sorted(n.image.name for n in ink)==['circuit-rm.png','circuit.png']
    assert all(list(n.image.size)==[SHEET,SHEET] and n.image.library for n in ink)
    return ink


def mapping():
    g = bpy.data.node_groups.new('SF-26 / Two shoulder registrations','ShaderNodeTree')
    for title,mode in [('Paint','INPUT'),('UV','OUTPUT')]:
        g.interface.new_socket(name=title,in_out=mode,socket_type='NodeSocketVector')
    g.interface.new_socket(name='Window',in_out='OUTPUT',socket_type='NodeSocketFloat')
    g.interface.new_socket(name='Atlas',in_out='OUTPUT',socket_type='NodeSocketVector')
    link=g.links.new

    def make(kind,title,x,y):
        n=g.nodes.new(kind)
        n.label=title
        n.location=(x,y)
        return n

    def vector(title,op,values,x,y):
        n=make('ShaderNodeVectorMath',title,x,y)
        n.operation=op
        for i,v in enumerate(values):
            if isinstance(v,bpy.types.NodeSocket):
                link(v,n.inputs[i])
            else:
                n.inputs[i].default_value=v
        return n.outputs[1 if op=='DOT_PRODUCT' else 0]

    def inside(title,coord,x,y):
        # Keep a clean guard band beyond the actual 142 x 86 pixel ink.
        a=vector(title+' / absolute','ABSOLUTE',[coord],x,y)
        b=make('ShaderNodeSeparateXYZ',title+' / edges',x+195,y)
        link(a,b.inputs[0])
        mask=make('ShaderNodeMath',title+' / inside',x+605,y)
        mask.operation='MULTIPLY'
        for j,half in enumerate((77.,49.)):
            edge=make('ShaderNodeMath',title+' / limit',x+390,y-181*j)
            edge.operation='LESS_THAN'
            link(b.outputs[j],edge.inputs[0])
            edge.inputs[1].default_value=half
            link(edge.outputs[0],mask.inputs[j])
        return mask.outputs[0]

    def switch(title,take,old,new,x,y):
        n=make('ShaderNodeMixRGB',title,x,y)
        n.use_clamp=False
        for i,item in enumerate((take,old,new)):
            if isinstance(item,bpy.types.NodeSocket):
                link(item,n.inputs[i])
            else:
                n.inputs[i].default_value=(*item,1.)
        return n.outputs[0]

    start=make('NodeGroupInput','Paint',-2060,470)
    atlas=vector('Atlas units','MULTIPLY_ADD',
                 [start.outputs[0],(SHEET,-SHEET,0.),(0.,SHEET,0.)],-1840,470)
    result=atlas
    areas=[]
    for i,label in enumerate(('Left','Right')):
        y=430-1440*i
        centre=(*INK[i],0.)
        offset=vector(label+' / old centre','SUBTRACT',[atlas,centre],-1520,y)
        old=inside(label+' / erase',offset,-1300,y)
        origin=registration(i)
        transform=np.linalg.inv(origin[0])
        moved=vector(label+' / new centre','SUBTRACT',[atlas,(*origin[1],0.)],-1520,y-620)
        combine=make('ShaderNodeCombineXYZ',label+' / local',-1010,y-620)
        for j,row in enumerate(transform):
            projection=vector(label+' / row '+str(j),'DOT_PRODUCT',
                              [moved,(*row,0.)],-1295,y-606-226*j)
            link(projection,combine.inputs[j])
        coord=combine.outputs[0]
        place=inside(label+' / register',coord,-770,y-600)
        areas.append(place)
        source=vector(label+' / ink','ADD',[coord,centre],-500,y-1020)
        clean=switch(label+' / clear',old,result,(6090.,6100.,0.),70,y)
        result=switch(label+' / print',place,clean,source,305,y-310)
    uv=vector('Texture space','MULTIPLY_ADD',[result,(1/SHEET,-1/SHEET,0.),(0.,1.,0.)],550,-1410)
    finish=make('NodeGroupOutput','UV',803,-1410)
    link(uv,finish.inputs[0])
    whole=make('ShaderNodeMath','Lettering windows',536,-1760)
    whole.operation='MAXIMUM'
    link(areas[0],whole.inputs[0])
    link(areas[1],whole.inputs[1])
    link(whole.outputs[0],finish.inputs['Window'])
    link(atlas,finish.inputs['Atlas'])
    return g


def protective_film(mat,block):
    """Matte black ink over pearl. The warning mark and flush seat below
    it follow the two independent UV islands. Model the small dish by bump
    only. Retain the carbon rim, titanium mounts and laminated white shell.
    """
    from forebody_enamel import srgb
    g=bpy.data.node_groups.new('SF-26 / Ink and inspection marks','ShaderNodeTree')
    for name,k in [('Finish','Shader'),('Print','Color'),('Window','Float'),('Atlas','Vector')]:
        g.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocket'+k)
    g.interface.new_socket(name='Lacquer',in_out='OUTPUT',socket_type='NodeSocketShader')
    start=g.nodes.new('NodeGroupInput')
    start.location=(-4450,0)
    def bind(value,socket):
        if isinstance(value,bpy.types.NodeSocket):
            g.links.new(value,socket)
        else:
            socket.default_value=value
    def new(kind,title,x,y):
        n=g.nodes.new('ShaderNode'+kind)
        n.label=title
        n.location=(x,y)
        return n
    def function(op,a,b,x,y):
        n=new('Math',op.title(),x,y)
        n.operation=op
        bind(a,n.inputs[0])
        if b is not None:
            bind(b,n.inputs[1])
        return n.outputs[0]
    def mapping(title,v,lo,hi,x,y):
        n=new('MapRange',title,x,y)
        n.clamp=True
        n.interpolation_type='SMOOTHERSTEP'
        for j,val in enumerate((v,lo,hi)):
            bind(val,n.inputs[j])
        return n.outputs[0]
    def film(title,colour,rough,level,x,y):
        n=new('BsdfPrincipled',title,x,y)
        for key,v in [('Base Color',colour),('Roughness',rough),
                      ('Metallic',0.),('Specular IOR Level',level)]:
            bind(v,n.inputs[key])
        return n
    def layer(title,f,top,bottom,x,y):
        n=new('MixShader',title,x,y)
        for j,v in enumerate((f,bottom,top.outputs[0])):
            bind(v,n.inputs[j])
        return n.outputs[0]
    atlas=start.outputs['Atlas']
    marks=[]
    buttons=[]
    for j,label in enumerate(('Left','Right')):
        y=2100-1620*j
        a,b,u,v=DETAILS[j]
        pos=new('VectorMath',label+' / warning',-4120,y)
        pos.operation='SUBTRACT'
        bind(atlas,pos.inputs[0])
        bind((a,b,0.),pos.inputs[1])
        uv=new('SeparateXYZ',label,-3900,y)
        bind(pos.outputs[0],uv.inputs[0])
        x=function('ABSOLUTE',uv.outputs[0],None,-3710,y)
        h=function('MULTIPLY',uv.outputs[1],1.-2*j,-3710,y-230)
        slope=function('MULTIPLY',x,1.89,-3480,y)
        edge=function('ADD',slope,h,-3290,y)
        apex=function('SUBTRACT',edge,16.,-3090,y)
        base=function('SUBTRACT',-11.,h,-3090,y-209)
        sd=function('MAXIMUM',apex,function('MULTIPLY',base,2.,-2890,y-215),-2680,y)
        # The central symbol is only a few pixels high on the original.
        centre=function('LESS_THAN',x,1.25,-3310,y-470)
        stem=function('LESS_THAN',function('ABSOLUTE',h,None,-3310,y-677),4.6,-3090,y-664)
        dot=function('LESS_THAN',function('ABSOLUTE',
            function('ADD',h,7.,-3520,y-895),None,-3310,y-891),1.15,-3090,y-902)
        glyph=function('MULTIPLY',centre,function('MAXIMUM',stem,dot,-2870,y-772),-2630,y-551)
        fill=function('MAXIMUM',sd,function('SUBTRACT',function('MULTIPLY',glyph,16.,-2450,y-518),
                      18.,-2220,y-511),-2010,y-179)
        marks.append((sd,fill))
        r=new('VectorMath',label+' / button',-4100,y-1060)
        r.operation='SUBTRACT'
        bind(atlas,r.inputs[0])
        bind((u,v,0.),r.inputs[1])
        dims=new('VectorMath','Seat radii',-3860,y-1060)
        dims.operation='MULTIPLY'
        bind(r.outputs[0],dims.inputs[0])
        bind((1/5.1,1/7.8,0.),dims.inputs[1])
        d=new('VectorMath','Radius',-3600,y-1180)
        d.operation='LENGTH'
        bind(dims.outputs[0],d.inputs[0])
        buttons.append(d.outputs[1])
    outer,inner=[function('MINIMUM',a,b,-1770,1870-310*j)
                 for j,(a,b) in enumerate(zip(*marks))]
    surround=mapping('Printed border',outer,1.,-.9,-1550,1860)
    gold=mapping('Yellow field',inner,-2.8,-4.6,-1550,1530)
    colour=new('MixRGB','Warning film',-1330,1660)
    for i,value in enumerate([gold,srgb('121316'),srgb('ffcc16')]):
        bind(value,colour.inputs[i])
    hazard=film('Registration triangle',colour.outputs[0],.38,.113,-1060,1560)
    contrast=new('RGBToBW','Printed density',-4050,-1300)
    bind(start.outputs['Print'],contrast.inputs[0])
    ink=mapping('Pigment',contrast.outputs[0],.66,.06,-3720,-1330)
    weight=function('MULTIPLY',ink,start.outputs['Window'],-3400,-1320)
    black=film('Black film',start.outputs['Print'],.365,.131,-2620,-1510)
    matte=new('BsdfDiffuse','Absorbing ink',-2550,-1200)
    bind(start.outputs['Print'],matte.inputs['Color'])
    matte.inputs['Roughness'].default_value=.35
    finish=layer('Ink clear fraction',.23,black,matte.outputs[0],-1800,-1040)
    coat=layer('Ink over pearl',weight,finish.node,start.outputs['Finish'],-1310,-425)
    coat=layer('Warning over pearl',surround,hazard,coat,-704,490)
    d=function('MINIMUM',*buttons,-1640,-1300)
    cup=mapping('Recess',d,1.07,.78,-1430,-1290)
    head=mapping('Titanium face',d,.77,.55,-1430,-1620)
    socket=mapping('Drive',d,.21,.4,-1430,-1940)
    disc=function('MULTIPLY',head,socket,-1210,-1660)
    cap=new('MixRGB','Recess and cap',-990,-1610)
    for i,value in enumerate([disc,srgb('090a0d'),srgb('78777d')]):
        bind(value,cap.inputs[i])
    lip=function('SUBTRACT',function('MULTIPLY',disc,.72,-1100,-1970),cup,-895,-1950)
    relief=new('Bump','Optical relief only',-676,-1930)
    bind(lip,relief.inputs['Height'])
    relief.inputs['Strength'].default_value=.67
    relief.inputs['Distance'].default_value=.000375
    plug=film('Button',cap.outputs[0],.26,.42,-395,-1170)
    bind(relief.outputs[0],plug.inputs['Normal'])
    plug.inputs['Metallic'].default_value=.76
    result=layer('Recessed button',cup,plug,coat,7,118)
    out=g.nodes.new('NodeGroupOutput')
    out.location=(269,128)
    bind(result,out.inputs[0])

    tree=mat.node_tree
    dest,=(n for n in tree.nodes if n.type=='OUTPUT_MATERIAL' and n.is_active_output)
    base=dest.inputs['Surface'].links[0].from_socket
    sheet,=(n for n in inputs(mat) if n.image.name=='circuit.png')
    group=tree.nodes.new('ShaderNodeGroup')
    group.location=dest.location
    group.label='Lettering topcoat'
    group.node_tree=g
    group.width=245
    dest.location.x+=299
    for name,val in [('Finish',base),('Print',sheet.outputs[0]),
                     ('Window',block.outputs['Window']),('Atlas',block.outputs['Atlas'])]:
        tree.links.new(val,group.inputs[name])
    tree.links.new(group.outputs[0],dest.inputs['Surface'])


def fit(sc):
    src,k,prior=painted(sc)
    assert TAG not in sc and TAG not in prior and prior.library
    obj=src.copy()
    material=prior.copy()
    material.name='SF-26 / Forward lettering'
    material[TAG]=digest(Path(__file__))
    t=material.node_tree
    nodes=inputs(material)
    x=min(n.location.x for n in nodes)
    y=max(n.location.y for n in nodes)
    paint=t.nodes.new('ShaderNodeUVMap')
    paint.uv_map='Paint'
    paint.location=x-627,y
    block=t.nodes.new('ShaderNodeGroup')
    block.node_tree=mapping()
    block.label=TAG
    block.location=x-364,y
    block.width=255.
    t.links.new(paint.outputs[0],block.inputs[0])
    for n in nodes:
        assert not n.inputs[0].is_linked
        t.links.new(block.outputs[0],n.inputs[0])
    protective_film(material,block)
    obj.material_slots[k].link='OBJECT'
    obj.material_slots[k].material=material
    assert src.material_slots[k].material==prior and obj.data==src.data
    assert all(a.material==b.material for j,(a,b) in
               enumerate(zip(obj.material_slots,src.material_slots,strict=True)) if j!=k)
    replace(sc.collection,{src:obj},CODE+' · Ink')
    sc[TAG]=material.name
    return obj


def inspect(sc):
    ob,k,mat=painted(sc)
    assert ob.material_slots[k].link=='OBJECT' and not mat.library
    assert sc[TAG]==mat.name and mat[TAG]==digest(Path(__file__))
    assert ob.data.materials[k].library and TAG not in ob.data.materials[k]
    node,=(n for n in mat.node_tree.nodes if n.label==TAG)
    assert node.inputs[0].links[0].from_node.uv_map=='Paint'
    assert all(n.inputs[0].links[0].from_node==node for n in inputs(mat))
    rows={n.label:n for n in node.node_tree.nodes}
    for j,label in enumerate(('Left','Right')):
        m,origin=registration(j)
        np.testing.assert_allclose(rows[label+' / new centre'].inputs[1].default_value[:2],origin,rtol=0,atol=.001)
        np.testing.assert_allclose(rows[label+' / old centre'].inputs[1].default_value[:2],INK[j],rtol=0,atol=.001)
        for n,coef in enumerate(np.linalg.inv(m)):
            np.testing.assert_allclose(rows[label+' / row '+str(n)].inputs[1].default_value[:2],coef,atol=1.e-7)
    coat,=(n for n in mat.node_tree.nodes if n.label=='Lettering topcoat')
    assert coat.inputs['Window'].links[0].from_node==coat.inputs['Atlas'].links[0].from_node==node
    marks={n.label:n for n in coat.node_tree.nodes}
    for j,label in enumerate(('Left','Right')):
        for tag,offset in [(' / warning',0),(' / button',2)]:
            np.testing.assert_allclose(marks[label+tag].inputs[1].default_value[:2],
                                       DETAILS[j][offset:offset+2],rtol=0,atol=.001)
    return dict(slot=k,material=mat.name,parameters=REVISED,details=[list(t) for t in DETAILS])


def points(ob,layer,places):
    # UV triangles on the evaluated shell, keeping the source XYZ and UV
    # corners together through the seat cuts and face material changes.
    mesh=ob.data
    uv=np.empty(2*len(mesh.loops),'f')
    mesh.uv_layers['Paint'].data.foreach_get('uv',uv)
    uv=uv.reshape(-1,2).astype('d')
    uv[:,1]=1-uv[:,1]
    uv*=SHEET
    uv=uv[np.asarray([t.loops[:] for t in mesh.loop_triangles])]
    xyz=np.asarray([v.co[:] for v in mesh.vertices])
    xyz=xyz[np.asarray([t.vertices[:] for t in mesh.loop_triangles])]
    active=np.asarray([t.material_index==layer for t in mesh.loop_triangles])
    matrix=(uv[:,1:]-uv[:,:1]).transpose(0,2,1)
    low,high=uv.min(1),uv.max(1)
    active &= abs(np.linalg.det(matrix))>1.e-6
    hits=[]
    for place in places:
        chosen=active&(low<=place).all(1)&(high>=place).all(1)
        v=(np.linalg.inv(matrix[chosen])@(place-uv[chosen,0])[...,None]).squeeze(-1)
        weights=np.c_[1.-v.sum(1),v]
        inside=weights.min(1)>=-1.e-6
        point=(weights[inside,:,None]*xyz[chosen][inside]).sum(1)
        assert len(point) and np.ptp(point,axis=0).max()<.0001,(place,point)
        hits.append(ob.matrix_world@Vector(point[0]))
    return hits


def measure(sc,info,key,iteration):
    obj,slot,_=painted(sc)
    side=int(key=='P')
    raw=np.asarray(STROKES[side],float)+BOUNDS[side]
    atlas=raw[:,:2]
    if iteration:
        m,v=registration(side)
        atlas=(atlas-INK[side])@m.T+v
    layer=bpy.context.view_layer
    layer.update()
    graph=bpy.context.evaluated_depsgraph_get()
    target=obj.evaluated_get(graph)
    assert not obj.hide_render and bpy.context.scene==sc
    positions=points(target,slot,atlas)
    camera=sc.camera
    origin=camera.matrix_world.translation
    x0,y0,x1,y1=info['rect']
    probes=[]
    for point,ref in zip(positions,raw[:,2:],strict=True):
        xy=world_to_camera_view(sc,camera,point)
        pixel=np.array([x0+xy.x*(x1-x0),y1-xy.y*(y1-y0)])
        assert x0<pixel[0]<x1 and y0<pixel[1]<y1
        # Start close to the airbox to avoid cancellation in the 120 m camera.
        v=(point-origin).normalized()
        hit,where,_,_,part,_=sc.ray_cast(graph,point-v*2.,v,distance=2.001)
        assert hit
        seen=part.original==obj.original and (point-where).length<.00016
        probes.append(dict(photo=ref.tolist(),render=pixel.round(4).tolist(),
                           error=round(float(np.linalg.norm(pixel-ref)),4),visible=bool(seen),
                           mm=(np.asarray(point)*1000).round(4).tolist(),
                           blocker=None if seen else part.name))
    error=round(float(np.mean([p['error'] for p in probes])),4)
    seen=sum(int(p['visible']) for p in probes)
    print('Shoulder',key,iteration,'registration',error,'visible',seen,flush=True)
    if iteration:
        assert error<(5 if key=='O' else 10) and seen>=13,probes
    return dict(mean=error,seen=seen,probes=probes)


if __name__=='__main__':
    from forebody_material_pair import sample
    assert __debug__ and len(args)>=4
    sample(sys.modules[__name__],args[2],args[3],args[4:] or ['O','P'])
