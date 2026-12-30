"""Non-destructive CAD inserts in the full car.

Reference objects are unlinked from scene collections. Geometry nodes read
their registered meshes, select matching strips of the legacy UV atlas and
substitute faces once, retaining names, clearances and chassis transforms.
"""
from pathlib import Path
from collections import defaultdict
import json,subprocess,os,sys,io
from hashlib import sha256
import numpy as np
import bpy
from mathutils.bvhtree import BVHTree
from forebody_front_field import read,digest,coordinates,indices,corner,hasharr
from forebody_outfit import Network

SRC=Path(__file__).resolve().parent
TAG='CAD face source'
KEY='Assembly guide'
ROLE='Surface band'
CHART='CAD print coordinates'
LABEL='Seat machining'


def locate(sc,record,strict=True):
    """Identify a retained strip by its face range and actual coordinates.
    A display edition may have removed an earlier part in the same panel.
    """
    graph=bpy.context.evaluated_depsgraph_get()
    placed=[];owned=set()
    possible=defaultdict(list)
    for ob in sc.objects:
        if ob.type!='MESH' or ob.hide_render:continue
        possible[len(ob.data.vertices)].append(ob)
    for panel in record['panels']:
        spans=panel['spans']
        cut=spans[0].get('detached',False)
        if cut:
            assert len(spans)==1
            pattern='%04d '%spans[0]['id']
            candidates=[o for o in sc.objects if o.type=='MESH'and not o.hide_render and
                        (o.name.startswith(pattern)or o.get('Fitted part','').startswith(pattern))]
            candidates=[o for o in candidates if o.data.uv_layers]
        elif panel['group']==0:
            candidates=[o for o in sc.objects if o.type=='MESH'and not o.hide_render
                        and o.name.startswith('Chassis') and 'Twill carbon'in o.name]
        else:
            candidates=[o for o in possible[panel['verts']] if len(o.data.polygons)==panel['faces']]
        def resolve(o):
            mesh=o.data if cut else o.evaluated_get(graph).data
            if len(mesh.loops)!=3*len(mesh.polygons):return None
            pts=coordinates(mesh)
            tri=indices(mesh).reshape(-1,3)
            xyz=pts[tri]
            selected=[]
            for span in spans:
                a,b=span['installed']
                target=np.array(span['bounds'])*.001
                def matches(lo,hi):
                    q=xyz[lo:hi]
                    if len(q)!=b-a:return False
                    dims=np.array((q.min((0,1)),q.max((0,1))))
                    if np.abs(dims-target).max()>.000001:return False
                    if strict and not cut and hasharr(q)!=span['surface']:
                        # Some GLBs carry a signed zero, which Blender may
                        # normalize when a linked surface is evaluated.
                        return False
                    return True
                if not matches(a,b):
                    valid=((xyz>=(target[0]-1.e-6))&(xyz<=(target[1]+1.e-6))).all((1,2))
                    intervals=np.flatnonzero(np.diff(np.r_[0,valid,0])).reshape(-1,2)
                    alt=[(int(start),int(start+b-a))for u,v in intervals for start in range(u,v-(b-a)+1)
                         if matches(start,start+b-a)]
                    if len(alt)!=1:return None
                    a,b=alt[0]
                selected.append(dict(id=span['id'],start=a,end=b))
            return selected
        matches=[(ob,r)for ob in candidates if (r:=resolve(ob))is not None]
        key=str(panel['group'])+'-'+str(panel['type'])
        if len(matches)!=1:
            raise ValueError((sc.name,key,[(o.name,len(o.data.polygons),o.modifiers.keys())for o in candidates],len(matches)))
        old,spans=matches[0]
        assert old not in owned
        owned.add(old)
        loc=panel['type']
        if loc=='paint':assert old.data.uv_layers.get('Paint')
        placed.append((old,key,spans,cut,11 if loc=='paint'else int(loc)))
    return placed


def marker(code,i):return '%s / %04d / CAD'%(code,i)


