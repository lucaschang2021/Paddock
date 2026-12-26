"""One draw record for mechanically identical Track parts.

Do not change the per-constructor CAD assembly, its part numbering, or its
triangle samples. The runtime already positions the common wheels relative
to XF. Match positions, normals, winding, materials and group byte for byte
before pooling any additional item. A changed model must opt out explicitly.
"""
from functools import lru_cache
from hashlib import sha256

from assembly import shared,specific
from edition import TRACK
from grid import GRID


# Finish is selected by the active car's shader. The two aft sets of
# inspection shoes lie at the same power-unit and cockpit datums. Leave
# the leading set with the individual chassis on its own axle station.
IDENTICAL=frozenset(('Centre return','Centre colour ring','Axle end dome',
          'Drive lobe','Lock witness','Floor winglet','Diffuser return',
          'Gearbox keel','Halo foot','Cockpit return','Driveshaft bellows',
          'Instrument binnacle','Dash return','Halo retention collar',
          'Halo retention pin','Headrest fastener bezel','Headrest fastener core',
          'Driveshaft','Boot clamp','Rocker mounting lug','Exhaust mount foot'))


# Only the aft suspension uses a common datum. A name alone would also
# take the steerable front corners, including the shorter McLaren.
REAR=frozenset(('Lower wishbone','Upright fork cheek','Upright','Track rod',
                'Brake duct fence','Push rod','Rod boot retaining band','Rod end locknut'))
# Endpoints of plain turning parts are not arrays of loft control rings.
# Group 2 uses the same retainer name on the movable rear wing.
REAR_RODS=frozenset(('Pivot retainer','Suspension clevis','Pivot dust seal',
                     'Pivot socket','Damper link ferrule','Rod end boot','Rod end spindle'))


def common_part(p):
    if p.name in REAR_RODS:
        return p.group==0 and p.kind=='rod' and min(p.data[0][0],p.data[1][0])>1000.
    if p.name in REAR:
        return p.group==0 and p.kind=='skin' and p.data[0][:,:,0].min()>1000.
    if p.name in ('Metal skid sector','M6 recessed skid screw'):
        from track_plank import locations
        return any(abs(p.data[1]-x)<49. for x in locations(GRID[0].front)[1:])
    return p.name in IDENTICAL


def signatures(pieces):
    from sculpt import part_mesh
    output=[]
    for p in pieces:
        v,f=part_mesh(p)
        digest=sha256(v.tobytes())
        digest.update(f.tobytes())
        output.append((p.group,p.name,digest.hexdigest()))
    return tuple(sorted(output))


@lru_cache(maxsize=1)
def pool():
    if not TRACK:return [],()
    items=[p for p in specific(GRID[0]) if common_part(p)]
    return items,signatures(items)


def common(items=None):
    return (shared() if items is None else items)+pool()[0]


def unique(car,items=None):
    pieces=specific(car) if items is None else items
    if not TRACK:return pieces
    base=[p for p in pieces if common_part(p)]
    if signatures(base)!=pool()[1]:
        from collections import Counter
        delta=Counter(pool()[1])-Counter(signatures(base))
        raise ValueError((car.code,'Changed shared geometry',sorted({p[1] for p in delta})))
    return [p for p in pieces if not common_part(p)]
