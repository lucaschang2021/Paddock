"""Local, editable intake liner, kept separate from the linked engine cover.

Use the signed parametric draw data for the B-spline part. Only 608 points of
the lining are local. A final node masks the original island, leaving all
other modifiers, material coordinates and source collections intact.
"""
from pathlib import Path
from hashlib import sha256
from io import BytesIO
import os
import subprocess

import bpy
import numpy as np

from forebody_surface import root, work, read
from forebody_front_field import coordinates, indices, corner, rotate
from assemble import replace

TOOL = Path(__file__).with_name('forebody_ports.py')
STAMP = 'Roll hoop lining'
EXCLUDE = 'Exclude stock lining'
SIZE = 608
FACES = 1152


def load(codes):
    required = [c for c in codes if c != 'VCARB-03']
    if not required:
        return {}
    args=[os.environ['ATELIER_FIT_PY'],'-B',str(TOOL),str(root),str(work),'pack',*required]
    stream = subprocess.check_output(args)
    check = read(root/'Checks/Ports.json')['cars']
    out = {}
    with np.load(BytesIO(stream),allow_pickle=False) as data:
        for code in required:
            pair = {}
            for field in ('stock','insert'):
                a = data[code+'-'+field]
                assert a.shape == (2,SIZE,3)
                assert sha256(a.tobytes()).hexdigest() == check[code]['lining'][field]
                pair[field] = (rotate(a[0])*.001,rotate(a[1]))
            out[code] = pair
        assert len(data.files) == len(out)*2
    return out


def locate(m,old):
    pos = coordinates(m)
    start = np.flatnonzero(np.max(abs(pos-old[0]),axis=1)<.0000006)
    return [int(i) for i in start if len(pos)-i>=SIZE and abs(pos[i:i+SIZE]-old).max()<.0000006]


def isolate(m,start):
    f = indices(m).reshape(-1,3)
    band = (f>=start)&(f<start+SIZE)
    mask = band.all(1)
    assert mask.sum()==FACES and np.array_equal(mask,band.any(1))
    assert np.unique(f[mask]).size == SIZE
    return f,mask


def rest(m,active):
    # Seam retention, including the ordering of the rest of the cover.
    ids = indices(m).reshape(-1,3)[active]
    signature = sha256()
    v = coordinates(m)
    signature.update(v[ids].tobytes())
    assignment = np.empty(len(active),'i')
    m.polygons.foreach_get('material_index',assignment)
    signature.update(assignment[active].tobytes())
    for layer in m.uv_layers:
        uv = np.empty((len(m.loops),2),'f')
        layer.uv.foreach_get('vector',uv.ravel())
        signature.update(uv.reshape(-1,6)[active].tobytes())
    return signature.hexdigest()


def exclude(obj,first):
    graph = bpy.data.node_groups.new(EXCLUDE,'GeometryNodeTree')
    graph.interface.new_socket(name='Geometry',in_out='INPUT',socket_type='NodeSocketGeometry')
    graph.interface.new_socket(name='Geometry',in_out='OUTPUT',socket_type='NodeSocketGeometry')
    entry = graph.nodes.new('NodeGroupInput')
    entry.location = (-690,180)
    out = graph.nodes.new('NodeGroupOutput')
    out.location = (245,120)
    index = graph.nodes.new('GeometryNodeInputIndex')
    index.location = (-975,-75)
    both = graph.nodes.new('FunctionNodeBooleanMath')
    both.location = (-339,-22)
    both.operation = 'AND'
    for i,(op,cut) in enumerate([('GREATER_THAN',first-1),('LESS_THAN',first+SIZE)]):
        bound=graph.nodes.new('FunctionNodeCompare')
        bound.data_type, bound.operation = 'INT',op
        bound.location = (-659,-47-223*i)
        pair={s.name:s for s in bound.inputs if s.type=='INT' and s.enabled}
        graph.links.new(index.outputs[0],pair['A'])
        pair['B'].default_value = int(cut)
        graph.links.new(bound.outputs[0],both.inputs[i])
    remove = graph.nodes.new('GeometryNodeDeleteGeometry')
    remove.location = (-49,145)
    remove.domain = 'POINT'
    remove.mode = 'ALL'
    graph.links.new(entry.outputs[0],remove.inputs['Geometry'])
    graph.links.new(both.outputs[0],remove.inputs['Selection'])
    graph.links.new(remove.outputs['Geometry'],out.inputs[0])
    obj.modifiers.new(EXCLUDE,'NODES').node_group = graph


