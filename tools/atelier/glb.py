"""Export self-contained, true-scale glTFs with switchable colourways.

Unroll the same B-spline strips used in the native app. Derive UV distances from
the surface travel so the printed text has adequate texel density on curves.
No photometric lighting or AO is baked into the paint. Renderers can relight it.
"""
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import argparse
import json
import re
import struct
import subprocess
import tempfile

import numpy as np

from assembly import GROUPS, shared, specific, offset
from colourways import colours
from geometry import sample
from grid import GRID
from sculpt import ASSETS, part_mesh

PAINTED = {1, 2, 3, 4, 9, 10, 11, 13, 15, 17, 18, 19, 27, 28}
# Flat material factors are in linear space. Paint uses the RGB atlas plus
# a spatially varying roughness / metallic map, including printed labels.
FINISHES = {
    0: ('Twill carbon', (.007,.0075,.009), .16,.235),
    4: ('Accent', (.03,.52,.44), .30,.19),
    5: ('Vulcanised rubber', (.008,.0078,.009), 0,.62),
    6: ('Anodised alloy', (.047,.05,.056), .86,.255),
    7: ('Machined alloy', (.66,.64,.62), .95,.19),
    8: ('Inner lining', (.003,.003,.0035), 0,.78),
    12: ('Signal red', (.78,.005,.003), .12,.22),
    20: ('Wheel lock', (.55,.84,.004), .65,.24),
    21: ('Skid plank', (.20,.107,.057), .015,.55),
    23: ('Mirror', (.74,.79,.84), .995,.034),
    24: ('Brake disc', (.156,.151,.143), .63,.336),
    25: ('Caliper', (.245,.108,.062), .80,.249),
    26: ('Harness', (.014,.014,.016), .02,.67),
}


def travel(segment, axis):
    distance = np.linalg.norm(np.diff(segment, axis=axis), axis=2)
    step = distance.mean(axis=1-axis)*.68 + distance.max(axis=1-axis)*.32
    return np.r_[0.,np.cumsum(np.maximum(.35,step))]


class Panel:
    def __init__(self, group, vertices, triangles, uv=None, weight=1):
        self.group = group
        self.mat = int(vertices[0,6])%32
        self.v = vertices[:,:6].astype('<f4')
        self.v[:,:3] /= 1000
        self.f = triangles.astype('<u4')
        self.uv = None
        if uv is not None:
            extent = np.ptp(uv,axis=0)
            if extent[0]>extent[1]:
                extent = extent[::-1]
                uv = uv[:,::-1]
            self.size = np.maximum(extent,1.)*weight
            self.uv = (uv-uv.min(axis=0))/np.maximum(.01,extent)
            assert np.isfinite(self.uv).all()


def panels(car):
    for part in shared()+specific(car):
        v,f = part_mesh(part)
        v[:,0] += offset(car,part.group)
        if part.material not in PAINTED and part.name!='Slick':
            yield Panel(part.group,v,f)
            continue
        p,_,caps = sample(part)
        count,r = p.shape[:2]
        pos = 0
        first = 0
        # The lip and intake lining have independent normals and draw materials.
        limits = [limit*part.data[1] for limit,_ in part.lining]+[count-1]
        for stop in limits:
            rows = stop-first+1
            end = pos + rows*r
            local = v[pos:end]
            tri = f[(f[:,0]>=pos)&(f[:,0]<end)]-pos
            m = int(local[0,6])%32
            if m in PAINTED or m==5:
                # Open the periodic seam by duplicating column zero.
                last = np.arange(rows*r).reshape(rows,r)
                local = local[np.column_stack((last,last[:,0])).ravel()]
                i,j = np.divmod(tri,r)
                j[(np.ptp(j,axis=1)[:,None]>1)&(j==0)] = r
                tri = i*(r+1)+j
                xyz = local[:,:3].reshape(rows,r+1,3)
                u,h = travel(xyz,1),travel(xyz,0)
                if m==5:
                    # Reserve texels for cast lettering. The tread, bead and
                    # inside sidewall only carry low-frequency pigment.
                    outboard = np.abs(xyz[:,0,2])
                    weight = np.where(np.maximum(outboard[1:],outboard[:-1])>875.,1.,.155)
                    h = np.r_[0.,np.cumsum(np.diff(h)*weight)]
                uv = np.stack(np.meshgrid(u,h),-1).reshape(-1,2)
                scale = {1:1.22, 5:1.32, 9:1.49, 10:1.1, 11:1.55, 18:1.6, 27:2}.get(m,1.)
                yield Panel(part.group,local,tri,uv,scale)
            else:
                yield Panel(part.group,local,tri)
            first,pos = stop,end
        if caps:
            for _ in range(2):
                local = v[pos:pos+r]
                tri = f[(f[:,0]>=pos)&(f[:,0]<pos+r)]-pos
                uv = np.delete(local[:,:3],np.argmax(abs(local[0,3:6])),axis=1)
                yield Panel(part.group,local,tri,uv if int(local[0,6])%32 in PAINTED else None,.8)
                pos += r
        assert pos==len(v)


