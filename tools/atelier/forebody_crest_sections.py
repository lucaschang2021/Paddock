"""Measure the light gap between the two crown vanes and the actual Halo.

Use the installed and re-trimmed solids. Casting a vertical ray through
the outline at three stations distinguishes an air gap from an attached
foot. The drawings are sampled sections, not design tolerances.
"""
from pathlib import Path
import numpy as np
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
if __name__=='__main__':
    import sys
    sys.path.insert(0,str(Path(sys.argv[1]).resolve()/'Source'))

from forebody_arch import ARC
from forebody_hardware import KIT
from forebody_step_join import CARS, read_changes, digest, read
from forebody_fitted_sections import xlines
from forebody_joint_plate import write_json, publish, style, GREY, LIGHT, INK, SWATCH

BLADE='Halo crown vane'
RAIL='Halo'
STATIONS=(.115,.50,.88)


def bodies(folder,code):
    from forebody_datum_fit import TOOL
    groups=[('Datum',TOOL)] if code=='A526' else [('Arc',ARC),('Mount',KIT)]
    data=read(folder/'Checks'/(code+'-Complete.json'))
    entries=[]
    sources={}
    for tag,kit in groups:
        name='Checks/'+code+'-'+tag+'.json'
        doc=read(folder/name)
        sources[name]=digest(folder/name)
        file=doc['file']
        sources[file]=digest(folder/file)
        assert sources[name]==data['source'][name] and sources[file]==data['source'][file]==doc['sha256']
        options={r['sg']:kit['modules'][r['sg']]for r in doc['items']}
        shape=read_changes(folder/file,CARS[code],doc['items'],study=kit['study'],modules=options)
        for r in doc['items']:
            if r['part'] in (RAIL,BLADE):
                entries.append((r['id'],r['part'],shape[r['local']]))
    return entries,sources


def bounds(solid):
    box=Bnd_Box()
    BRepBndLib.AddOptimal_s(solid,box,False,False)
    return np.array([box.CornerMin().Coord(),box.CornerMax().Coord()])


def ray(solid):
    tool=IntCurvesFace_ShapeIntersector()
    tool.Load(solid,.000001)
    def hit(x,y):
        tool.Perform(gp_Lin(gp_Pnt(x,-y,0.),gp_Dir(0.,0.,1.)),0.,1300.)
        assert tool.IsDone()
        return sorted(set(round(tool.Pnt(i+1).Z(),6) for i in range(tool.NbPnt())))
    return hit


def section(mesh,post,solid,slot,ratio,side):
    a,b=bounds(solid)
    x=float(a[0]+ratio*(b[0]-a[0]))
    tab=xlines(solid,x)
    beam=[l for l in xlines(mesh,x) if np.mean(l[:,0])*side>0]
    assert tab and beam
    span=np.vstack(tab)[:,0]
    assert min(side*span)>0
    cut=.5*(span.min()+span.max())
    top,base=slot(x,float(cut)),post(x,float(cut))
    if len(top)!=2 or len(base)<2:
        raise ValueError((x,ratio,cut,top,base))
    gap=top[0]-base[-1]
    assert gap>-.002 and top[1]>top[0] and top[1]-base[-1]<24., (ratio,top,base)
    return dict(x=round(x,5),at=round(float(cut),5),tip=top[1],root=top[0],beam=base[-1],
                gap=round(max(gap,0.),5),profile=dict(rail=[p.tolist()for p in beam],
                                                       vane=[q.tolist()for q in tab]))


def survey(folder,code):
    entries,sources=bodies(folder,code)
    ident,body=next((j,s)for j,n,s in entries if n==RAIL)
    blades=[(j,s)for j,n,s in entries if n==BLADE]
    assert len(blades) in (0,2)
    answer=dict(rail=ident,sources=sources,blades={})
    if not blades:
        return answer
    post=ray(body)
    for j,plate in blades:
        side=1 if bounds(plate)[:,1].mean()<0 else -1
        where='right' if side>0 else 'left'
        slot=ray(plate)
        rows=[section(body,post,plate,slot,f,side)for f in STATIONS]
        answer['blades'][where]=dict(id=j,rows=rows)
        print(code,where,j,[(r['x'],r['gap'])for r in rows],flush=True)
    return answer


