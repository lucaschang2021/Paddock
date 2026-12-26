"""Read-only Blender inventory for the existing 2026 cars."""
from pathlib import Path
from hashlib import sha256
import json
import sys
import bpy
from mathutils import Vector


def inventory(folder,destination):
    files=sorted(folder.rglob('*.blend'))
    entries=[]
    for path in files:
        relative=path.relative_to(folder)
        row=dict(file=relative.as_posix(),size=path.stat().st_size,
                 sha256=sha256(path.read_bytes()).hexdigest())
        # Inspect every library header without importing unrelated personal renders.
        with bpy.data.libraries.load(str(path),link=True) as (src,dst):
            row.update(meshes=len(src.meshes),materials=len(src.materials),
                       objects=len(src.objects),scenes=len(src.scenes))
        if relative.parts[0]=='Track' or (relative.parts[0]=='Studio' and path.stem.endswith('-hero')):
            bpy.ops.wm.open_mainfile(filepath=str(path),load_ui=False,use_scripts=False)
            scene=bpy.context.scene
            root=next((g for g in scene.collection.children if g.name.endswith(' • Vehicle')),None)
            row.update(sceneName=scene.name,unit=scene.unit_settings.system,scale=scene.unit_settings.scale_length,
                       bodies=0,cameras=len(bpy.data.cameras),active=scene.camera.name if scene.camera else None,
                       engine=scene.render.engine,model=str(scene.get('Atelier model','')),
                       missing=[p.name for p in bpy.data.libraries if not Path(bpy.path.abspath(p.filepath)).exists()])
            if root:
                models=[o for o in root.all_objects if o.type=='MESH']
                xyz=[o.matrix_world@Vector(p) for o in models for p in o.bound_box]
                row.update(bodies=len(models),faces=sum(len(o.data.polygons) for o in models),
                           bounds=[[round(min(a[i] for a in xyz),5),round(max(a[i] for a in xyz),5)] for i in range(3)],
                           linkedMeshCount=sum(bool(o.data.library) for o in models))
            print(row['file'],row['model'],row['bodies'],row['missing'],flush=True)
        entries.append(row)
    destination.write_text(json.dumps(dict(blender=bpy.app.version_string,files=entries),indent=2,
                                      ensure_ascii=False)+'\n',encoding='utf-8')
    print('Checked',len(entries),'Blender files')


if __name__=='__main__':
    folder,out=map(Path,sys.argv[sys.argv.index('--')+1:])
    inventory(folder,out)