def new_reference(code,rec,m):
    i=rec['id']
    name=marker(code,i)+(' / Bahrain' if 'seat'in rec else '')
    src=bpy.data.objects.new(name,m)
    assert src.name==name
    src[TAG]=i
    src['Part']=rec['name']
    src['Centre (mm)']=rec['origin']
    src['Facets']=rec['triangles']
    src['Enclosed (mm3)']=rec['exact']
    src.hide_select=True
    src.hide_render=True
    return src


def tessellation(root,code,grey,alternate=False):
    script=SRC/('forebody_vent_seats.py'if alternate else 'forebody_join_seats.py')
    cmd=[os.environ['ATELIER_FIT_PY'],'-B',str(script),str(root),code]
    q=subprocess.run(cmd,stdout=subprocess.PIPE,check=True,cwd=SRC.parents[1],timeout=540)
    with np.load(io.BytesIO(q.stdout),allow_pickle=False)as pack:
        doc=json.loads(pack['manifest'].tobytes())
        assert doc['code']==code and digest(script)==doc['script']
        assert doc['source']==digest(root/(code+'-Sockets.step'))
        for r in doc['parts']:
            stem=str(r['id'])
            v,f,n=(pack[stem+t]for t in 'vfn')
            m=bpy.data.meshes.new(marker(code,r['id'])+' / '+r['name'])
            m.vertices.add(len(v));m.loops.add(f.size);m.polygons.add(len(f))
            m.vertices.foreach_set('co',np.ascontiguousarray(v*.001).ravel())
            m.loops.foreach_set('vertex_index',f.ravel())
            m.polygons.foreach_set('loop_start',np.arange(len(f),dtype='i')*3)
            m.polygons.foreach_set('use_smooth',np.ones(len(f),bool))
            m.materials.append(grey)
            m.update(calc_edges=True)
            assert not m.validate(clean_customdata=False)
            m.normals_split_custom_set((n.reshape(-1,3).astype('f')/32767).tolist())
            m.update()
            assert m.has_custom_normals and len(m.edges)*2==f.size
            if 'map'in r:
                uv=pack[stem+'paint'].reshape(-1,2)
                assert len(uv)==len(m.loops)
                param=np.zeros((len(uv),3),'f')
                param[:,:2]=uv
                # A vector field is deliberately distinct from the render
                # UV layer. The original shader must still read Paint.
                m.attributes.new(CHART,'FLOAT_VECTOR','CORNER')
                m.attributes[CHART].data.foreach_set('vector',param.ravel())
                m.update()
            obj=new_reference(code,r,m)
            if 'map'in r:obj['Surface chart']=json.dumps(r['map'])
            yield obj


def create(root,record):
    code=record['code']
    doc=read(root/'Checks'/'Halo.json')
    assert digest(root/doc['file'])==doc['sha256']
    ids={r['id']:r for r in record['jobs']}
    rows={r['id']:r for r in doc['cars'][code]['parts']if r['id']in ids and r['section']==0}
    def label(i):return code+' · '+str(i).zfill(4)+'   '
    with bpy.data.libraries.load(str(root/doc['file']),link=True,relative=False)as (a,b):
        b.meshes=[n for n in a.meshes if any(n.startswith(label(i)) for i in rows)]
    pool={}
    for m in b.meshes:
        i,=[i for i in rows if m.name.startswith(label(i))]
        assert m.library and m.has_custom_normals and len(m.polygons)==rows[i]['triangles']
        pool[i]=new_reference(code,rows[i],m)
    assert set(pool)==set(rows)
    grey=next(o.data.materials[0] for o in pool.values()if o['Part']=='Halo')
    for anchor in tessellation(root,code,grey):pool[anchor[TAG]]=anchor
    assert set(pool)==set(ids)
    for i,r in ids.items():
        assert pool[i]['Part']==r['part']
        assert abs(pool[i]['Enclosed (mm3)']/r['volume']-1.)<.0000021
    return pool

