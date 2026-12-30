"""W17 engine-cover artwork in developed coordinates, millimetres.

Two opposed, independently calibrated photographs constrain the tangential
sweep. The overhead detail fixes the alternating rows next to the fin.
The height and breadth coordinates are deliberately mixed so that the same
continuous mark follows both the curved crown and the steep shoulder ledge.
The fin, wordmarks and suspension use different paint domains.
"""
from pathlib import Path
from hashlib import sha256

# X, 0.60 * half breadth - 0.80 * height, tip radius. The final tip is
# visible from overhead only. These are finite pieces, not a repeating tile.
FOIL = (
    (844, -597, 21),
    (939, -631, 26),
    (1027, -604, 31),
    (1118, -555, 37),
    (1212, -507, 36),
    (1305, -462, 28),
    (1386, -457, 14),
    (932, -550, 33),
    (1024, -504, 45),
    (1114, -459, 42),
    (1211, -412, 36),
    (1306, -384, 23),
    (919, -462, 42),
    (1016, -411, 41),
    (1111, -374, 40),
    (1172, -331, 24),
    (908, -370, 31),
    (1041, -326, 22),
    (827, -342, 21),
    (1462, -473, 24),
)

# Independent hand picks in the full source image, in matching order.
# The side photo is the W17 panel of the multi-car composite.
SIDE = (
    (384.5, 389.75),
    (367.5, 386.25),
    (348.5, 397.5),
    (330, 410.75),
    (309.5, 422),
    (289.75, 435.75),
    (269.5, 442),
    (365.25, 400.75),
    (346.25, 414.25),
    (327.5, 426),
    (306.5, 439),
    (286, 445.5),
    (366, 417.5),
    (344.5, 430.75),
    (325.75, 440),
    (310.75, 450.25),
    (364.5, 434.25),
    (338, 446.25),
    (380.75, 438.25),
)
REVERSE = (
    (2085, 730.5),
    (2127, 721),
    (2170, 746.5),
    (2213.5, 774.5),
    (2261, 804),
    (2309, 832),
    (2353.5, 849),
    (2130.5, 755.5),
    (2173.5, 786.5),
    (2218, 813),
    (2267, 841.5),
    (2315.5, 857),
    (2125.5, 793.5),
    (2177, 825),
    (2223, 846),
    (2255.5, 869),
    (2128.5, 833),
    (2190.5, 861.5),
    (2091.5, 844),
)
CROWN = (
    (806.5, 414),
    (861.5, 322.5),
    (905.5, 324.5),
    (952, 327),
    (998.5, 327),
    (1041, 322),
    (1085, 328),
    (854.5, 302.5),
    (900, 301),
    (943.5, 303),
    (988, 302),
    (1032.5, 307.5),
    (840, 278.5),
    (891, 275),
    (937.5, 284.5),
    (962.5, 271),
    (831, 245),
    (893.5, 253.5),
    (772.5, 248.5),
    (1128.5, 335.5),
)


def stamp():
    return sha256(Path(__file__).read_bytes()).hexdigest()


def shader():
    lines = ['// W17 / finite silver foils',
             'float printedSpoke(vec2 sheet, vec3 patchInfo) {',
             '    vec2 v=sheet-patchInfo.xy;',
             '    float a=abs(v.x), b=v.y;',
             '    float leg=max(-b,.5*b+.8660254*a);',
             '    float sideLeg=.5*a-.8660254*b;',
             '    float crossArm=(-b>.5*b+.8660254*a)?v.x:((v.x<0.)?-sideLeg:sideLeg);',
             '    float edge=leg+4.94*abs(crossArm);',
             '    float shade=.418+.214*smoothstep(-.84,.84,crossArm);',
             '    return shade*(1.-smoothstep(patchInfo.z-1.55,patchInfo.z+1.55,edge));',
             '}',
             'float coverFoil(vec3 p) {',
             '    vec2 sheet=vec2(p.x, .6*abs(p.z)-.8*p.y)*1000.;',
             '    float silver=.0;']
    for x, y, radius in FOIL:
        lines.append(f'    silver=max(silver,printedSpoke(sheet,vec3({x}.,{y}.,{radius}.)));')
    lines.extend(['    return silver;', '}', '// End W17 / finite silver foils'])
    return '\n'.join(lines)
