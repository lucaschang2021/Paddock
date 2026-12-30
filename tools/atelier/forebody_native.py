"""Check native Track, the installed service kits and on-GPU return paths.

Read the immutable kit specifications in place, never write to the original
Track/Checks directory. This checker is for an unpacked development tree.
"""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import os
os.environ.setdefault('ATELIER_SERIES','track')
from edition import ASSETS,TRACK
from verify_track_package import check_drive_variant,TOOLS,ASSETS as SRC


HERE=Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Proof:
    def __init__(self,root,basis,buffers=ASSETS):
        self.buffers=buffers
        self.root=root
        self.basis=basis

    def path(self,name):
        assert '/' in name and '..' not in name
        if name.startswith(TOOLS):base=HERE
        elif name.startswith(SRC):base=self.buffers
        else:
            assert name.startswith('Track/Checks/')
            original=name.split('/')[-1] in ('AMR26-Vents.json','R26-Bahrain.json')
            base=(self.basis if original else self.root)/'Checks'
        return base/name.split('/')[-1]

    def read(self,name):
        return self.path(name).read_bytes()

    def match(self,name,expected):
        assert digest(self.path(name))==expected,name

    def data(self,name):
        return json.loads(self.read(name))


def check(root,basis,*,stage=None):
    assert TRACK and __debug__
    dest=stage if stage is not None else root
    buffers=stage/'pack' if stage is not None else ASSETS
    pack=Proof(dest,basis,buffers)
    for slot in (4,9):
        check_drive_variant(pack,slot)
    shots={}
    for name in ('Rays','AMR26-Returns','R26-Returns'):
        row=pack.data('Track/Checks/'+name+'.json')
        assert row['reference']=='Embree' and row['cameraViews']==[0,4,5,11,12]
        for key,file in [('assembly','ray.js'),('shader','ray.glsl'),('shading','secondary.glsl')]:
            pack.match(TOOLS+file,row[key])
        if name=='Rays':
            for ext,ident in [('mesh','geometry'),('rays','trees'),('light','light')]:
                pack.match(SRC+'Atelier.'+ext,row[ident])
            assert len(row['results'])==11
        for q in row['results']:
            assert all(q[k]==0 for k in ('wrong','missing','extra','overflow','tag')) and q['maxErrorMM']<1.
            assert q['count']>10000 and q['hit']>4000
        shots[name]=dict(occupied=row['occupied'],reflected=row['secondaryHits'],
                         maximumMM=max(q['maxErrorMM']for q in row['results']))
    survey=json.loads((root/'Oblique.json').read_bytes())['mesh']
    mounted=os.environ.get('ATELIER_DRIVE_PASS')=='installed'
    if mounted:
        manifest=dest/'Checks'/'DriveInstalled.json'
        live=json.loads(manifest.read_bytes())
        assert live['survey']==survey and len(live['cars'])==11
        if os.environ.get('ATELIER_BODY_PASS')=='surface':assert live['surface']
        for filename,value in live['sources'].items():
            pack.match(TOOLS+filename,value)
        for name,row in live['cars'].items():
            for k,stamp in row['steps'].items():
                assert stamp==digest(root/'Checks'/(name+'-'+k+'.json'))
        for code,file in [('AMR26','AMR26.fit'),('R26','Atelier.fit')]:
            pack.match(SRC+file,live['kits'][code]['archive'])
        pack.match(SRC+'Atelier.mesh',live['mesh'])
    else:pack.match(SRC+'Atelier.mesh',survey)
    names=['Atelier.'+k for k in ('mesh','light','field','wet','shade','rays','coat','fit')]+['AMR26.fit']
    files={k:((ASSETS if k=='Atelier.coat' else buffers)/k) for k in names}
    data=dict(bindings={k:digest(path)for k,path in files.items()},rays=shots,
              metal=digest(ASSETS.parents[1]/'UI'/'Atelier.metal'))
    assert all(path.stat().st_size<100*1024**2 for path in files.values())
    if mounted:
        data['installed']=digest(manifest)
        if live['cars']['VF-26'].get('ductSpans'):
            from forebody_throat_delta import verify as delta
            from forebody_sakhir_check import checked,ROWS
            if 'Span' in live['cars']['SF-26']['steps']:
                from forebody_roll_delta import verify as validate_roll
                change=validate_roll(root,dest,live,data['bindings']['Atelier.mesh'])
                data['roll']=digest(dest/'Checks/RollDelta.json')
                data['vanes']=digest(root/'Checks/VaneDelta.json')
                data['chin']=digest(root/'Checks/ChinDelta.json')
                data['radio']=digest(root/'Checks/RadioDelta.json')
                data['inlet']=digest(root/'Checks/DuctDelta.json')
            elif 'Vanes' in live['cars']['SF-26']['steps']:
                from forebody_vane_delta import verify as validate_vanes
                change=validate_vanes(root,dest,live,data['bindings']['Atelier.mesh'])
                data['vanes']=digest(dest/'Checks/VaneDelta.json')
                data['chin']=digest(root/'Checks/ChinDelta.json')
                data['radio']=digest(root/'Checks/RadioDelta.json')
                data['inlet']=digest(root/'Checks/DuctDelta.json')
            elif 'Chin' in live['cars']['A526']['steps']:
                from forebody_chin_delta import verify as validate_chin
                change=validate_chin(root,dest,live,data['bindings']['Atelier.mesh'])
                data['chin']=digest(dest/'Checks/ChinDelta.json')
                data['radio']=digest(root/'Checks/RadioDelta.json')
                data['inlet']=digest(root/'Checks/DuctDelta.json')
            elif live['cars']['R26'].get('radioSpans'):
                from forebody_radio_delta import verify as validate_radio
                change=validate_radio(root,dest,live,data['bindings']['Atelier.mesh'])
                data['radio']=digest(dest/'Checks/RadioDelta.json')
                data['inlet']=digest(root/'Checks/DuctDelta.json')
            else:
                change=delta(dest,live,data['bindings']['Atelier.mesh'])
                data['inlet']=digest(dest/'Checks/DuctDelta.json')
            assert change['previous']==json.loads((root/'Checks/BoardDelta.json').read_bytes())['current']
            data['airboxes']={}
            for code in ROWS:
                report=checked(code,root,dest,buffers,live)
                data['bindings'][code+'.fit']=report['archive']
                data['airboxes'][code]=report
                shots[code+'-Change']=dict(occupied=report['occupied'],reflected=report['reflected'],
                                           maximumMM=report['maximumMM'])
    print(shots,flush=True)
    dst=dest/'Native.json'
    tmp=dst.with_suffix('.pending')
    assert dest.is_dir() and not dst.is_symlink() and not tmp.is_symlink()
    tmp.write_text(json.dumps(data,indent=1)+'\n',encoding='utf8')
    tmp.replace(dst)


if __name__=='__main__':
    ap=ArgumentParser(description=__doc__)
    ap.add_argument('root',type=Path)
    ap.add_argument('basis',type=Path)
    ap.add_argument('--stage',type=Path,help='Use pack and Checks inside this directory')
    opt=ap.parse_args()
    check(opt.root,opt.basis,stage=opt.stage)