def make(code,mesh,src,first,pair):
    pts,normals = pair['insert']
    pos = coordinates(mesh)
    original = pos[first:first+SIZE]
    f,keep = isolate(mesh,first)
    local = f[keep]-first
    actual = corner(mesh).reshape(-1,3,3)[keep]
    dot = (actual*pair['stock'][1][local]).sum(-1)
    assert dot.min()>.994,(code,'stock normals',float(dot.min()))
    pts = pts.copy()
    fixed = (abs(pair['insert'][0]-pair['stock'][0]).max(1)<1.e-8)
    assert fixed[:32].all() and fixed[-32:].all()
    # Reuse the exact floats from the model either side of each join.
    pts[fixed] = original[fixed]
    out = bpy.data.meshes.new(code+' / Inlet bore')
    out.from_pydata(pts.tolist(),[],local.tolist())
    assert not out.validate(clean_customdata=False) and len(out.polygons)==FACES
    out.update()
    out.polygons.foreach_set('use_smooth',np.ones(FACES,bool))
    out.normals_split_custom_set(normals[local].reshape(-1,3).tolist())
    out.update()
    # Keep object-space coordinates and existing material inputs. A generic
    # split of the coat would erase e.g. the Audi detector's face mask.
    slots=np.empty(len(f),'i')
    mesh.polygons.foreach_get('material_index',slots)
    slot, = np.unique(slots[keep])
    # Use the actual object override. The evaluated data block belongs to
    # the temporary graph and may carry only the raw carbon substrate.
    mat = src.material_slots[int(slot)].material
    assert mat and not mat.is_evaluated and mat.library and not mesh.uv_layers
    out.materials.append(mat)
    for a in mesh.attributes:
        if a.domain=='FACE' and a.data_type=='FLOAT' and not a.name.startswith('.'):
            field = np.empty(len(f),'f')
            a.data.foreach_get('value',field)
            out.attributes.new(a.name,'FLOAT','FACE').data.foreach_set('value',field[keep])
    out[STAMP] = code
    out['Remainder'] = rest(mesh,~keep)
    out['Original faces'] = len(f)
    out['Reference start'] = int(first)
    out['Actual material'] = mat.name
    return out


def build(scene,code,pair,bench):
    matches = [(obj,i) for obj in scene.objects if obj.type=='MESH' and not obj.hide_render and
               obj.name.startswith('Engine cover') and len(obj.data.vertices)>=SIZE
               for i in locate(obj.data,pair['stock'][0])]
    assert len(matches)==1,(code,[(ob.name,i) for ob,i in matches])
    src,_ = matches[0]
    with bench.evaluation_only(src):
        old = bench.evaluated(src)
        first, = locate(old,pair['stock'][0])
        mesh = make(code,old,src,first,pair)
    holder=src.copy()
    assert src.data==holder.data and src.data.library
    exclude(holder,first)
    holder[EXCLUDE]=code
    insert = bpy.data.objects.new(code+' / 通道内壁',mesh)
    replace(scene.collection,{src:holder},code+' · Seat')
    scene.collection.objects.link(insert)
    insert.matrix_world = holder.matrix_world.copy()
    insert[STAMP] = code
    print('Editable lining',code,first,mesh['Actual material'],flush=True)


def verify(scene,code,pair,bench):
    holder,=(o for o in scene.objects if EXCLUDE in o)
    insert,=(o for o in scene.objects if STAMP in o)
    mesh=insert.data
    assert holder[EXCLUDE]==insert[STAMP]==mesh[STAMP]==code
    assert holder.modifiers[-1].name==EXCLUDE and not insert.modifiers
    assert not insert.hide_render and holder.data.library and not mesh.library
    assert len(mesh.vertices)==SIZE and len(mesh.polygons)==FACES
    assert mesh.materials[0].name==mesh['Actual material'] and mesh.materials[0].library
    assert np.allclose(insert.matrix_world,holder.matrix_world,atol=1.e-6)
    v,n=pair['insert']
    assert abs(coordinates(mesh)-v).max()<.00000065 and mesh.has_custom_normals
    dot=(corner(mesh)*n[indices(mesh)]).sum(1)
    assert dot.min()>.998
    with bench.evaluation_only(holder):
        current=bench.evaluated(holder)
        assert not locate(current,pair['stock'][0])
        assert len(current.polygons)+FACES==mesh['Original faces']
        assert rest(current,np.ones(len(current.polygons),bool))==mesh['Remainder']
    return dict(part=insert.name,geometry=bench.shape_stamp(mesh),other=mesh['Remainder'],
                material=mesh['Actual material'],faces=FACES,points=SIZE)
