"""Create the transferable desktop edition. Only publish explicit local outputs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED
from comparison import KEYS

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ASSETS = REPO/'Paddock/Resources'


def package(folder, hdr, evidence):
    members = {}
    def add(file, archive_name=None):
        assert file.is_file() and file.stat().st_size>0, file
        name = archive_name or file.relative_to(folder).as_posix()
        assert not name.startswith('/') and '..' not in name.split('/')
        assert name not in members, name
        members[name] = file

    for name in ('Index.html','Paddock-Atelier.html','Grid-2026.png','README.md',
                 'GLB/Validation.json','STEP/Grid.json','Checks/Geometry.json','Checks/Blender.json',
                 'Checks/Parts.csv','Checks/Models.csv'):
        add(folder/name)
    cars = json.loads((ASSETS/'Atelier.json').read_text(encoding='utf-8'))
    for car in cars:
        name = car['code'].replace(' ','-')
        add(folder/'STEP'/(name+'.step'))
        add(folder/'GLB'/(name+'.glb'))
        add(folder/'Studio'/(name+'-hero.blend'))
        for view in ['hero','cockpit','front']:
            add(folder/'Studio'/(name+'-'+view+'.png'))
    for view in ['front','cockpit']:
        add(folder/'Studio'/('W17-'+view+'.blend'))
    for view in ['wing','wheel','side']:
        for extension in ('.png','.blend'):
            add(folder/'Studio/Details'/('W17-'+view+extension))
    for key in KEYS:
        add(folder/'Finishes'/(key+'.png'))
        add(folder/'Finishes'/(key+'.glb'))
    add(folder/'Finishes/Validation.json')
    for file in sorted((folder/'Checks').glob('*.png')):
        if file.name.startswith(('Index-','Viewer-','Stills-','Live-')):
            add(file)
    if evidence:
        native=folder/evidence
        assert native.parent==folder and native.name.startswith('iOS-')
        evidence_files=sorted(native.glob('*.png'))
        assert len(evidence_files)>5
        for file in evidence_files:
            add(file)
    # Leave the Xcode project in version control. Preserve the folder layout
    # needed to rebuild the CAD data, lighting, shaders and offline renderer.
    source_files = [s for s in HERE.iterdir() if s.is_file()
                    and s.suffix in ('.py','.cjs','.js','.html','.glsl','.txt','.md')]
    source_files += [REPO/'docs/frontend/ATELIER.md',REPO/'Paddock/UI/Atelier.metal',
                     ASSETS/'Atelier.json',ASSETS/'Insignia.png',ASSETS/'Atelier.mesh',
                     ASSETS/'Atelier.ibl',ASSETS/'Atelier.shade']
    source_files.extend((ASSETS/'AtelierStills').glob('*.jpg'))
    for file in sorted(source_files):
        add(file,'Source/'+file.relative_to(REPO).as_posix())
    assert sha256(hdr.read_bytes()).hexdigest()=='30933d55e45f0795daf49f3cbefbe0e5ebcb821ee04fb0a2818c02ffc3938817'
    add(hdr,'Source/studio_small_03_1k.hdr')

    sums = []
    output = folder/'Paddock-Atelier-2026.zip'
    with ZipFile(output,'w',allowZip64=True) as z:
        for name,file in sorted(members.items()):
            digest = sha256(file.read_bytes()).hexdigest()
            sums.append(digest+'  '+name)
            codec = ZIP_STORED if file.suffix in ('.png','.jpg','.blend') else ZIP_DEFLATED
            z.write(file,name,compress_type=codec,compresslevel=5)
        z.writestr('SHA256SUMS.txt','\n'.join(sums)+'\n')
    with ZipFile(output) as z:
        assert z.testzip() is None
        for line in z.read('SHA256SUMS.txt').decode().splitlines():
            digest,name = line.split('  ',1)
            assert sha256(z.read(name)).hexdigest()==digest, name
        print(len(z.namelist()),'verified entries')
    with output.open('rb') as f:
        digest = sha256()
        for chunk in iter(lambda:f.read(1<<22),b''):
            digest.update(chunk)
    output.with_suffix('.zip.sha256').write_text(digest.hexdigest()+'  '+output.name+'\n',encoding='ascii')
    print(output,output.stat().st_size,digest.hexdigest())


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--hdri',required=True,type=Path)
    parser.add_argument('--evidence')
    opt=parser.parse_args()
    package(opt.folder.resolve(),opt.hdri,opt.evidence)
