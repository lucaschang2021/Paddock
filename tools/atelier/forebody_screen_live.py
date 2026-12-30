"""A subpixel, volume-compensated sampling of the five R26 inlet blades.

Native world coordinates are quantized to eighths of a mm. Uniform coarse
rings underestimated the small section areas. Limit the compensation to
0.04 mm on the spanwise ordinate and leave all seating planes unchanged.
The STEP surfaces and high-detail render meshes do not use this allowance.
"""
from dataclasses import replace
import numpy as np
from forebody_screen import LOCAL,CENTRES,assembly


def sampled(source,z):
    from sculpt import part_mesh
    if abs(z)>10.:
        steps=4
        samples=tuple(k+.5 for k in range(12))
        extension=.037
    elif z:
        steps=5
        samples=(.5,1.5,4.5,5.5,6.5,7.5,10.5,11.5)
        extension=.031
    else:
        steps=5
        samples=(1.5,2.5,3.5,4.5,7.5,8.5,9.5,10.5)
        extension=.033
    loft=replace(source,data=(source.data[0],steps,1),section_samples=samples,packed_fan=True)
    v,f=part_mesh(loft)
    old=v[:,2].copy()
    v[:,2]+=extension*(v[:,2]-z)
    assert float(np.max(np.abs(v[:,2]-old)))<.04
    # Correct the analytic normals by the inverse transpose.
    v[:,5]/=1.+extension
    v[:,3:6]/=np.linalg.norm(v[:,3:6],axis=1)[:,None]
    return replace(source,kind='installed',data=(v,f))


def fit(parts):
    items=assembly(parts)
    rendered=[sampled(p,z)for p,z in zip(items,CENTRES,strict=True)]
    for i,obj in zip(LOCAL,rendered[:4],strict=True):parts[i]=obj
    parts.append(rendered[-1])
    return parts
