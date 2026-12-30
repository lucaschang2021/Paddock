"""Read the datum from the approved SF-26, form the front detail and verify
the STEP, uncompressed mesh, integer mesh and relative image dimensions.
This is an exterior study. The depth of the recess is a design choice.
"""
import sys
from pathlib import Path
import numpy as np
from forebody_arch import CARS,FRONT,read,save,digest
from forebody_socket_fit import reimport,export
from forebody_front_package import fingerprint
from forebody_stays import (PYLON,SHOE,FACE,MID,WIDTH,HEIGHT,RADIUS,LIP,DEPTH,
                             fittings,finish,terminal)
from forebody_photograph import mounted
from sculpt import part_mesh
from track_projection import project

KIT=dict(study='Front bridge and aperture',modules={0:'Moulded tip',1:'Mainplane stays'})
NAME='SF-26'
BODY=(0,)+PYLON+SHOE
# Fitted to wheels, camera and rear wing on the 894 x 672 crop with
# origin (196,698). Translate the crop to the mouth for the LOCAL study.
# Reads are hand traces, uncertain by about two source pixels.
POSE=[-0.8197652191588659,1.1818495596972736,-0.79617498135744,190,0.43666797924107453,464.9494466183959,403.5013993521306]
MARKS={510:[388.,398.,490.,504.],515:[387.,395.,494.,506.],
       520:[385.,394.,496.,508.],525:[383.,393.,498.,508.],
       531:[382.,391.,498.,508.],539:[382.,391.,498.,508.]}


def project_front(x,pose=POSE):
    pin=project(pose,np.array([[FACE,MID,0.]]))
    return project(pose,x)-pin+[444.5,510.5]


def widths(parts,pose=POSE):
    cuts={y:[]for y in MARKS}
    for i in PYLON:
        v,f=part_mesh(parts[i])
        q=project_front(v[:,:3],pose)[f]
        r=np.roll(q,-1,axis=1)
        for y,line in cuts.items():
            sel=(q[:,:,1]<=y)!=(r[:,:,1]<=y)
            a,b=q[sel],r[sel]
            d=a[:,0]+(y-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1])
            line.extend([d.min(),d.max()])
    levels=np.sort(list(cuts.values()),axis=1)
    diff=levels-np.array(list(MARKS.values()))
    return dict(edges=levels.round(3).tolist(),mae=float(abs(diff).mean()),
                p90=float(np.percentile(abs(diff),90.)),peak=float(abs(diff).max()))


def trace(before,after,ref):
    old,new=widths(before),widths(after)
    assert old['mae']>3. and new['mae']<1.6 and new['mae']<.4*old['mae']
    x=project_front(np.array([[FACE,MID-HEIGHT*.5,-WIDTH*.5],[FACE,MID+HEIGHT*.5,WIDTH*.5]]))
    return dict(photo=ref.name,sha256=digest(ref),crop=[196,698,1090,1370],pose=POSE,
                anchor=[444.5,510.5],handPx=MARKS,before=old,after=new,
                portPx=np.abs(np.subtract(*x)).round(3).tolist(),tolerancePx=2.,
                label='Local registration. Trace points estimated on the same photograph used in fitting.')


def signed():
    return {name:digest(Path(__file__).with_name(name+'.py')) for name in
            ('forebody_stays','forebody_stays_fit')}


def geometry():
    c,b=mounted(NAME)
    from forebody_intakes import revise
    profile=read(Path(__file__).with_name('forebody_cap_profiles.json'))[NAME]
    assert fingerprint(b[0].data[0])==profile['parent']
    old=revise(NAME,b,profile)
    new=fittings(old)
    new[0]=finish(old[0])
    return c,old,new


