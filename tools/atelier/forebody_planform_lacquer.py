"""Registered nose transfers for the three exhibition options only.

The existing race atlas supplies all marks. Define the surfaces in chassis
metres, independent of the camera, then emit the same operations for Cycles,
Metal and WebGL. Nothing here moves a vertex, rescales a photo or edits an
original print. q is axial distance from the plate's datum, h is height.
"""
from dataclasses import dataclass

ROWS={'R26':9,'MAC-26':10,'A526':5}


@dataclass(frozen=True)
class Term:
    table: list
    key: str

    def op(self,kind,*args):
        out=Term(self.table,'ink'+str(len(self.table)))
        self.table.append((out.key,kind,(self,*args)))
        return out

    def __add__(self,x):return self.op('+',x)
    def __sub__(self,x):return self.op('-',x)
    def __mul__(self,x):return self.op('*',x)
    def rise(self,lo,hi):return self.op('rise',lo,hi)
    def fall(self,lo,hi):return self.op('fall',lo,hi)
    def sample(self,lateral):return self.op('tile',lateral)
    def blend(self,a,b):return self.op('blend',a,b)


def finish(c):
    nodes=[]
    q,h,l,z,n=[Term(nodes,key)for key in ('advance','height','across','span','up')]
    layers=[]
    # The screen-print axes lean over the upper skin. A level logo should
    # not turn down along both shoulders when the new nose narrows.
    if c=='MAC-26':
        # White centre sweeps round the lower front edge. Taper the
        # boundary through the cheeks and keep the dark lower shell.
        run=q.fall(.684,.914)
        shoulder=z-q.rise(.052,.522)*.017
        side=shoulder.fall(.114,.122)
        radius=z*10.
        r2=radius*radius
        plane=h+q*.095
        line=plane-.224-r2*(r2*r2*.035+.002)
        top=line.rise(-.0012,.0012)*shoulder.fall(.112,.118)
        # Compensate for the old white cheek on both flanks without
        # changing the exposed carbon or the registration of the side ink.
        mask=run*side*h.rise(.18,.209)*n.rise(-.12,.08)
        u=(plane-.260)*2.26-.110
        broad=l*(z.rise(.088,.136)*(-.120)+.864)
        plate=u.op('max',.006).sample(broad)
        # Roll into the original transfer through the unprinted white zone.
        layers.append((mask*top.fall(.001,1.),'14171e',(.34,.186,.16,.186,.16),'Twill reveal'))
        layers.append((mask*top,plate,(.289,.22,.214,.148,.206),'Ivory return'))
        dry=plate.op('b').fall(.33,.66)
        layers.append((mask*top*dry,None,(.383,.139,.069,.220,.019),'Black transfer'))
    elif c=='A526':
        # Preserve the dark carbon nose tip. Separate the blue/pink join
        # and the lower edge of the lacquer, each with a distinct radius.
        run=q.fall(1.106,1.177)
        rim=z.fall(.099,.112)
        t=h-.300+q*.060
        r=z*10.
        r2=r*r
        lower=(t-r2*r2*.020).rise(-.004,-.001)
        wrap=run*rim*n.rise(.055,.25)*h.rise(.219,.260)
        u=t*(t*2.5+1.70)+.024-t.rise(.063,.139)*.022
        plate=u.op('max',.052).sample(l*.987)
        # Keep the existing white letter and the sponsor marks dry.
        pink=plate.op('r').rise(.42,.83)*plate.op('g').fall(.59,.79)
        blue=(plate.op('b')-plate.op('r')).rise(.16,.35)*plate.op('b').rise(.42,.68)
        colour=pink.blend(plate,'f267ad')
        paint=blue.blend(colour,'167bd0')
        layers.append((wrap*lower.fall(.001,1.),'1a1e28',(.286,.239,.236,.125,.314),'Carbon lower rim'))
        layers.append((wrap*lower,paint,(.269,.23,.236,.139,.204),'Rounded pink deck'))
        layers.append((wrap*lower*blue,None,(.239,.247,.311,.118,.573),'Blue metallic base'))
        # Navy lettering and the white transfer are separate from blue
        # metallic pigment. Keep the narrow highlight off the ink.
        dry=blue.fall(.08,.91)*pink.fall(.08,.91)
        layers.append((wrap*lower*dry,None,(.39,.125,.057,.216,.023),'Dry transfer'))
    else:
        assert c=='R26'
        # Correct the lateral travel already present in the four-ring
        # engraving. The forward satin band and the duct stay untouched.
        r=z*13.84
        rr=r*r
        u=q*.410+(h-.263)*1.28-.034
        travel=rr*(rr*.012+.025)
        # The unprinted gutter at 93 mm separates the rings and R.
        # Collapse surplus travel strictly inside that gutter. Blending
        # a large lateral correction away too fast inverted the stencil.
        stop=(u+travel).op('min',.093)
        word=u.rise(.234,.283)*u.fall(.365,.470)*.042
        mark=stop.op('max',u+word)
        mask=q.fall(.423,.569)*n.rise(.14,.36)*z.fall(.080,.097)*h.rise(.239,.252)
        plate=mark.op('max',0.).sample(l*.964)
        # Prevent the first atlas column from streaking down the lip.
        paint=mark.rise(.0005,.0025).blend('a8a8ab',plate)
        red=(plate.op('r')-plate.op('g')).rise(.22,.59)*mark.rise(.001,.003)
        ink=red.blend(paint,'ed0a14')
        dark=plate.op('b').fall(.126,.26)
        layers.append((mask,ink,(.213,.207,.334,.122,.727),'Silver and crest'))
        layers.append((mask*(red.op('max',dark)),None,(.352,.145,.085,.203,.02),'Satin lettering'))
    return nodes,layers


def shader():
    def arg(t):
        if isinstance(t,Term):return t.key
        if isinstance(t,str):
            return 'vec3('+','.join(f'{v/255.:.7f}'for v in bytes.fromhex(t))+')'
        return str(float(t))
    out=['// Vehicle coordinates only. Plate origin (120, 1664), 2144 x 608.',
         'vec3 exhibitionPrint(vec3 p,vec3 n,float team,vec3 colour,TEX_ARG){',
         '    float advance=p.x+2.860, height=p.y, across=p.z, span=abs(p.z), up=n.y;']
    for code,row in ROWS.items():
        nodes,stages=finish(code)
        out.append('    if(team=='+str(row)+'.){ // '+code)
        for key,op,inputs in nodes:
            a,*v=map(arg,inputs)
            if op in ('+','-','*'):expr=a+' '+op+' '+v[0]
            elif op in ('rise','fall'):
                assert inputs[1]<inputs[2]
                expr=('1.-'if op=='fall'else'')+f'smoothstep({v[0]},{v[1]},{a})'
            elif op in ('max','min'):expr=f'{op}({a},{v[0]})'
            elif op in ('r','g','b'):expr=a+'.'+op
            elif op=='tile':
                expr=f'PLATE(vec2(120.,1664.),vec2(2144.,608.),vec2({a}/2.144,.5+{v[0]}/.608))'
            elif op=='blend':expr=f'mix({v[0]},{v[1]},{a})'
            else:raise ValueError(op)
            kind='vec3' if op in ('tile','blend') else 'float'
            out.append(f'        {kind} {key}={expr};')
        for mask,ink,_,label in stages:
            if ink is not None:
                out.append(f'        colour=mix(colour,{arg(ink)},{mask.key}); // {label}')
        out.append('    }')
    return '\n'.join(out+['    return colour;','}'])
