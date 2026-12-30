"""Optical checks for the optional FW48 side fairing, in native photo pixels.

The lower edge of the side image is soft. Keep it in the report. The
outermost x checks are independent of the two edge height functions.
No camera is moved between the two variants of a view.
"""
import numpy as np
from geometry import sample
from track_projection import project
from track_root_check import bounds
from forebody_wall_fit import digest, read
from forebody_fw_vane_survey import FRAMES
from forebody_wingcase import CODE,IDS,ROOT

# Columns are pixel centres. Every other column was withheld.
FX=np.arange(1638.,1741.,13.)+.5
FY=np.array([[355.59,357.89,359.97,361.85,363.85,365.67,367.35,369.14],
             [398.83,400.34,402.30,404.07,405.60,406.95,408.75,411.28]])
SX=np.arange(1959.,2006.,9.)+.5
SY=np.array([[484.63,482.4,482.06,482.52,484.03,485.84],
             [499.93,501.59,501.44,500.98,500.98,499.14]])
# Lateral registration from the leading lip and copper shoulder.
# The side overlay is much less precise than the intake crown front-on.
SIDE=np.array([-31.5,12.])


def survey(root,work,parts,lip):
    record=read(root/'Checks/FW48-Vanes.json')
    result=[]
    for index,(frame,sha,rect,_,_) in enumerate(FRAMES):
        view=record['photos'][index]
        assert view['file']==frame and view['sha256']==sha==digest(work.parent/'shared/reference'/frame)
        bank=dict(file=frame,sha256=sha,rect=rect,lens=view['lens'])
        if index==1:
            bank.update(present=False,translation=None)
            result.append(bank)
            continue
        lens=np.array(view['lens'])
        shift=(np.array(view['translation']) if index==0 else SIDE)
        image=[]
        for i in IDS:
            g=sample(parts[i])[0]
            image.append(project(lens,g.reshape(-1,3)).reshape(*g.shape[:2],2))
        raw=np.concatenate([s.reshape(-1,2) for s in image])
        x,obs=(FX,FY) if index==0 else (SX,SY)
        aligned=[g-shift for g in image]
        predicted=bounds(aligned,x)
        minimum,maximum=raw.min(0)-shift,raw.max(0)-shift
        assert np.isfinite(predicted).all()
        err=np.abs(predicted-obs)
        extents=[maximum[0]-1747.]if index==0 else [minimum[0]-1947.4,maximum[0]-2018.5]
        anchor=project(lens,sample(lip)[0][17,18][None])[0]
        bank.update(present=True,translation=shift,lateralDatum=anchor-shift,columns=x,
                  measured=obs,projected=predicted,rawBounds=[raw.min(0),raw.max(0)],
                  trainMAE=err[:,::2].mean(),holdMAE=err[:,1::2].mean(),
                  heightMAE=np.abs(np.ptp(predicted,axis=0)-np.ptp(obs,axis=0)).mean(),
                  outwardOffsets=extents,maximum=err.max())
        print('Housing',index,bank['trainMAE'],bank['holdMAE'],bank['heightMAE'],
              extents,bank['maximum'],bank['lateralDatum'],flush=True)
        result.append(bank)
    return result
