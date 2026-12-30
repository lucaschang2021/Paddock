"""Inspect the actual W17 nose material in the parent and current libraries.

Render the three sockets through an unlit output on temporary scenes. Camera
coordinates and colour management are fixed. No change to the saved materials.
Run Blender once with -- ROOT LATEST sample and then Python ROOT LATEST chart.
"""
from pathlib import Path
import hashlib
import json
import os
import sys

import numpy as np

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
NAME = 'W17'
PORTS = ('Color', 'Emboss', 'Metal')


def sha(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()


def get(path):
    return json.loads(path.read_bytes())


def identity(root, work):
    assert root.name == 'Forebody' and work.name == 'latest'
    release = get(root/'Checks'/'W17-Surface.json')
    source = root/release['file']
    template = work.parent/'shared'/'v1_baseline'/'W17-BeforeWall.blend'
    baseline = release['wall']['parent']
    assert sha(source) == release['sha256'] and sha(template) == baseline
    assert sha(HERE.with_name('forebody_wall_coat.py')) == release['wall']['authors']['forebody_wall_coat.py']
    return dict(code=NAME, program=sha(HERE), parent=baseline, installed=release['sha256'],
                size=[700, 500], scaleMM=280, locationM=[-2.73, 0., 1.], spp=8), template, source


def sample(root, work):
    import bpy
    from forebody_surface import show, title
    info, old, new = identity(root, work)
    fixed = work/'profile'
    checks = work/'checks'
    anchor = root/'.W17-Foil.link.blend'
    assert not anchor.is_symlink() and not anchor.exists()
    os.link(old, anchor)
    try:
        for stage, lib in enumerate((anchor, new)):
            bpy.ops.wm.open_mainfile(filepath=str(lib), load_ui=False, use_scripts=False)
            assert not any(a.is_missing for a in bpy.data.libraries)
            sc = bpy.data.scenes[title(NAME, 2)]
            show(sc)
            body, = [o for o in sc.objects if 'Original finish' in o and o.active_material.get('Finish') == 'Nose']
            for ob in sc.objects:
                if ob != body and ob.type == 'MESH':
                    ob.hide_render = True
            cam = sc.camera
            cam.data = cam.data.copy()
            cam.data.type = 'ORTHO'
            cam.data.ortho_scale = info['scaleMM']*.001
            cam.data.shift_x = cam.data.shift_y = 0.
            cam.data.dof.use_dof = False
            cam.parent = None
            cam.animation_data_clear()
            cam.constraints.clear()
            cam.location = info['locationM']
            cam.rotation_mode = 'XYZ'
            cam.rotation_euler = (0., 0., 0.)
            r = sc.render
            r.resolution_x, r.resolution_y = info['size']
            r.resolution_percentage = 100
            r.use_border = r.use_compositing = r.use_persistent_data = False
            r.image_settings.file_format = 'PNG'
            r.image_settings.color_mode = 'RGB'
            r.image_settings.color_depth = '8'
            r.dither_intensity = 0.
            sc.cycles.device = 'CPU'
            sc.cycles.samples = info['spp']
            sc.cycles.seed = 0
            sc.cycles.use_denoising = sc.cycles.use_adaptive_sampling = False
            sc.view_settings.view_transform = 'Standard'
            sc.view_settings.look = 'None'
            sc.view_settings.exposure = 0.
            sc.view_settings.gamma = 1.
            tree = body.active_material.node_tree
            p, = [n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED']
            out = p.outputs[0].links[0].to_node
            em = tree.nodes.new('ShaderNodeEmission')
            tree.links.new(em.outputs[0], out.inputs[0])
            relief = p.inputs['Normal'].links[0].from_node
            assert p.inputs['Coat Normal'].links[0].from_node == relief
            assert abs(relief.inputs['Distance'].default_value-.00078) < .0000001
            sockets = (p.inputs['Base Color'], relief.inputs['Height'], p.inputs['Metallic'])
            for name, src in zip(PORTS, sockets, strict=True):
                key = 'W17-Channel-'+str(stage)+'-'+name
                dest = fixed/(key+'.png')
                receipt = checks/(key+'.json')
                assert not dest.is_symlink() and not receipt.is_symlink()
                if dest.exists():
                    assert sha(dest) == get(receipt)['sha256']
                    if get(receipt)['sources'] == info:
                        continue
                tree.links.new(src.links[0].from_socket, em.inputs['Color'])
                r.filepath = str(dest)
                bpy.ops.render.render(write_still=True, scene=sc.name)
                log = dict(sources=info, name=name, stage=stage, sha256=sha(dest))
                receipt.write_text(json.dumps(log, indent=1), encoding='utf8')
                print('Registered', key, log['sha256'][:12], flush=True)
    finally:
        assert anchor.samefile(old) and not anchor.is_symlink()
        anchor.unlink()


def measure(colour, height):
    # Fixed object-space window centred at x=-2.73 m. The red component of
    # the light print is above 210. The unloaded height field is 0.06
    # linear (69.3 on Standard/sRGB), so 74 excludes its flat base.
    row = np.asarray(colour)[:, :, 0]
    h = np.asarray(height)[:, :, 0]
    y, x = np.indices(row.shape)
    valid = (x > 100) & (x < 610) & (y > 70) & (y < 430)
    foil = valid & (row > 210)
    port = valid & (h > 74)
    shared = foil & port
    union = foil | port
    assert foil.sum() > 30000 and port.sum() > 30000
    values = dict(ink=int(foil.sum()), relief=int(port.sum()), overlap=int(shared.sum()),
                  union=int(union.sum()), iou=float(shared.sum()/union.sum()))
    mask = np.full((*h.shape, 3), (28, 32, 40), dtype=np.uint8)
    mask[foil] = (250, 170, 109)
    mask[port] = (119, 156, 255)
    mask[shared] = (104, 228, 204)
    return values, mask


def chart(root, work):
    from forebody_foil_chart import plate
    info, _, _ = identity(root, work)
    plate(work, info, PORTS, measure)


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else sys.argv[1:]
    folder, stage, verb = args
    assert __debug__
    {'sample': sample, 'chart': chart}[verb](Path(folder), Path(stage))
