"""Compare unretouched frame values in small registered material regions.

The readings are encoded RGB code values, not BRDF or reflectance measurements.
Read-only reference input. No processing writes a reference or changes a photo.
"""
from pathlib import Path
from argparse import ArgumentParser
from hashlib import sha256
from PIL import Image
import numpy as np
import json

# On the two reference photographs at 1200 x 750. Exclude badges, borders
# and background from paint readings, and never include the driver.
RECTS={
 'front':{
    'tread':[(86,273,198,397),(1007,271,1118,403)],
    'tyre shoulder':[(85,223,210,260),(988,222,1117,258)],
    'nose silver':[(549,302,650,343),(562,397,636,412),(561,454,639,467)],
    'nose rims':[(522,292,545,406),(656,291,679,407)],
    'intake':[(344,275,469,316),(735,275,861,316)],
    'wishbones':[(302,353,495,440),(708,351,898,439)],
    'wing':[(317,517,495,561),(702,514,873,563),(470,580,730,608)],
    'wet floor':[(302,644,904,723)],
    'warm haze':[(100,41,328,186),(843,31,1150,178)]
 },
 'cockpit':{
    'silver shoulder':[(199,58,328,131),(183,610,276,670)],
    'metal stripe':[(346,40,427,116),(496,103,531,153)],
    'black backbone':[(663,333,962,386)],
    'black cowl':[(591,203,880,297),(623,409,916,493)],
    'carbon deck':[(722,62,926,96),(813,609,1019,703)],
    'seat':[(183,322,356,418)],
    'halo':[(207,179,449,221),(231,489,473,530)]
 }
}

def readings(path,boxes,frame=(1200.,750.)):
    """Sample boxes expressed in the annotation frame, not in image pixels."""
    w,h=frame
    im=Image.open(path).convert('RGB')
    m=np.asarray(im,'f')
    values={}
    for name,blocks in boxes.items():
        arrays=[]
        for box in blocks:
            x,y,u,v=np.rint(np.array(box)*[im.width/w,im.height/h,im.width/w,im.height/h]).astype(int)
            arrays.append(m[y:v,x:u,:].reshape(-1,3))
        rgb=np.vstack(arrays)
        level=rgb @ [.2126,.7152,.0722]
        values[name]={'levels':np.round(np.percentile(level,[10,50,90,98]),2).tolist(),
                      'avg':np.round(rgb.mean(axis=0),2).tolist()}
    return values

def evaluate(path,baseline):
    return {k:{'delta':round(float(np.abs(np.subtract(stats['levels'],baseline[k]['levels'])).mean()),2),**stats}
            for k,stats in readings(path,RECTS['front' if path.stem.endswith('front') else 'cockpit']).items()}

def compare(gold,folders):
    data={}
    for name,source in zip(('front','cockpit'),gold):
        a=readings(source,RECTS[name])
        b={folder.name:evaluate(folder/('W17-'+name+'.png'),a) for folder in folders if (folder/('W17-'+name+'.png')).exists()}
        for area,v in a.items():
            print(area,' '.join(str(round(k)) for k in v['levels']), ' | '.join(' '.join(str(round(k)) for k in row[area]['levels']) for row in b.values()))
        error={k:round(float(np.mean([p['delta'] for p in v.values()])),2) for k,v in b.items()}
        print(name,error)
        data[name]=dict(sha256=sha256(source.read_bytes()).hexdigest(),areas=RECTS[name],reference=a,results=b,mae=error)
    return data

if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('reference',type=Path,nargs=2)
    p.add_argument('frames',type=Path,nargs='+')
    p.add_argument('--out',type=Path)
    args=p.parse_args()
    values=compare(args.reference,args.frames)
    if args.out:args.out.write_text(json.dumps(values,indent=2)+'\n',encoding='utf8')
