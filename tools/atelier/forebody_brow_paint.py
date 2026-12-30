"""Conformal lettering and layered finishes at the merged front junction.

The crest spans the post and the shroud. The two side films follow a
developed coordinate along the bow, with independent local heights.
Keep the original finish and lettering controls in the parent group.
"""
from pathlib import Path
from hashlib import sha256
import bpy
from forebody_enamel import Coat,TARGET,wire
from forebody_brow_art import POST,post_box,post_ids,DRIVER,FRONT,SIDE,DISTAL,EDGE,SPINE,CODES,DIE,WIDTH,CELL
from forebody_brow_lacquer import FINE,CARBON,COLOUR,BACKING,SMOKE,STRIPE,REBATE
import forebody_bridge as rail

TAG='Paddock • windward return'
def seal():
    return sha256(b''.join(p.read_bytes()for p in (
        Path(__file__),DIE,DIE.with_name('forebody_brow_art.py'),DIE.with_name('forebody_brow_lacquer.py')))).hexdigest()


class Print(Coat):
    def imprint(self,code,name,u,v,side=False,post=False,driver=False):
        im=bpy.data.images.load(str(DIE),check_existing=True)
        assert tuple(im.size)==(WIDTH,CELL*len(CODES))
        point=self.node('CombineXYZ','Develop / '+name)
        top=0. if post else CODES.index(code)*CELL+(240. if side else 0.)
        height=90. if side else 234.
        if post or driver:
            start,top,width,height=DRIVER if driver else post_box(code)
            u0=self.plus(u,width/im.size[0],start/im.size[0])
        else:u0=u
        wire(self.g,u0,point.inputs[0])
        wire(self.g,self.plus(v,-height/im.size[1],1.-top/im.size[1]),point.inputs[1])
        q=self.node('TexImage',name,image=im,interpolation='Linear',extension='CLIP')
        wire(self.g,point.outputs[0],q.inputs['Vector'])
        inside=self.mul(self.window(u,0.,1.,.002),self.window(v,0.,1.,.006))
        return self.mul(q.outputs['Alpha'],inside),q.outputs['Color']

    def __init__(self,code):
        g=self.g=bpy.data.node_groups.new('Front return / '+code,'ShaderNodeTree')
        g['Seal']=seal()
        for io in ('INPUT','OUTPUT'):
            for j,name in enumerate(TARGET):
                node=g.interface.new_socket(name=name,in_out=io,socket_type='NodeSocketFloat'if j else 'NodeSocketColor')
                if j:node.min_value=0.;node.max_value=1.
        for name in ('Wrap','Lettering'):
            dial=g.interface.new_socket(name=name,in_out='INPUT',socket_type='NodeSocketFloat')
            dial.min_value=0.;dial.max_value=1.;dial.default_value=1.
        start=g.nodes.new('NodeGroupInput')
        end=g.nodes.new('NodeGroupOutput')
        col,*finish=list(start.outputs)[:6]
        wrap,ink=start.outputs['Wrap'],start.outputs['Lettering']
        add,mul,sub,step,band=self.add,self.mul,self.sub,self.ramp,self.window
        coords=self.node('TexCoord','Chassis metres')
        x,y,h=self.xyz(coords.outputs['Object'])
        normal=self.node('VectorTransform','Formed skin',vector_type='NORMAL',
                         convert_from='WORLD',convert_to='OBJECT')
        wire(g,self.node('NewGeometry','Wetted face').outputs['Normal'],normal.inputs[0])
        nx,ny,nz=self.xyz(normal.outputs[0])
        z=self.calc('ABSOLUTE',y)
        anchor,coeff,deviation=SPINE[code]
        assert deviation<1.1
        lead=add(x,anchor*.001)
        arc=mul(.286,self.calc('ARCTAN2',z,sub(.286,lead)))
        centre=coeff[-1]
        for a in coeff[-2::-1]:centre=self.plus(centre,arc,a)
        rise=sub(h,centre)
        delta=sub(h,coeff[0])
        side=self.calc('SIGN',y)
        # Sample in the fixed vehicle frame, across both CAD faces.
        tangent=mul(ny,side)
        height=add(mul(-1.,nx),mul(.51,nz))
        exterior=step(-.15,.3,add(height,mul(tangent,.81)))
        stop=EDGE[code]*.001
        panel=mul(step(stop+.007,stop-.005,lead),step(-.092,-.050,rise),
                  step(-.109,-.065,delta))
        if code=='W17':
            inside=mul(step(.67,.91,nz),step(.014,.029,lead),step(.159,.120,z))
            panel=mul(panel,sub(1.,inside))
        if code=='R26':
            panel=mul(panel,step(-.41,-.03,tangent))
        if code=='MAC-26':
            panel=mul(panel,step(-.079,-.045,rise))
        if code=='VF-26':
            panel=mul(panel,step(-.109,-.063,lead))
        if code=='MCL40':
            panel=mul(panel,step(-.139,-.105,lead))

        def lay(k,shade,text,stack):
            nonlocal col
            col=self.mix(k,col,shade,label=text)
            for j,v in enumerate(stack):finish[j]=self.plus(k,sub(v,finish[j]),finish[j])

        if code in CARBON:
            low,high,layer=CARBON[code]
            tow=self.fabric(x,y,h)
            colour=self.mix(tow,low,high,label='Continuous 2/2 tow')
            layer=(self.plus(sub(tow,.44),-.076,layer[0]),*layer[1:])
        else:colour,layer=COLOUR[code]
        lay(mul(wrap,panel),colour,'Carbon or body-colour substrate',layer)
        if code=='MAC-26':
            # Porcelain stops at the underside of the bow. Preserve the
            # darker backing at the inboard lip and the separate heel.
            toe=step(.029,.077,z)
            lip=mul(panel,toe,step(-.013,-.017,rise))
            twill=self.mix(self.fabric(x,y,h),*BACKING[:2],label='Exposed return')
            lay(mul(wrap,lip),twill,'Carbon lower return',BACKING[-1])
            gutter=sub(z,mul(.179,delta))
            trough=mul(band(gutter,.018,.0194,.00038),band(delta,-.042,.025,.003),exterior)
            lay(mul(.68,trough,wrap),REBATE[0],'Fairing rebate',REBATE[-1])
        if code=='W17':
            line=mul(panel,step(.134,.111,z),band(add(lead,mul(z,z,-1.27)),.008,.016,.0012),
                     step(.46,.85,nz))
            lay(mul(wrap,line),STRIPE[0],'Teal shoulder pinstripe',STRIPE[-1])
        if code=='R26':
            # A narrow strip of dark clear near the letter, fading to the
            # brighter titanium on either side of the column.
            key=mul(panel,step(.067,.023,z),band(delta,-.056,.026,.014),exterior)
            wash=self.mix(mul(.37,key),colour,SMOKE[0],label='Smoked centre')
            lay(mul(wrap,key),wash,'Titanium centre',SMOKE[-1])
        if code in FRONT:
            name,w,t,offset,pitch,_=FRONT[code]
            u=self.plus(y,-1000./w,.5)
            along=add(delta,mul(pitch,add(lead,.062)))
            v=self.plus(along,-1000./t,.5+offset/t)
            a,rgb=self.imprint(code,name,u,v)
            k=mul(a,exterior,ink,step(.019,-.009,lead))
            if code=='MCL40':k=mul(k,step(.100,.068,z))
            lay(k,rgb,'Registered frontal transfer / '+name,FINE)
        if code in POST:
            # Restore paint where the old lettering disappears behind the
            # return. Apply the new stamps above it, on the outward faces.
            facing=step(.19,.38,tangent)
            pillar=mul(step(.033,.023,z),facing)
            if code=='AMR26':
                belt=self.plus(add(x,.917),-.024,.702)
                heel=step(.0015,-.0015,sub(h,belt))
                mask=mul(pillar,band(x,-.999,-.829,.008),band(h,.636,.724,.009),wrap)
                lay(mul(heel,mask),'0a1315','Graphite mounting shoe',rail.SATIN)
                lay(mul(sub(1.,heel),mask),'006352','Green above the sole',layer)
            else:
                erase=mul(band(x,-.875,-.722,.008),band(h,.625,.732,.009),pillar)
                if code=='W17':
                    lay(mul(erase,wrap),colour,'Post / obsidian binder',layer)
                else:
                    lay(mul(erase,wrap),rail.PAINT[code][0],'Post / pink binder',rail.PAINT[code][1])
            for tag in post_ids(code):
                name,cx,cy,w,t,_,_,tint=POST[tag]
                u=self.plus(mul(side,add(x,cx*.001)),-1000./w,.5)
                v=self.plus(h,-1000./t,.5+cy/t)
                a,rgb=self.imprint(tag,name,u,v,post=True)
                if tag.endswith('-R'):a=mul(a,step(0.,.002,y))
                if tag.endswith('-L'):a=mul(a,step(0.,-.002,y))
                stack=(.421,.126,.032,.241,.012)if code=='A526'else FINE
                lay(mul(a,pillar,ink),tint,'Visible heel / '+name,stack)
        for labels in (SIDE,DISTAL):
            if code not in labels:continue
            name,s,shift,w,t,_=labels[code]
            u=self.plus(mul(side,sub(arc,.001*s)),-1000./w,.5)
            v=self.plus(rise,-1000./t,.5+shift/t)
            a,rgb=self.imprint(code,name,u,v,labels is SIDE)
            k=mul(a,exterior,ink,step(.13,.09,self.calc('ABSOLUTE',delta)),step(.064,.092,z))
            lay(k,rgb,'Matched lateral pair / '+name,FINE)
        if code=='AMR26':
            # Separate the driver's satin rim from the exposed face.
            radial=sub(self.calc('SQRT',add(mul(sub(.286,lead),sub(.286,lead)),mul(z,z))),.286)
            lip=add(add(.011,mul(.004,step(.08,.172,arc))),mul(-.017,step(.192,.317,arc)))
            span=sub(radial,lip)
            inward=sub(mul(nx,sub(.286,lead)),mul(tangent,z))
            underside=step(-.16,.31,add(nz,mul(1.75,inward)))
            envelope=mul(step(.374,.349,arc),step(.797,.826,h),underside)
            rim=mul(envelope,step(.0008,-.0008,span))
            lay(mul(wrap,rim),'10161a','Driver side / satin black',rail.SATIN)
            stripe=mul(.00435,step(.245,.052,arc))
            bar=mul(step(.241,.217,arc),step(.0006,-.0006,sub(self.calc('ABSOLUTE',span),stripe)))
            lay(mul(wrap,bar,envelope),'daff28','Fluorescent line over the green',STRIPE[-1])
            u=self.plus(mul(side,arc),1./.660,.5)
            v=self.plus(add(span,.018),-1./.040,.5)
            a,_=self.imprint(code,'inner film',u,v,driver=True)
            lay(mul(rim,a,ink),'eef0ee','Valhalla / driver sight line',FINE)
        for socket,v in zip(end.inputs,[col]+finish):wire(g,v,socket)
        self.layout(end)


