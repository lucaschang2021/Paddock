"""Emit the race-paint sidepod windows for both track.glsl and the Metal build.

Run with --write after changing forebody_deck, or without it to check parity.
No render host or Blender import needed. Dimensions stay in body metres.
"""
import argparse
from pathlib import Path

from forebody_deck import TEAMS, BADGES, accept, finish, keep_seam


def val(value):
    if isinstance(value, str):
        return value
    n = round(float(value), 7)
    return str(n) if n >= 0 else '('+str(n)+')'


def srgb(t):
    return 12.92*t if t <= .0031308 else 1.055*t**(1./2.4)-.055


class Stock:
    """Emit the pigment branch of Coat for normalized, sRGB mobile plates."""
    def __init__(self):
        self.lines = []

    def calc(self, op, *args):
        if op == 'ABSOLUTE':
            return f'abs({args[0]})'
        return {'MINIMUM': 'min', 'MAXIMUM': 'max'}[op]+'('+','.join(map(val, args))+')'

    def xyz(self, source):
        return [source+'.'+k for k in 'rgb']

    def add(self, a, b):
        return '('+val(a)+'+'+val(b)+')'

    def sub(self, a, b):
        return '('+val(a)+'-'+val(b)+')'

    def mul(self, *args):
        return '*'.join(map(val, args))

    def plus(self, a, b, d):
        return self.add(self.mul(a, b), d)

    def ramp(self, a, b, q):
        if q in ('ink.r', 'ink.g', 'ink.b'):
            a, b = srgb(a), srgb(b)
        args = ','.join(map(val, (min(a, b), max(a, b), q)))
        s = 'smoothstep('+args+')'
        return s if a < b else '(1.-'+s+')'

    def window(self, q, a, b, w):
        return 'podStrip('+','.join(map(val, (q, a, b, w)))+')'

    def mix(self, mask, a, b, *, label):
        def rgb(s):
            if len(s) != 6 or not all(x in '0123456789abcdef' for x in s):
                return s
            return 'vec3('+','.join(val(n/255.) for n in bytes.fromhex(s))+')'
        if label == 'TWG / return':
            mask = keep_seam(self, 'x', 'h', mask)
        if label == 'Cash App / intake':
            mask = '(pod?1.:0.)*'+mask
        name = 'pod'+str(len(self.lines))
        self.lines.append('        // '+label+'\n        vec3 '+name+'=mix('+rgb(a)+','+rgb(b)+',\n            '+mask+');')
        return name


START = '// Begin forebody_deck.py'
END = '// End forebody_deck.py'


# Original emulsion rectangles in flanks.py, before the side projection.
ORIGINAL = {
    'A526': (.441, .345, .751, .239, 0.),
    'FW48': (1.168, .446, .184, .173, 0.),
    'VCARB-03': (1.025, .418, .278, .138, -.06993),
    'AMR26': (1.194, .794, .423, .039, 0.),
}
DIES = {
    'A526': """        float letters=smoothstep(.17,.43,paper.r)*(1.-smoothstep(.497,.500,abs(q.x)));
        float rim=(1.-smoothstep(.236,.298,paper.b))*(1.-smoothstep(.510,.514,abs(q.x)));
        inked=mix(inked,vec3(.07059,.09020,.20392),mask*rim);
        return mix(inked,vec3(.93725,.49020,.69804),mask*letters);""",
    'FW48': """        vec2 curve=abs(q)*vec2(1.075,1.);
        float disc=1.-smoothstep(.489,.503,length(curve));
        float bar=1.-smoothstep(.128,.140,abs(q.y));
        return mix(inked,paper,mask*max(disc,bar));""",
    'VCARB-03': """        vec2 d=(q-vec2(0.,.153))/vec2(.464,.349);
        float rr=dot(d,d);
        float field=1.-smoothstep(.981,1.028,rr);
        inked=mix(inked,vec3(.08627,.18039,.40784),field*mask);
        float white=smoothstep(.11,.96,paper.g);
        float stem=(1.-smoothstep(.76,.81,rr))*(1.-white);
        float rule=field*smoothstep(.892,.941,rr);
        float racing=white*(1.-smoothstep(-.286,-.255,q.y));
        return mix(inked,vec3(.9765,.9765,.9647),mask*(stem+rule+racing));""",
    'AMR26': "        return mix(inked,vec3(.9765,.9765,.9647),mask*smoothstep(.064,.954,paper.r));",
}


def vector(*values):
    return 'vec'+str(len(values))+'('+','.join(map(val, values))+')'


def stencil(car, ops, register):
    # Reuse the signed source in the active 4096 px bank. No new texture,
    # fetch for unrelated teams, or new mechanism for mirroring type.
    key, x, h, w, depth, rake = BADGES[car]
    a, b, c, d, slope = ORIGINAL[car]
    return f"""        vec3 inked={register};
        vec2 q=p.xy-{vector(x, h)};
        q.y-={val(rake)}*q.x;
        q/={vector(w, depth)};
        float mask={accept(ops, car, 'x', 'y')};
        if(mask<.0001||max(abs(q.x),abs(q.y))>.526)return inked;
        vec2 origin={vector(a, b)}+q*{vector(c, d)};
        origin.y+={val(slope*c)}*q.x;
        vec2 pt=vec2(1901.5,815.)-origin*730.;
        if(p.z>0.)pt.x=4096.-pt.x;
        vec3 paper=PLATE(vec2(0.,p.z>0.?832.:0.),vec2(4096.,832.),pt/vec2(4096.,832.));
        // {key}
{DIES[car]}"""


