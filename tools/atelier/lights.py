"""Rectangular fixtures shared by the Cycles scene and the diffuse transport bake.

Positions and sizes are in metres, +Y up, the nose towards -X. Each emitter's
three power settings apply to the standard, wet and overhead sets, respectively.
"""
from typing import NamedTuple

X = (1,0,0)
Z = (0,0,-1)
TARGET = (-.35,.41,0.)


class Panel(NamedTuple):
    name: str
    source: tuple
    aim: tuple
    size: tuple
    power: tuple
    colour: tuple = (1.,.946,.881)
    axis: tuple = X


def panels():
    yield Panel('Key • diffusion silk',(-.5,4.33,2.55),TARGET,(5.5,1.48),(810,430,810))
    yield Panel('Fill • silver reflector',(1.85,3.66,-3.05),TARGET,(4.15,1.45),
                (545,305,545),(.817,.895,1.))
    yield Panel('Top sweep',(-.52,4.7,-.58),(-.62,.29,0.),(5.7,.112),(156,125,0))
    yield Panel('Top sweep',(-.52,4.7,.14),(-.62,.29,0.),(5.7,.112),(0,0,66))
    yield Panel('Cool strip',(.86,1.66,2.95),(.29,.47,0.),(5.52,.114),(166,)*3,(.787,.868,1.))
    yield Panel('Warm strip',(-.63,1.26,-2.66),(-.85,.43,0.),(4.95,.104),(215,)*3,(1.,.822,.631))
    yield Panel('Nose catchlight',(-3.35,2.69,.62),(-1.93,.354,0.),(1.81,.139),(51,)*3,axis=Z)
    for s in (1,-1):
        yield Panel('Shoulder grazing strip',(.57,1.02,1.41*s),(-1.6,.41,.76*s),(.103,1.26),
                    (0,158,0),(1.,.864,.717),Z)
        yield Panel('Back edge',(2.72,1.52,2.46*s),(-1.26,.45,0.),(.183,2.64),
                    (0,363,0),(1.,.844,.628),Z)
    yield Panel('Halo reflection',(-1.09,1.58,-2.23),(-.26,.67,0.),(1.38,.145),(0,0,154))
    yield Panel('Rear sweep',(3.46,2.75,-1.39),(1.2,.447,0.),(3.7,.35),(407,0,0),(1.,.86,.721),Z)
    yield Panel('Front bank',(-3.67,2.31,-1.71),(-1.56,.34,0.),(2.73,.77),(184,0,0),(.915,.926,1.),Z)


def blender(p):
    return p[0], -p[2], p[1]


def detail_panels():
    """Additional close-up returns in the portrait and custom camera sets."""
    yield Panel('Forward strip',(-3.48,1.44,-.04),(-2.34,.11,0.),(2.76,.041),
                (0,47,0),(.98,.985,1.),Z)
    for s in (1,-1):
        yield Panel('Slick shoulder',(-1.68,.98,1.42*s),(-1.65,.33,.86*s),
                    (.84,.048),(0,24,0),(1.,.93,.81))
    yield Panel('Harness reveal',(-.69,1.66,-.56),(-.16,.46,-.01),(.49,.164),
                (0,0,26),(.93,.974,1.))
    yield Panel('Silver return',(1.94,1.99,.94),(.33,.62,0.),(2.61,.074),
                (0,0,65),(1.,.946,.874),Z)


def concrete_panels():
    """Stable order of the standard and overhead light apertures in Atelier.shade."""
    return tuple(p for p in (*panels(),*detail_panels()) if p.power[0] or p.power[2])


def inspection_panels():
    """Moving inspection arch at X=0. The slider translates it along the car."""
    tint = (.902,.959,1.)
    yield Panel('Inspection crown',(0.,2.34,0.),(0.,0.,0.),(.084,4.6),(138.,)*3,tint)
    for side,label in ((1,'right'),(-1,'left')):
        yield Panel('Inspection '+label,(0.,1.17,2.34*side),(0.,1.17,0.),(.084,2.22),(68.,)*3,tint)


def panel_axes(panel):
    """Axes of a rectangular area emitter, with local -Z along the beam."""
    def unit(p):
        length = sum(c*c for c in p)**.5
        return tuple(c/length for c in p)

    def cross(a,b):
        return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])

    z = unit(tuple(a-b for a,b in zip(panel.source,panel.aim)))
    y = unit(cross(z,panel.axis))
    return cross(y,z),y,z


def wet_sources(side):
    """The two low lamps that dominate specular return from the wet slab."""
    return (Panel('Haze backlight',(6.28,1.78,1.35*side),(3.,.84,1.38*side),
                  (.55,1.1),(0,64,0),(1.,.91,.69),Z),
            next(p for p in panels() if p.name=='Shoulder grazing strip' and p.source[2]*side>0))
