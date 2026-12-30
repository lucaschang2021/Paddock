"""Register the intake plates and preserve the cover and all stock UV coordinates."""
from pathlib import Path
import forebody_front_field as field
from forebody_fixture_bind import endpoint
from forebody_index import read,digest

HERE=Path(__file__).resolve().parent
MODELS={'AMR26':(264,265,266,267)}
SLOTS={'AMR26':{'5-0'}}
STAMP='Intake flags'


def title(code):
    assert code=='AMR26'
    return 'Flags'


def label(code):
    return code+'-'+title(code)


def authors():
    return {p:digest(HERE/p) for p in (
        'forebody_amr_flag_bind.py','forebody_amr_flag_pass.py','forebody_front_field.py',
        'forebody_collar.py','CircuitPrint.png','forebody_fixture_bind.py')}


def jobs(root,plan):
    code=plan['code']
    ids = MODELS[code]
    rec=root/'Checks'/(label(code)+'.json')
    doc=read(rec)
    assert doc['code']==code and digest(rec)==plan['checks']
    assert doc['sha256']==plan['source']==digest(root/(label(code)+'.step'))
    assert plan['patch']==digest(root/(label(plan['code'])+'Patch.npz'))
    assert [q['id'] for q in doc['items']]==[683+i for i in ids]
    for ledger in (doc,plan):
        for name,h in ledger['authors'].items():
            assert Path(name).name==name and digest(HERE/name)==h,name
    return doc['items']


def validate(root,deck):
    layer=deck[title(deck['code']).lower()]
    assert layer['authors']==authors() and layer['packet']['code']==deck['code']
    groups=layer['groups']
    assert set(groups)==set('12345') and all(groups[k]==groups['1'] for k in '234')
    assert set(groups['1'])==SLOTS[deck['code']]
    assert set(groups['5'])=={str(q['id']) for q in jobs(root,layer['packet'])}


def fields(root,plan):
    import numpy as np
    path=root/(label(plan['code'])+'Patch.npz')
    signature=plan['patch']
    assert not path.is_symlink() and digest(path)==signature
    rules={}
    with np.load(path,allow_pickle=False) as z:
        for k in z.files:
            name,col=k.split('_')
            slot=rules.setdefault(name,dict(digest=signature,key=name,name=name))
            slot[col]=z[k].tolist() if col=='dims' else z[k]
    assert set(rules)==SLOTS[plan['code']]
    return rules


def apply(scene,rules,replace,cache):
    import bpy
    swaps={}
    for name,r in rules.items():
        old=endpoint(scene,r,False)
        assert STAMP not in old
        new=old.copy()
        key=(old.data,name)
        if key not in cache:
            mesh=field.shape(old.data,r)
            for prop in old.data.keys():
                if prop not in mesh:
                    mesh[prop]=old.data[prop]
            cache[key]=mesh
        field.attach(new,cache[key])
        new[STAMP]=name
        # End-cap topology may move; material ownership must not.
        assert len(old.material_slots)==len(new.material_slots)
        assert all(a.material==b.material for a,b in zip(old.material_slots,new.material_slots,strict=True))
        assert new.active_material==old.active_material and old not in swaps
        assert new.parent==old.parent and len(new.modifiers)==len(old.modifiers)
        swaps[old]=new
    replace(scene.collection,swaps,'Side tooling')
    bpy.context.view_layer.update()
    assert not set(swaps).intersection(scene.objects)


def inspect(scene,rules):
    status={}
    for name,r in rules.items():
        ob=endpoint(scene,r,True)
        assert ob[STAMP]==name and ob.visible_get()
        status[name]=field.check(ob,r)
    return status



TAG='Intake fin marking'
INK=(217,1354,433,1483)


def signature():
    return authors()['forebody_amr_flag_bind.py']


