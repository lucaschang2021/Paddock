"""Use the same two arch nets in the assembled mobile car.

Columns give the two milling allowances and simplification tolerances in
mm. Preserve the T-bar, lower attachment, camera and the common vertex
format. There are no extra pieces, draw calls or per-vertex channels.
"""
from dataclasses import replace
from forebody_brow import BOW,POST,LIP,fillet,unfold
from forebody_live_seats import PLAN,Bench
from forebody_live_mesh import wrap
from forebody_fairing import rolled


CUT={
    'W17':     (.208, .088, .194, .274),
    'SF-26':   (.161, .235, .225, .355),
    'MCL40':   (.184, .088, .213, .211),
    'RB22':    (.184, .172, .244, .3185),
    'AMR26':   (.165, .088, .158, .236),
    'A526':    (.184, .088, .213, .274),
    'FW48':    (.260, .125, .246, .333),
    'VCARB-03':(.184, .088, .213, .292),
    'VF-26':   (.185, .088, .221, .2578),
    'R26':     (.185, .088, .182, .260),
    'MAC-26':  (.165, .125, .206, .284),
}


def fit(code,stock,layout,result):
    r,i,j=[next(index for index,o in enumerate(layout)if o.name==name)for name in (BOW,POST,LIP)]
    assert stock[r].name==BOW and layout[r].kind=='installed'
    active=layout.copy()
    active[i]=fillet(layout[i],stock[r],code)
    active[j]=rolled(code,active[i],unfold(layout[j],code))
    if code=='AMR26':
        # One extra axial sample per knot resolves the steep green throat
        # that would invert a triangle on the eighth-millimetre lattice.
        p=active[j]
        active[j]=replace(p,data=(p.data[0],5,p.data[2]))
    plan=PLAN[code]
    assert set(plan[i][0])=={0,r} and set(plan[j][0])=={r,i}
    bench=Bench(active,{r:stock[r]})
    a,b,c,d=CUT[code]
    finished=result.copy()
    for k,gap,tol in ((i,a,b),(j,c,d)):
        v,f=bench.machine(k,plan[k][0],gap,tol)
        finished[k]=wrap(active[k],(v,f))
    return finished
