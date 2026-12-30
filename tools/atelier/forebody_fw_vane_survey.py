"""FW48 fin tips in the two images where they can be resolved.

The Bahrain image separates both elements on both sides. The backlit
second edges in the race image are less precise. The side photograph
is included as a visual holdout, without assigning a position to a
hidden tip or mistaking the separate horizontal pod for a winglet.
"""
import numpy as np
from geometry import sample
from track_projection import project
from forebody_fw_vanes import LIP,TABS
from forebody_wall_fit import read,digest

FRAMES=(
    ('gp-williams-7.webp','7264b77f575bc589a3e227b8ec244d7b6b9b2cc9d6432c96b40c73665e7498fe',
     (1204,172,1834,592),(1496.,311.),((1323.,244.),(1318.,252.),(1660.,289.),(1647.,301.))),
    ('bahrain-13-williams.webp','c64059bb0e3956bb255f14cd57454bb755f33793d7497ba5f16e66affd3d8241',
     (1425,72,1692,250),(1557.,131.),((1476.,125.),(1476.,130.),(1625.,119.),(1624.,125.))),
    ('gp-williams-4.webp','af436266cc65c9c0a6316160951952978d9ffb533d9ef84527ee65e60e450b68',
     (1720,310,2200,630),None,None),
)


def assess(old,new,work):
    inlet=read(work/'checks/FW48-InductionStudy.json')['shots']
    side=read(work/'checks/FW48-RoofStudy.json')['shots']
    views=(inlet['Primary'],inlet['Alternate'],side['Alternate'])
    rows=[]
    for view,(frame,sha,box,crown,tips) in zip(views,FRAMES,strict=True):
        source=view['setup']
        assert source['file']==frame and source['sha256']==sha==digest(work.parent/'shared/reference'/frame)
        eye=np.array(source['lens'],float)
        shift=project(eye,sample(old[LIP])[0][17])[18]-crown if crown else np.zeros(2)
        row=dict(file=frame,sha256=sha,rect=box,lens=eye.tolist(),picked=tips,translation=shift.tolist())
        rows.append(row)
        if not tips:
            continue
        for name,parts in (('before',old),('after',new)):
            # Project the centre of the end section. The end chord has
            # finite thickness. Do not snap to the nearest pixel on it.
            points=np.stack([sample(parts[j])[0][-1].mean(0) for j in TABS])
            raw=project(eye,points)
            local=raw-shift
            e=np.linalg.norm(local-tips,axis=1)
            row[name]=dict(raw=raw.tolist(),points=local.tolist(),errors=e.tolist(),
                meanPx=float(e.mean()),maxPx=float(e.max()),
                rawMeanPx=float(np.linalg.norm(raw-tips,axis=1).mean()))
        a,b=row['before'],row['after']
        assert b['meanPx']<a['meanPx']*.3 and b['maxPx']<a['maxPx'] and b['rawMeanPx']<a['rawMeanPx']
    return rows
