"""Persistent Cycles preview for an explicit desktop viewport session.

The launcher supplies a validated camera packet on stdin. There is no server.
The foreground keeps rendering the interactive mesh while a frame develops.
"""
from argparse import ArgumentParser, Namespace
import json
from pathlib import Path
import sys
import time
import traceback

import bpy
from framing import lighting, pose, reframe
from photography import prepare_scene

PREFIX='ATELIER_VIEW '


class Studio:
    def __init__(self,settings):
        self.settings=settings
        self.key=None
        self.lamps=[]

    def draw(self,request):
        start=time.monotonic()
        job=request['job']
        model=Path(request['model'])
        position,_,_=pose(job)
        state=(model,job.get('series','studio'),job['team'],job['mode'],job['colour'],job['gloss'],job['recipe'],request['mix'],
               lighting(job),job['view']==10,position.z<=.005,'lamp' in job)
        lamp=job.get('lamp',0.)
        if not -3.5<=lamp<=3.5:
            raise ValueError('Inspection lamp outside the rail')
        cached=state==self.key
        if not cached:
            self.key=None
            opts=Namespace(car=model,season=not job['mode'],mix=request['mix'],
                           width=self.settings.width,samples=self.settings.samples,
                           hdri=self.settings.hdri,threads=self.settings.threads,device=self.settings.device,
                           microfinish=True,no_haze=False,exposure=-1.7,format='JPEG')
            scene,arch=prepare_scene(opts,'custom',job)
            self.lamps=[(source,source.location.x-lamp) for source in arch]
            scene.render.use_persistent_data=True
            scene.render.filepath=str(self.settings.output)
            self.key=state
        else:
            # Camera motion and the lamp slider never require new paint
            # textures or a rebuild of the car's acceleration structure.
            scene=bpy.context.scene
            reframe(job,scene.camera,self.settings.width)
            for source,offset in self.lamps:
                source.location.x=offset+lamp
            bpy.context.view_layer.update()
        render_time=time.monotonic()
        bpy.ops.render.render(write_still=True)
        return dict(reused=cached,device=scene.cycles.device,samples=scene.cycles.samples,
                    width=scene.render.resolution_x,height=scene.render.resolution_y,
                    setupSeconds=round(render_time-start,3),
                    seconds=round(time.monotonic()-start,3))


def run():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('hdri',type=Path)
    parser.add_argument('--width',type=int,default=1280)
    parser.add_argument('--samples',type=int,default=28)
    parser.add_argument('--threads',type=int,default=6)
    parser.add_argument('--device',default='AUTO',choices=('AUTO','CPU','CUDA','OPTIX','HIP','METAL'))
    opts=parser.parse_args()
    if not (256<=opts.width<=1920 and 1<=opts.samples<=64 and 1<=opts.threads<=32):
        raise ValueError('Invalid view quality')
    studio=Studio(opts)
    for line in sys.stdin:
        try:
            result=studio.draw(json.loads(line))
        except Exception:
            studio.key=None
            traceback.print_exc()
            result={'error':True}
        print(PREFIX+json.dumps(result),flush=True)


if __name__=='__main__':
    run()