def plot(path,data,old):
    from PIL import Image, ImageDraw
    blue='#65d6ec'
    gold='#ffbd6e'
    bg='#161b23'
    rows=[(k,v) for k,v in data.items()if v['blades']]
    assert len(rows)==7 and len(data)==11
    w,h=2310,315
    top=281
    image=Image.new('RGB',(w,top+7*h+177),INK)
    canvas=ImageDraw.Draw(image)

    def label(x,y,s,n=28,col=LIGHT,weight='regular'):
        canvas.text((x,y),s,font=style(n,weight),fill=col)

    label(42,22,'Halo 上缘与窄翼的装配间隙',54,LIGHT,'bold')
    label(43,105,'按装车 STEP 截取横向剖面。图示右侧，每个截面在窄翼横向中点作铅垂测量。不同车型的前后位置随翼片长度变化。',30)
    label(43,198,'装配件',31,LIGHT,'bold')
    label(202,199,'主环',26,blue)
    label(277,199,'窄翼',26,gold)
    for i,t in enumerate(('前段     11.5 %','中央     50 %','后段     88 %')):
        label(425+625*i,201,t,29,LIGHT,'bold')

    def loop(draw,edges,where,fill,edge):
        remaining=[np.asarray(e) for e in edges if len(e)>1]
        while remaining:
            curve=remaining.pop().tolist()
            while remaining and np.linalg.norm(np.subtract(curve[0],curve[-1]))>.018:
                err,j,end=min((np.linalg.norm(np.subtract(curve[-1],e[q])),k,q)
                              for k,e in enumerate(remaining)for q in (0,-1))
                if err>.04:
                    break
                inc=remaining.pop(j)
                curve.extend((inc if end==0 else inc[::-1]).tolist())
            xy=[where(a) for a in curve]
            if len(xy)>2 and np.linalg.norm(np.subtract(curve[-1],curve[0]))<.045:
                draw.polygon(xy,fill=fill)
            draw.line(xy,fill=edge,width=5,joint='curve')

    for j,(code,line) in enumerate(rows):
        right,left=(line['blades'][k]for k in ('right','left'))
        y=top+j*h
        label(43,y+57,code,43,SWATCH[code],'bold')
        label(44,y+132,f"环   {line['rail']}     翼   {right['id']} / {left['id']}",25)
        label(44,y+179,'左右差  < 0.01 mm',23,GREY)
        canvas.line((44,y+h-11,w-42,y+h-11),fill='#38404a',width=1)
        for i,(a,b) in enumerate(zip(right['rows'],left['rows'],strict=True)):
            assert abs(a['gap']-b['gap'])<.01
            assert i!=1 or a['gap']<.002
            tile=Image.new('RGB',(768,556),bg)
            draw=ImageDraw.Draw(tile)
            scale=5.90
            def coords(p):
                xy=427+scale*(p[0]-a['at']),140+scale*(a['beam']-p[1])
                assert 9<xy[0]<759 and 9<xy[1]<547
                return xy
            loop(draw,a['profile']['rail'],coords,'#224153',blue)
            loop(draw,a['profile']['vane'],coords,'#724f2d',gold)
            draw.line((427,20,427,236),fill='#9aa3ad',width=1)
            for level in ('beam','root'):
                px,py=coords((a['at'],a[level]))
                draw.line((px-10,py,px+10,py),fill='#ffffff',width=3)
            x=390+625*i
            image.paste(tile.resize((384,278),Image.Resampling.LANCZOS),(x,y+8))
            label(x+404,y+66,'贴合' if a['gap']<.005 else '透空',25,GREY)
            label(x+404,y+112,f"{a['gap']:.2f} mm",35,LIGHT,'mono')
            label(x+404,y+182,f"X  {a['x']:.1f}",25,GREY,'mono')
    y=top+len(rows)*h
    label(44,y+23,'RB22、VCARB-03、VF-26 和 R26 的当前装配没有独立同名窄翼。表中保留各队不同的弧度与支承方式。',27)
    label(44,y+83,'数字为模型测量值，单位为毫米。剖面线用 0.04 mm 弦高离散，表列垂直间隙直接求交，无法据此推断实车间隙。',25,GREY)
    return publish(path,image,old),list(image.size)


def run(folder,work):
    mark=work/'checks/Crest.json'
    path=work/'audit/Crest.webp'
    assert mark.exists()==path.exists() and not path.is_symlink()
    previous=read(mark)if mark.exists()else None
    evidence={code:survey(folder,code) for code in CARS}
    signature=digest(Path(__file__))
    if previous and previous['script']==signature:
        assert previous['cars']==evidence and previous['sha256']==digest(path)
        return
    sha,size=plot(path,evidence,previous['sha256'] if previous else None)
    current=dict(script=signature,cars=evidence,file=path.name,dimensions=size,
                 stations=list(STATIONS),sha256=sha)
    write_json(mark,current)
    assert read(mark)==current and sha==digest(path)


if __name__=='__main__':
    run(*(Path(v).resolve()for v in sys.argv[1:]))
