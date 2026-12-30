"""Quick side exposures. Uses the same glass, driver and lamp rig as Course."""
from pathlib import Path
import sys,bpy,subprocess,os
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view
sys.path.insert(0,str(Path(__file__).resolve().parent))
import forebody_surface as ed
from forebody_surface_exposure import render
import forebody_bridge as ink

CROP="""from PIL import Image
from pathlib import Path
import sys
from hashlib import sha256
path=Path(sys.argv[1])
sig=sys.argv[2]
assert path.name=='Bridge-proof.png'and path.parent.name=='profile' and not path.is_symlink()
assert sha256(path.read_bytes()).hexdigest()==sig
dest=path.with_name('Wrap-'+sys.argv[3]+'.webp')
assert not dest.is_symlink()
with Image.open(path)as img:
    u,v=map(float,sys.argv[4:6])
    a,b=round(u*img.width),round(v*img.height)
    tile=img.crop((a-601,b-183,a+601,b+183))
    assert max(tile.convert('L').getextrema())>60
    tile.save(dest,quality=96,method=4)
with Image.open(dest) as verify:verify.verify()
assert sha256(path.read_bytes()).hexdigest()==sig
path.unlink()
"""


def run(code):
    rec=ed.read(ed.receipt(code))
    path=ed.path(code)
    assert rec['code']==code and ed.digest(path)==rec['sha256']
    bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
    sc=bpy.data.scenes[ed.title(code,1)]
    ed.show(sc)
    if 'trim' in rec:ink.proof(sc,code)
    else:
        ink.mount(sc,code,{})
        from forebody_cheek_preview import preview
        preview(sc,code)
    print('Bridge',code,ink.proof(sc,code),flush=True)
    aim=world_to_camera_view(sc,sc.camera,Vector((-.273,.253,.77)))
    u,v=aim.x,1.-aim.y
    w,h=3200*u,1800*v
    dy=183./5280.*sc.render.resolution_x/sc.render.resolution_y
    assert .26<u<.76 and .08<v<.92,(code,u,v)
    border=(w-320,h-1800*dy,w+320,h+1800*dy)
    dest=ed.work/'profile'/'Bridge-proof.png'
    assert not dest.exists() and dest.resolve().parent==ed.work/'profile'
    render(sc,5280,54,dest,border)
    subprocess.run([os.environ['ATELIER_FIT_PY'],'-B','-c',CROP,str(dest),
                    ed.digest(dest),code,str(u),str(v)],check=True,timeout=60)
    assert ed.digest(path)==rec['sha256']


if __name__=='__main__':
    for key in ed.args[2:]:
        assert key in ink.CARS
        run(key)