def assign_bands(sc,placed,pool):
    # Shoulder surfaces cross a carbon cap, a lining and the woven paint
    # panel. Assign each triangle once using the original face positions.
    graph=bpy.context.evaluated_depsgraph_get()
    reference=defaultdict(list)
    for ob,key,rows,cut,kind in placed:
        mesh=ob.data if cut else ob.evaluated_get(graph).data
        for job in rows:
            i=job['id']
            if pool[i].data.library:continue
            f=indices(mesh).reshape(-1,3)[job['start']:job['end']]
            reference[i].append((kind,coordinates(mesh),f))
    for i,bands in reference.items():
        anchor=pool[i];m=anchor.data
        assert not m.library
        if len(bands)==1:continue
        p=[];t=[];slot=[];n=0
        for kind,v,f in bands:
            p.append(v);t.append(f+n)
            slot.extend([kind]*len(f));n+=len(v)
        tree=BVHTree.FromPolygons(np.vstack(p).tolist(),np.vstack(t).tolist(),all_triangles=True)
        centre=coordinates(m)[indices(m).reshape(-1,3)].mean(1)+np.array(anchor['Centre (mm)'])*.001
        which=np.array([slot[tree.find_nearest(x)[2]]for x in centre],dtype='i')
        assert set(which)==set(q[0]for q in bands),(anchor.name,np.unique(which))
        m.attributes.new(ROLE,'INT','FACE').data.foreach_set('value',which)
        anchor[ROLE]=json.dumps({str(int(k)):int((which==k).sum())for k in np.unique(which)})
        m.update()


