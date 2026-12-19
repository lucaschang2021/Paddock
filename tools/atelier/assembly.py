"""Parts common to the grid and parts which vary with the constructor."""
from geometry import Assembly
from running_gear import cockpit, corners, tail
from bodywork import monocoque, engine, sidepod
from aero import floor, boards, front_wing, rear_wing

GROUPS = ('Chassis', 'Front wing', 'Rear wing', 'Sidepod left', 'Sidepod right',
          'Engine cover','Halo','Floor','Front left','Front right','Rear left','Rear right')


def shared():
    a = Assembly()
    floor(a)
    cockpit(a)
    corners(a)
    tail(a)
    return a.pieces


def specific(car):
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
