"""Locate the actual outer panel under a mark, in test-photo coordinates."""
from pathlib import Path
import sys
import json
import bpy
from mathutils import Vector

sys.dont_write_bytecode=True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from forebody_elevation_camera import CHECK, aim, digest, ed, read, registered, root, work
from forebody_installation import surface_deck

# (Left to right), rows from top of contact-sheet cell, in source pixels.
PROBES = {
    'MCL40': ([310,320,328,335,345,360,375,397,414,432,440], list(range(86,130,4))),
    'A526': ([335,340,344,352,361,371,386,397,411,423,436], list(range(49,94,4))),
    'FW48': (list(range(300,480,10)),list(range(62,114,4))),
    'W17': ([1080,1084,1088,1092,1097,1102,1107,1112,1117,1123,1128,1132,1136],list(range(175,221,3)))
}


def sample(code):
    deck = surface_deck(root, code)
    base = root/deck['file']
    assert deck['sha256'] == digest(base)
    old = read(CHECK/(code+'-Elevation.json'))
    photo,job = registered(code)
    assert photo == old['sources']['photo']
    bpy.ops.wm.open_mainfile(filepath=str(base),load_ui=False,use_scripts=False)
    sc = bpy.data.scenes[deck['scenes']['1']['name']]
    assert aim(sc,job,True,'OPTIX') == old['rig']
    cam=sc.camera
    deps=bpy.context.evaluated_depsgraph_get()
    obj=cam.evaluated_get(deps)
    basis=obj.matrix_world.normalized()
    points=cam.data.view_frame(scene=sc)
    left=min(p.x for p in points)
    right=max(p.x for p in points)
    lo=min(p.y for p in points)
    hi=max(p.y for p in points)
    frameH=sc.render.resolution_y/3
    frames={}
    for v in PROBES[code][1]:
        for u in PROBES[code][0]:
            px=left+(u/1200)*(right-left)
            py=hi-(v/frameH)*(hi-lo)
            origin=basis.translation
            cursor=basis@Vector((px,py,points[0].z))
            direction=(cursor-origin).normalized()
            if cam.data.type=='ORTHO':
                origin=cursor
                direction=basis.to_quaternion()@Vector((0.,0.,-1.))
            hit, loc, n, face, item, mx=sc.ray_cast(deps,origin,direction)
            if not hit:
                continue
            p=mx.inverted()@loc
            mat='-'
            if item.type=='MESH' and 0<=face<len(item.data.polygons):
                slot=item.data.polygons[face].material_index
                if slot<len(item.material_slots) and item.material_slots[slot].material:
                    mat=item.material_slots[slot].material.name
            measure=[*loc,*p,.85*p.z-.527*abs(p.y)]
            frames[f'{u},{v}']=[item.name,mat,*[round(k*1000,3) for k in measure]]
    print('Read panel',code,len(frames),flush=True)
    doc=CHECK/('PrintProbe-'+code+'.json')
    assert doc.parent==CHECK and doc.resolve()==doc and not doc.is_symlink()
    assert not doc.exists() or read(doc).get('purpose')=='PrintProbe'
    doc.write_text(json.dumps(dict(code=code,purpose='PrintProbe',source=digest(base),
        probes=frames,grid=PROBES[code]),ensure_ascii=False),encoding='utf8')


if __name__ == '__main__':
    for key in ed.args[2:]:
        assert key in PROBES
        sample(key)
