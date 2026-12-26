"""Meter actual light groups on the two W17 camera setups.

Run inside Blender with the same model, HDRI and sample arguments as track_studio.
The output is a small JSON table of per-light scene-linear contributions. The
one temporary uncompressed EXR lives only until its samples have been read.
"""
from pathlib import Path
import json
import struct
import os
import sys
import tempfile

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from track_studio import arguments,setup

# In the 1200 x 750 reference frames supplied by the project owner.
BOXES={
    'cockpit':{
        'silver':(168,68,338,154),'silverNear':(186,600,306,675),
        'harness':(200,290,434,445),'floor':(751,50,1050,125),
        'floorNear':(861,595,1071,682),'spine':(644,261,996,490),
        'halo':(136,192,360,233),'mirror':(39,26,111,96)},
    'front':{
        'haze':(7,0,359,162),'lamp':(475,0,725,135),'slick':(78,257,213,439),
        'right':(963,260,1100,446),'silver':(553,331,659,412),
        'wing':(394,522,838,602),'wet':(224,619,960,747),
        'centre':(553,90,653,236)}
}


# Split the two sides of the rig and sample the specular peak separately
# when diagnosing a fresh material stack. Keep the old eight-zone readings.
DETAIL=os.environ.get('ATELIER_BENCH_DETAIL')=='1'
if DETAIL:
    BOXES['front'].update(lip=(536,427,674,492),rimL=(55,278,86,416),rimR=(1096,282,1147,424),
                          shoulderL=(516,274,548,331),shoulderR=(651,274,683,331),
                          badge=(566,461,638,501),flap=(438,565,772,618),nose=(542,340,655,449),
                          halo=(491,157,711,184),crown=(474,110,728,213))
    BOXES['cockpit'].update(brow=(20,233,181,481),tub=(186,248,433,437),entry=(72,134,168,226))


def read(path,boxes,w,h):
    """Read only light-group scanlines from the uncompressed, flat file."""
    def name(f):
        chars=bytearray()
        while len(chars)<256:
            b=f.read(1)
            if not b:raise EOFError()
            if b==b'\0':return chars.decode()
            chars.extend(b)
        raise ValueError('channel name')
    from io import BytesIO
    with path.open('rb') as f:
        assert f.read(4)==b'v/1\x01'
        version=struct.unpack('<I',f.read(4))[0]
        multipart=bool(version&0x1000)
        parts=[]
        while True:
            attrs={}
            while key:=name(f):
                datatype=name(f)
                size=struct.unpack('<I',f.read(4))[0]
                attrs[key]=f.read(size)
            if not attrs:break
            assert attrs['compression']==b'\0'
            assert struct.unpack('<4i',attrs['dataWindow'])==(0,0,w-1,h-1)
            parts.append(attrs)
            if not multipart:break
        groups={}
        layers=[]
        layouts=[]
        for attrs in parts:
            stream=BytesIO(attrs['channels'])
            selected=[]
            pitch=0
            partname=attrs.get('name',b'').decode().strip('\0')
            while channel:=name(stream):
                depth,_,dx,dy=struct.unpack('<4i',stream.read(16))
                assert depth in (1,2) and dx==dy==1
                fields=(partname+'.'+channel).split('.')
                layer=next((s for s in fields if s.startswith('Combined_G')),None)
                if fields[-1]=='R':layers.append(partname+' '+channel)
                if layer and fields[-1] in ('R','G','B'):
                    i=groups.setdefault(layer[9:],len(groups))
                    selected.append((pitch,depth,i,{'R':.2126,'G':.7152,'B':.0722}[fields[-1]]))
                pitch+=depth*2*w
            offsets=struct.unpack('<'+str(h)+'Q',f.read(8*h))
            layouts.append((pitch,selected,offsets))
        if not groups:raise ValueError((version,layers))
        data=np.zeros((len(groups),h,w),'f')
        for part,(pitch,selected,offsets) in enumerate(layouts):
            if not selected:continue
            for at in offsets:
                f.seek(at)
                if multipart:assert struct.unpack('<I',f.read(4))[0]==part
                y,size=struct.unpack('<2i',f.read(8))
                assert pitch==size and 0<=y<h
                row=f.read(size)
                for start,depth,i,k in selected:
                    data[i,y]+=np.frombuffer(row,'<f2' if depth==1 else '<f4',w,start).astype('f')*k
    result={}
    for name,(left,top,right,bottom) in boxes.items():
        patch=data[:,round(top*h/750):round(bottom*h/750),round(left*w/1200):round(right*w/1200)]
        total=patch.sum(axis=0)
        # A specular glint should not count like a broad fill.
        weight=1./(.045+total)
        scores=(patch*weight[None]).mean(axis=(1,2))
        contribution={k:round(float(scores[i]/scores.sum()),5) for k,i in groups.items()}
        result[name]=dict(levels=np.percentile(total,[10,50,90]).tolist(),share=contribution)
        if DETAIL:
            # Lamp contributions at selected scene-linear ranks are
            # diagnostics. Moving lights still requires another exposure.
            ranks=np.argsort(total.ravel())
            samples={}
            for rank in (.10,.50,.90,.98):
                a,b=int(len(ranks)*(rank-.02)),int(len(ranks)*(rank+.02))
                energy=patch.reshape(len(groups),-1)[:,ranks[a:max(a+1,b)]].mean(axis=1)
                samples[str(round(rank*100))]={g:round(float(energy[i]),7) for g,i in groups.items()
                                              if energy[i]>1.e-6}
            result[name]['bands']=samples
    return result


