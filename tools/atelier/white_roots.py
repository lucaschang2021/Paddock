"""Re-render the protected geometry and the current car in identical inspection rigs."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

from PIL import Image, ImageDraw
import numpy as np

from white_wall import typeface, INK, PAPER, GRAY, GREEN
import white_audit as wa
from assembly import specific
from grid import GRID
from track_bridge_check import NOSE, LEG, SHOE
from track_root_check import REFERENCE, before, survey
from track_setup import PROFILES
from geometry import sample


def inspect_rail(car,parts,width=972,samples=24):
    shell = [p for p in parts if (p.name in (NOSE,LEG,SHOE,'Nose grille blade','Flush adjuster bezel','Flush adjuster socket','Instrument mast collar','Nose quarter turn retaining ring','Nose quarter turn cup','Nose quarter turn screw land','Central flap housing','Actuator collar','Flap actuator','Nose access lid seal') or p.name.startswith('Pitot '))]
    obj=wa.assembly(car,parts=shell)
    assert not any(q[-2] or q[-1] for q in obj[6])
    # Keep the fingerprint of the whole captured set. If the actuators
    # mount outboard on omitted flaps, omit those two outboard fasteners
    # too, identically in both drawings.
    if not any(p.name=='Central flap housing' for p in shell):
        visible=wa.assembly(car,parts=[p for p in shell if p.name not in
                                     ('Actuator collar','Flap actuator')])
    else:
        visible=obj
    wa.PLATES["root"]=((-.119,.12,-1),(car.front-570,422,0),1550,1.8)
    panels=wa.draw(wa.make_scene(visible,False),'root',width,samples,True)
    assert panels["clay"].size==(width,round(width/1.8))
    return panels,obj[7]


def isolate_halo(car,parts,width=864,samples=20):
    elements=[p for p in parts if p.group==6 and p.name.startswith('Halo')]
    assert {p.name for p in elements}>={'Halo','Halo post'}
    obj=wa.assembly(car,parts=elements)
    assert not any(q[-2] or q[-1] for q in obj[6])
    wa.PLATES["crown"]=((-.12,.155,-1),(-356,749,0),1610,2.4)
    wa.PLATES["brow"]=((-.76,.88,-.48),(PROFILES[car.id].cockpit[1]+18,776,0),1080,1.6)
    studio=wa.make_scene(obj,False)
    plates=wa.draw(studio,'crown',width,samples,True)
    plates["brow"]=wa.draw(studio,'brow',width*2//3,samples,False)['clay']
    return plates,obj[-1]


def probes(c,parts,focus,span):
    items=[p for p in parts if p.name.startswith(('Pitot ','Instrument mast')) or p.name==NOSE]
    obj=wa.assembly(c,parts=items)
    assert not any(q[-2] or q[-1] for q in obj[6])
    wa.PLATES['sensor']=((-.18,.114,-1.),focus,span,1.51)
    return wa.draw(wa.make_scene(obj,False),'sensor',820,24,True),obj[-1]


def focus_both(versions):
    clouds=[sample(p)[0].reshape(-1,3) for group in versions for p in group
            if p.name.startswith(('Pitot ','Instrument mast'))]
    points=np.concatenate(clouds)
    a,b=points.min(axis=0),points.max(axis=0)
    span=max(1.28*(b[0]-a[0]),1.76*(b[1]-a[1]),298.)
    return tuple((a+b)*.5),span


def sockets(car,parts,shell,samples=24):
    """Keep the same nose and interchangeable clay finish in both views."""
    from track_root_check import sleeve_pair
    from track_nose_check import ROOT_COVERS
    plots={k:Image.new('RGB',(1080,525),PAPER) for k in ('clay','zebra','wire')}
    panels=sleeve_pair(parts,shell)
    receipts=[]
    base=wa.finish
    try:
        # Isolate the grey shroud in white on both sides of the comparison.
        wa.finish=lambda p:0 if p.name in ROOT_COVERS else base(p)
        for k,(cover,arm,_) in enumerate(panels):
            capture=wa.assembly(car,parts=[shell,cover,arm])
            assert not any(q[-2] or q[-1] for q in capture[6])
            receipts.append(capture[7])
            centre=sample(arm)[0][0].mean(0)
            up=-.45 if arm.name=='Pull rod' else .515
            wa.PLATES['socket']=((-.94,up,.89),tuple(centre),182.,537/525)
            images=wa.draw(wa.make_scene(capture,False),'socket',537,samples,True)
            for mode,board in plots.items():
                board.paste(images[mode],(k*543,0))
    finally:
        wa.finish=base
    return plots,tuple(receipts),[n for _,_,n in panels],panels[1][1].name


CONFIG={
    'Seats': ('前悬架与鼻肩收口','每格左为上叉臂前腿，右为推杆或拉杆。保持车壳与碳杆不动，整流罩统一以白色显示。每圈 28 点，记录未进入整流罩或车壳的点数。',720,350,('clay','zebra','wire')),
    'Roots': ('鼻锥后段与前翼连接','XF 前 292 mm 处的截面高度',648,360,('clay','zebra','wire')),
    'Halos': ('Halo 前柱与顶环','侧照内外缘平均偏差',648,270,('clay','zebra','wire','brow')),
    'Pitots': ('空速管与安装座','最上方探头尖端的投影偏差',552,366,('clay','zebra','wire'))
}
COLUMNS={'clay':'白模','zebra':'反射条纹','wire':'线框','brow':'俯视接头'}


class Plate:
    def __init__(self,name):
        self.name=name
        title,caption,w,h,styles=CONFIG[name]
        self.h=h
        self.widths=[round(1.6*h) if tag=='brow' else w for tag in styles]
        self.styles=styles
        self.stride=h+22
        self.page=Image.new('RGB',(369+sum(2*x+32 for x in self.widths),464+11*self.stride),PAPER)
        self.draw=ImageDraw.Draw(self.page)
        self.label(48,34,'PADDOCK     /     ATELIER              2026     +     11 TEAMS',25,GREEN,True)
        self.label(48,96,title,68,INK,True)
        self.label(self.page.width-832,114,'同一机位与光源     /     模型外形复核     /     11 台',31,GRAY)
        self.line(197)
        self.label(48,233,'车型',29,INK,True)
        note={'Roots':'相同截面  ·  毫米','Seats':'单侧端圈  ·  露出点'}
        self.label(48,292,note.get(name,'相同侧照  ·  像素'),24,GRAY)
        x=350
        for tag,width in zip(styles,self.widths,strict=True):
            self.label(x,233,COLUMNS[tag],29,INK,True)
            self.label(x,292,'精修前',24,GRAY)
            self.label(x+width+4,292,'精修后',24,GREEN,True)
            x+=width*2+32
        self.line(self.page.height-113)
        if name!='Seats':
            caption+='。画面只保留检查所需的零件。测量按原图车轴对齐，照片的视角、运动模糊与遮挡都会影响读数。'
        self.label(48,self.page.height-74,caption,27,GRAY)

    def label(self,x,y,text,size,color,bold=False,edge=None):
        f=typeface(size,bold)
        bbox=self.draw.textbbox((x,y),text,font=f,anchor='lt')
        assert bbox[0]>=0 and bbox[2]<(edge or self.page.width) and bbox[3]<self.page.height, (text,bbox)
        self.draw.text((x,y),text,color,font=f,anchor='lt')

    def line(self,y):
        self.draw.line((48,y,self.page.width-48,y),fill=GRAY,width=2)

    def row(self,i,code,measures,pictures):
        y=340+i*self.stride
        self.label(48,y+21,code,35,INK,True,343)
        title,fn=({
            'Seats':('上叉臂前腿',lambda row:row['arm'][0]),
            'Roots':('截面高度',lambda row:row['depth'][4]),
            'Halos':('内外缘偏差',lambda row:row['halo']['meanPx']),
            'Pitots':('探头尖端偏差',lambda row:row['tipErrorPx'])})[self.name]
        self.label(48,y+91,title,25,GRAY)
        u,v=map(fn,measures)
        if self.name=='Seats':
            self.label(48,y+136,f'{u}  →  {v}',30,GREEN,True,342)
            self.label(48,y+209,'拉杆' if pictures[1][3]=='Pull rod' else '推杆',23,GRAY)
            l,r=[m['arm'][1] for m in measures]
            self.label(48,y+253,f'{l}  →  {r}',29,GREEN,True,342)
        else:
            self.label(48,y+136,f'{u:.1f}  →  {v:.1f}',30,GREEN,True,342)
        if self.name=='Roots':
            self.label(48,y+211,'上缘偏差  ·  像素',23,GRAY)
            l,r=[m['upper']['meanPx'] for m in measures]
            self.label(48,y+259,f'{l:.2f}  →  {r:.2f}',29,GREEN,True,342)
        if self.name=='Pitots':
            count=len(measures[1]['probes'])
            self.label(48,y+218,'双探头' if count==2 else '单探头',25,INK,True,340)
        x=350
        for tag,width in zip(self.styles,self.widths,strict=True):
            for j,img in enumerate(pictures):
                frame=img[0][tag]
                assert abs(frame.width/frame.height-width/self.h)<.007
                self.page.paste(frame.resize((width,self.h),Image.Resampling.LANCZOS),(x+j*(width+4),y))
            x+=2*width+32

    def save(self,root):
        path=root/(self.name+'.jpg')
        self.page.save(path,quality=95,subsampling=0,optimize=True)
        return dict(file=path.name,size=list(self.page.size),sha256=sha256(path.read_bytes()).hexdigest())


def build(folder):
    docs={name:Plate(name) for name in CONFIG}
    for i,c in enumerate(GRID):
        code=c.code.replace(' ','-')
        r=REFERENCE['cars'][code]
        versions=(before(c),specific(c))
        stats=[survey(c,p,r) for p in versions]
        target=focus_both(versions)
        shell=next(q for q in versions[1] if q.name==NOSE)
        pair=[sockets(c,p,shell) for p in versions]
        assert pair[1][2]==[0,0] and all(a!=b for a,b in zip(pair[0][1],pair[1][1],strict=True))
        docs['Seats'].row(i,code,[{'arm':r[2]} for r in pair],pair)
        for key,func,ref in [('Roots',inspect_rail,'forebody'),('Halos',isolate_halo,'bow'),
                             ('Pitots',lambda car,parts:probes(car,parts,*target),None)]:
            results=[func(c,p) for p in versions]
            if ref:assert results[0][1]==r[ref],(code,key,results[0][1])
            assert results[0][1]!=results[1][1]
            docs[key].row(i,code,stats,results)
        print(code,flush=True)
    for name,doc in docs.items():
        print(doc.save(folder/'White'),flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('track',type=Path)
    build(parser.parse_args().track)