def pack(items, size):
    charts = sorted([p for p in items if p.uv is not None], key=lambda p:-p.size[1])
    pad = 5
    def attempt(density, final=False):
        rows = []
        height = 0
        for p in charts:
            w,h = np.maximum(5,np.ceil(p.size*density).astype(int))+pad*2
            if w>size or h>size:
                return False
            for line in rows:
                if line[0]+w<=size and h<=line[2]:
                    break
            else:
                if height+h>size:
                    return False
                line = [0,height,h]
                height += h
                rows.append(line)
            if final:
                p.uv = ((np.asarray(line[:2])+pad+p.uv*([w-2*pad,h-2*pad]))/size).astype('<f4')
            line[0] += w
        return True
    lo,hi = 0.,10.
    for _ in range(18):
        mid = (lo+hi)/2
        if attempt(mid):
            lo = mid
        else:
            hi = mid
    if not attempt(lo,True):
        raise ValueError('Atlas too small')
    print(f'  {len(charts)} charts, {lo:.3f} pixels/mm',flush=True)


def bake(folder,index,items,size,car,mixes):
    vs,fs,cursor = [],[],0
    for p in items:
        if p.uv is None:
            continue
        vs.append(np.column_stack((p.v,np.full(len(p.v),p.mat),p.uv)))
        fs.append(p.f+cursor)
        cursor += len(p.v)
    np.vstack(vs).astype('<f4').tofile(folder/'vertices.bin')
    np.vstack(fs).astype('<u4').tofile(folder/'faces.bin')
    command=['node',str(Path(__file__).with_name('bake.cjs')),str(folder),str(index),str(size),
             car.base,str(car.finish),str(car.gloss)]
    if mixes:
        command.append(json.dumps(mixes,separators=(',',':')))
    subprocess.run(command,check=True)


