"""Re-fit the developed print to the actual upper cheek of both blue/red cars."""
from forebody_checks import GRID,placed,skin,refine,spline_at,section_curve
import numpy as np


def fitted(c,edition='volume'):
    p=skin(placed(c,edition))
    net,knots=refine(p.data[0],p.seams)
    t=np.linspace(-1.,1.,111)
    cross=spline_at(net,-2225.+325.*t,knots)
    band,_=section_curve(cross[:,:,1:],16)
    mid=band.shape[1]//4
    rows=band[:,np.arange(mid,-mid-1,-1)]
    length=np.cumsum(np.hypot(*(np.diff(rows,axis=1).transpose(2,0,1))),axis=1)
    y,z=rows[:,1:,0],rows[:,1:,1]
    crown=rows[:,0,0]
    fall=(crown[:,None]-y)*.01
    x,y=np.nonzero((fall<1.675)&(length<259.))
    # Start with the earlier developed transfer as an independent benchmark.
    a=fall[x,y]
    mat=np.column_stack([a**i*t[x]**j for i in (1,2,3) for j in range(5-i)])
    delta=length[x,y]-z[x,y]
    train=(x%3)!=0
    before=np.array(([6.868,-.110,-5.032,-3.312,78.037,-10.780,2.903,-20.39,4.948] if c.id=='rb'
                     else [5.575,.001,-.795,-5.263,66.014,10.161,-1.108,-14.278,-5.026]))
    zoff=z[x,y]*.01-1.
    # Include lateral sweep to distinguish the rolled edge from the near
    # vertical portion at the same height. Fit on two of three stations.
    m=np.column_stack([a**i*t[x]**j for i,n in enumerate([5,5,4,3],1) for j in range(n)]+
                      [a**i*zoff*t[x]**j for i,n in enumerate([3,3,2],1) for j in range(n)])
    coeff=np.linalg.lstsq(m[train],delta[train],rcond=None)[0].round(5)
    crest=np.polynomial.polynomial.polyfit(t[x][train],crown[x][train]*.001,6).round(6)
    def measure(q,k):
        approx=np.polynomial.polynomial.polyval(t[x],q)*1000.
        d=np.clip(a+(approx-crown[x])*.01,0.,1.675)
        f=np.column_stack([d**i*t[x]**j for i,n in enumerate([5,5,4,3],1) for j in range(n)]+
                          [d**i*zoff*t[x]**j for i,n in enumerate([3,3,2],1) for j in range(n)])
        e=abs(f[~train]@k-delta[~train])
        assert e.mean()<.15 and e.max()<1.5,(c.code,e.mean(),e.max())
        return dict(points=len(e),formerMean=float(abs(mat[~train]@before-delta[~train]).mean()),
                    mean=float(e.mean()),maximum=float(e.max()))
    return crest,coeff,measure(crest,coeff)


def poly(v):
    text=f'{v[-1]:.6f}'
    for a in v[-2::-1]:text=f'{a:.6f}+t*({text})'
    return text


def shader(fits):
    def both(lo,hi,extra=False):
        def block(n):
            _,v,_=fits[n]
            s=poly(v[lo:hi])
            if extra:s+='+dz*('+poly(v[extra[0]:extra[1]])+')'
            return s
        return 'satellite?\n        '+block(1)+':\n        '+block(0)+';'
    return '\n'.join([
        'vec2 circuitArc(vec3 p,bool satellite){',
        '    float t=clamp((p.x+2.225)/.325,-1.,1.);',
        '    float h=satellite?',
        '        '+poly(fits[1][0])+':',
        '        '+poly(fits[0][0])+';',
        '    float fall=max(0.,h-p.y);',
        '    float a=min(1.675,10.*fall);',
        '    float dz=abs(p.z)*10.-1.;',
        '    float e0='+both(0,5,(17,20)),
        '    float e1='+both(5,10,(20,23)),
        '    float e2='+both(10,14,(23,25)),
        '    float e3='+both(14,17),
        '    float s=abs(p.z)+.001*a*(e0+a*(e1+a*(e2+a*e3)));',
        '    return vec2(s,fall);',
        '}'])


if __name__=='__main__':
    from pathlib import Path
    from argparse import ArgumentParser
    import json
    p=ArgumentParser()
    p.add_argument('--apply',action='store_true')
    p.add_argument('--report',type=Path)
    args=p.parse_args()
    fits=[fitted(GRID[i]) for i in (3,7)]
    formula=shader(fits)
    path=Path(__file__).with_name('track.glsl')
    src=path.read_text('utf8')
    start=src.index('vec2 circuitArc(')
    end=src.index('\n}',start)+2
    if args.apply and src[start:end]!=formula:
        path.write_text(src[:start]+formula+src[end:],encoding='utf8',newline='\n')
    else:assert src[start:end]==formula
    report={GRID[i].code:rec[2] for i,rec in zip((3,7),fits,strict=True)}
    print(json.dumps(report,indent=1))
    if args.report:args.report.write_text(json.dumps(report,indent=1),encoding='utf8')