class Interface(Network):
    def material(self,input,stock,dye,x,y):
        m=self.add('GeometryNodeReplaceMaterial',x,y,'Use panel finish')
        m.inputs['Old'].default_value=stock
        m.inputs['New'].default_value=dye
        self.tie(input,m.inputs['Geometry'])
        return m.outputs['Geometry']

    def solid(self,obj,x,y,adjust=(0.,0.,0.)):
        block=self.add('GeometryNodeObjectInfo',x,y,obj['Part'],transform_space='ORIGINAL')
        block.inputs['Object'].default_value=obj
        block.inputs['As Instance'].default_value=False
        move=self.add('GeometryNodeTransform',x+1,y,'Millimetres to assembly')
        move.inputs['Translation'].default_value=np.asarray(obj['Centre (mm)'])*.001+adjust
        self.tie(block.outputs['Geometry'],move.inputs['Geometry'])
        return move.outputs['Geometry']

    def strip(self,solid,tag,x,y):
        attr=self.add('GeometryNodeInputNamedAttribute',x,y-2,ROLE,data_type='INT')
        attr.inputs['Name'].default_value=ROLE
        test=self.add('ShaderNodeMath',x+1,y-1.5,'Surface '+str(tag),operation='COMPARE')
        test.inputs[1].default_value=float(tag);test.inputs[2].default_value=.05
        self.tie(attr.outputs['Attribute'],test.inputs[0])
        selector=self.add('GeometryNodeSeparateGeometry',x+2.15,y,domain='FACE')
        self.tie(solid,selector.inputs['Geometry']);self.tie(test.outputs[0],selector.inputs['Selection'])
        return selector.outputs['Selection']

    def project(self,mask,solid,x,y,registered=False):
        field=self.add('GeometryNodeInputNamedAttribute',x,y-2.35,'Source print',data_type='FLOAT_VECTOR')
        field.inputs['Name'].default_value='Paint'
        src=self.add('GeometryNodeSeparateGeometry',x,y-1.,'Original part only',domain='FACE')
        self.tie(self.input.outputs[0],src.inputs['Geometry']);self.tie(mask,src.inputs['Selection'])
        tex=self.add('GeometryNodeSampleNearestSurface',x+1.1,y-1.,'Transfer UV by closest surface',data_type='FLOAT_VECTOR')
        self.tie(src.outputs['Selection'],tex.inputs['Mesh'])
        self.tie(field.outputs['Attribute'],tex.inputs['Value'])
        write=self.add('GeometryNodeStoreNamedAttribute',x+2.2,y,'Retain Paint corners',data_type='FLOAT2',domain='CORNER')
        write.inputs['Name'].default_value='Paint'
        value=tex.outputs['Value']
        if registered:
            source=self.add('GeometryNodeInputNamedAttribute',x,y-3.7,'Original chart',data_type='FLOAT_VECTOR')
            source.inputs['Name'].default_value=CHART
            uv=source.outputs['Attribute']
            split=self.add('ShaderNodeSeparateXYZ',x+.98,y-3.7)
            self.tie(uv,split.inputs[0])
            test=self.add('ShaderNodeMath',x+1.91,y-3.7,'On the original wall',operation='GREATER_THAN')
            self.tie(split.outputs[0],test.inputs[0])
            test.inputs[1].default_value=-.1
            take=self.add('GeometryNodeSwitch',x+2.12,y-1.51,'Use spline U and V',input_type='VECTOR')
            self.tie(test.outputs[0],take.inputs['Switch'])
            self.tie(value,take.inputs['False'])
            self.tie(uv,take.inputs['True'])
            value=take.outputs[0]
        self.tie(solid,write.inputs['Geometry']);self.tie(value,write.inputs['Value'])
        out=write.outputs['Geometry']
        if registered:
            clear=self.add('GeometryNodeRemoveAttribute',x+3.18,y,'Drop unwrapped coordinates')
            clear.inputs['Name'].default_value=CHART
            self.tie(out,clear.inputs['Geometry'])
            out=clear.outputs['Geometry']
        return out

    def install(self,frames,anchors,kind,dye):
        self.input.location=(-1900,400);self.result.location=(2950,200)
        joint=self.add('GeometryNodeJoinGeometry',11,1,'Retained surface and CAD')
        keep=self.add('GeometryNodeDeleteGeometry',8,2,'Remove old strips once',domain='FACE',mode='ALL')
        self.tie(self.input.outputs[0],keep.inputs['Geometry'])
        self.tie(keep.outputs['Geometry'],joint.inputs['Geometry'])
        self.tie(joint.outputs['Geometry'],self.result.inputs[0])
        prior=None;count=0
        for j,job in enumerate(frames):
            i=job['id'];ref=anchors[i]
            y=-5*j-1
            mask=self.ranges([job])
            mask.node.location=(-710,y*193-170)
            mask.node.inputs[0].links[0].from_node.location=(-925,y*193-180)
            if prior is None:prior=mask
            else:
                union=self.add('FunctionNodeBooleanMath',-6,y,'Accumulate strips',operation='OR')
                self.tie(prior,union.inputs[0]);self.tie(mask,union.inputs[1]);prior=union.outputs[0]
            solid=self.solid(ref,0,y)
            if ROLE in ref:
                count+=json.loads(ref[ROLE])[str(kind)]
                solid=self.strip(solid,kind,2.2,y)
            else:count+=ref['Facets']
            if kind==11:solid=self.project(mask,solid,5.65,y,'Surface chart'in ref)
            body=self.material(solid,ref.data.materials[0],dye,9,y)
            self.tie(body,joint.inputs['Geometry'])
        self.tie(prior,keep.inputs['Selection'])
        return int(count)


