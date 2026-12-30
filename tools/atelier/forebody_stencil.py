"""Optional final ink, in local metres. No changes to meshes or cameras.

The previous linked surface group remains connected. This second, removable
group is confined to the paint and resin channels of the affected part.
All witness marks are printed rings, with no inference about hole depth.
"""
from pathlib import Path
from hashlib import sha256
import json
import bpy
from forebody_enamel import Coat,wire,TARGET

BASE=Path(__file__).resolve()
SPEC=BASE.with_suffix('.json')
CARS=json.loads(SPEC.read_bytes())['cars']
TAG='Paddock • registered transfers'
COLOURS=(.34,.225,.106,.211,.041)
SATIN=(.385,.195,.092,.236,.034)
CARBON=(.331,.277,.16,.171,.109)


def identity():
    return sha256(BASE.read_bytes()+SPEC.read_bytes()).hexdigest()


def sections(code):
    if code=='AMR26':return ('Arch',)
    if code=='VCARB-03':return ('Foreplane',)
    if code=='RB22':return ()
    return ('Nose',)


class Transfer(Coat):
    def __init__(self,code,key):
        g=self.g=bpy.data.node_groups.new('Transfer / '+code+' / '+key,'ShaderNodeTree')
        g['Application']=identity()
        for direction in ('INPUT','OUTPUT'):
            for i,k in enumerate(TARGET):
                s=g.interface.new_socket(name=k,in_out=direction,socket_type='NodeSocketColor' if i==0 else 'NodeSocketFloat')
                if i:s.min_value=0.;s.max_value=1.
        control=g.interface.new_socket(name='Transfer',in_out='INPUT',socket_type='NodeSocketFloat')
        control.min_value=0.;control.max_value=1.;control.default_value=1.
        start=g.nodes.new('NodeGroupInput')
        end=g.nodes.new('NodeGroupOutput')
        col,*film=list(start.outputs)[:6]
        amt=start.outputs['Transfer']
        add,sub,mul,step,band=self.add,self.sub,self.mul,self.ramp,self.window
        tex=self.node('TexCoord','Position on mould')
        pos=tex.outputs['Object']
        x,y,h=self.xyz(pos)
        z=self.calc('ABSOLUTE',y)
        u=mul(-1.,x)
        def lay(mask,colour,title,finish=COLOURS):
            nonlocal col
            a=mul(mask,amt)
            col=self.mix(a,col,colour,label=title)
            for i,value in enumerate(finish):
                film[i]=self.plus(a,sub(value,film[i]),film[i])
        def dist(X,Y,H):
            v=self.node('VectorMath',operation='DISTANCE')
            wire(g,pos,v.inputs[0])
            # Blender is Z-up, the mobile assembly and metrology are Y-up.
            wire(g,(X*.001,-Y*.001,H*.001),v.inputs[1])
            return v.outputs['Value']
        if code=='W17':
            # Break the hard square end of the turquoise return without
            # erasing the AMG wordmark. The lower foil has a radiused heel.
            level=self.plus(sub(u,1.1),.013,h)
            local=mul(step(.122,.173,z),band(u,.717,1.085,.008))
            rim=mul(local,band(level,.586,.629,.0014))
            angle=self.plus(sub(level,.59),1.44,.827)
            visible=step(-.0018,.0018,sub(u,angle))
            lay(rim,self.mix(visible,'0c0f16','047a77'),'Inclined return',(.293,.329,.213,.131,.352))
            cap=self.calc('MAXIMUM',0.,sub(level,.547))
            kink=self.plus(cap,self.mul(cap,18.6),self.plus(sub(h,.47),.98,.717))
            mask=mul(local,band(level,.545,.572,.0014),step(.002,-.002,sub(u,kink)))
            lay(mask,'0e0e11','Radiused silver heel',CARBON)
        if code=='AMR26':
            # The full Breitling word survives on the front half of the
            # arch. In profile the rear half carries a second transfer.
            arc=mul(step(.223,.257,z),band(u,.145,.596,.019),step(.71,.75,h))
            under=self.mix(step(.337,.553,u),'081818','006251',label='Tint over the bridge')
            lay(arc,under,'Bridge | split substrate',(.288,.229,.193,.147,.248))
            def word(name,cx,cy,w,t,tilt):
                a,_=self.label(name,x,y,h,cx,cy,w,t,tilt)
                lay(mul(arc,a),'d1dadd','Upper rail | '+name,SATIN)
            word('cognizant',.314,.798,.176,.027,-.184)
            word('breitling',.492,.829,.147,.022,-.184)
            dark=mul(step(.737,.813,u),step(.716,.68,h),step(.062,.032,z))
            lay(mul(dark,.22),'050809','Stem return',CARBON)
        if code=='MCL40':
            d=dist(-1608.6,115.1,605.3)
            lay(step(.016,.0146,d),'19191f','Upper cheek collar',CARBON)
            lay(step(.014,.0129,d),'747172','Upper cheek disc',(.289,.351,.125,.138,.598))
        if code=='A526':
            # A single seam follows the shoulder. The pink top print used
            # to repeat below the blue return from the side texture.
            q=self.plus(add(x,1.76438),.258,.54879)
            zone=mul(step(.087,.12,z),band(u,1.503,2.10,.058))
            r,_,b=self.xyz(col)
            fall=sub(q,h)
            stray=mul(zone,step(.001,.009,fall),step(.044,.367,r),step(.054,.22,b))
            lay(stray,'0c429a','Sapphire below the cheek',(.313,.282,.241,.14,.547))
            mark=mul(zone,band(fall,-.003,.009,.0012))
            lay(mark,'132442','Pink to blue shoulder',(.286,.282,.191,.146,.201))
        if code=='FW48':
            mark,dye=self.label('gulf',x,y,h,1.389,.489,.114,.103,-.032)
            lay(mul(mark,step(.132,.169,y)),dye,'Gulf | front shoulder',SATIN)
        if code=='VCARB-03':
            # The white strips terminate just outboard of the supports.
            # A narrow black return bends around the load-bearing feet.
            width=self.plus(add(x,2.667),-.057,.123)
            roll=mul(step(.0023,-.0023,sub(z,width)),step(-2.327,-2.411,x),step(.201,.167,h))
            cloth=self.mix(self.fabric(x,y,h),'090a0c','28292d',label='Twill beneath aperture')
            lay(roll,cloth,'Mainplane | exposed centre',(.322,.285,.122,.177,.098))
        if code=='VF-26':
            # The red perimeter stays above the turn, with a dark underside.
            seam=self.plus(add(x,2.943),.118,.220)
            depth=mul(step(-2.584,-2.758,x),step(.004,-.002,sub(h,seam)))
            lay(depth,'101015','Black return below perimeter',CARBON)
        for j,(_,_,X,Y,H,r,ri,pigment) in enumerate(CARS[code]['rings']):
            d=dist(X,Y,H)
            edge=step((r+.66)*.001,(r-.66)*.001,d)
            lay(edge,'13141a','Backing %d'%(1+j),(.402,.18,.074,.245,.024))
            rim=step((ri-.61)*.001,(ri+.61)*.001,d)
            lay(mul(edge,rim),pigment,'Inspection %d'%(1+j),SATIN)
        for plug,value in zip(end.inputs,[col]+film):wire(g,value,plug)
        self.layout(end)


