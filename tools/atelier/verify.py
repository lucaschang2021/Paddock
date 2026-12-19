"""Offline regression checks for the parametric assembly and its exports."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import struct

import numpy as np
import trimesh
from colourways import colours
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.IFSelect import IFSelect_RetDone
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDocStd import TDocStd_Document
from OCP.TopAbs import TopAbs_SOLID
from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool
from OCP.collections import Sequence_TDF_Label

from assembly import GROUPS, shared, specific, offset
from geometry import Piece, sample
from grid import GRID
from closeups import closeup
from sculpt import ASSETS, part_mesh
from step import skin_surface, shapes, check, colour


def read_mesh():
    catalogue=json.loads((ASSETS/'Atelier.json').read_text(encoding='utf-8'))
    assert len(catalogue)==len(GRID)
    for car,record in zip(GRID,catalogue,strict=True):
        assert car.id==record['id'] and record['closeup']==closeup(car.id)
    data = (ASSETS/'Atelier.mesh').read_bytes()
    magic,version,count,stride = struct.unpack_from('<4I',data)
    assert (magic,version,count,stride)==(0x50444631,2,len(GRID)+1,16)
    blocks = []
    end = (count+1)*stride
    for i in range(count):
        start,n,m,size = struct.unpack_from('<4I',data,(i+1)*stride)
        assert start==end and m%3==0 and size in (2,4)
        v = np.frombuffer(data,'<i2',n*8,start).reshape(-1,8)
        f = np.frombuffer(data,'<u'+str(size),m,start+n*16).reshape(-1,3)
        end = (start+n*16+size*m+15)//16*16
        assert f.max()<n and v[:,7].min()>0
        assert np.allclose(np.linalg.norm(v[:,3:6]/32767,axis=1),1,atol=.00005)
        q = v[f,:3].astype(np.int64)
        assert np.all(np.any(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1))
        assert np.all(np.ptp(v[f,6],axis=1)==0)
        blocks.append((v,f))
    assert end==len(data)
    light=(ASSETS/'Atelier.light').read_bytes()
    assert struct.unpack_from('<4I',light)==(0x314C5441,1,len(data),len(GRID))
    assert light[16:48]==hashlib.sha256(data).digest()
    cursor=48
    common=len(blocks[0][0])
    shared_light=set()
    for rows,_ in blocks[1:]:
        n=common+len(rows)
        samples=np.frombuffer(light,dtype=np.uint8,count=n*4,offset=cursor).reshape(-1,4)
        assert not samples[common-4:common].any()
        assert (samples.max(axis=0)>60).all() and (samples.max(axis=0)<255).all()
        assert np.count_nonzero(samples[:,0]!=samples[:,1])>10000
        assert np.count_nonzero(samples[:,0]!=samples[:,2])>10000
        shared_light.add(samples[:common].tobytes())
        cursor+=4*n
    assert len(shared_light)==len(GRID) and cursor==len(light)
    field_data=(ASSETS/'Atelier.field').read_bytes()
    assert struct.unpack_from('<5I',field_data)==(0x31464450,len(GRID),224,48,88)
    assert field_data[20:52]==light[16:48]
    volumes=np.frombuffer(field_data,dtype=np.uint8,offset=52).reshape(len(GRID),88,48,224)
    assert len({v.tobytes() for v in volumes})==len(GRID)
    assert np.all(volumes[:,(75,13,74,13),26,(46,45,181,181)]<63)
    assert np.all(volumes[:,83,45,132]==255)
    occupied=(volumes<63).sum(axis=(1,2,3))
    assert (occupied>25000).all() and (occupied<180000).all()
    wet=(ASSETS/'Atelier.wet').read_bytes()
    assert struct.unpack_from('<5I',wet)==(0x32545750,len(GRID),256,320,6)
    assert wet[20:52]==light[16:48]
    lamps=np.frombuffer(wet,dtype=np.uint8,offset=52).reshape(len(GRID),6,320,256,4)
    assert len({v.tobytes() for v in lamps})==len(GRID)
    assert not lamps[:,:,[253,66],201].any()
    for z,near,far in ((309,2,5),(10,5,2)):
        assert np.all(lamps[:,near,z,240]==255) and not lamps[:,far,z,240].any()
    assert (ASSETS/'Atelier.ibl').stat().st_size==sum((1024>>i)*(512>>i)*4 for i in range(8))
    look=np.fromfile(ASSETS/'Atelier.look',dtype=np.uint8).reshape(32,32,32,4)
    grey=look[np.arange(32),np.arange(32),np.arange(32),:3].astype(int)
    assert grey[0].max()<4 and grey[-1].min()>240 and (np.diff(grey,axis=0)>=0).all()
    assert (look[:,:,:,3]==255).all()
    shadow=np.fromfile(ASSETS/'Atelier.shade',dtype=np.uint8).reshape(len(GRID),256,512)
    assert len({field.tobytes() for field in shadow})==len(GRID)
    for car,field in zip(GRID,shadow):
        assert not np.any(field[[0,-1],:]) and not np.any(field[:,[0,-1]])
        for x,z in [(car.front,790),(1745,744)]:
            for sign in (1,-1):
                i,j=int((x/7040+.5)*512),int((z*sign/3520+.5)*256)
                assert field[j,i]>228, (car.code,'lost tyre shadow',x,z*sign,int(field[j,i]))
    return blocks


def geometry(pieces,block,car=None):
    coords,indices = block
    cursor,count,worst,probes = 0,0,0.,0
    raw = 0
    for part in pieces:
        v,f = part_mesh(part)
        packed = coords[cursor:cursor+len(v)]
        assert np.max(abs(v[:,:3]-packed[:,:3]/8.))<.063, part.name
        assert np.max(abs(v[:,3:6]-packed[:,3:6]/32767.))<.00004
        assert np.array_equal(v[:,6],packed[:,6])
        assert part.group in range(len(GROUPS))
        x = trimesh.Trimesh(vertices=v[:,:3],faces=f)
        assert x.is_volume and x.is_watertight and x.is_winding_consistent, part.name
        q = v[f,:3]
        dot = (np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0])*v[f,3:6].mean(axis=1)).sum(axis=1)
        assert np.all(dot>0), (part.name,dot.min())
        qp = packed[f,:3].astype(np.int64)
        keep = np.any(np.cross(qp[:,1]-qp[:,0],qp[:,2]-qp[:,0]),axis=1)
        match = indices[count:count+keep.sum()]
        assert np.array_equal(f[keep]+cursor,match)
        count += int(keep.sum())
        cursor += len(v)
        raw += len(f)
        if part.kind!='skin':
            continue
        # Independent BSpline evaluation at axial boundaries, crown,
        # perimeter seam and intermediate stations on each loft.
        poles,steps,around = part.data
        shift = offset(car,part.group) if car else 0
        surface = skin_surface(poles,shift)
        strip = sample(part)[0]
        for i in np.linspace(0,len(strip)-1,5,dtype=int):
            for j in np.linspace(0,len(strip[0])-1,7,dtype=int):
                pt = surface.Value(j/around-1,i/steps)
                diff = strip[i,j]-[pt.X()-shift,pt.Z(),-pt.Y()]
                worst=max(worst,float(np.linalg.norm(diff)))
                probes+=1
    assert len(coords)==cursor+(0 if car else 4)
    assert len(indices)==count+(0 if car else 2)
    assert worst<1e-6
    return dict(raw=raw,display=count,maxError=worst,probes=probes)


def open_assembly(file,car):
    """Open the delivered AP214 document as an assembly, including names and surface colours."""
    doc = TDocStd_Document(TCollection_ExtendedString('XmlXCAF'))
    tree = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colours = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    assert reader.ReadFile(str(file))==IFSelect_RetDone
    assert reader.Transfer(doc)

    def name(label):
        text = TDataStd_Name()
        assert label.FindAttribute(TDataStd_Name.GetID_s(),text), (car.code,'unnamed part')
        return text.Get().ToExtString()

    def children(parent=None):
        labels = Sequence_TDF_Label()
        if parent is None:
            tree.GetFreeShapes(labels)
        else:
            assert tree.GetComponents_s(parent,labels), (car.code,name(parent))
        result = {}
        for i in range(1,labels.Length()+1):
            label = labels.Value(i)
            reference = TDF_Label()
            if tree.GetReferredShape_s(label,reference):
                label = reference
            key = name(label)
            assert key not in result, (car.code,'duplicate name',key)
            result[key] = label
        return result

    roots = children()
    assert list(roots)==[f'Paddock - {car.team} {car.code} - exterior study']
    groups = children(next(iter(roots.values())))
    assert groups.keys()==set(GROUPS), (car.code,groups.keys())
    return doc,tree,colours,groups,children


def reimport(file,car,parts):
    doc,tree,colours,groups,children=open_assembly(file,car)
    expected = {key:{} for key in GROUPS}
    numbers = Counter()
    for piece in parts:
        numbers[piece.name]+=1
        title = f'{piece.name} {numbers[piece.name]:02d}'
        expected[GROUPS[piece.group]][title] = colour(car,piece.material)
    def corners(box):
        return np.array([(pt.X(),pt.Y(),pt.Z()) for pt in (box.CornerMin(),box.CornerMax())])

    measured = []
    tyres = {}
    envelope = Bnd_Box()
    for group,items in expected.items():
        labels = children(groups[group])
        assert labels.keys()==items.keys(), (car.code,group,labels.keys() ^ items.keys())
        for key,label in labels.items():
            solids = list(shapes(tree.GetShape_s(label),TopAbs_SOLID))
            assert len(solids)==1, (car.code,group,key)
            volume = check(solids[0])
            box = Bnd_Box()
            # Work on the reimported analytic solid in the STEP assembly's
            # Z-up coordinates. No tessellation tolerance enters this box.
            BRepBndLib.AddOptimal_s(solids[0],box,False,False)
            extents=corners(box)
            assert np.all(extents[1]>extents[0]) and np.isfinite(extents).all()
            envelope.Add(box)
            if key.startswith('Slick '):
                tyres[group]=extents.mean(axis=0)
            actual = Quantity_Color()
            assert colours.GetColor_s(label,XCAFDoc_ColorSurf,actual), (car.code,key)
            assert actual.Distance(items[key])<1e-5, (car.code,key,actual.Distance(items[key]))
            rgb='#'+''.join(f'{round(c*255):02X}' for c in actual.Values(Quantity_TOC_sRGB))
            measured.append((car.code,group,key,rgb,*np.round(extents.ravel(),3),round(volume,4)))
    assert len(measured)==len(parts) and len(tyres)==4
    fl,fr,rl,rr=[tyres[g] for g in GROUPS[8:]]
    assert abs(fl[0]-fr[0])<.01 and abs(rl[0]-rr[0])<.01
    assert abs((rl[0]-fl[0])-car.wheelbase)<.01
    lower,upper = corners(envelope)
    dimensions=(car.team,car.code,len(measured),*np.round(upper-lower,2),
                round(rl[0]-fl[0],2),round(abs(fl[1]-fr[1]),2),round(abs(rl[1]-rr[1]),2))
    return measured,dimensions


def glb(file,car,total):
    blob = file.read_bytes()
    assert struct.unpack_from('<III',blob)==(0x46546C67,2,len(blob))
    length,kind = struct.unpack_from('<I4s',blob,12)
    assert kind==b'JSON'
    doc=json.loads(blob[20:20+length])
    assert len(doc['meshes'])==len(GROUPS)
    assert [m['name'] for m in doc['meshes']]==list(GROUPS)
    variants = 'KHR_materials_variants'
    film = 'KHR_materials_iridescence'
    choices=doc['extensions'][variants]['variants']
    assert len(choices) in (2,5) and len(doc['images'])==2*len(choices)
    mixes=colours(car.id)['mixes'] if len(choices)==5 else []
    assert [v['name'] for v in choices]==[car.special,'Season']+[m['name'] for m in mixes]
    assert [v['extras'] for v in choices[2:]]==[dict(m,livery='season') for m in mixes]
    recipes=[car.finish]*2+[m['recipe'] for m in mixes]
    gloss=[car.gloss]*2+[m['gloss'] for m in mixes]
    assert (film in doc['extensionsUsed'])==any(r in (3,4) for r in recipes)
    assert len(blob)==length+28+doc['buffers'][0]['byteLength']
    used=0
    painted=0
    for m in doc['meshes']:
        for p in m['primitives']:
            used+=doc['accessors'][p['indices']]['count']//3
            if variants not in p.get('extensions',{}):
                continue
            mappings = p['extensions'][variants]['mappings']
            assert [mapping['variants'] for mapping in mappings]==[[i] for i in range(len(choices))]
            assert mappings[0]['material']==p['material']
            for mode,mapping in enumerate(mappings):
                mat=doc['materials'][mapping['material']]
                pbr=mat['pbrMetallicRoughness']
                assert pbr['baseColorTexture']['index']==mode*2
                assert pbr['metallicRoughnessTexture']['index']==mode*2+1
                coat=mat['extensions']['KHR_materials_clearcoat']
                assert coat['clearcoatFactor']==(.24 if recipes[mode]==1 else .86)
                assert abs(coat['clearcoatRoughnessFactor']-(.064+.27*(1-gloss[mode]/100)))<1e-6
                assert (film in mat['extensions'])==(recipes[mode] in (3,4))
                if recipes[mode] in (3,4):
                    assert mat['extensions'][film]['iridescenceTexture']['index']==mode*2+1
            painted+=1
    assert painted>0
    assert used==total,(file,used,total)
    pigments=set()
    for i,image in enumerate(doc['images']):
        assert doc['textures'][i]['source']==i
        view=doc['bufferViews'][image['bufferView']]
        pos=length+28+view['byteOffset']
        png=blob[pos:pos+view['byteLength']]
        assert png[:8]==b'\x89PNG\r\n\x1a\n'
        assert struct.unpack_from('>II',png,16)==(4096,4096)
        if i%2==0:
            pigments.add(hashlib.sha256(png).hexdigest())
    assert len(pigments)==len(choices), 'Missing paint or livery variant'
    return len(choices)


def harness_check(parts):
    """Catch a shoulder strap disappearing through the curved backrest.

    Compare Y with the highest seat point across its full width at each X.
    This conservative vertical measurement excludes the intentional lap and
    lower anchorage intersections. It is not a manufacturing clearance.
    """
    seat=next(p for p in parts if p.name=='Seat')
    counts=Counter(p.name for p in parts)
    expected={'Shoulder belt':2,'Belt binding':4,'Lap belt':2,'Lower belt':2,
              'Harness adjuster':4,'Adjuster cheek':4}
    for name,count in expected.items():
        assert counts[name]==count, (name,counts[name])
    report={'sharedBy':len(GRID),'parts':expected,'minimumVerticalGapMM':{}}
    for density in ('display','dense'):
        def points(piece):
            if density=='dense':
                piece=Piece(piece.name,piece.group,piece.material,piece.kind,(piece.data[0],96,5))
            return sample(piece)[0]
        rows=points(seat)
        xx,yy=rows[:,0,0],rows[:,:,1].max(axis=1)
        assert np.all(np.diff(xx)>0)
        gaps={}
        for p in parts:
            if p.name not in ('Shoulder belt','Belt binding'):
                continue
            xyz=points(p).reshape(-1,3)
            assert xx.min()<=xyz[:,0].min() and xyz[:,0].max()<=xx.max()
            gap=float(np.min(xyz[:,1]-np.interp(xyz[:,0],xx,yy)))
            assert gap>1., (density,p.name,gap)
            gaps.setdefault(p.name,[]).append(round(gap,4))
        report['minimumVerticalGapMM'][density]=gaps
    return report


def validate(folder,with_step,with_glb):
    blocks=read_mesh()
    manifest=json.loads((ASSETS/'Atelier.json').read_text(encoding='utf8'))
    assert [m['id'] for m in manifest]==[car.id for car in GRID]
    common=shared()
    harness=harness_check(common)
    common_data=geometry(common,blocks[0])
    rows=[]
    parts_table,dimensions_table=[],[]
    for i,car in enumerate(GRID):
        parts=specific(car)
        ident=car.code.replace(' ','-')
        own=geometry(parts,blocks[i+1],car)
        groups={p.group for p in parts+common}
        assert groups==set(range(len(GROUPS)))
        solids=len(parts)+len(common)
        named=0
        if with_step:
            records,dimensions=reimport(folder/'STEP'/(ident+'.step'),car,common+parts)
            named=len(records)
            parts_table.extend(records)
            dimensions_table.append(dimensions)
        variants=glb(folder/'GLB'/(ident+'.glb'),car,own['raw']+common_data['raw']) if with_glb else 0
        summary=dict(model=car.code,solids=solids,displayTriangles=common_data['display']+own['display'],
                     sourceTriangles=common_data['raw']+own['raw'],samplePoints=own['probes']+common_data['probes'],
                     maxDeviationMM=max(own['maxError'],common_data['maxError']),stepReimport=with_step,
                     stepNamedAndColouredSolids=named,glbRead=with_glb,glbVariants=variants)
        rows.append(summary)
        print(summary,flush=True)
    if folder:
        (folder/'Checks').mkdir(exist_ok=True)
        (folder/'Checks'/'Geometry.json').write_text(json.dumps(rows,indent=2),encoding='utf8')
        (folder/'Checks'/'Harness.json').write_text(json.dumps(harness,indent=2),encoding='utf8')
        if with_step:
            for target,headers,table in [
                    ('Parts.csv',['车型','装配组','STEP 零件名','零件颜色 sRGB',
                                  'X 最小 mm','Y 最小 mm','Z 最小 mm','X 最大 mm','Y 最大 mm',
                                  'Z 最大 mm','单件几何体积 mm³'],parts_table),
                    ('Models.csv',['车队','车型','实体数','模型总长 mm','模型总宽 mm','模型总高 mm',
                                   '模型轴距 mm','模型前轮距 mm','模型后轮距 mm'],dimensions_table)]:
                with (folder/'Checks'/target).open('w',encoding='utf-8-sig',newline='') as stream:
                    export=csv.writer(stream)
                    export.writerow(headers)
                    export.writerows(table)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder',type=Path,nargs='?')
    parser.add_argument('--step',action='store_true')
    parser.add_argument('--glb',action='store_true')
    opts=parser.parse_args()
    if (opts.step or opts.glb) and not opts.folder:
        parser.error('Supply the export folder for STEP/GLB round trips')
    validate(opts.folder,opts.step,opts.glb)
