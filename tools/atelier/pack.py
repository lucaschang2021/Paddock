"""Create the transferable desktop edition. Only publish explicit local outputs."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from shutil import copyfile
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import contextmanager
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED
from comparison import KEYS
from sweep_spec import cases

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ASSETS = REPO/'Paddock/Resources'


def sources(hdr, road=None):
    # Keep paths relative so a relocated Source tree still builds.
    files = [s for s in HERE.iterdir() if s.is_file()
             and s.suffix in ('.py','.cjs','.js','.html','.glsl','.txt','.md','.cmd')]
    files += [REPO/'docs/frontend/ATELIER.md',REPO/'Paddock/UI/Atelier.metal',
              ASSETS/'Atelier.json',ASSETS/'Insignia.png',ASSETS/'Atelier.mesh',
              ASSETS/'Atelier.ibl',ASSETS/'Atelier.shade',ASSETS/'Atelier.light',ASSETS/'Atelier.look',ASSETS/'Atelier.field',ASSETS/'Atelier.wet',ASSETS/'Atelier.coat',ASSETS/'Atelier.rays']
    files.extend((ASSETS/'AtelierStills').glob('*.jpg'))
    files.extend((ASSETS/'AtelierStills').glob('*-light.mp4'))
    movie=ASSETS/'AtelierStills/W17-motion.mp4'
    if movie.is_file():
        files.append(movie)
    for file in sorted(files):
        yield file,'Source/'+file.relative_to(REPO).as_posix()
    assert sha256(hdr.read_bytes()).hexdigest()=='30933d55e45f0795daf49f3cbefbe0e5ebcb821ee04fb0a2818c02ffc3938817'
    yield hdr,'Source/studio_small_03_1k.hdr'
    if road is not None:
        import pack_track
        yield from pack_track.sources(REPO,road)


LINKED_TYPES = frozenset({
    '.mesh','.ibl','.shade','.light','.look','.field','.wet','.coat','.rays',
    '.png','.jpg','.jpeg','.webp','.mp4','.hdr','.exr','.glb','.blend','.step'
})


def install_entry(src,target,link_assets):
    """Install generated data once on a shared volume. Never truncate an
    existing link to another source or follow a link outside the destination.
    Source code and manifests remain independent editable files.
    """
    if target.is_symlink():
        raise ValueError('Unexpected symbolic link '+str(target))
    if target.exists() and target.samefile(src):
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    pending=target.with_name('.'+target.name+'.install')
    if link_assets and src.suffix.lower() in LINKED_TYPES:
        # Fails explicitly on an unsupported filesystem or a second volume.
        pending.hardlink_to(src)
    else:
        with pending.open('xb'):
            pass
    try:
        if not pending.samefile(src):
            copyfile(src,pending)
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)


def install(folder,hdr,road=None,link_assets=False):
    files=list(sources(hdr,road))
    if road is not None:
        from verify_track_package import verify_files
        verify_files({key:path for path,key in files},sources_only=True)
    for src,relative in files:
        target=folder/relative
        if not target.resolve().is_relative_to(folder.resolve()):
            raise ValueError('Installation escaped the destination '+relative)
        install_entry(src,target,link_assets)
    if road is not None:
        from pack_track import launchers
        for _,name in launchers(folder,HERE):
            print('Installed',name)
    else:
        script=(HERE/'launch.cmd').read_text(encoding='ascii')
        (folder/'Paddock-Cycles.cmd').write_text(script,encoding='ascii',newline='\r\n')


@contextmanager
def package_space(folder,stage):
    if stage is None:
        with TemporaryDirectory(dir=folder) as tmp:
            yield Path(tmp)
        return
    stage=stage.absolute()
    stage.mkdir(parents=True,exist_ok=True)
    if stage.resolve()!=stage or stage.is_symlink() or any(stage.iterdir()):
        raise ValueError('Packaging requires an empty dedicated directory')
    if stage.stat().st_dev!=folder.stat().st_dev:
        raise ValueError('Use the destination drive for atomic archive replacement')
    try:
        yield stage
    finally:
        for name in ('Paddock-Track.cmd','Paddock-Cycles.cmd',
                     'Paddock-Atelier-2026.zip','Paddock-Atelier-2026.zip.sha256'):
            f=stage/name
            if f.is_file() and not f.is_symlink():f.unlink()


def package(folder, hdr, evidence, road=None, stage=None):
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
                 'Checks/Rays.json','Inspection.html','Checks/Sweeps.json','Checks/Film.json','Checks/Coating.json','Checks/Appearance.json'):
        add(folder/name)
    film=json.loads((folder/'Checks/Coating.json').read_text(encoding='utf-8'))
    assert film['sha256']==sha256((ASSETS/'Atelier.coat').read_bytes()).hexdigest()
    assert film['size']==[64,257,5] and len(film['layers'])==10 and film['maxUnitResponse']<=1.001
    assert len(film['holdoutResponse'])==4
    assert len(film['unpainted']['tests'])==12 and film['unpainted']['holdoutProfiles']==13
    assert all(row['p99']<.01 for row in film['unpainted']['tests'])
    assert all(row[channel]['p99']<.02 for row in film['holdoutResponse'] for channel in ('glossy','diffuse','total'))
    alignment=json.loads((folder/'Checks/Appearance.json').read_text(encoding='utf-8'))
    assert alignment['viewer']==sha256((folder/'Paddock-Atelier.html').read_bytes()).hexdigest()
    assert alignment['feature']['count']==11 and alignment['paint']['count']==33
    assert alignment['paint']['meanErrorOnDryGround']<10
    cars = json.loads((ASSETS/'Atelier.json').read_text(encoding='utf-8'))
    paths=json.loads((folder/'Checks/Rays.json').read_text(encoding='utf-8'))
    assert paths['geometry']==sha256((ASSETS/'Atelier.mesh').read_bytes()).hexdigest()
    assert paths['trees']==sha256((ASSETS/'Atelier.rays').read_bytes()).hexdigest()
    assert paths['shader']==sha256((HERE/'ray.glsl').read_bytes()).hexdigest()
    assert paths['assembly']==sha256((HERE/'ray.js').read_bytes()).hexdigest()
    assert paths['shading']==sha256((HERE/'secondary.glsl').read_bytes()).hexdigest()
    assert paths['light']==sha256((ASSETS/'Atelier.light').read_bytes()).hexdigest()
    for row in paths['results']:
        attrs=row['returnedSurface']
        assert attrs['positionMM']['mean']<.05 and attrs['positionMM']['max']<1
        assert attrs['normalDifference']['max']<.01 and attrs['visibility']['max']<.003 and attrs['light']['max']<.01
    assert paths['cameraViews']==[0,4,5,11,12] and paths['reference']=='Embree'
    assert paths['occupied']>350000 and paths['secondaryHits']>130000
    assert [ray['code'] for ray in paths['results']]==[c['code'] for c in cars]
    assert all(r['maxErrorMM']<1 and all(r[k]==0 for k in ('tag','overflow','wrong','missing','extra'))
               for r in paths['results'])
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
    scans=json.loads((folder/'Checks/Sweeps.json').read_text(encoding='utf-8'))
    assert scans['totalFrames']==2397 and scans['frameCount']==141 and scans['fps']==30
    assert (scans['startMetres'],scans['endMetres'],scans['stepMetres'])==(-3.5,3.5,.05)
    assert len({row['video'] for row in scans['movies']})==len(scans['movies'])==17
    for (name,original),row in zip(cases(folder),scans['movies'],strict=True):
        assert row['name']==name and row['source']==sha256(original.read_bytes()).hexdigest()
        assert row['maxPositionErrorMetres']<1.e-5 and row['minRGBPSNR']>=32.
        for ext,key in [('mp4','video'),('blend','project')]:
            file=folder/'Sweeps'/(name+'.'+ext)
            assert row[key]==sha256(file.read_bytes()).hexdigest(),file
            add(file)
        if name not in KEYS:
            clip=ASSETS/'AtelierStills'/(name+'-light.mp4')
            assert sha256(clip.read_bytes()).hexdigest()==row['video'],clip
    assert len(list((ASSETS/'AtelierStills').glob('*-light.mp4')))==11
    optical=alignment['inspection']
    assert optical['count']==85 and len(optical['models'])==17
    for key,entry in zip(KEYS,alignment['finishes']['frames'],strict=True):
        assert key==entry['name']
        assert entry['source']==sha256((folder/'Finishes'/(key+'.png')).read_bytes()).hexdigest()
    for proof,clip in zip(optical['models'],scans['movies'],strict=True):
        assert proof['model']==clip['name'] and proof['source']==clip['video']
        assert proof['highlightPixels']>0 and proof['responseCosine']>0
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
        if file.name.startswith(('Index-','Viewer-','Stills-','Live-','Cycles-','Inspection-','Sweep-')):
            add(file)
    if evidence:
        native=folder/evidence
        assert native.parent==folder and native.name.startswith('iOS-')
        evidence_files=sorted(native.glob('*.png'))
        assert len(evidence_files)>5
        for file in evidence_files:
            add(file)
    for file,name in sources(hdr,road):
        add(file,name)

    # An interruption during compression or CRC verification must not
    # leave a half-written public archive over the previous delivery.
    with package_space(folder,stage) as stage:
        if road is not None:
            import pack_track as track
            from verify_track_package import verify_files
            cars=track.cars_by_stem(json.loads(members[track.ASSETS+'Atelier.json'].read_bytes()))
            movies=any(name.startswith(track.STILLS) and name.endswith('-light.mp4') for name in members)
            for file,name in track.outputs(folder,cars,movies):
                add(file,name)
            for file,name in track.launchers(Path(stage),HERE):
                add(file,name)
            verify_files(members)
        pending = Path(stage)/'Paddock-Atelier-2026.zip'
        digest = write_archive(pending,members)
        output = pending.replace(folder/pending.name)
        pending.with_suffix('.zip.sha256').replace(output.with_suffix('.zip.sha256'))
        print(output,output.stat().st_size,digest)


def stream_digest(stream):
    result = sha256()
    for chunk in iter(lambda:stream.read(1<<22),b''):
        result.update(chunk)
    return result.hexdigest()


def write_archive(output,members):
    sums = []
    with ZipFile(output,'w',allowZip64=True) as z:
        for name,file in sorted(members.items()):
            with file.open('rb') as stream:
                digest = stream_digest(stream)
            sums.append(digest+'  '+name)
            codec = ZIP_STORED if file.suffix in ('.png','.jpg','.blend','.mp4') else ZIP_DEFLATED
            z.write(file,name,compress_type=codec,compresslevel=5)
        z.writestr('SHA256SUMS.txt','\n'.join(sums)+'\n')
    with ZipFile(output) as z:
        # Reading every ZipExtFile to EOF checks its CRC as well as its SHA.
        if len(z.infolist()) != len(members)+1 or z.read('SHA256SUMS.txt').decode().splitlines() != sums:
            raise ValueError('Archive inventory mismatch')
        for line in sums:
            digest,name = line.split('  ',1)
            with z.open(name) as stream:
                if stream_digest(stream) != digest:
                    raise ValueError('Archive member changed '+name)
        print(len(z.namelist()),'verified entries')
    with output.open('rb') as f:
        digest = stream_digest(f)
    output.with_suffix('.zip.sha256').write_text(digest+'  '+output.name+'\n',encoding='ascii')
    return digest


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--hdri',required=True,type=Path)
    parser.add_argument('--evidence')
    parser.add_argument('--work',type=Path,help='Empty staging directory on the same drive as the final archive')
    parser.add_argument('--install',action='store_true',help='Copy desktop sources and launcher instead of packaging')
    parser.add_argument('--link-assets',action='store_true',
                        help='With --install, hard-link generated binary assets on this volume')
    parser.add_argument('--track',action='store_true',help='Include the Track collection along with Studio')
    parser.add_argument('--road',type=Path,help='Verified Poly Haven assets and surfaces.json for --track')
    opt=parser.parse_args()
    if opt.track != (opt.road is not None):
        parser.error('Supply --track and --road together')
    if not __debug__:
        parser.error('Do not disable package assertions with -O')
    if opt.install:
        install(opt.folder.resolve(),opt.hdri,opt.road,opt.link_assets)
    elif opt.link_assets:
        parser.error('--link-assets requires --install')
    else:
        package(opt.folder.resolve(),opt.hdri,opt.evidence,opt.road,opt.work)