class Binary:
    def __init__(self,car,mixes=()):
        self.data = bytearray()
        self.doc = dict(asset={'version':'2.0','generator':'Paddock Atelier'},
            extensionsUsed=['KHR_materials_clearcoat','KHR_materials_variants'],
            extensions={'KHR_materials_variants':{'variants':[{'name':car.special},{'name':'Season'}]}},
            scene=0,scenes=[dict(name=car.team+' '+car.code,nodes=[])],nodes=[],meshes=[],
            materials=[],images=[],textures=[],accessors=[],bufferViews=[])
        self.cache = {}
        self.variants = [car,car]
        self.layers = ['circuit','season']
        for index,mix in enumerate(mixes,1):
            self.variants.append(replace(car,base=mix['color'],finish=mix['recipe'],gloss=mix['gloss']))
            self.layers.append(f'mix{index}')
            self.doc['extensions']['KHR_materials_variants']['variants'].append({
                'name':mix['name'], 'extras':dict(mix,livery='season')})

    def view(self,data):
        at = len(self.data)
        self.data.extend(data)
        self.data.extend(b'\0'*(-len(self.data)%4))
        views = self.doc['bufferViews']
        views.append(dict(buffer=0,byteOffset=at,byteLength=len(data)))
        return len(views)-1

    def image(self,path):
        refs = self.doc['images']
        idx = len(refs)
        refs.append(dict(name=path.stem,mimeType='image/png',bufferView=self.view(path.read_bytes())))
        self.doc['textures'].append(dict(source=idx))
        return idx

    def attr(self,array,position=False):
        width = array.shape[1]
        row = dict(bufferView=self.view(array.tobytes()),count=len(array),
                   componentType={'<f4':5126,'<u4':5125,'<u2':5123}[array.dtype.str],
                   type={1:'SCALAR',2:'VEC2',3:'VEC3'}[width])
        self.doc['bufferViews'][row['bufferView']]['target'] = 34963 if width==1 else 34962
        if position:
            row.update(min=array.min(axis=0).tolist(),max=array.max(axis=0).tolist())
        acc = self.doc['accessors']
        acc.append(row)
        return len(acc)-1

    def material(self,car,kind,mode=0):
        key = kind,mode
        if key not in self.cache:
            coat = 0
            if kind in ('paint','tire'):
                name = ('Livery' if kind=='paint' else 'Slick')+'.'+self.layers[mode]
                pbr = dict(baseColorTexture={'index':mode*2},metallicRoughnessTexture={'index':mode*2+1})
                if kind=='paint':
                    coat = .24 if car.finish==1 else .86
            else:
                name,color,metal,rough = FINISHES[kind]
                if kind==0:
                    coat = .53
                pbr = dict(baseColorFactor=[*color,1],metallicFactor=metal,roughnessFactor=rough)
            mat = dict(name=name,pbrMetallicRoughness=pbr)
            if coat:
                mat['extensions'] = {'KHR_materials_clearcoat':{
                    'clearcoatFactor':coat,'clearcoatRoughnessFactor':.16 if kind==0 else .064+.27*(1-car.gloss/100)}}
            if kind=='paint' and car.finish in (3,4):
                # The unused red channel in each packed RM map marks the
                # effect paint, independently of lettering and black vinyl.
                ext = 'KHR_materials_iridescence'
                if ext not in self.doc['extensionsUsed']:
                    self.doc['extensionsUsed'].append(ext)
                pearl = car.finish==3
                mat['extensions'][ext] = {
                    'iridescenceFactor':.43 if pearl else .89,
                    'iridescenceIor':1.38 if pearl else 1.34,
                    'iridescenceThicknessMaximum':276 if pearl else 380,
                    'iridescenceTexture':{'index':mode*2+1}
                }
            self.cache[key] = len(self.doc['materials'])
            self.doc['materials'].append(mat)
        return self.cache[key]

    def group(self,car,index,items):
        pools = defaultdict(list)
        for p in items:
            pools[('tire' if p.mat==5 else 'paint') if p.uv is not None else p.mat].append(p)
        primitives = []
        for kind,parts in pools.items():
            v = np.vstack([p.v for p in parts])
            offsets = np.cumsum([0]+[len(p.v) for p in parts[:-1]])
            f = np.vstack([p.f+n for p,n in zip(parts,offsets)])
            f = f.reshape(-1,1).astype('<u2' if len(v)<65536 else '<u4')
            attrs = dict(POSITION=self.attr(v[:,:3],True),NORMAL=self.attr(v[:,3:]))
            primary = self.material(car,kind)
            primitive = dict(attributes=attrs,indices=self.attr(f),material=primary)
            if kind in ('tire','paint'):
                attrs['TEXCOORD_0'] = self.attr(np.vstack([p.uv for p in parts]))
                if kind=='paint':
                    primitive['extensions'] = {'KHR_materials_variants':{'mappings':[
                        {'material':self.material(variant,kind,i),'variants':[i]}
                        for i,variant in enumerate(self.variants)]}}
            primitives.append(primitive)
        self.doc['scenes'][0]['nodes'].append(index)
        self.doc['nodes'].append(dict(mesh=index,name=GROUPS[index]))
        self.doc['meshes'].append(dict(name=GROUPS[index],primitives=primitives))

    def save(self,file):
        self.doc['buffers'] = [dict(byteLength=len(self.data))]
        header = json.dumps(self.doc,separators=(',',':'),ensure_ascii=False).encode()
        header += b' '*(-len(header)%4)
        with file.open('wb') as fp:
            fp.write(struct.pack('<III',0x46546c67,2,len(header)+len(self.data)+28))
            fp.write(struct.pack('<I4s',len(header),b'JSON'))
            fp.write(header)
            fp.write(struct.pack('<I4s',len(self.data),b'BIN\0'))
            fp.write(self.data)


def export(index,car,root,folder,size,paints=False):
    print(car.code,flush=True)
    items = list(panels(car))
    pack(items,size)
    mixes=colours(car.id)['mixes'] if paints else []
    bake(folder,index,items,size,car,mixes)
    binary = Binary(car,mixes)
    for layer in binary.layers:
        binary.image(folder/f'{layer}.png')
        binary.image(folder/f'{layer}-rm.png')
    for i in range(len(GROUPS)):
        binary.group(car,i,[p for p in items if p.group==i])
    target = root/(car.code.replace(' ','-')+'.glb')
    binary.save(target)
    print(f'  {sum(len(p.f) for p in items):,} triangles, {target.stat().st_size/1e6:.1f} MB',flush=True)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    parser.add_argument('--team',nargs='+',choices=[c.id for c in GRID])
    parser.add_argument('--size',type=int,default=4096)
    parser.add_argument('--paints',action='store_true',help='Include three additional season paint variants per team')
    parser.add_argument('--colour',help='Primary paint in sRGB hex, as shown in the viewer')
    parser.add_argument('--finish',type=int,choices=range(6),help='Enamel, satin, metal, pearl, flip or chrome')
    parser.add_argument('--gloss',type=int,metavar='0-100')
    args = parser.parse_args()
    if args.colour and not re.fullmatch(r'#?[a-fA-F0-9]{6}',args.colour):
        parser.error('Use six sRGB hex digits for --colour')
    if args.gloss is not None and not 0<=args.gloss<=100:
        parser.error('Use a percentage from 0 to 100 for --gloss')
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output) as folder:
        for i,car in enumerate(GRID):
            if not args.team or car.id in args.team:
                car=replace(car,base=args.colour.lstrip('#').lower() if args.colour else car.base,
                            finish=args.finish if args.finish is not None else car.finish,
                            gloss=args.gloss if args.gloss is not None else car.gloss)
                export(i,car,args.output,Path(folder),args.size,args.paints)