def crossing(c,old,new):
    import trimesh
    from compact_faces import display_faces
    from forebody_checks import mesh_verify,travel,static_pairs,validate_solid
    from track_bridge_check import embed
    from forebody_checks import sample_layers
    stats={}
    for i in BODY:
        piece=new[i]
        v,f=part_mesh(piece)
        r=stats[i]=mesh_verify(piece,True)
        if i:r['volume']=validate_solid(c,piece)
        source=v.astype('f')
        encoded=np.rint(np.column_stack((source[:,:3]*8,source[:,3:6]*32767,source[:,6]))).astype('<i2')
        g=display_faces(encoded,f,source)
        m=trimesh.Trimesh(encoded[:,:3]/8.,g)
        assert m.is_volume and m.is_watertight and m.euler_number==2 and len(g)==len(f)
        r['packedVolume']=float(m.volume)
    pairs,n=static_pairs(c,old,PYLON+SHOE)
    other,m=static_pairs(c,new,PYLON+SHOE)
    assert pairs==other and len(pairs)==6
    assert np.allclose(part_mesh(old[0])[0],new[0].data[0][:len(part_mesh(old[0])[0])],rtol=0.,atol=0.)
    layers=sample_layers(new)
    check=[embed(layers,i,'Main plane') for i in (1,2)]
    return dict(mesh=stats,contacts=sorted(pairs),tested=[n,m],embedded=check,travel=travel(c,new,25))


def mill(parent):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.TopAbs import TopAbs_EDGE,TopAbs_SOLID
    from OCP.TopoDS import TopoDS
    from step import check,shapes
    from forebody_inlay import broad,machine,volume
    def radius(item,gauge,where,count):
        arc=BRepFilletAPI_MakeFillet(item)
        edges=[]
        for edge in shapes(item,TopAbs_EDGE):
            p=TopoDS.Edge(edge)
            if any(p.IsSame(q)for q in edges) or not where(broad(p)):continue
            arc.Add(gauge,p)
            edges.append(p)
        assert len(edges)==count,(len(edges),count)
        arc.Build()
        assert arc.IsDone()
        s,=shapes(arc.Shape(),TopAbs_SOLID)
        check(s)
        return s
    blank=BRepPrimAPI_MakeBox(gp_Pnt(FACE-2.,-WIDTH*.5,MID-HEIGHT*.5),
                              gp_Pnt(FACE+DEPTH,WIDTH*.5,MID+HEIGHT*.5)).Solid()
    tool=radius(blank,RADIUS,lambda box:np.ptp(box[:,0])>DEPTH,4)
    cut,details=machine(parent,[tool])
    assert not details['offcuts']
    def mouth(box):
        return (np.max(abs(box[:,0]-FACE))<.01 and np.max(abs(box[:,1]))<WIDTH*.5+.1
                and np.max(abs(box[:,2]-MID))<HEIGHT*.5+.1)
    result=radius(cut,LIP,mouth,8)
    delta=volume(parent)-volume(result)
    flat=(WIDTH*HEIGHT+(np.pi-4.)*RADIUS**2)*DEPTH
    assert np.max(abs(broad(parent)-broad(result)))<.0003
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    box=BRepPrimAPI_MakeBox(gp_Pnt(FACE,-WIDTH*.5-1.,MID-HEIGHT*.5-1.),
                             gp_Pnt(FACE+DEPTH+1.,WIDTH*.5+1.,MID+HEIGHT*.5+1.)).Solid()
    removed,=shapes(BRepAlgoAPI_Cut(box,result).Shape(),TopAbs_SOLID)
    measured=volume(removed)
    peri=2.*(WIDTH+HEIGHT)+(2.*np.pi-8.)*RADIUS
    extra=peri*LIP**2*(1.-np.pi/4.)+np.pi*LIP**3*(5./3.-np.pi/2.)
    # The large spline's integral changes by about 3e-8 with a new trim.
    # Check the actual local void against the exact parallel-curve integral
    # instead of subtracting two half-billion mm^3 estimates.
    assert abs(measured-flat-extra)<.05
    assert abs(measured-delta)<.00000012*volume(parent)
    return result,dict(net=measured,wallVolume=flat,lipVolume=measured-flat,
                       analytic=flat+extra,shellIntegrationDelta=delta-measured)