def group(mat):
    return next(p for p in mat.node_tree.nodes if p.label==rail.TAG)


def apply(sc,code,cache=None):
    if cache is None:cache={}
    mat=rail.arch(sc)
    node=group(mat)
    if TAG not in mat:
        if code not in cache:
            # Do not alter the previous proof, even if another scene
            # shares this print group with the current one.
            old=node.node_tree
            parent=old.copy()
            parent.name='Arch / '+code+' / final'
            out,=[q for q in parent.nodes if q.type=='GROUP_OUTPUT']
            src,=[q for q in parent.nodes if q.type=='GROUP_INPUT']
            press=parent.nodes.new('ShaderNodeGroup')
            press.label=TAG
            press.node_tree=Print(code).g
            press.width=255.
            press.location=out.location
            out.location.x+=340.
            for k in TARGET:
                port=out.inputs[k]
                wire(parent,port.links[0].from_socket,press.inputs[k])
                wire(parent,press.outputs[k],port)
            for k in ('Wrap','Lettering'):wire(parent,src.outputs[k],press.inputs[k])
            cache[code]=parent
        node.node_tree=cache[code]
        mat[TAG]=seal()
    sc[TAG]=mat[TAG]
    return verify(sc,code)


def verify(sc,code):
    rail.proof(sc,code)
    mat=rail.arch(sc)
    assert mat[TAG]==sc[TAG]==seal()
    parent=group(mat).node_tree
    proof,=[q for q in parent.nodes if q.label==TAG]
    out,=[q for q in parent.nodes if q.type=='GROUP_OUTPUT']
    assert proof.node_tree['Seal']==mat[TAG]
    for k in TARGET:
        assert out.inputs[k].links[0].from_node==proof and proof.inputs[k].is_linked
    for k in ('Wrap','Lettering'):assert proof.inputs[k].is_linked
    labels=set()
    for p in proof.node_tree.nodes:
        if p.type!='TEX_IMAGE' or p.label.startswith('2/2'):continue
        image=p.image
        assert not image.is_missing and Path(bpy.path.abspath(image.filepath)).resolve()==DIE.resolve()
        labels.add(p.label)
    expected={q[code][0]for q in (FRONT,SIDE,DISTAL)if code in q}
    if code=='AMR26':expected.add('inner film')
    assert labels==expected.union(POST[k][0]for k in post_ids(code))
    return dict(plate=mat[TAG],marks=sorted(labels),nodes=len(proof.node_tree.nodes))
