"""Registered, reversible material changes on linked meshes. No image editing."""
import json

import bpy

from forebody_front_field import digest


def sample(studio, mode, device, keys):
    code = studio.CODE
    import forebody_matched as bench
    from forebody_fairing_camera import record
    assert mode in ('test','print','probe') and device in ('CPU','OPTIX')
    assert all(k in studio.FACTORS for k in keys)
    entries = bench.guides([code])
    bench.setup([code],entries,grade=False)
    sources = bench.stamps([code])
    for key in keys:
        info = entries[code][key]
        sc = bpy.data.scenes[bench.title(code,key,info)]
        bench.show(sc)
        reference,k,orig = studio.painted(sc)
        with bench.evaluation_only(reference):
            stamp = bench.shape_stamp(bench.evaluated(reference))
        factor = studio.FACTORS[key][int(mode == 'print')]
        w,h = info['size']
        sc.render.resolution_x,sc.render.resolution_y = w*factor,h*factor
        sc.cycles.samples = 96 if mode == 'print' else 16
        before = record(sc,device)
        for iteration in (0,1):
            if iteration:
                new = studio.fit(sc)
                bench.show(sc)
                assert new.data == reference.data and new.matrix_world == reference.matrix_world
                with bench.evaluation_only(new):
                    assert bench.shape_stamp(bench.evaluated(new)) == stamp
            data = studio.inspect(sc) if iteration else dict(studio.REFERENCE)
            if hasattr(studio,'measure'):
                data['proof'] = studio.measure(sc,info,key,iteration)
            settings = record(sc,device)
            assert settings == before and bench.reproject(sc,info) < .04
            print(studio.PREFIX,key,iteration,settings['width'],settings['samples'],flush=True)
            if mode == 'probe':
                continue
            image = bench.work/'profile'/f'{studio.PREFIX}-{key}-{iteration}.png'
            note = image.with_suffix('.json')
            assert all(f.resolve() == f and not f.is_symlink() for f in [image,note])
            sig = dict(code=code,mode=mode,key=key,slot=k,info=info,rig=settings,
                       material=data,mesh=stamp,sources=sources,iteration=iteration)
            if image.exists():
                assert note.is_file() and digest(image) == bench.read(note)['sha256']
                if bench.read(note)['signature'] == sig:
                    continue
            sc.render.filepath = str(image)
            eye = sc.camera
            bpy.ops.render.render(write_still=True,scene=sc.name)
            assert not sc.timeline_markers and sc.camera == eye and record(sc,device) == settings
            assert image.stat().st_size > 2500
            note.write_text(json.dumps(dict(signature=sig,sha256=digest(image)),allow_nan=False),encoding='utf8')
    assert sources == bench.stamps([code])
