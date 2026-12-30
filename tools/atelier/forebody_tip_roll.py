"""External lip roll, before the first front-wing joint.

Do not scale the nose. Only vertical controls inside the last four leading
stations are eligible. The throat of both vented cars, both lateral datums,
all seam anchors and the old behind-wheel structure remain fixed.
"""
from dataclasses import replace
import numpy as np
from forebody_mould import cubic_station

# X coordinates are relative to the foremost section. The second and third
# numbers displace the crown and keel controls, respectively, in millimetres.
SETTINGS={
    'W17':(7,1.,1.,[(0.,-1.,3.),(3.,-4.,10.),(10.,-6.,11.),(38.,2.,-1.)]),
    'AMR26':(7,1.,1.,[(0.,0.,2.),(5.,-2.,9.),(30.,-3.,12.)]),
    'RB22':(1,1.,.60,[(1.1,0.,-2.),(15.4,0.,-1.)]),
}

def rolled(body,code):
    start,a,b,shifts=SETTINGS[code]
    assert body.name=='Survival cell and nose'
    net=body.data[0].copy()
    x=net[:,:,0].min()
    for i,(dx,up,lo)in enumerate(shifts,start):
        assert abs(net[i,0,0]-x-dx)<.055,(i,dx,net[i,0,0]-x)
        row=net[i,:,1]
        above=np.maximum(row-row[0],0.)**a
        below=np.maximum(row[0]-row,0.)**b
        row+=up*above/cubic_station(above).max()+lo*below/cubic_station(below).max()
    old=body.data[0]
    assert np.array_equal(net[:start],old[:start])
    assert np.array_equal(net[start+len(shifts):],old[start+len(shifts):])
    assert np.array_equal(net[:,:,[0,2]],old[:,:,[0,2]])
    assert np.array_equal(net[:,::16,:],old[:,::16,:])
    return replace(body,data=(net,*body.data[1:]))

def apply(car,parts):
    code=car.code.replace(' ','-')
    fixed=list(parts)
    i,=[i for i,p in enumerate(parts) if p.name=='Survival cell and nose']
    fixed[i]=rolled(parts[i],code)
    return fixed
