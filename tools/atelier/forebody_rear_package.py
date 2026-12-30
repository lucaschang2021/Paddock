"""A small, named STEP change set, not a duplicate car. Transfer meshes via stdout."""
import argparse, io, json, sys
from pathlib import Path
from hashlib import sha256
import numpy as np
from OCP.BRep import BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopAbs import TopAbs_FACE,TopAbs_REVERSED,TopAbs_SOLID
from OCP.TopoDS import TopoDS
from OCP.TopLoc import TopLoc_Location
from step import (TDocStd_Document,TCollection_ExtendedString,XCAFDoc_DocumentTool,
                  name,colour,XCAFDoc_ColorGen,STEPCAFControl_Writer,IFSelect_RetDone,check,shapes)
from verify import open_assembly
from assembly import shared
from forebody_machine import CARS,SEATS,make
from forebody_rear import axis
from forebody_clevis import inspect

STUDY='Rear pushrod fit'
MODULES={-1:'Inboard set A',1:'Inboard set B',0:'Shell relief'}
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
def method():
    return {k:digest(Path(__file__).with_name('forebody_'+k+'.py'))
            for k in ('machine','rear','clevis')}

def read(p):
    return json.loads(p.read_bytes())
def path_for(root,code):
    return root/(code+'-Rear.step'),root/'Checks'/(code+'-Rear.json')
