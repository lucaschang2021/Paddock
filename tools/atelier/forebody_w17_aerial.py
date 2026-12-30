"""W17: resolve the two near-coincident forward aerials from the rear lead.

Dimensions here are fits to photographs. Use the existing crown rather
than an extrapolated airbox roof. Keep the lens and tower interfaces.
"""
from geometry import Assembly

CODE = 'W17'
LABEL = CODE + '-Aerials'
FIRST = 1019
SHELL = 175
OLD = (196,197,198,199)
EXTRA = (FIRST,FIRST+1)
IDS = OLD+EXTRA
# Two transverse feet followed by one centreline station. The numbering
# retains the original rear fin and socket at 198/199.
AXES = ((262.,-42.5,1120.), (347.9,0.,1110.), (262.,42.5,1120.))


def cluster(mobile=False):
    a = Assembly()
    a.group = 5
    for x,z,h in AXES:
        label = 'Telemetry antenna' if z else 'Aerial lead'
        # Start inside the elastomer collar, not inside the optical case.
        # The middle section carries the rake. Keep a tiny rolled shoulder
        # and a small flat on the top rather than a pointed end.
        rows = [(1084.50,-11.1,11.1,7.85),
                (1087.25,-11.65,11.65,8.08),
                (1090.25,-11.45,11.60,8.01),
                (h-2.14,-6.07,10.87,5.71),
                (h-.46,-5.53,10.23,5.17),
                (h,-4.38,9.08,4.29)]
        seat = [(1081.80,-16.05,16.05,11.98),
                (1084.07,-16.36,16.36,12.08),
                (1085.77,-16.04,16.04,11.75),
                (1086.63,-15.60,15.60,10.96),
                (1086.97,-14.08,14.08,10.05)]
        for name,sections,shape in ((label,rows,.78), ('Aerial grommet',seat,.72)):
            a.loft(name,6,[(y,x+l,x+r,w) for y,l,r,w in sections],
                   shape,16,axis=1,steps=2 if mobile else 4,around=2)
            p = a.pieces[-1]
            p.data[0][:,:,2] += z
            p.packed_fan = True
    assert len(a.pieces)==6
    return a.pieces


def apply(car, parts, mobile=True):
    assert car.id=='mercedes' and parts[SHELL].name=='Onboard camera'
    assert len(parts)==(FIRST if mobile else 1002)
    out = list(parts)
    for i,p in zip(IDS,cluster(mobile),strict=True):
        if i in OLD:
            assert (p.name,p.material,p.group)==(parts[i].name,6,5)
            out[i]=p
        else:
            assert len(out)==i if mobile else len(out)==1002+i-FIRST
            out.append(p)
    return out