def apply(sc,code,groups=None):
    if groups is None:groups={}
    assert TAG not in sc
    total={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in sections(code):continue
        total[key]=total.get(key,0)+1
        assert not mat.library
        if TAG in mat:
            assert mat[TAG]==identity()
            continue
        block=mat.node_tree
        p,=[n for n in block.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:groups[key]=Transfer(code,key).g
        q=block.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=TAG
        q.width=274
        q.use_custom_color=True
        q.color=(.258,.198,.107)
        q.location=p.location
        p.location.x+=362.
        for n in block.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=362.
        for k in TARGET:
            s=p.inputs[k]
            assert s.is_linked and s.links[0].from_node.label=='Paddock • '+key+' / '+code
            wire(block,s.links[0].from_socket,q.inputs[k])
            wire(block,q.outputs[k],s)
        mat[TAG]=identity()
    assert set(total)==set(sections(code)),(code,sc.name,total)
    sc[TAG]=identity()
    assert total==check(sc,code)
    return total


def check(sc,code):
    total={}
    assert sc[TAG]==identity()
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat['Finish']
        if key not in sections(code):
            assert TAG not in mat
            continue
        assert not mat.library and mat[TAG]==identity()
        total[key]=total.get(key,0)+1
        p,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in mat.node_tree.nodes if n.label==TAG]
        assert q.node_tree['Application']==identity() and q.inputs['Transfer'].default_value==1.
        for k in TARGET:
            assert p.inputs[k].links[0].from_node==q
            assert q.inputs[k].links[0].from_node.label=='Paddock • '+key+' / '+code
    assert set(total)==set(sections(code))
    return total
