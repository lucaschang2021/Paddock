"""Create the transferable desktop edition. Only publish explicit local outputs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from shutil import copyfile
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED
from comparison import KEYS

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ASSETS = REPO/'Paddock/Resources'


def sources(hdr):
    # Keep paths relative so a relocated Source tree still builds.
    files = [s for s in HERE.iterdir() if s.is_file()
             and s.suffix in ('.py','.cjs','.js','.html','.glsl','.txt','.md','.cmd')]
    files += [REPO/'docs/frontend/ATELIER.md',REPO/'Paddock/UI/Atelier.metal',
              ASSETS/'Atelier.json',ASSETS/'Insignia.png',ASSETS/'Atelier.mesh',
              ASSETS/'Atelier.ibl',ASSETS/'Atelier.shade',ASSETS/'Atelier.light',ASSETS/'Atelier.look',ASSETS/'Atelier.field',ASSETS/'Atelier.wet']
    files.extend((ASSETS/'AtelierStills').glob('*.jpg'))
    movie=ASSETS/'AtelierStills/W17-motion.mp4'
    if movie.is_file():
        files.append(movie)
    for file in sorted(files):
        yield file,'Source/'+file.relative_to(REPO).as_posix()
    assert sha256(hdr.read_bytes()).hexdigest()=='30933d55e45f0795daf49f3cbefbe0e5ebcb821ee04fb0a2818c02ffc3938817'
    yield hdr,'Source/studio_small_03_1k.hdr'


def install(folder,hdr):
    for src,relative in sources(hdr):
        target=folder/relative
        if target.resolve()!=src.resolve():
            target.parent.mkdir(parents=True,exist_ok=True)
            copyfile(src,target)
    script=(HERE/'launch.cmd').read_text(encoding='ascii')
    (folder/'Paddock-Cycles.cmd').write_text(script,encoding='ascii',newline='\r\n')


def package(folder, hdr, evidence):
    members = {}
    def add(file, archive_name=None):
        assert file.is_file() and file.stat().st_size>0, file
        name = archive_name or file.relative_to(folder).as_posix()
        assert not name.startswith('/') and '..' not in name.split('/')
        assert name not in members, name
        members[name] = file

    for name in ('Index.html','Paddock-Atelier.html','Grid-2026.png','Team-Details.png','README.md',
                 'Paints.html','Team-Paints.png','W17-Finishes.png','Checks/Paints.csv','Checks/Mixes.json',
                 'Sections.html','Checks/Sections.csv','Checks/Sections.json',
                 'GLB/Validation.json','STEP/Grid.json','Checks/Geometry.json','Checks/Blender.json',
                 'Checks/Parts.csv','Checks/Models.csv','Checks/Harness.json','Checks/Reflections.json',
                 'Checks/Film.json','Checks/Appearance.json'):
        add(folder/name)
    alignment=json.loads((folder/'Checks/Appearance.json').read_text(encoding='utf-8'))
    assert alignment['viewer']==sha256((folder/'Paddock-Atelier.html').read_bytes()).hexdigest()
    assert alignment['feature']['count']==11 and alignment['paint']['count']==33
    cars = json.loads((ASSETS/'Atelier.json').read_text(encoding='utf-8'))
    geometry=json.loads((folder/'Checks/Geometry.json').read_text(encoding='utf-8'))
    scenes=json.loads((folder/'Checks/Blender.json').read_text(encoding='utf-8'))
    mixes=json.loads((folder/'Checks/Mixes.json').read_text(encoding='utf-8'))
    assert [r['model'] for r in geometry]==[c['code'] for c in cars]
    assert all(r['glbVariants']==5 and r['stepNamedAndColouredSolids']==r['solids'] for r in geometry)
    frames={(m['team'],m['number']):m for m in mixes}
    assert len(mixes)==len(frames)==len({m['png'] for m in mixes})==len(cars)*3
    assert len({m['jpg'] for m in mixes})==len(cars)*3
    assert all(m['lens']==mixes[0]['lens'] and m['livery']=='season' for m in mixes)
    profiles=json.loads((folder/'Checks/Sections.json').read_text(encoding='utf-8'))
    assert profiles['curves']==715 and profiles['comparisons']==69355
    assert len(profiles['models'])==len(cars)
    for car,profile in zip(cars,profiles['models']):
        name = car['code'].replace(' ','-')
        assert profile['code']==car['code']
        assert profile['dxf']=='DXF/'+name+'-left.dxf' and profile['step']=='STEP/'+name+'.step'
        assert profile['dxfHash']==sha256((folder/profile['dxf']).read_bytes()).hexdigest()
        assert profile['sha256']==sha256((folder/profile['step']).read_bytes()).hexdigest()
        add(folder/profile['dxf'])
        add(folder/'STEP'/(name+'.step'))
        add(folder/'GLB'/(name+'.glb'))
        source_digest=sha256((folder/'GLB'/(name+'.glb')).read_bytes()).hexdigest()
        for index,paint in enumerate(car['mixes'],1):
            frame=frames[car['id'],index]
            assert frame['paint']==paint and frame['model']==name and frame['glb']==source_digest
            assert (frame['width'],frame['height'])==(2560,1600) and frame['samples']>=96
            assert frame['renderer']=='Cycles'
            key=f'{name}-mix{index}'
            image=folder/'Paints'/(key+'.png')
            still=ASSETS/'AtelierStills'/(key+'.jpg')
            assert frame['png']==sha256(image.read_bytes()).hexdigest(),image
            assert frame['jpg']==sha256(still.read_bytes()).hexdigest(),still
            add(image)
        add(folder/'Studio'/(name+'-hero.blend'))
        add(folder/'Studio'/(name+'-feature.blend'))
        for view in ['hero','cockpit','front','feature']:
            add(folder/'Studio'/(name+'-'+view+'.png'))
    for view in ['front','cockpit']:
        add(folder/'Studio'/('W17-'+view+'.blend'))
        for ext in ['.png','.blend']:
            add(folder/'Studio/Optics'/('W17-'+view+ext))
    movie=folder/'Studio/W17-motion.mp4'
    assert movie.read_bytes()==(ASSETS/'AtelierStills'/movie.name).read_bytes()
    add(movie)
    for view in ['wing','wheel','side']:
        for extension in ('.png','.blend'):
            add(folder/'Studio/Details'/('W17-'+view+extension))
    for key in KEYS:
        add(folder/'Finishes'/(key+'.png'))
        add(folder/'Finishes'/(key+'.glb'))
        add(folder/'Studio/Finishes'/key/'W17-paint.blend')
    add(folder/'Finishes/Validation.json')
    studio={key for key in members if key.startswith('Studio/') and key.endswith('.blend')}
    assert len(studio)==len(scenes) and studio=={'Studio/'+s['file'] for s in scenes}
    for scene in scenes:
        file=members['Studio/'+scene['file']]
        assert scene['microfinish'] and scene['sha256']==sha256(file.read_bytes()).hexdigest(),file
        code=file.stem.rpartition('-')[0]
        assert scene['triangles']==next(r['sourceTriangles'] for r in geometry if r['model'].replace(' ','-')==code)
    # Private user captures and their preferences must stay outside the
    # distribution. Copy only the explicit, verified examples.
    report=folder/'Checks/Cameras.json'
    if report.is_file():
        add(report)
        captures=json.loads(report.read_text(encoding='utf-8'))['captures']
        if captures:
            validation=folder/'Checks/CaptureValidation.json'
            checks=json.loads(validation.read_text(encoding='utf-8'))
            assert set(checks)=={f"Renders/{c['folder']}/{c['stem']}.glb" for c in captures}
            assert all(v['issues'][k]==0 for v in checks.values() for k in ('numErrors','numWarnings'))
            add(validation)
        for row in captures:
            parent=folder/'Renders'/row['folder']
            assert parent.resolve().parent==(folder/'Renders').resolve()
            assert row['stem'] in {c['code'].replace(' ','-') for c in cars}
            blend=parent/(row['stem']+'-custom.blend')
            assert row['scene']['microfinish'] and row['scene']['sha256']==sha256(blend.read_bytes()).hexdigest()
            assert row['scene']['triangles']==next(r['sourceTriangles'] for r in geometry
                                                   if r['model'].replace(' ','-')==row['stem'])
            wet=alignment.get('wetFloor',{})
            if row['folder']==wet.get('camera'):
                assert wet['reference']==sha256((parent/'W17-custom.png').read_bytes()).hexdigest()
            for ext in ['.glb','-custom.png','-custom.blend']:
                add(parent/(row['stem']+ext))
            add(parent/'camera.json')
    for file in sorted((folder/'Checks').glob('*.png')):
        if file.name.startswith(('Index-','Viewer-','Stills-','Live-','Cycles-')):
            add(file)
    if evidence:
        native=folder/evidence
        assert native.parent==folder and native.name.startswith('iOS-')
        evidence_files=sorted(native.glob('*.png'))
        assert len(evidence_files)>5
        for file in evidence_files:
            add(file)
    for file,name in sources(hdr):
        add(file,name)

    # An interruption during compression or CRC verification must not
    # leave a half-written public archive over the previous delivery.
    with TemporaryDirectory(dir=folder) as stage:
        pending = Path(stage)/'Paddock-Atelier-2026.zip'
        digest = write_archive(pending,members)
        output = pending.replace(folder/pending.name)
        pending.with_suffix('.zip.sha256').replace(output.with_suffix('.zip.sha256'))
        print(output,output.stat().st_size,digest)


def write_archive(output,members):
    sums = []
    with ZipFile(output,'w',allowZip64=True) as z:
        for name,file in sorted(members.items()):
            digest = sha256(file.read_bytes()).hexdigest()
            sums.append(digest+'  '+name)
            codec = ZIP_STORED if file.suffix in ('.png','.jpg','.blend','.mp4') else ZIP_DEFLATED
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
    return digest.hexdigest()


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--hdri',required=True,type=Path)
    parser.add_argument('--evidence')
    parser.add_argument('--install',action='store_true',help='Copy desktop sources and launcher instead of packaging')
    opt=parser.parse_args()
    if opt.install:
        install(opt.folder.resolve(),opt.hdri)
    else:
        package(opt.folder.resolve(),opt.hdri,opt.evidence)