def imprint(rect=INK,name="CoreWeave"):
    """Pack the selected alpha field from the existing ink plate."""
    import bpy
    import numpy as np
    x0,y0,x1,y1=rect
    master=bpy.data.images.load(str(HERE/'CircuitPrint.png'),check_existing=False)
    try:
        w,h=master.size
        assert master.channels==4 and x1<w and y1<h
        rgba=np.empty(w*h*4,np.float32)
        master.pixels.foreach_get(rgba)
        alpha=rgba.reshape(h,w,4)[h-y1:h-y0,x0:x1,3].copy()
        assert .08<float(alpha.mean())<.76 and alpha.min()==0 and alpha.max()==1
        del rgba
    finally:
        bpy.data.images.remove(master)
    film=bpy.data.images.new('AMR26 / '+name,x1-x0,y1-y0,alpha=False)
    pixels=np.ones((*alpha.shape,4),np.float32)
    pixels[:,:,:3]=alpha[:,:,None]
    film.colorspace_settings.name='Non-Color'
    film.pixels.foreach_set(pixels.ravel())
    film.update()
    film.pack()
    assert film.packed_file
    return film


def shade(old,picture,small):
    import bpy
    from forebody_enamel import srgb
    mat=old.copy()
    mat.name='AMR26 / '+('Tip screen print' if picture else 'Backing strip')
    mat[TAG]=signature()
    net=mat.node_tree
    core=net.nodes['Principled BSDF']
    n=0

    def node(kind,name):
        nonlocal n
        h=net.nodes.new('ShaderNode'+kind)
        h.label=name
        h.location=(-2430+(n%10)*240,-6120-(n//10)*298)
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
    if picture:
        # The roll plates are near-vertical. Restrict the transfer to the
        # outboard faces so the print cannot bleed through the laminate.
        pos=node('CombineXYZ','Plate coordinates')
        u=mult(calc('SUBTRACT',x,.2275),calc('SIGN',y),-1./.155)
        v=mult(calc('SUBTRACT',z,.979),1./.082)
        put(calc('ADD',.5,u),pos.inputs[0])
        put(calc('ADD',.5,v),pos.inputs[1])
        stamp=node('TexImage','Outside transfer')
        stamp.image=picture
        stamp.extension='CLIP'
        put(pos.outputs[0],stamp.inputs[0])
        normal=node('SeparateXYZ','Outside')
        put(node('NewGeometry','Surface normal').outputs['True Normal'],normal.inputs[0])
        weight=mult(normal.outputs[1],calc('SIGN',y))
        mask=mult(band(span,.153,.187,.001),smooth(weight,.72,.89),stamp.outputs['Color'])
        glaze('f3f2ec',mask,.324,.067,.21,.334)
    else:
        # Continue the dark wrapped cowl under the plate. Leave the
        # separate yellow return and the much lower word mark legible.
        along=calc('SUBTRACT',z,.828)
        rear=calc('SUBTRACT',x,calc('ADD',.0387,mult(.261,along)))
        clear=smooth(rear,-.0012,.0017)
        rgb=node('SeparateColor','Original ink')
        rgb.mode='RGB'
        put(ref(core.inputs['Base Color']),rgb.inputs[0])
        neutral=calc('MINIMUM',calc('MINIMUM',rgb.outputs[0],rgb.outputs[1]),rgb.outputs[2])
        word=mult(band(x,.174,.502,.003),smooth(z,.920,.916),smooth(neutral,.055,.575))
        edge=calc('SUBTRACT',z,calc('ADD',.835,mult(.142,calc('SUBTRACT',x,.33))))
        trail=calc('SUBTRACT',x,calc('ADD',.560,mult(.990,calc('SUBTRACT',z,.866))))
        # The housing shares this mesh and the same paint slot. Keep
        # the transition entirely inside the air between the islands.
        cover=smooth(z,1.036,1.019)
        stripe=mult(clear,smooth(edge,-.0011,.0011),smooth(trail,.002,-.002),
                    smooth(span,.252,.229),calc('SUBTRACT',1.,word),cover)
        glaze('0b0f16',stripe,.328,.128,.289,.331)
        pos=node('CombineXYZ','Flank coordinates')
        u=mult(calc('SUBTRACT',x,.267),1./.068)
        v=mult(calc('SUBTRACT',z,.799),1./.042)
        put(calc('ADD',.5,u),pos.inputs[0])
        put(calc('ADD',.5,v),pos.inputs[1])
        stamp=node('TexImage','Lower flank mark')
        stamp.image=small
        stamp.extension='CLIP'
        put(pos.outputs[0],stamp.inputs[0])
        glaze('e8e7e2',mult(smooth(span,.113,.162),stamp.outputs['Color']),.337,.079,.22,.329)
    return mat


def cowling(sc):
    # The window below the plate belongs to the removable 0890 panel.
    # The five-scene edition keeps lining, carbon and paint in one mesh.
    # The catalogue splits these into separate draws with preserved UVs.
    rows=[o for o in sc.objects if o.type=='MESH' and not o.hide_render and
          (str(o.get('Recessed kit',''))=='890' or
           (o.get('Fitted part')=='0890 Engine cowling' and len(o.data.uv_layers)))]
    assert len(rows)==1, [(o.name,len(o.data.vertices)) for o in rows]
    obj=rows[0]
    index=0 if obj.get('Fitted part') else 2
    assert len(obj.data.vertices)==(7708 if index==0 else 8512)
    assert obj.visible_get() and not obj.parent and obj.material_slots[index].material
    assert max(abs(obj.matrix_world[i][j]-int(i==j)) for i in range(4) for j in range(4))<1.e-6
    return obj,index


def paint(sc,rules,exchange,cache):
    import bpy
    import forebody_collar as collar
    ink=cache.get('picture')
    if ink is None:
        ink=cache['picture']=imprint()
        cache['outer']=imprint((3206,1212,3373,1342),'Puma')
    hardware=endpoint(sc,rules['5-0'],True)
    cover=collar.surface(sc,'AMR26')
    casing,seat=cowling(sc)
    swaps={}
    for obj,pic,index in ((hardware,ink,hardware.active_material_index),
                          (cover,None,cover.active_material_index),(casing,None,seat)):
        mat=obj.material_slots[index].material
        assert mat and TAG not in mat and TAG not in obj
        assert not obj.parent
        key=(mat,bool(pic))
        if key not in cache:
            cache[key]=shade(mat,pic,cache['outer'])
        newer=obj.copy()
        slot=newer.material_slots[index]
        slot.link='OBJECT'
        slot.material=cache[key]
        newer[TAG]=signature()
        assert newer.material_slots[index].material!=mat and newer.data==obj.data
        swaps[obj]=newer
    exchange(sc.collection,swaps,'Tip plates')
    sc[TAG]=signature()
    bpy.context.view_layer.update()


def check_print(sc,rules):
    import forebody_collar as collar
    assert sc[TAG]==signature()
    plate=endpoint(sc,rules['5-0'],True)
    back=collar.surface(sc,'AMR26')
    for ob in (plate,back):
        assert ob[TAG]==ob.active_material[TAG]==sc[TAG]
    img,=[n.image for n in plate.active_material.node_tree.nodes if n.label=='Outside transfer']
    assert tuple(img.size)==(216,129) and img.packed_file
    icon,=[n.image for n in back.active_material.node_tree.nodes if n.label=='Lower flank mark']
    assert tuple(icon.size)==(167,130) and icon.packed_file
    casing,index=cowling(sc)
    shell=casing.material_slots[index].material
    assert casing[TAG]==shell[TAG]==sc[TAG]
    assert [n.image for n in shell.node_tree.nodes if n.label=='Lower flank mark']==[icon]
    # Measured after all surgery, including the optional test configuration.
    z=field.coordinates(back.data).reshape(-1,3)[:,2]
    assert (z>1.036).sum()==3565 and z[z<1.036].max()<1.019
    collar.inspect(sc,'AMR26')


def linked(scene,root,deck,replace,printed):
    rules=fields(root,deck[title(deck['code']).lower()]['packet'])
    apply(scene,rules,replace,{})
    status=inspect(scene,rules)
    if printed:
        paint(scene,rules,replace,{})
        check_print(scene,rules)
    for key,row in status.items():
        expected=deck[title(deck['code']).lower()]['groups']['1'][key]
        assert all(row[k]==expected[k] for k in ('vertices','triangles'))
