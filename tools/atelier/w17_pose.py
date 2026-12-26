"""Shared optical datums for the two W17 detail photographs (metres).

Body coordinates are +Y up and the nose faces -X.  The Blender basis is
(X, -Z, Y). The top camera is orthographic with a small transverse tilt.
"""
from math import sin, cos, hypot

FRONT=(7.19,.489,.404,2.172)
TOP=(.4225,.0272,.0683,2.3445)
FRONT_X=-1.62
TOP_HEIGHT=.655


def head_on(pose=FRONT):
    d,height,centre,span=pose
    return (-d,0.,height),(FRONT_X,0.,centre),hypot(d+FRONT_X,height-centre),span


def overhead(pose=TOP):
    x,z,angle,span=pose
    # Remain clear of every part of the airbox and the upper edge of the fin.
    length=5.71-TOP_HEIGHT
    return (x,-z-length*sin(angle),TOP_HEIGHT+length*cos(angle)),(angle,0.,0.),span
