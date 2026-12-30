"""Parts common to the grid and parts which vary with the constructor."""
from geometry import Assembly
from edition import TRACK
from running_gear import cockpit, corners, tail
from bodywork import monocoque, engine, sidepod
from aero import floor, boards, front_wing, rear_wing

GROUPS = ('Chassis', 'Front wing', 'Rear wing', 'Sidepod left', 'Sidepod right',
          'Engine cover','Halo','Floor','Front left','Front right','Rear left','Rear right')


def shared():
    a = Assembly()
    if not TRACK:floor(a)
    cockpit(a,studio_harness=not TRACK)
    corners(a,circuit=TRACK)
    if not TRACK:tail(a)
    if TRACK:
        from track_wheels import mount
        from track_trim import fittings
        from track_restraints import restraints
        fittings(a)
        restraints(a)
        return mount([p for p in a.pieces if p.group!=6 and p.name not in ('Pitot stem','Pitot sensor','Nose camera','Camera window')])
    return a.pieces


def specific(car):
    if TRACK:
        from track_body import race_parts
        from track_wheels import mount
        from forebody_mould import selected
        parts=mount(race_parts(car))
        if selected()=='equipped':
            from forebody_optics import form
            parts.extend(form(car))
        return parts
    a = Assembly()
    monocoque(a,car)
    for sign in (-1,1):
        sidepod(a,car,sign)
    engine(a,car)
    front_wing(a,car)
    rear_wing(a,car)
    boards(a,car)
    corners(a,car)
    return a.pieces


def offset(car, group):
    return car.front+1645 if group in (8,9) else 0
