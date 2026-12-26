"""Longitudinal return lips in the cockpit side fairings.

The cut lines are measured in the Bahrain side elevations. Return depth,
fillet size and the part of the join under the bodywork are inferred.
"""
import numpy as np
from bodywork import fastening


# (x, height above the reference plane, return depth) in millimetres.
# Sign of the last column determines which half overlaps at the shut line.
LIPS={
    'mclaren':((-218,642,0),(-119,648,-1.),(93,657,-3.7),(336,632,-4.2),
               (550,599,-5.3),(803,570,-4.5),(981,536,-2.3),(1155,493,0)),
    'ferrari':((-258,600,1),(-137,601,4),(103,603,7),(415,605,8),
               (572,608,7),(691,620,5),(782,647,2),(856,658,0)),
    'williams':((-296,597,0),(-137,591,-5),(103,579,-15),(321,562,-22),
                (498,538,-26),(698,503,-29),(846,474,-18),(931,469,0)),
    'haas':((-265,625,0),(-118,629,4),(103,625,10),(415,622,12),
            (633,621,12),(753,617,14),(764,602,20),(778,604,18),(957,603,0)),
    'rb':((-255,568,0),(-137,542,-4),(103,517,-9),(321,514,-10),
          (511,529,-11),(658,550,-10),(770,573,-6),(857,589,0))
}


def shoulder(key,base,s,edge):
    # The rail is one closed B-spline surface. A deep longitudinal
    # return, a narrow land and a shallow rebate meet at pole zero.
    # Use the same transverse parameter for the joint and fitted screws.
    alt={
        # The rear frame shows a single wide exit around the central pipe.
        # Blend into its shoulders before the turned-in lip of that duct.
        'mclaren':((534,356,715,123,371),(714,357,697,116,353),
                   (907,364,679,116,332),(1092,383,651,109,322),
                   (1215,392,630,108,316),(1301,399,596,106,292),
                   (1373,406,564,98,237),(1422,411,529,93,191)),
        'ferrari':((515,358,693,128,320),(641,352,679,120,307),
                   (768,344,656,115,283),(913,321,614,98,245),
                   (1056,327,569,94,227),(1196,367,532,98,189)),
        'haas':((569,359,729,120,353),(712,355,722,118,344),
                (751,363,716,115,341),(759,377,712,115,340),
                (766,378,704,114,324),(779,377,699,113,323),
                (867,359,669,109,308),(962,357,641,103,281),(1049,347,601,98,265),
                (1171,324,537,92,222),(1294,357,493,91,192)),
        'williams':((518,338,722,122,327),(681,341,733,116,314),
                    (808,336,712,111,296),(911,356,672,108,283),(1023,338,617,98,262),
                    (1145,352,572,98,232),(1276,361,514,92,182)),
        'rb':((477,355,761,123,361),(581,348,753,121,352),(696,350,721,117,334),
              (809,352,675,112,315),(938,342,644,108,288),(1063,327,590,102,261),
              (1211,335,548,94,212),(1300,341,489,94,179))
    }
    cx,cy,cz=np.array(LIPS[key]).T
    frames=[]
    if key=='ferrari':
        # Raised front return. The outlet opens aft, and the upper
        # panel runs back to the IBM transfer on the chassis cover.
        base=base[:6]+[edge(*r,s) for r in (
            (156,424,721,158,360),(194,421,730,147,379),(211,415,731,147,384),
            (217,412,731,145,383),(222,412,718,144,333),(226,412,717,143,331),
            (269,410,716,138,331),(394,382,706,132,329),(447,368,699,131,326))]
    for row in base+[edge(*r,s) for r in alt[key]]:
        x,_,z=row[0]
        low,high=row[14][1],row[5][1]
        # Ease the return into the nose and aft fillet.
        y=np.clip(np.interp(x,cx,cy),low+.29*(high-low),low+.795*(high-low))
        d=np.interp(x,cx,cz)
        above=max(0,-d)
        below=max(0,d)
        u=y-low
        v=high-y
        lip=[(0,-abs(d)*.17),(2,-above*.07-.043),(5,-above*.36-.15),
             (.29*v,-above*.94-.37),(.67*v,-above-.8)]
        heel=[(-.71*u,-below-3.6),(-.32*u,-below-.6),(-.14*u,-below-.297),
              (-6,-below*.6-.125),(-2,-below*.12-.036)]
        def mount(pairs):
            return [(x,y+h,z+s*g) for h,g in pairs]
        # Roll the upper face into the sloping engine cover. Ease
        # the back of the fairing *inside* the shell, leaving no abrupt
        # vertical end wall where the two cast shadows used to meet.
        fade=np.clip((x-129.)/196.,0.,1.)*np.clip((1094.-x)/305.,0.,1.)
        amount,slope={
            'ferrari':(98,31),'haas':(87,30),'mclaren':(77,49),
            'williams':(69,17),'rb':(70,43)
        }[key]
        if key=='mclaren':
            fade=np.clip((x-102.)/240.,0.,1.)*np.clip((1322.-x)/469.,0.,1.)
        if key in ('ferrari','haas'):
            # Delay only the inboard rise until aft of the roll-hoop
            # window. The outer sill and the coloured shut line stay put.
            amount*=np.clip((x-212.)/157.,0.,1.)
        radius=slope*fade
        span=s*(z-row[11][2])
        cap=[(x,high-.125*v,z-s*(above+4.3+radius*.27)),
             (x,high-.022*v,z-s*(above+12.4+radius*.68))]
        inner=row[5:17]
        for j,(f,delta) in enumerate(((.28,.17),(.51,.56),(.735,1.),(.907,.89),(.989,.56))):
            base_y,base_z=inner[j][1:]
            inner[j]=(x,base_y+fade*amount*delta,
                      z-s*span*f*fade+(1-fade)*(base_z-z))
        # Pass a short part of the lower return beneath the rolled wall.
        loop=mount(lip)+cap+inner+mount(heel)
        if key=='ferrari' and 145<=x<=217:
            # The vent blends away below the sill. Keep its projection
            # at the shoulder, out of the channel in the lower sidepod.
            loop=[(x,h,z0-s*(abs(z)-334.)*np.clip((629.-h)/83.,0.,1.)*
                   np.clip((abs(z0)-150.)/155.,0.,1.)) for _,h,z0 in loop]
        frames.append(loop)
    return frames


