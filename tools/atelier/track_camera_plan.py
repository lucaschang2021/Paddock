"""The #63 camera fairing against the supplied plan and head-on photographs.

X aft, Y vertical, Z transverse. The asymmetric return is visible in plan.
A check in the Bahrain lens is retained separately by track_station_check.
Only readings on the original 1200 x 750 frames are kept. No image tracing
data from the references enters the renders.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from edition import ASSETS, TRACK
from front_registration import frontal, plan
from geometry import Assembly, sample
from grid import GRID
from ray_tree import read_block
from sculpt import part_mesh, specific
from track_fittings import camera
from track_mast_check import heights, stations, get_parts, PARTS, POST, SHELL
from track_setup import PROFILES
from w17_pose import FRONT, TOP
import white_audit as wa
from white_wall import typeface, INK, PAPER, GRAY, GREEN


ROWS = [284,289,294,299,303,307,311,315,320,332,354,372,392,405,410]
REAR = [554,554,555,557,563,570,579,585,585,585,585,585,585,585,584]
TIPS = [[518,346],[562,346]]
CAR = GRID[0]


def unit(prior):
    a = Assembly()
    camera(a,CAR,PROFILES[CAR.id],prior_plan=prior)
    return a.pieces


def rear_edge(vertices,faces):
    # Intersect projected triangles with constant image rows. Take only
    # the trailing silhouette, not the tower or the socket below it.
    points = plan(vertices,TOP)[faces]
    next_point = np.roll(points,-1,axis=1)
    out = []
    for ordinate in ROWS:
        use = (points[:,:,1]>=ordinate)!=(next_point[:,:,1]>=ordinate)
        a,b = points[use],next_point[use]
        hits = a[:,0] + (b[:,0]-a[:,0])*(ordinate-a[:,1])/(b[:,1]-a[:,1])
        out.append(float(hits.max()))
    return np.array(out)


def seats(pieces,layer):
    deck, = [item[layer] for item in pieces if item[0].name==SHELL]
    attachments = [row for row in pieces if row[0].name in (*POST,'Aerial grommet')]
    assert [a[0].name for a in attachments]==[POST[0],'Aerial grommet',POST[1],'Aerial grommet']
    records = []
    for lead,seal in (attachments[:2],attachments[2:]):
        for assembly,under in ((lead,seal[layer]),(seal,deck)):
            shape=sample(assembly[0])[0].shape
            points=assembly[layer][0][:shape[0]*shape[1]].reshape(shape)
            base=points[0]
            floor,top=heights(under,base)
            depth = float(np.minimum(top-base[:,1],base[:,1]-floor).min())
            above = float((points[-1,:,1]-top).min())
            assert depth>1.85 and above>2.45
            records.append(dict(part=assembly[0].name,probes=len(base),
                                engagementMM=round(depth,4),exposedMM=round(above,4)))
    return records


def measure(pieces,layer):
    deck, = [item[layer] for item in pieces if item[0].name==SHELL]
    edge = rear_edge(*deck)
    errors = edge-REAR
    tips = plan(stations(pieces,layer)['tips'],TOP)
    head = frontal(deck[0],FRONT)
    return dict(rearX=edge.round(4).tolist(),residualPx=errors.round(4).tolist(),
                rearMAE=round(float(np.mean(abs(errors))),4),tips=tips.round(4).tolist(),
                tipMAE=round(float(np.mean(np.linalg.norm(tips-TIPS,axis=1))),4),
                frontWidthPx=round(float(np.ptp(head[:,0])),4),
                frontHeightPx=round(float(np.ptp(head[:,1])),4))


def replay_case(pieces):
    """Restore only the seven deck parts before checking the older wing passes.

    Retain both non-mirror digests, so no neighbouring part can silently
    move between the rear-wing inspection and the camera inspection.
    """
    from collections import Counter
    from track_body import race_parts
    from track_endplate_check import digest
    from track_wheels import mount
    prior = mount(race_parts(CAR,prior_plan=True))
    changed, finish = Counter(), Counter()
    old, new = sha256(), sha256()
    for a, b in zip(prior,pieces,strict=True):
        assert (a.group,a.name)==(b.group,b.name)
        if a.material!=b.material:
            assert (a.group,a.material,b.material)==(5,0,6)
            finish[a.name]+=1
        v, f = part_mesh(a)
        w, g = part_mesh(b)
        if not a.name.startswith('Mirror '):
            digest(old,a,v,f)
            digest(new,b,w,g)
        if not np.array_equal(v,w) or not np.array_equal(f,g):
            assert a.group==5
            changed[a.name]+=1
    assert finish=={'Telemetry antenna':1,'Aerial lead':1}
    assert changed=={'Onboard camera':1, 'Camera ferrule':2,
                     'Telemetry antenna':1, 'Aerial lead':1, 'Aerial grommet':2}
    return prior,dict(prior=old.hexdigest(), current=new.hexdigest(), changed=dict(changed), finish=dict(finish),
                      retained=len(prior)-sum(changed.values()))


def evidence(folder):
    assert TRACK and CAR.id=='mercedes'
    raw = (ASSETS/'Atelier.mesh').read_bytes()
    subset = get_parts(specific(CAR),read_block(raw,1))
    previous = []
    for p in unit(True):
        if p.name in PARTS:
            v,f = part_mesh(p)
            previous.append((p,(v[:,:3],f)))
    prior = measure(previous,1)
    model = measure(subset,1)
    mobile = measure(subset,2)
    for layer,row in ((1,model),(2,mobile)):
        row['seats']=seats(subset,layer)
        assert row['rearMAE']<.60 and max(map(abs,row['residualPx']))<1.65
        assert row['tipMAE']<1.1
        assert abs(row['frontWidthPx']-prior['frontWidthPx'])<.75
        assert abs(row['frontHeightPx']-prior['frontHeightPx'])<1.5
    placement = json.loads((folder/'Checks'/'W17-Registration.json').read_bytes())
    check = json.loads((folder/'Checks'/'StationDetails.json').read_bytes())
    digest = sha256(raw).hexdigest()
    assert check['mesh']==digest and check['cars'][0]['id']=='mercedes'
    side = check['cars'][0]['camera']
    assert side['meanPx']<=.5
    from track_nose_check import previous as pre_nose
    _, replay = replay_case(pre_nose(CAR))
    return dict(mesh=digest, assembly=replay, caseSource=sha256(Path(__file__).with_name('track_fittings.py').read_bytes()).hexdigest(),
                photo=placement['cockpit']['referenceSHA256'],frame=[1200,750],
                rows=ROWS,observations=REAR,bladeCentres=TIPS,prior=prior,native=model,mobile=mobile,
                side=side,scope='Outer shape and seated rims. Not a specification for electronic equipment.')


def plates(prior,view):
    case = unit(prior)
    group = wa.assembly(CAR,parts=case)
    assert not any(r[-2] or r[-1] for r in group[6])
    for i,p in enumerate(case):
        if p.name==SHELL:
            group[4][group[5]==i]=0
        if p.name in POST:
            group[4][group[5]==i]=3
        if p.name=='Aerial grommet':
            group[4][group[5]==i]=1
    wa.PLATES['camera_case']=view
    try:
        return wa.draw(wa.make_scene(group,False),'camera_case',1024,24,True)
    finally:
        del wa.PLATES['camera_case']


def poster(folder,r):
    page = Image.new('RGB',(2784,2250),PAPER)
    draw = ImageDraw.Draw(page)

    def text(x,y,title,size=27,colour=INK,bold=False):
        font=typeface(size,bold)
        box=draw.textbbox((x,y),title,font=font,anchor='lt')
        assert box[2] < page.width-30 and box[3] < page.height
        draw.text((x,y),title,font=font,anchor='lt',fill=colour)

    text(56,37,'PADDOCK     /     ATELIER                              63     +     W17',27,GREEN,True)
    text(53,102,'顶置相机的切角与安装座',64,INK,True)
    text(1625,128,'俯视照片与巴林侧照各自保持原机位。下图拆出相机总成。',29,GRAY)
    draw.line((55,205,2728,205),fill=INK,width=3)
    overhead=((0.,np.cos(TOP[2]),np.sin(TOP[2])),(300.,1060.,0.),312.,1.08)
    slant=((-0.73,.55,-.82),(291.,1042.,0.),428.,1.52)
    views=((overhead,'clay','俯视  ·  后缘'),(slant,'clay','斜前  ·  底座'),
           (slant,'zebra','反射线'),(slant,'wire','线框'))
    for i,old in enumerate((True,False)):
        x=56+1344*i
        text(x,239,'01    调整前' if old else '02    调整后',35,GREEN if not old else INK,True)
        top=plates(old,overhead)
        other=plates(old,slant)
        for j,(_,key,caption) in enumerate(views):
            xx=x+669*(j%2)
            yy=318+708*(j//2)
            text(xx,yy,caption,26,GRAY)
            img=(top if j==0 else other)[key]
            size=(648,round(648*img.height/img.width))
            pad=Image.new('RGB',(648,600),img.getpixel((0,0)))
            pad.paste(img.resize(size,Image.Resampling.LANCZOS),(0,(600-size[1])//2))
            page.paste(pad,(xx,yy+46))
    draw.line((55,1742,2728,1742),fill=INK,width=2)
    for j,(caption,field) in enumerate((('后缘  ·  15 个高度','rearMAE'),('顶部  ·  两根天线','tipMAE'))):
        x=56+j*922
        text(x,1794,caption,32,GRAY)
        text(x,1853,f"{r['prior'][field]:.2f}   →   {r['mobile'][field]:.2f}  px",57,INK,True)
    text(1900,1794,'侧拍  ·  6 个测点',32,GRAY)
    text(1900,1853,f"{r['side']['meanPx']:.2f}  px",57,INK,True)
    text(55,1992,'与 1,200 像素宽的照片比对。俯视偏差分别为沿横向测得的平均绝对值与天线顶端到标注中心的平均距离。',31)
    text(55,2063,'原先的两侧收尖改为一侧斜切，另一侧直收。底面向内回折。保留镜头、支柱和两根天线的高度，抬高两个座圈。',31)
    text(55,2140,'白色检测涂层仅用于显示壳体。照片无法确定电子器件、壳厚或内部固定方式。',30,GRAY)
    path=folder/'White'/'CameraPlan.jpg'
    page.save(path,quality=96,subsampling=0,optimize=True)
    return dict(file=path.name,size=list(page.size),sha256=sha256(path.read_bytes()).hexdigest())


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('track',type=Path)
    root=cli.parse_args().track
    data=evidence(root)
    data['sheet']=poster(root,data)
    (root/'Checks'/'CameraPlan.json').write_text(json.dumps(data,indent=1)+'\n',encoding='utf8')
    print('Plan',data['prior']['rearMAE'],data['mobile']['rearMAE'],
          'tips',data['prior']['tipMAE'],data['mobile']['tipMAE'])
