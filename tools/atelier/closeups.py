"""Individual inspection cameras, shared by Metal, WebGL and Blender.

Yaw and elevation are radians. The centre and the width across the
focus plane are in metres, using the model's +Y up convention.
"""
import math

# Coordinates of the physical paint camera in Blender's Z-up frame.
# Keep the same entrance pupil in the live orbit and the exported scene.
PAINT_LENS = ((-1.39,-2.22,2.76),(.013,-.421,.589),1.43)


def paint_camera():
    position,focus,span=PAINT_LENS
    dx,dy,dz=(a-b for a,b in zip(position,focus))
    return dict(centre=[focus[0],focus[2],-focus[1]],span=span,
                yaw=math.atan2(dx,-dy),pitch=math.atan2(dz,math.hypot(dx,dy)))


def orbit_distance(view):
    if view==12:
        return math.dist(*PAINT_LENS[:2])
    return 9.5 if view==5 else 9.


POSES = {
    'mercedes':     (-.740, .257, 1.59, (-.221,.501,.488)),
    'ferrari':      ( .498, .236, 1.56, ( .816,.731,.112)),
    'mclaren':      ( .629, .608, 2.08, ( .531,.493,.441)),
    'redbull':      ( .846, .751, 2.14, ( .688,.581,.142)),
    'aston_martin': (-1.19, .219, 1.12, ( .259,.887,.041)),
    'alpine':       ( .252,1.018, 1.92, ( .421,.635,.381)),
    'williams':     (-.985, .184, 1.38, (-.385,.503,.478)),
    'rb':           (-2.03, .191, 1.05, ( .312,.853,-.033)),
    'haas':         (-.191, .224, 2.16, ( .457,.459,.468)),
    'audi':         (-.816, .284, 1.49, (-.240,.464,.415)),
    'cadillac':     (-1.46, .173, 1.35, (-1.42,.392,.339)),
}


def closeup(team):
    yaw,pitch,span,centre=POSES[team]
    return dict(yaw=yaw,pitch=pitch,span=span,centre=list(centre))