def lettering():
    """Use the same station, centres and masks as the optical proofs.

    Read the near-side source at either bank. Its GR was baked after
    rotating both originals together with the sloping engine cover.
    """
    import math
    from forebody_lettering import DIES, window, position
    lines = ["""vec3 letterPrint(vec3 p,float team,float mat,vec3 ink,TEX_ARG){
    float x=p.x,h=p.y,y=-p.z;
    if(h<.59||h>1.05)return ink;"""]
    for car, dies in DIES.items():
        c = Stock()
        vf = car == 'VF-26'
        body = '(mat==3.||mat==13.)' if vf else 'mat==3.'
        white = vector(*(i/255. for i in bytes.fromhex('f2f2f1' if vf else 'f5f5f2')))
        field, height = window(c, car, 'x', 'y', 'h')
        lines.extend((f'    if(team=={TEAMS[car]}.&&{body})'+'{ // '+car,
                      f'        float clean={field};',
                      '        if(clean<.0001)return ink;',
                      f'        float level={height};',
                      '        vec3 pigment='+white+';'))
        for die in dies:
            u, v = position(c, 'sign(y)', 'x', 'level', die)
            a, b, w, h = die.source
            rgb = vector(*(k/255. for k in bytes.fromhex(die.ink)))
            lines.append('        { // '+die.name)
            lines.append(f'            vec2 q=vec2({u},{v});')
            lines.append(f'            vec2 donor={vector(a,b)}+q*{vector(w,h)};')
            if vf:
                lines.append('            donor.y-='+val(math.tan(math.radians(11.6))*w)+'*q.x;')
            lines.extend(('            vec2 st=(vec2(1901.5,815.)-730.*donor)/vec2(4096.,832.);',
                          '            float green=PLATE(vec2(0.),vec2(4096.,832.),st).g;'))
            if vf:
                bound = 'donor.x' if die.name == 'G' else '-donor.x'
                cut = '1.047,1.054' if die.name == 'G' else '-1.044,-1.037'
                lines.append(f'            float gate=smoothstep({cut},{bound})*podStrip(q.y,-.49,.49,.009);')
                lines.append('            gate*=smoothstep(.618,.622,donor.y);')
            else:
                lines.append('            float gate=podStrip(q.y,-.49,.49,.009)*smoothstep(.283,.291,abs(y));')
            lines.extend(('            gate*=podStrip(q.x,-.48,.48,.009);',
                          f'            pigment=mix(pigment,{rgb},gate*(1.-smoothstep(.11,.92,green)));',
                          '        }'))
        lines.extend(('        return mix(ink,pigment,clean);', '    }'))
    return '\n'.join([*lines, '    return ink;', '}'])


def source():
    lines = [START, """float podStrip(float q,float a,float b,float w){
    return smoothstep(a-w,a+w,q)*(1.-smoothstep(b-w,b+w,q));
}
vec3 returnPrint(vec3 p,float team,float mat,vec3 ink,TEX_ARG){
    if(p.x<-.7||p.x>1.56||p.y<.14||p.y>.98)return ink;
    bool pod=mat==2.;
    float x=p.x,h=p.y,y=-p.z;
    // Parts hidden by the cockpit in side elevation also carry the plate.
    // A second transfer must not flash through the gap under the halo.
    if(mat==3.&&abs(y)>.17&&abs(y)<.251&&x>-.127&&x<.205&&h>.598&&h<.703){
        if(team==1.&&h>.621&&x>-.091&&x<.087&&ink.r<.56)ink=vec3(.96,.96,.949);
        if(team==2.&&h>.607&&x>-.024&&x<.174&&ink.r<.44)ink=vec3(1.,.40,.0);
        if(team==4.&&h>.642&&ink.r>.324)ink=vec3(.0,.349,.314);
        if(team==7.&&h>.606&&ink.g>ink.r+.3)ink=vec3(.96,.96,.949);
    }"""]
    for car, team in TEAMS.items():
        if car == 'AMR26':
            s = Stock()
            dst, _, _ = finish(s, car, 'x', 'y', 'h', 'ink', None)
            lines.extend(('    if(team==4.&&pod){', *s.lines, '        return '+dst+';', '    }'))
        condition = {
            'AMR26': '(mat==3.||mat==13.)',
            'VCARB-03': '(pod||mat==3.)',
            'FW48': '(pod||mat==3.)',
            'A526': '(pod||(mat==3.&&h<.482))',
            'VF-26': '(pod||(mat==3.&&abs(y)<.39&&h<.56))',
            'R26': '(pod||(mat==3.&&abs(y)<.39&&h<.56))',
        }.get(car, 'pod')
        ops = Stock()
        result, _, _ = finish(ops, car, 'x', 'y', 'h', 'ink', None, shell=car == 'AMR26')
        lines.append('    if(team=='+str(team)+'.&&'+condition+'){ // '+car)
        lines.extend(ops.lines)
        if car in BADGES:
            lines.append(stencil(car, ops, result))
        else:
            lines.append('        return '+result+';')
        lines.append('    }')
    return '\n'.join([*lines, '    return ink;', '}', lettering(), END])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--write', action='store_true')
    args = p.parse_args()
    path = Path(__file__).with_name('track.glsl')
    current = path.read_text(encoding='utf8')
    assert current.count(START) == current.count(END) == 1
    a, b = current.index(START), current.index(END)+len(END)
    updated = current[:a]+source()+current[b:]
    if current != updated:
        if not args.write:
            raise SystemExit('Stale sidepod print. Regenerate with --write and run build.py --metal-only')
        path.write_text(updated, encoding='utf8', newline='\n')
    print(len(TEAMS), 'pod registrations matched')


if __name__ == '__main__':
    main()
