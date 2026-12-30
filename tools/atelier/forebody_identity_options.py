"""Expose the two optional T-cam comparisons with day-specific ID sleeves.

Reuse the checked option scenes, unmodified lenses, and the previous light
recipe. Never change the registered parts or write a library.
"""
from pathlib import Path
import json
import os
import subprocess
import sys

import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import forebody_variant_camera as vc
import forebody_wingcase_pass as option
import forebody_identity_exposure as sleeve
from forebody_variant_camera import digest, read, ed, studio

CASES = {'FW48': ('Outrigger', (1, 0)), 'VCARB-03': ('Casings', (0, 0, 0))}


def print_option(code, engine, probe):
    name, shades = CASES[code]
    label = code+'-'+name
    receipt = vc.CHECK/(label+'Study.json')
    old = read(receipt)
    src = dict(old['sources'])
    image = vc.work/'audit'/old['file']
    option.use(code)
    parent = ed.path(code)
    mark = ed.CHECKS/(label+'.json')
    data, book = read(mark), read(option.NOTE)
    assert digest(image) == old['sha256']
    assert digest(mark) == src['checks'] == book['packets'][code]['checks']
    assert digest(parent) == src['parent'] and digest(option.BOOK) == src['current'] == book['sha256']
    assert book['sources'] == option.recipe() and book['authors'] == option.authors()
    assert src['code'] == code and src['label'] == name and src['quality'] == 'print'
    assert src['step'] == digest(vc.root/data['file']) == data['sha256']
    assert src['tool'] == digest(Path(vc.__file__))
    # The option plates predate the four-view AMR chart. Keep their
    # provenance, then regenerate every cell using the current compositor.
    old_chart = 'de65c92c23fce87336a5b02062e34e97fe3a69e13f3be3f62f13635d57338784'
    assert src['chart'] in (old_chart, digest(vc.BOARD))
    src['chart'] = digest(vc.BOARD)
    src['firstChart'] = old_chart
    assert src['studio'] == digest(Path(studio.__file__)) and src['register'] == digest(ed.register(code))
    assert src['lens'] == digest(HERE/'forebody_tip_lens.py')
    assert all(digest(vc.REF/f) == h for f,h in src['photos'].items())
    info = dict(author=digest(Path(__file__)), sleeve=digest(Path(sleeve.__file__)),
                marks=digest(HERE/'forebody_photo_marks.py'), yellow=list(shades))
    if not probe and src.get('daylightID') == info:
        print('Current',label,flush=True)
        return
    src['daylightID'] = info
    shots, jobs = {}, {}
    for key in vc.IMAGES:
        setup = old['shots'][key]['setup']
        assert setup['sha256'] == src['photos'][setup['file']]
        jobs[key] = ('entry', np.array(setup['lens'], float), tuple(setup['rect']), setup['file'], (0,0))
    paint = vc.IMAGES+(('Side',) if 'side' in src else ())
    assert len(shades) == len(paint) and shades[1] == sleeve.MARKS[code][1][-1] == 0
    for side in (0,1):
        vc.fitting(code,side)
        if not probe and shades[0]:
            vc.expose(side,src,shots,engine,jobs,('Primary',))
        stage = bpy.data.scenes[ed.title(code,2)]
        ed.show(stage)
        meta = sleeve.finish(stage,code,studio)
        assert not meta['shade']
        print('Fitting',code,side,meta['bar'],meta['untouched'],flush=True)
        if not probe:
            names = paint[int(shades[0]):]
            vc.expose(side,src,shots,engine,jobs,names+vc.SCOPE)
            for key in names:
                shots[key]['frames'][side]['assignment'] = meta
    if probe:
        return
    assert old['shots'].keys() == shots.keys()
    for key,entry in old['shots'].items():
        assert shots[key]['rig'] == entry['rig'] and shots[key]['setup'] == entry['setup'],(code,key)
    assert digest(parent) == src['parent'] and digest(option.BOOK) == src['current']
    assert read(receipt) == old and digest(image) == old['sha256']
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B',str(vc.BOARD),str(vc.root),str(vc.work)],
                   input=json.dumps(dict(sources=src,shots=shots),allow_nan=False).encode('utf8'),
                   check=True,cwd=HERE.parents[1])
    assert read(receipt)['sources'] == src


if __name__ == '__main__':
    mode, device, *codes = ed.args[2:]
    assert __debug__ and mode in ('probe','print') and device in ('CPU','OPTIX')
    for key in codes or CASES:
        print_option(key,device,mode=='probe')