def joint(a,key,s,v,n):
    start,end=LIPS[key][0][0],LIPS[key][-1][0]
    path=v[(v[:,0,0]>start)&(v[:,0,0]<end),0].copy()
    path[:,2]-=s*.38
    segments=[path]
    if key=='ferrari':
        extractor(a,s)
        segments=[path[path[:,0]<215.],path[path[:,0]>231.]]
    for segment in segments:
        a.pipe('Shoulder cover joint',8,segment,1.26 if key!='haas' else 1.74,n=8,steps=2)
    if key=='rb':
        # Short transverse parting line behind the Cash App mark.
        i=np.argmin(abs(v[:,0,0]-459))
        path=v[i,2:16:2].copy()
        path[:,2]-=s*.28
        a.pipe('Upper access seam',8,path,.98,n=8,steps=3)
        for j in (5,9,12):
            fastening(a,v[i-1,j],n[i-1,j]*np.sign(s*n[i-1,j,2]),3.3)
    if key=='haas':
        # Turned face of the short vertical offset under the fin.
        i=np.argmin(abs(v[:,0,0]-754))
        path=v[i,:13:2].copy()
        path[:,2]-=s*.43
        a.pipe('Cheek closing seam',8,path,1.13,n=8,steps=3)



def extractor(a,s):
    """Aft-facing cut behind the high return. The striped IBM mark is ink."""
    # The tapered opening is shallow at the top and bottom, deepest
    # above the tricolour. One surface wraps inward to the dark stop.
    rim=np.array([(659,381),(678,379),(700,373),(713,362),
                  (725,344),(733,316),(734,297),(728,290),
                  (711,307),(692,319),(671,325),(643,326),
                  (619,328),(608,326),(601,323),(602,331),
                  (617,351),(632,370),(646,379)],float)
    anchor=np.array([665.,350.])
    rows=[]
    for x,scale in ((208,.841),(213,.966),(218,1.018),(224,1.012),
                    (228,1.003),(229,.979),(228,.949),
                    (225,.93),(222,.91),(219,.887)):
        yz=anchor+(rim-anchor)*scale
        rows.append([(x,y,z*s) for y,z in yz])
    a.skin('Shoulder outlet return',8,rows,steps=4,around=2)
