"""Stationed outer fairings for the native and offline viewer mesh.

All dimensions in mm, Y up. Use the same shoulder and fairing control
nets as the editable STEP. Machine only concealed mating faces. This is
a two-pass trim since the rail is also the shoulder's tool. Do not feed a
tessellated shoulder's bore back into the laminate as a second cutter.
"""
from forebody_cheek import ROWS,SHELL,saddle,shoulder
from forebody_axle import inflate
from forebody_live_seats import Bench
from forebody_live_mesh import body
from forebody_wake_live import packed_part
from sculpt import part_mesh

# Hidden clearances to the shoulder, hoop and local simplification error.
# Calibrated separately where mirrored cuts land on different diagonals
# on the 1/8 mm grid. Topology and both contact sets are checked again
# after quantisation by forebody_drive_check, independent of this table.
STD=(.232,.203,.100)
SECOND=(.238,.209,.100)
CLEAR=(.214,.214,.100)
GAPS={
    'W17':(STD,SECOND),
    'SF-26':(STD,(.307,.245,.100)),
    'MCL40':((.214,.214,.130),(.214,.214,.114)),
    'RB22':(CLEAR,STD),
    'A526':(STD,STD),
    'FW48':(STD,(.232,.203,.130)),
    'VCARB-03':(STD,STD),
    'VF-26':((.232,.203,.130),STD),
    'R26':(STD,CLEAR),
    'MAC-26':((.232,.203,.082),SECOND)}
assert set(ROWS)==set(GAPS)


def guides(code,stock):
    if code=='AMR26':return stock
    layout=stock.copy()
    lids=[i for i,p in enumerate(stock) if p.name==SHELL]
    assert [stock[i].group for i in lids]==[3,4]
    if code=='MCL40':
        assert lids==[102,170]
        for i in lids:layout[i]=shoulder(stock[i])
    return layout


def finish(code,original,layout,current):
    if code=='AMR26':return current
    stock={i:p for i,p in enumerate(original)if p.name in ('Halo foot','Halo')}
    blanks=layout.copy()
    for i,p in enumerate(blanks):
        if p.name==SHELL and code=='MCL40':blanks[i]=shoulder(original[i])
    station=Bench(blanks,stock)
    rail,=[i for i,p in enumerate(layout)if p.name=='Halo']
    sides=[i for i,p in enumerate(layout)if p.name==SHELL]
    assert len(sides)==2 and all(current[i].kind=='installed' for i in sides)
    result=current.copy()
    for sign,i,(pad,gap,tol)in zip((-1,1),sides,GAPS[code]):
        part=saddle(code,sign)
        shell=body(part_mesh(part))-body(inflate(station.mesh(i),pad))-body(station.blank(rail,gap))
        main,*chips=sorted(shell.decompose(),key=lambda s:-s.volume())
        assert sum(abs(b.volume())for b in chips)<25.
        result.append(packed_part(part,main,tol,36.))
    return result