def meter(opts,view):
    scene=setup(opts,'W17',view)
    scene.render.use_compositing=False
    scene.cycles.use_denoising=False
    current=scene.view_layers[0]
    current.cycles.denoising_store_passes=False
    names={}
    for ob in [obj for obj in scene.objects if obj.type=='LIGHT']+[scene.world]:
        key=ob.name.split('.')[0].split(' •')[0]
        if DETAIL and hasattr(ob,'location') and key in (
                'Tread return','Tyre card','Outside reflector','Slick return','Haze backlight',
                'Wing wire','Rocker lip','Slick shoulder','Flank silk','Mirror cap'):
            key+=' Y+' if ob.location.y>0. else ' Y-'
        if key not in names:
            names[key]=current.lightgroups.add(name=f'G{len(names):02d}').name
        ob.lightgroup=names[key]
    current.update_render_passes()
    bpy.context.view_layer.update()
    cfg=scene.render.image_settings
    if hasattr(cfg,'media_type'):cfg.media_type='MULTI_LAYER_IMAGE'
    cfg.file_format='OPEN_EXR_MULTILAYER'
    cfg.exr_codec='NONE'
    cfg.color_depth='16'
    with tempfile.NamedTemporaryFile(suffix='.exr',dir=os.environ.get('ATELIER_RAW') or opts.out,delete=False) as f:
        target=Path(f.name)
    try:
        scene.render.filepath=str(target)
        bpy.ops.render.render(write_still=True)
        result=read(target,BOXES[view],scene.render.resolution_x,scene.render.resolution_y)
    finally:
        target.unlink(missing_ok=True)
    for region,stats in result.items():
        shares=stats['share']
        stats['share']={name:shares[key] for name,key in names.items()}
        if DETAIL:
            for k,band in stats['bands'].items():
                stats['bands'][k]={name:band[key] for name,key in names.items() if key in band}
        top=sorted(stats['share'].items(),key=lambda it:-it[1])[:3]
        print(view,region,' '.join(f'{name} {p:.1%}' for name,p in top),flush=True)
    (opts.out/f'{view}-light.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')


if __name__=='__main__':
    opts=arguments()
    for view in opts.views:
        if view not in BOXES:raise ValueError('Choose front and/or cockpit')
        meter(opts,view)
