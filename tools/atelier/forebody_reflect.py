"""Read actual 8-bit display values at the same head-on and overhead stations.

No registration shift, histogram remapping or rendering is done here.
Reference images are supplied by the operator and never stored in the repo.
"""
from pathlib import Path
from hashlib import sha256
import argparse,json
from PIL import Image
import numpy as np

# Original 1200 x 750 frames. Select the plain surfaces between wordmarks
# as well as the surrounding highlights, rubber and woven structure.
ZONES={
 'front':{
    'nose':[(553,313,644,482)],'lip':[(560,485,640,527)],
    'rails':[(524,285,551,435),(648,285,675,435)],
    'shoulders':[(457,239,533,281),(667,239,743,281)],
    'arch':[(463,145,603,204),(603,145,743,204)],
    'sidewall':[(212,257,282,480),(918,257,988,480)],
    'rubber':[(93,259,210,468),(991,259,1107,468)],
    'arms':[(282,306,513,445),(687,306,918,445)],
    'wing':[(230,525,508,599),(692,525,970,599)],
    'tray':[(437,573,763,628)],
    'reflection':[(259,621,934,706)],
    'haze':[(58,55,412,197),(788,55,1142,197)]},
 'cockpit':{
    'silver':[(202,56,448,185)],'lower':[(190,575,422,685)],
    'upper bars':[(456,96,711,180)],'lower bars':[(457,537,705,611)],
    'head restraint':[(114,281,205,450)],'harness':[(216,301,410,436)],
    'halo':[(178,185,402,242),(178,482,404,544)],
    'inlet':[(495,249,580,449)],'cover':[(691,264,908,489)],
    'spine':[(769,342,1009,389)],'floor':[(807,83,1006,147),(805,587,1019,667)],
    'mirror':[(36,22,113,127),(35,610,109,722)]}
}

def meter(path,camera):
    with Image.open(path)as im:
        assert im.size[0]*5==8*im.size[1],im.size
        content=np.asarray(im.convert('RGB').resize((1200,750),Image.Resampling.LANCZOS),dtype='f')
    out={}
    for k,zones in ZONES[camera].items():
        pixels=np.vstack([content[y:b,x:r].reshape(-1,3)for x,y,r,b in zones])
        y=pixels@np.asarray([.2126,.7152,.0722])
        colour=pixels.mean(axis=0)
        out[k]=dict(rgb=np.round(colour,2).tolist(),luma=np.percentile(y,[10,50,90,98]).round(2).tolist(),
               glints=round(float((y>222).mean()),5),black=round(float((y<10).mean()),5))
    return dict(sha256=sha256(path.read_bytes()).hexdigest(),areas=out)

def score(a,b):
    def delta(k):
        x=a['areas'][k];y=b['areas'][k]
        dy=np.array(x['luma'])-y['luma']
        rgb=np.array(x['rgb'])-y['rgb']
        return round(float(abs(dy)@[.10,.41,.35,.14]),3),round(float(np.mean(abs(rgb))),3)
    error={k:delta(k)for k in a['areas']}
    total=np.array(list(error.values())).mean(axis=0)
    return dict(weightedLuma=round(total[0],3),colour=round(total[1],3),byArea=error)

def run(location,source,view,images):
    old=json.loads(location.read_bytes())if location.exists()else {}
    comparison=old.setdefault(view,{})
    ref=meter(source,view)
    if 'provided'in comparison:assert comparison['provided']==ref
    comparison['provided']=ref
    for k,file in images.items():
        image=meter(file,view)
        item=dict(**image,score=score(ref,image))
        comparison[k]=item
        print(view,k,*[item['score'][n]for n in ('weightedLuma','colour')])
    pending=location.with_suffix('.pending')
    assert not location.is_symlink() and not pending.is_symlink()
    pending.write_text(json.dumps(old,indent=1,allow_nan=False),encoding='utf8')
    pending.replace(location)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('report',type=Path)
    p.add_argument('view',choices=ZONES)
    p.add_argument('reference',type=Path)
    p.add_argument('case')
    p.add_argument('image',type=Path)
    a=p.parse_args()
    assert __debug__ and a.case!='provided'
    run(a.report,a.reference,a.view,{a.case:a.image})
