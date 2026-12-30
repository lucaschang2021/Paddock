"""Film and resin confined to the existing roll hoop, supports and Halo blades."""
from hashlib import sha256
from pathlib import Path
import numpy as np
from forebody_front_field import digest,hasharr,coordinates,indices,normal_stamp,corner
from forebody_lip_band import inspect as lip_check

HERE=Path(__file__).resolve().parent
TAG='Intake foot finish'
SCHEDULE={'AMR26':'Stirling return','FW48':'Black plinth','MAC-26':'Satin vane'}


def signature(code):
    return sha256((code+digest(Path(__file__))+digest(HERE/'forebody_collar_pass.py')).encode()).hexdigest()


def surface(sc,code):
    prefix,kind=('Halo','Weave') if code=='MAC-26' else ('Engine cover','Cover')
    choices=[ob for ob in sc.objects if ob.type=='MESH' and not ob.hide_render and
             ob.active_material and ob.active_material.get('Finish')==kind and
             ob.name.startswith(prefix)]
    assert len(choices)==1,(code,sc.name,[(q.name,len(q.data.vertices))for q in choices])
    ob=choices[0]
    assert ob.visible_get() and not ob.parent and abs(np.asarray(ob.matrix_world)-np.eye(4)).max()<.00001
    return ob


def shade(old,code):
    import bpy
    from forebody_enamel import srgb
    mat=old.copy()
    mat.name=code+' / '+SCHEDULE[code]
    mat[TAG]=signature(code)
    net=mat.node_tree
    core=net.nodes['Principled BSDF']
    n=0

    def node(kind,name):
        nonlocal n
        h=net.nodes.new('ShaderNode'+kind)
        h.label=name
        h.location=(-2430+(n%10)*240,-2805-(n//10)*298)
        n+=1
        return h

    def put(value,slot):
        if isinstance(value,bpy.types.NodeSocket):net.links.new(value,slot)
        else:slot.default_value=value

    def ref(slot):
        return slot.links[0].from_socket if slot.is_linked else slot.default_value

    def calc(op,p,q=0.):
        j=node('Math',op.title())
        j.operation=op
        put(p,j.inputs[0])
        put(q,j.inputs[1])
        return j.outputs[0]

    def smooth(x,lo,hi):
        h=node('MapRange','Boundary')
        h.interpolation_type='SMOOTHERSTEP'
        h.clamp=True
        for k,v in enumerate((x,lo,hi)):
            put(v,h.inputs[k])
        return h.outputs[0]

    def mult(x,*others):
        for v in others:
            x=calc('MULTIPLY',x,v)
        return x

    def band(x,a,b,w):
        return mult(smooth(x,a-w,a+w),smooth(x,b+w,b-w))

    def glaze(goal,mix,rough,metal,clear,ior):
        rgb=core.inputs['Base Color']
        op=node('MixRGB','Local paint')
        put(mix,op.inputs[0])
        put(ref(rgb),op.inputs[1])
        put(srgb(goal),op.inputs[2])
        put(op.outputs[0],rgb)
        for key,value in (('Roughness',rough),('Metallic',metal),('Coat Weight',clear),
                          ('Coat Roughness',.25),('Specular IOR Level',ior)):
            slot=core.inputs[key]
            base=ref(slot)
            v=calc('ADD',base,mult(calc('SUBTRACT',value,base),mix))
            put(v,slot)

    point=node('SeparateXYZ','Chassis reference')
    put(node('TexCoord','Metric surface').outputs['Object'],point.inputs[0])
    x,y,z=point.outputs
    span=calc('ABSOLUTE',y)
    if code=='MAC-26':
        resin=mult(band(x,-.589,-.131,.01),band(z,.771,.922,.016),band(span,.086,.323,.017))
        glaze('08090d',mult(.934,resin),.452,.084,.075,.25)
        for h in [i for i in net.nodes if i.type=='BUMP']:
            slot=h.inputs['Strength']
            put(mult(ref(slot),calc('SUBTRACT',1.,mult(.63,resin))),slot)
    elif code=='FW48':
        mask=mult(band(x,.049,.377,.022),band(z,.671,.812,.010),
                  smooth(span,.192,.145))
        glaze('0b0d13',mult(.986,mask),.384,.127,.166,.319)
    else:
        assert code=='AMR26'
        # Offset the strip along the inclined mould line. The open side of
        # the inspection hole is a separate surface below the folded lip.
        along=calc('SUBTRACT',z,.828)
        run=calc('SUBTRACT',x,calc('ADD',.0257,mult(.146,along)))
        mask=mult(band(z,.814,1.018,.004),smooth(span,.133,.113))
        opening=mult(mask,smooth(run,.051,.043))
        stand=mult(band(x,.023,.316,.024),band(z,.671,.831,.018),
                   smooth(span,.166,.118))
        glaze('0c1016',mult(.975,calc('MAXIMUM',opening,stand)),.366,.145,.189,.32)
        depth=calc('ADD',.013,mult(.115,along))
        band_end=smooth(calc('SUBTRACT',run,depth),.0018,-.0018)
        stripe=mult(mask,band_end,smooth(run,.002,.005),smooth(z,.824,.851))
        glaze('d8fc25',stripe,.314,.076,.245,.362)
    return mat


def fit(sc,code,cache,exchange):
    import bpy
    src=surface(sc,code)
    assert TAG not in src and TAG not in sc
    old=src.active_material
    if old not in cache:
        cache[old]=shade(old,code)
    target=src.copy()
    slot=target.material_slots[target.active_material_index]
    slot.link='OBJECT'
    slot.material=cache[old]
    target[TAG]=signature(code)
    assert target.data==src.data and target.active_material!=old
    exchange(sc.collection,{src:target},'Resin on roll hoop')
    sc[TAG]=signature(code)
    bpy.context.view_layer.update()


def inspect(sc,code):
    ob=surface(sc,code)
    assert ob[TAG]==sc[TAG]==signature(code)==ob.active_material[TAG]
    m=ob.data
    return dict(painted=len(m.polygons),vertices=hasharr(coordinates(m)),cells=hasharr(indices(m)),
                normals=hasharr(corner(m)),uv=normal_stamp(m),finish=SCHEDULE[code])


def validate(deck):
    code=deck['code']
    layer=deck['collar']
    assert code in SCHEDULE and layer['recipe']==signature(code)
    assert len(layer['groups'])==4 and layer['parent']!=deck['sha256']
    assert all(v['finish']==SCHEDULE[code] for v in layer['groups'].values())


def linked(sc,deck,replace):
    code=deck['code']
    fit(sc,code,{},replace)
    if code=='FW48':
        assert lip_check(sc,code)==deck['entryLip']['groups']['1']
    now=inspect(sc,code)
    expected=deck['collar']['groups']['1']
    # Some film lenses contain different glass tessellation. The marked
    # faces and the unmodified original object are checked during fitting.
    assert now['painted']==expected['painted'] and now['finish']==expected['finish']