def source(folder):
    base=folder/(NAME+'.step')
    row=read(folder/'Checks'/(NAME+'-Cap.json'))['step']
    assert row['file']==NAME+'-Cap.step'and digest(folder/row['file'])==row['sha256']
    assert row['items'][0]['id']==683
    return {base.name:digest(base),row['file']:row['sha256'],
            'Checks/'+NAME+'-Cap.json':digest(folder/'Checks'/(NAME+'-Cap.json'))}


def verify(root,record):
    assert record['source']==source(root) and record['authors']==signed()
    assert record['code']==NAME and record['file']==NAME+'-Pylons.step'
    assert digest(root/record['file'])==record['sha256']
    assert record['validation']['travel']['newContacts']==0
    assert record['validation']['travel']['poses']==25
    assert len(record['items'])==5 and {t['local']for t in record['items']}==set(BODY)
    for t in record['items']:
        assert t['replace'] and t['id']==683+t['local'] and t['sg']==int(t['local']!=0)
    assert record['photo']['after']['mae']<1.6


def execute(root,ref,trial=False):
    from step import build,check
    from OCP.BOPAlgo import BOPAlgo_CheckerSI
    from forebody_rear_package import volume
    out=root/(NAME+'-Pylons.step')
    note=root/'Checks'/(out.stem+'.json')
    temp=out.with_suffix('.pending')
    assert not any(p.is_symlink()for p in (out,note,temp))
    if out.exists()or note.exists():
        r=read(note)
        verify(root,r)
        assert r['photo']['sha256']==digest(ref)
        print('Verified',out.name,flush=True)
        return r
    assert not temp.exists()
    c,p,q=geometry()
    provenance=source(root)
    view=trace(p,q,ref)
    print('Bridge | mean projection deviation (px)',view['before']['mae'],view['after']['mae'],flush=True)
    cap=read(root/'Checks'/(NAME+'-Cap.json'))['step']
    assert cap['items'][0]['net']==fingerprint(p[0].data[0])
    parent=reimport(root/cap['file'],c,cap['items'],study='Front details',modules={0:FRONT[0]})[0]
    shell,method=mill(parent)
    print('Milled',method,flush=True)
    solids={0:shell}
    solids.update({i:build(q[i],0)for i in PYLON+SHOE})
    validation=crossing(c,p,q)
    print('Contacts and 25 flap positions verified',flush=True)
    packet=dict(work=solids,parts={i:q[i]for i in BODY},
                modes={i:(int(i!=0),'port'if i==0 else 'shoe'if i in SHOE else 'stay')for i in BODY},
                original=len(p))
    with temp.open('xb'):pass
    try:
        items=export(temp,c,packet,**KIT)
        loaded=reimport(temp,c,items,**KIT)
        for rec in items:
            i=rec['local']
            s=loaded[i]
            check(s)
            si=BOPAlgo_CheckerSI()
            si.AddArgument(s)
            si.SetLevelOfCheck(5)
            si.SetRunParallel(False)
            si.SetNonDestructive(True)
            si.Perform()
            assert not si.HasErrors()and not si.DS().Interferences().Extent(),i
            rec['baseline']=fingerprint(p[i].data[0])
            rec['net']=fingerprint(q[i].data[0])
            rec['facets']=fingerprint(part_mesh(q[i])[1].astype('<i4'))
            rec['delta']=abs(rec['volume']-volume(s))
            assert rec['delta']<max(.002,2.e-6*rec['volume'])
        record=dict(code=NAME,file=out.name,sha256=digest(temp),source=provenance,authors=signed(),
                    items=items,validation=validation,photo=view,milling=method,
                    designMM=dict(width=WIDTH,height=HEIGHT,radius=RADIUS,lip=LIP,inferredDepth=DEPTH))
        if not trial:
            temp.rename(out)
            save(note,record)
            verify(root,read(note))
        print('Verified',len(items),'solids',flush=True)
        return record
    finally:
        if temp.is_file() and not temp.is_symlink():temp.unlink()


if __name__=='__main__':
    execute(Path(sys.argv[1]),Path(sys.argv[2]),'--trial'in sys.argv)