def write(p,row):
    temp=p.with_suffix('.pending')
    assert not p.is_symlink()and not temp.is_symlink()
    temp.write_text(json.dumps(row,allow_nan=False,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
    temp.replace(p)

def volume(s):
    check(s)
    mass=GProp_GProps()
    BRepGProp.VolumeProperties_s(s,mass,1.e-8,True,False)
    assert mass.Mass()>0
    return mass.Mass()

def export(dst,c,packet,*,study=STUDY,modules=MODULES):
    doc=TDocStd_Document(TCollection_ExtendedString('XmlXCAF'))
    tools=XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    colours=XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    origin=TopLoc_Location()
    main=name(tools.NewShape(),f'Paddock - {c.team} {c.code} - {study}')
    groups={}
    for sg,heading in modules.items():
        groups[sg]=name(tools.NewShape(),heading)
        name(tools.AddComponent(main,groups[sg],origin),heading)
    entries=[]
    start=len(shared())
    for i,s in sorted(packet['work'].items()):
        p=packet['parts'][i]
        sign,role=packet['modes'][i]
        title=f'{i+start:04d} {p.name}'
        target=name(tools.AddShape(s,False),title)
        colours.SetColor(target,colour(c,p.material,p),XCAFDoc_ColorGen)
        name(tools.AddComponent(groups[sign],target,origin),title)
        item=dict(id=i+start,title=title,part=p.name,group=p.group,sg=sign,role=role,
                  material=p.material,volume=volume(s),local=i,replace=i<packet['original'])
        entries.append(item)
    tools.UpdateAssemblies()
    writer=STEPCAFControl_Writer()
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    if not writer.Transfer(doc)or writer.Write(str(dst))!=IFSelect_RetDone:raise ValueError(str(dst))
    return entries

def reimport(path,c,entries,*,study=STUDY,modules=MODULES):
    doc,tree,colours,groups,children=open_assembly(path,c,study=study,modules=list(modules.values()))
    index={title:children(group)for title,group in groups.items()}
    assert sum(map(len,index.values()))==len(entries)
    parts={}
    for r in entries:
        data=index[modules[r['sg']]][r['title']]
        part,=shapes(tree.GetShape_s(data),TopAbs_SOLID)
        delta=abs(volume(part)-r['volume'])
        r['reopenVolumeDelta']=delta
        assert delta<max(.002,.000002*r['volume']),(r['title'],r['volume'],delta)
        parts[r['local']]=part
    return parts

def mesh(solid,wide):
    chord=.112 if wide else .046
    # MCL40 has a pair of very short tangencies on the outer cowl.
    # Ask OCC to avoid microscopic interior faces at that surface.
    if wide==2:
        from OCP.IMeshTools import IMeshTools_Parameters
        settings=IMeshTools_Parameters()
        settings.Deflection=chord
        settings.Angle=.26
        settings.AngleInterior=.45
        settings.DeflectionInterior=.12
        settings.MinSize=.045
        quality=BRepMesh_IncrementalMesh(solid,settings)
    else:
        quality=BRepMesh_IncrementalMesh(solid,chord,False,.16,False)
    if not quality.IsDone():raise ValueError('tessellation')
    rows=[]
    faces=[]
    count=0
    for raw in shapes(solid,TopAbs_FACE):
        face=TopoDS.Face(raw)
        loc=TopLoc_Location()
        tess=BRep_Tool.Triangulation_s(face,loc)
        assert tess and tess.NbTriangles()
        tr=loc.Transformation()
        nodes=[tess.Node(i+1).Transformed(tr)for i in range(tess.NbNodes())]
        v=np.array([(p.X(),p.Y(),p.Z())for p in nodes])
        f=np.array([tess.Triangle(i+1).Get()for i in range(tess.NbTriangles())],dtype='i')-1
        if face.Orientation()==TopAbs_REVERSED:f=f[:,::-1]
        rows.append(v)
        faces.append(f+count)
        count+=len(v)
    verts=np.vstack(rows)
    raw=np.vstack(faces)
    for tol in (1.e-6,1.e-5,.0001):
        _,ids,reverse=np.unique(np.rint(verts/tol).astype('int64'),axis=0,return_inverse=True,return_index=True)
        v=verts[ids]
        f=reverse.reshape(-1)[raw]
        f=f[(f[:,0]!=f[:,1])&(f[:,0]!=f[:,2])&(f[:,1]!=f[:,2])]
        edges=f[:,[0,1,1,2,2,0]].reshape(-1,2)
        keys=edges[:,0]*len(v)+edges[:,1]
        reversed_keys=edges[:,1]*len(v)+edges[:,0]
        if len(np.unique(keys))==len(keys)and np.array_equal(np.sort(keys),np.sort(reversed_keys)):break
    else:raise ValueError(('open mesh',len(v),len(f)))
    a,b,c=(v-v[0])[f].transpose(1,0,2)
    vol=float(np.einsum('ij,ij->',a,np.cross(b,c))/6.)
    assert vol>0 and abs(vol/check(solid)-1.)<.025,('mesh volume',vol,check(solid))
    return v,f.astype('i')

def sampling(code,item):
    if code=='MCL40'and item['part']=='Engine cowling':return 2
    return int(item['role']==13)

def transfer(root,code):
    path,stamp=path_for(root,code)
    info=read(stamp)
    assert digest(path)==info['sha256']
    c=CARS[code]
    solids=reimport(path,c,info['items'])
    arrays={}
    for item in info['items']:
        v,f=mesh(solids[item['local']],sampling(code,item))
        v[:,0]-=c.front
        arrays['v'+str(item['id'])]=(v*.001).astype('f')
        arrays['f'+str(item['id'])]=f
    buf=io.BytesIO()
    np.savez(buf,**arrays)
    sys.stdout.buffer.write(b'PADOCK_GEAR_V1\n'+buf.getvalue())

def install(root,code):
    src=read(root/'Assembly.json')[code]
    path,stamp=path_for(root,code)
    original=root/src['file']
    assert digest(original)==src['sha256']and not path.is_symlink()
    trial=None
    if stamp.is_file()and path.is_file():
        prior=read(stamp)
        assert prior['sha256']==digest(path) and prior['geometry']==src['sha256']
        if prior['seat']==list(SEATS[code]):
            print('Retained',code,flush=True)
            return
        # A revised image registration may replace only an unlinked trial.
        # Never invalidate a released file or a user-edited change set.
        assert not (root/'Checks'/'RearSet.json').exists()and not (root/'RearSet.blend').exists()
        trial=dict(sha256=prior['sha256'],seat=prior['seat'],angle=prior['angle'])
    else:assert not path.exists()and not stamp.exists(),path
    candidate=path.with_suffix('.pending')
    assert not candidate.is_symlink()
    c=CARS[code]
    packet=make(code,True)
    assert packet['original']+len(shared())==src['count']
    items=export(candidate,c,packet)
    solids=reimport(candidate,c,items)
    print(code,'Reopened',len(solids),flush=True)
    for it in items:
        try:
            v,t=mesh(solids[it['local']],sampling(code,it))
        except Exception:
            print(code,it['title'],flush=True)
            raise
        it['vertices']=len(v)
        it['triangles']=len(t)
    for sign in (-1,1):
        linked,overlap=inspect([solids[i]for i in packet['links'][sign]])
        assert len(linked)>=11 and not overlap,(code,sign,linked,overlap)
    assert digest(original)==src['sha256']
    if trial:assert digest(path)==trial['sha256']
    else:assert not path.exists()
    candidate.replace(path)
    p,q=axis(c,1)
    info=dict(method=method(),file=path.name,sha256=digest(path),geometry=src['sha256'],items=items,seat=SEATS[code],
              ends=[p.tolist(),q.tolist()],angle=float(np.rad2deg(np.arcsin((p-q)[1]/np.linalg.norm(p-q)))),
              sourcePairs=packet['sourcePairs'],sides=packet['bonds'],parts=len(items),checked=packet['checks'],
              contact=packet['seats'],count=src['count']+sum(not v['replace']for v in items))
    if trial:info['priorTrial']=trial
    write(stamp,info)
    print('Installed',code,len(items),info['count'],path.stat().st_size,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('mode',choices=('install','transfer'))
    p.add_argument('codes',nargs='*')
    opts=p.parse_args()
    assert __debug__ and opts.root.name=='Forebody'
    if opts.mode=='transfer':
        code,=opts.codes
        transfer(opts.root,code)
    else:
        for key in opts.codes or SEATS:install(opts.root,key)
