"""Build the local rail player and compute a to-scale top view for each chassis."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import struct

from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh
import numpy as np
from PIL import Image
from scipy.ndimage import maximum_filter, minimum_filter

from catalogue import MARK
from comparison import FINISHES, KEYS
from grid import GRID
from ray_tree import ASSETS, read_block
from sweep_spec import COUNT,FPS,station

HERE=Path(__file__).resolve().parent


def plan(raw,index,car):
    # Ray-cast from above the actual display mesh at a 6.25 mm pitch.
    # The entire 7 m rail uses a fixed scale, including empty space beyond
    # the front and rear wings. The cursor can therefore be read directly.
    common,a=read_block(raw,0)
    body,b=read_block(raw,index)
    vertices=np.vstack((common,body))
    faces=np.vstack((a.astype('i'),b.astype('i')+len(common)))
    code=vertices[:,6]
    faces=faces[code[faces[:,0]]%32!=16]
    points=vertices[:,:3].astype('f')*.125
    points[np.isin(code//32,[8,9]),0]+=car.front+1645
    w,h=1120,336
    z,x=np.indices((h,w),dtype='f')
    start=np.stack(((x+.5-w/2)*6.25,np.full((h,w),1400,dtype='f'),(z+.5-h/2)*6.25),-1).reshape(-1,3)
    rays=np.zeros_like(start)
    rays[:,1]=-1.
    scene=EmbreeScene()
    tracing=TriangleMesh(scene,points,faces)
    hit=scene.run(start,rays,output=1)
    face=hit['primID']
    mask=face>=0
    assert tracing is not None and .17<mask.mean()<.64
    tags=code[faces[face,0]]%32
    depth=np.where(mask,1400-hit['tfar'],0.).reshape(h,w)
    assert depth.max()<1300
    # Interpolate the same vertex normals as the mobile renderer.
    u,v=hit['u'][mask,None],hit['v'][mask,None]
    tri=vertices[faces[face[mask]],3:6].astype('f')/32767.
    normals=(1.-u-v)*tri[:,0]+u*tri[:,1]+v*tri[:,2]
    light=np.zeros(w*h,'f')
    light[mask]=np.maximum(0.,normals@np.array([-.35,.769,-.535],dtype='f'))
    colour=np.full(w*h,86,dtype='f')
    colour[tags==5]=20
    colour[np.isin(tags,(0,8,26))]=29
    value=(colour+61.*light).reshape(h,w)+.042*depth
    edge=maximum_filter(depth,size=3)-minimum_filter(depth,size=3)
    strength=np.minimum(1.,np.maximum(.0,(edge-34.)/93.))
    value+=strength*(218.-value)*.83
    bitmap=np.where(mask.reshape(h,w),value,0).clip(0,255).astype('u1')
    stream=BytesIO()
    Image.fromarray(bitmap).save(stream,'PNG',compress_level=9)
    return 'data:image/png;base64,'+b64encode(stream.getvalue()).decode()


def payload():
    raw=(ASSETS/'Atelier.mesh').read_bytes()
    assert struct.unpack_from('<4I',raw)==(0x50444631,2,len(GRID)+1,16)
    teams=[]
    for i,car in enumerate(GRID,1):
        name=car.code.replace(' ','-')
        teams.append(dict(name=name,id=car.id,code=car.code,team=car.team,number=car.number,base=car.base,trim=car.trim,
                          signature=car.signature,paint=FINISHES[car.finish],gloss=car.gloss,
                          plan=plan(raw,i,car)))
    assert len({item['plan'] for item in teams})==11
    return dict(teams=teams,coats=[dict(name=k,paint=f) for k,f in zip(KEYS,FINISHES)],
                fps=FPS,positions=[round(station(i)*100) for i in range(COUNT)])


def publish(root,bundle=None,link_assets=False):
    data=payload()
    report=json.loads((root/'Checks/Sweeps.json').read_text(encoding='utf-8'))
    assert report['fps']==FPS and report['frameCount']==COUNT
    for take,record in zip(data['teams']+data['coats'],report['movies'],strict=True):
        name=take['name']
        assert record['name']==name and record['minRGBPSNR']>32
        for ext,key in [('mp4','video'),('blend','project')]:
            assert sha256((root/'Sweeps'/(name+'.'+ext)).read_bytes()).hexdigest()==record[key]
    if bundle:
        from pack import install_entry
        bundle.mkdir(exist_ok=True,parents=True)
        for team in data['teams']:
            stem=team['name']
            install_entry(root/'Sweeps'/(stem+'.mp4'),bundle/(stem+'-light.mp4'),link_assets)
    template=(HERE/'inspection.html').read_text(encoding='utf-8')
    text=template.replace('__MARK__',MARK).replace('__MOVIES__',json.dumps(data,ensure_ascii=False,separators=(',',':')))
    (root/'Inspection.html').write_text(text,encoding='utf-8',newline='\n')


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('--bundle',type=Path,help='Also copy the eleven verified car films to AtelierStills')
    parser.add_argument('--link-assets',action='store_true',help='Hard-link MP4 files on this volume')
    opts=parser.parse_args()
    if opts.link_assets and not opts.bundle:parser.error('--link-assets requires --bundle')
    publish(opts.root,opts.bundle,opts.link_assets)
