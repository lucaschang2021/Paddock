"""Render each team's distinguishing geometry from its packed hero scene."""
from argparse import ArgumentParser
from pathlib import Path
import time

import bpy

from closeups import closeup
from framing import transfer
from framing_check import check
from grid import GRID
from microfinish import apply, lens_response
from photography import arrange, configure


def detail(car,opts):
    start=time.monotonic()
    stem=car.code.replace(' ','-')
    key=stem+'-feature'
    bpy.ops.wm.open_mainfile(filepath=str(opts.studio/(stem+'-hero.blend')),load_ui=False,use_scripts=False)
    scene=bpy.context.scene
    configure(opts)
    body=next(c for c in scene.collection.children if c.name.endswith(' • Vehicle'))
    job=dict(view=11,aspect=1.6,**closeup(car.id))
    cam=scene.camera
    transfer(job,cam,body)
    cam.name=cam.data.name='Atelier • feature'
    lens=cam.data
    lens.dof.use_dof=True
    lens.dof.aperture_fstop=18
    lens.dof.aperture_blades=9
    lens.dof.focus_distance=9.
    bpy.context.view_layer.update()
    error=check(scene,job)
    apply(scene)
    lens_response(scene)
    for material in bpy.data.materials:
        if material.node_tree:
            arrange(material.node_tree)
    if opts.save:
        bpy.context.preferences.filepaths.save_version=0
        scene.render.filepath='//'+key+'.png'
        bpy.ops.wm.save_as_mainfile(filepath=str(opts.out/(key+'.blend')),compress=True)
    scene.render.filepath=str(opts.out/(key+'.png'))
    bpy.ops.render.render(write_still=True)
    if opts.stills:
        scene.render.image_settings.file_format='JPEG'
        scene.render.image_settings.quality=94
        bpy.data.images['Render Result'].save_render(str(opts.stills/(key+'.jpg')),scene=scene)
    print('PASS',key,'lens error',round(error,5),'pixels,',round(time.monotonic()-start,1),'s',flush=True)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('studio',type=Path,help='Folder with the eleven packed hero scenes')
    parser.add_argument('out',type=Path,help='Use Studio for distribution or a separate directory for previews')
    parser.add_argument('--stills',type=Path,help='Also save optimized JPEGs to the native album')
    parser.add_argument('--save',action='store_true',help='Save independent editable feature cameras and materials')
    parser.add_argument('--team',nargs='+',choices=[c.id for c in GRID])
    parser.add_argument('--samples',type=int,default=80)
    parser.add_argument('--width',type=int,default=2160)
    parser.add_argument('--threads',type=int,default=6)
    parser.add_argument('--device',choices=('AUTO','CUDA','OPTIX','HIP','METAL','CPU'),default='AUTO')
    parser.set_defaults(exposure=-1.7,format='PNG')
    options=parser.parse_args()
    options.studio=options.studio.resolve()
    options.out=options.out.resolve()
    options.out.mkdir(exist_ok=True,parents=True)
    if options.stills:
        options.stills=options.stills.resolve()
        options.stills.mkdir(exist_ok=True,parents=True)
    for car in GRID:
        if not options.team or car.id in options.team:
            detail(car,options)