def match(sc,record,pool,replace,first=False):
    placed=locate(sc,record)
    if first:assign_bands(sc,placed,pool)
    suited={}
    graph=bpy.context.evaluated_depsgraph_get()
    for old,key,frames,cut,kind in placed:
        obj=old.copy()
        assert obj.data==old.data and old.data.materials
        count=len(old.data.polygons)if cut else len(old.evaluated_get(graph).data.polygons)
        remove=sum(q['end']-q['start']for q in frames)
        assert count>=remove
        unit=Interface(obj,LABEL)
        finish=0
        if cut:
            # The repositioned shoulder is a separate mesh. Its first
            # slot can be the cavity liner. Preserve the actual face
            # assignment, including for single-slot mobile assemblies.
            slots=np.empty(len(old.data.polygons),'i')
            old.data.polygons.foreach_get('material_index',slots)
            chosen=np.unique(np.concatenate([slots[r['start']:r['end']]for r in frames]))
            assert len(chosen)==1
            finish=int(chosen[0])
            assert old.material_slots[finish].material and old.data.materials[finish]
            obj['Painted slot']=finish
        added=unit.install(frames,pool,kind,old.data.materials[finish])
        if finish:
            # A whole replaced solid can leave an empty geometry input.
            # Blender then compacts slots when joining. Pin the face index
            # again before the clearance stack cuts its inner walls.
            slot=unit.add('GeometryNodeSetMaterialIndex',13,1,'Preserve original paint slot')
            slot.inputs['Material Index'].default_value=finish
            edge=unit.result.inputs[0].links[0]
            unit.tie(edge.from_socket,slot.inputs['Geometry'])
            unit.tie(slot.outputs['Geometry'],unit.result.inputs[0])
            unit.result.location.x+=440.
            obj.active_material_index=finish
        if cut and len(obj.modifiers)>1:
            # Registered rocker clearance modifiers stay after the insert.
            obj.modifiers.move(len(obj.modifiers)-1,0)
        obj[KEY]=key
        obj['Input facets']=count
        obj['Replaced facets']=remove
        obj['Installed facets']=added
        obj['Retain clearance']=bool(cut)
        obj['UV transfer']=kind==11
        suited[old]=obj
    assert sum(o['Installed facets'] for o in suited.values())==sum(o['Facets']for o in pool.values())
    replace(sc.collection,suited,'Seat')
    bpy.context.view_layer.update()
    assert all(o in set(sc.objects)for o in suited.values())and not set(suited)&set(sc.objects)
    assert len([o for o in sc.objects if KEY in o])==len(placed)
    return suited


def evaluate(sc,verbose=False):
    graph=bpy.context.evaluated_depsgraph_get()
    result={}
    for obj in sc.objects:
        if KEY not in obj:continue
        k=obj[KEY]
        assert k not in result
        ev=obj.evaluated_get(graph)
        mesh=ev.data
        actual=len(mesh.polygons)
        expected=obj['Input facets']-obj['Replaced facets']+obj['Installed facets']
        if verbose:
            print('Panel',k,actual,expected,mesh.has_custom_normals,len(mesh.materials),mesh.uv_layers.keys(),flush=True)
        assert actual==expected or (obj['Retain clearance']and abs(expected-actual)<max(60,.045*expected)),(k,expected,actual)
        assert obj.visible_get()and ev.active_material
        if obj['UV transfer']:
            attr=mesh.attributes['Paint']
            assert attr.domain=='CORNER' and attr.data_type=='FLOAT2'
            uv=np.empty(len(mesh.loops)*2,'f')
            attr.data.foreach_get('vector',uv)
            assert np.isfinite(uv).all()and np.ptp(uv)>.01,(k,np.ptp(uv))
        if 'Painted slot'in obj:
            # A finite UV attribute alone cannot prove that it reaches
            # the paint shader. Confirm actual face coverage after cuts.
            slot=int(obj['Painted slot'])
            mapping=np.empty(actual,'i')
            mesh.polygons.foreach_get('material_index',mapping)
            fraction=float((mapping==slot).sum()/actual)
            assert fraction>.93,(k,obj.name,slot,np.unique(mapping,return_counts=True))
            mat=ev.material_slots[slot].material
            assert mat and mat.original==obj.material_slots[slot].material.original
            assert 'Inner lining'not in mat.name,(k,mat.name)
        assertion=mesh.has_custom_normals
        xyz=coordinates(mesh)
        assert np.isfinite(xyz).all()
        result[k]=dict(facets=actual,inserted=obj['Installed facets'],custom=assertion)
    return result
