"""FW48. Separate the rolled carbon entry, drawn copper collar and painted spine.

Positions are local to the intake mesh. The plated area follows the rake at
the front and finishes perpendicular to the chassis behind the camera post.
The fluting is an optical relief only. The STEP and clay stay unchanged.
"""
from pathlib import Path
from hashlib import sha256
import numpy as np

from forebody_front_field import digest, hasharr, coordinates, indices, normal_stamp
from forebody_lip_band import identify, inspect as lip_check

HERE=Path(__file__).resolve().parent
TAG='Copper wrap'
SCHEDULE={'FW48':(21,36)}
PITCH=.0145


def signature(code):
    names=('forebody_copper.py','forebody_copper_pass.py','forebody_lip_band.py')
    return sha256((code+''.join(digest(HERE/p) for p in names)).encode()).hexdigest()


def zone(ob,first,code):
    beg,end=SCHEDULE[code]
    f=indices(ob.data).reshape(-1,3)
    a,b=[first+(q-9)*73 for q in (beg,end)]
    active=(f.min(1)>=a)&(f.max(1)<b+73)
    assert int(active.sum())==(end-beg)*144
    p=coordinates(ob.data)[a:b+73]
    assert p[:,0].min()>.045 and p[:,0].max()<.29 and p[:,2].min()>.785
    return active


def shade(code):
    import bpy
    from forebody_enamel import srgb
    mat=bpy.data.materials.new(code+' / Drawn copper')
    mat[TAG]=signature(code)
    mat.use_nodes=True
    mat.diffuse_color=srgb('b57545')
    mat.roughness=.318
    mat.metallic=.61
    tree=mat.node_tree
    bs=next(n for n in tree.nodes if n.type=='BSDF_PRINCIPLED')
    def add(kind,x,y,label):
        n=tree.nodes.new('ShaderNode'+kind)
        n.location=(x,y)
        n.label=label
        return n
    def bind(s,target):
        if hasattr(s,'node'):
            tree.links.new(s,target)
        else:
            target.default_value=s
    def calc(op,a,b,x,y,note=''):
        n=add('Math',x,y,note)
        n.operation=op
        bind(a,n.inputs[0])
        bind(b,n.inputs[1])
        return n.outputs[0]
    def fade(signal,lo,hi,x,y,label):
        n=add('MapRange',x,y,label)
        n.interpolation_type='SMOOTHERSTEP'
        n.clamp=True
        for i,v in enumerate((signal,lo,hi,0.,1.)):
            bind(v,n.inputs[i])
        return n.outputs[0]
    def tint(signal,col1,col2,x,y,title,mode='MIX'):
        n=add('MixRGB',x,y,title)
        n.blend_type=mode
        for i,v in enumerate((signal,col1,col2)):
            bind(v,n.inputs[i])
        return n.outputs[0]
    loc=add('TexCoord',-2940,340,'Intake').outputs['Object']
    axis=add('SeparateXYZ',-2730,340,'Local metres')
    bind(loc,axis.inputs[0])
    x,_,z=axis.outputs
    rake=calc('SUBTRACT',z,.907,-2550,370)
    shift=calc('MULTIPLY',rake,.156,-2360,370,'Rolled shoulder')
    sill=calc('ADD',x,shift,-2140,370)
    front=fade(sill,.082,.095,-1930,370,'Carbon return')
    end=fade(x,.253,.248,-1930,10,'Sleeve end')
    edge=calc('MULTIPLY',front,end,-1720,300)
    film=calc('MULTIPLY',edge,fade(z,.810,.831,-1710,-72,'Lower edge'),-1480,255)
    phase=calc('MULTIPLY',x,2.*np.pi/PITCH,-1940,-435,'14.5 mm')
    wave=calc('COSINE',phase,0.,-1725,-456)
    norm=calc('MULTIPLY',calc('ADD',wave,1.,-1510,-456),.5,-1290,-456)
    groove=calc('POWER',norm,3.,-1100,-435,'Drawn groove')
    amber=tint(groove,srgb('bc7b49'),srgb('844325'),-882,435,'Copper oxide')
    tone=tint(film,srgb('0d1119'),amber,-631,420,'Copper over carbon')
    height=calc('MULTIPLY',film,groove,-884,-469)
    bump=add('Bump',-635,-495,'Optical relief')
    bump.invert=True
    bind(.47,bump.inputs['Strength'])
    bind(.000105,bump.inputs['Distance'])
    bind(height,bump.inputs['Height'])
    spec=calc('MULTIPLY',film,.545,-1070,32)
    metal=calc('ADD',spec,.072,-851,42)
    polish=calc('ADD',.311,calc('MULTIPLY',height,.082,-868,-206),-633,-193)
    for key,value in [('Base Color',tone),('Metallic',metal),('Roughness',polish),
                      ('Normal',bump.outputs[0]),('Specular IOR Level',.283),
                      ('Coat Weight',.144),('Coat Roughness',.193)]:
        bind(value,bs.inputs[key])
    return mat


def fit(sc,code,cache,exchange):
    import bpy
    assert TAG not in sc and code in SCHEDULE
    ob,start=identify(sc,code)
    lip_check(sc,code)
    mask=zone(ob,start,code)
    if 'coat' not in cache:
        cache['coat']=shade(code)
    mat=cache['coat']
    m=ob.data
    if m not in cache:
        if TAG in m:
            raise ValueError('Intake already fitted')
        new=m.copy()
        slot=len(new.materials)
        assert slot>0
        index=np.empty(len(m.polygons),'i')
        m.polygons.foreach_get('material_index',index)
        assert len(np.unique(index[mask]))==1
        new.materials.append(mat)
        new[TAG]=slot
        index[mask]=slot
        new.polygons.foreach_set('material_index',index)
        new.update()
        assert normal_stamp(m)==normal_stamp(new)
        assert np.array_equal(indices(new),indices(m)) and np.array_equal(coordinates(new),coordinates(m))
        cache[m]=new
    new=cache[m]
    updated=ob.copy()
    prior=[(p.link,p.material) for p in ob.material_slots]
    updated.data=new
    for k,(role,coating) in enumerate(prior):
        if role=='OBJECT':
            updated.material_slots[k].link=role
            updated.material_slots[k].material=coating
        assert updated.material_slots[k].material==coating
    assert updated.active_material==ob.active_material
    exchange(sc.collection,{ob:updated},'Copper collar')
    sc[TAG]=signature(code)
    bpy.context.view_layer.update()


def inspect(sc,code):
    ob,start=identify(sc,code)
    m=ob.data
    mask=zone(ob,start,code)
    index=np.empty(len(m.polygons),'i')
    m.polygons.foreach_get('material_index',index)
    assert np.array_equal(index==m[TAG],mask)
    selected=ob.material_slots[m[TAG]].material
    assert sc[TAG]==signature(code)==selected[TAG]
    assert ob.visible_get() and selected!=ob.active_material
    face=indices(m).reshape(-1,3)[mask]
    return dict(first=start,painted=len(face),faces=hasharr(face),
                material=selected[TAG],uv=normal_stamp(m))


def validate(deck):
    row=deck['copper']
    code=deck['code']
    assert code in SCHEDULE and row['recipe']==signature(code)
    assert len(row['groups'])==4 and deck['sha256']!=row['parent']
    assert all(i['painted']==(SCHEDULE[code][1]-SCHEDULE[code][0])*144 for i in row['groups'].values())


def linked(scene,deck,replace):
    code=deck['code']
    fit(scene,code,{},replace)
    assert lip_check(scene,code)==deck['entryLip']['groups']['1']
    assert inspect(scene,code)==deck['copper']['groups']['1']
