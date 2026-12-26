"""Measured fairing stations downstream of the separate cooling inlets.

The profile and high-angle exposures constrain the envelope. Sections
between them, the radiator-side wall, and the local radii are estimates.
Dimensions in mm. The final five controls on every ring describe the
load-bearing lower return, in order from the keel to the outer tangent.
"""
import numpy as np

# X, exterior half-width, lower edge, shoulder line, return, gutter depth.
# See support_views.json and bahrain.json. X increases towards the gearbox.
RUNS={
    # The W17's silver panels roll over the edge of a broad shallow deck.
    'mercedes':(
        (-383,684,399,605,132,14),(-314,706,324,620,167,17),
        (-171,716,222,629,176,21),(28,713,159,618,166,28),
        (264,684,136,587,156,38),(480,634,143,552,142,43),
        (698,559,168,513,129,41),(911,483,207,475,104,28),
        (1068,421,212,434,93,19),(1214,344,218,409,74,11),
        (1407,233,237,377,49,6),(1568,174,257,339,24,0)),
    # A broad flat leading side and a hard bottom knuckle below the emblem.
    'ferrari':(
        (-409,666,351,623,103,15),(-307,685,302,647,146,18),
        (-152,701,231,645,161,31),(22,709,196,618,125,43),
        (197,689,184,590,95,54),(436,628,180,538,78,52),
        (652,541,183,489,62,38),(854,427,191,435,69,25),
        (1013,354,199,413,81,17),(1132,287,208,402,59,11),
        (1318,211,229,376,36,4),(1514,161,245,348,19,0)),
    # A high shoulder turns rapidly into the dark hollow above the floor.
    'mclaren':(
        (-304,668,364,654,133,19),(-209,689,312,649,173,36),
        (-74,700,218,621,164,51),(126,688,151,580,128,64),
        (342,641,131,537,98,66),(495,579,137,492,88,63),
        (649,514,150,426,79,52),(847,430,164,345,77,41),
        (1025,362,166,288,58,27),(1184,294,175,253,47,16),
        (1322,223,191,249,37,8),(1502,161,208,267,13,1)),
    # On RB22 the waist closes sharply behind ORACLE. There is a distinct
    # bulge ahead of it, particularly obvious in the overhead garage frame.
    'redbull':(
        (-329,649,426,612,143,15),(-231,677,357,633,184,31),
        (-115,679,260,627,192,43),(24,676,198,607,172,52),
        (237,651,150,571,124,65),(381,627,138,536,106,63),
        (569,549,146,476,96,54),(734,461,171,373,81,39),
        (911,368,186,292,69,23),(1065,309,199,266,64,13),
        (1260,249,219,294,39,8),(1488,180,224,336,23,2)),
    # Sheet-like upper rim over the deeply dished blue flank.
    'alpine':(
        (-420,690,332,565,117,18),(-328,723,272,576,121,39),
        (-173,738,191,579,108,67),(46,729,160,567,93,79),
        (272,705,148,532,79,89),(467,656,147,495,60,83),
        (672,588,150,462,39,67),(871,522,154,428,35,54),
        (1031,437,161,367,49,36),(1186,353,176,328,67,22),
        (1364,257,191,307,47,6),(1525,191,227,312,22,2)),
    # FW48 carries the very flat, long top before the abrupt cut behind
    # the white lower panel. The break in the flank is unusually low.
    'williams':(
        (-405,700,321,633,97,11),(-299,717,267,645,109,17),
        (-117,720,219,637,91,28),(102,708,197,617,76,29),
        (289,691,188,587,66,29),(463,668,185,555,59,28),
        (666,614,182,515,51,24),(838,557,186,482,38,21),
        (973,477,193,443,34,14),(1093,398,199,386,49,9),
        (1211,316,214,346,54,6),(1344,251,227,333,37,3),
        (1511,180,244,314,19,0)),
    # The lower return wraps under VISA before the high Ford side vent.
    'rb':(
        (-381,655,373,626,158,14),(-329,682,337,636,173,16),
        (-241,699,285,619,161,25),
        (-137,708,240,609,163,31),(-23,706,198,598,157,35),
        (54,699,178,576,137,44),
        (247,629,144,513,106,53),(446,571,133,464,88,53),
        (621,511,137,419,67,38),(804,448,149,379,69,26),
        (936,388,176,354,76,19),(1099,301,204,318,59,11),
        (1291,219,236,326,39,4),(1531,174,239,321,19,0)),
    # Tab-like nose of the pod and almost slab-sided shutter downstream.
    'haas':(
        (-408,659,303,596,79,13),(-330,686,278,608,88,24),
        (-156,709,219,598,97,38),(52,712,171,576,84,45),
        (253,696,142,549,63,53),(477,657,127,512,57,58),
        (715,603,123,467,49,57),(865,550,128,426,46,46),
        (1001,457,137,394,54,37),(1136,344,153,343,57,22),
        (1317,229,165,305,41,9),(1477,158,188,292,17,1)),
    # Silver blade intersects a dropped shoulder with a flat lower side.
    'cadillac':(
        (-393,693,372,606,115,8),(-229,711,295,625,162,13),
        (-102,717,229,603,149,15),(34,704,172,566,119,20),
        (273,656,143,504,89,21),(488,585,134,432,62,18),
        (680,522,129,366,46,17),(897,445,124,307,39,12),
        (1054,371,121,247,46,8),(1164,333,126,219,45,7),
        (1356,252,143,215,42,5),(1497,172,178,252,23,1)),
}


# Different turning radii, facet lengths and bottom returns. Heights of
# the knuckle and apron are fractions of the local full sidepod thickness.
# knee, edge blend, deck roll, inboard rise, apron, toe, waist, chine
SECTION={
    'mercedes':(.735,.049,19,38,.093,.046,.11,.52),
    'ferrari':(.851,.023,14,47,.109,.026,.02,.58),
    'mclaren':(.881,.035,23,49,.146,.068,.13,.57),
    'redbull':(.826,.044,31,41,.174,.113,.21,.51),
    'alpine':(.885,.023,18,54,.127,.061,.038,.54),
    'williams':(.793,.016,13,59,.056,.023,.027,.39),
    'rb':(.804,.028,22,39,.141,.073,.147,.54),
    'haas':(.863,.022,13,35,.064,.027,.036,.49),
    'cadillac':(.878,.015,8,47,.087,.036,.04,.52),
}


def ease(a,b,x):
    t=min(1.,max(0.,(x-a)/(b-a)))
    return t*t*(3.-2.*t)


def rolled_shoulder(p,row):
    # W17. Constrain the outer tangent and the exposed height of the
    # single side transfer from the overhead and panning views together.
    # Leave the radiator ring and rear closure unchanged.
    x,b,y,h,cut,_=row
    w=b-min(153.,.45*b)
    d=h-y
    cut=min(cut,.59*w)
    fade=ease(-427.,-183.,x)*(1.-ease(722.,1120.,x))
    b-=21.*(1.-ease(-50.,628.,x))+3.*ease(600.,776.,x)
    def pole(i,z,height):
        oz,oy=p[i]
        p[i]=(oz+fade*(z-oz),oy+fade*(height-oy))
    f=ease(120.,438.,x)
    knee=405.-96.*f+24.*ease(592.,853.,x)
    knee=max(y+.286*d,min(y+.702*d,knee))
    pole(0,b,knee)
    pole(1,b-(.021+.061*f)*w,knee+.274*(h-knee))
    pole(2,b-(.084+.081*f)*w,h-.171*d)
    pole(3,b-(.152+.041*f)*w,h+13.*min(1.,d/232.,w/261.))
    pole(23,b-.021*cut,y+.817*(knee-y))
    pole(22,b-.212*cut,y+.55*(knee-y))
    pole(21,b-.515*cut,y+.26*(knee-y))


def cross(car,s,row):
    x,b,y,h,cut,dip=row
    key=car.id
    knee,r,roll,lift,apron,toe,waist,chine=SECTION[key]
    d=h-y
    inside=min(153.,.45*b)
    w=b-inside
    scale=min(1.,d/232.,w/261.)
    cut=min(cut,.59*w)
    q=(x+420.)/1850.
    tuck=min(1.,max(0.,(x-497.)/677.))
    # Let the outer ridge descend towards the diffuser as well as towards
    # the inner wall. This changes the tangent reflected by a light strip.
    knee+=.015-.063*tuck
    sweep=min(.76,.49+.105*q) if key in ('alpine','redbull') else .53
    lip=h+roll*scale
    fall=(1.-knee)*d
    flat=key in ('williams','haas','cadillac','ferrari')
    rail=b-cut
    step=waist*w
    p=[
        (b,h-fall),(b-r*w*.21,h-.42*fall),(b-r*w,h),
        (b-(.086+r*.5)*w,lip),(b-.233*w,lip-1.6*scale),
        (b-.354*w,h+(roll*.28-.42*dip)*scale),
        (b-sweep*w,h-dip*scale),(b-.661*w,h-.69*dip*scale),
        (b-.763*w,h+.59*lift*scale),(b-.883*w,h+lift*scale),
        (inside+.034*w,h+lift*.66*scale),(inside,h-.134*d),
        (inside,y+.64*d),(inside,y+.386*d),
        (inside+.005*w,y+.135*d),(inside+.027*w,y+.042*d),
        (inside+.093*w,y+.006*d),(inside+.206*w,y),
        (min(inside+.375*w,rail-.104*w),y+.004*d),
        (rail-.076*w,y+toe*d),(rail,y+apron*d),
        (rail+cut*(.35 if flat else .498),y+.296*d),
        (b-.177*cut-step*.28,y+chine*d),
        (b-.026*cut,y+d*(knee-.074))]
    if key=='williams':
        # Hard chamfer at the apex of the white Komatsu triangle.
        p[21]=(b-.34*cut,y+.315*d)
        p[22]=(b-.325*cut,y+.364*d)
        p[23]=(b-.205*cut,y+.569*d)
    elif key=='mercedes':
        p[22]=(b-.143*cut,y+.486*d)
        p[23]=(b-.02*cut,y+.643*d)
        rolled_shoulder(p,row)
    elif key=='rb' and x<779.:
        # Angular shoulder just under the Cash App panel. Its hard
        # undercut unwinds before the narrow rear edge of the VISA field.
        weight=ease(0.,1.,min(1.,max(0.,(779.-x)/721.)))
        p[21]=(b-(.55+.18*weight)*cut,y+(.37-.042*weight)*d)
        p[22]=(b-(.31+.076*weight)*cut,y+(.522-.064*weight)*d)
        p[23]=(b-(.054-.037*weight)*cut,y+(.687-.094*weight)*d)
        p[0]=(b,h-(.927+.384*weight)*fall)
    elif key=='redbull':
        p[21]=(b-.56*cut,y+.283*d)
        p[22]=(b-.266*cut,y+.488*d)
    elif key=='cadillac':
        p[21]=(b-.21*cut,y+.271*d)
        p[22]=(b-.157*cut,y+.491*d)
        p[23]=(b-.067*cut,y+.774*d)
    elif key=='ferrari':
        p[19]=(rail-.044*w,y+.022*d)
        p[20]=(rail+.03*cut,y+.072*d)
        p[21]=(b-.563*cut,y+.192*d)
    # Draw back the lower flank independently of the lip. Preserve the
    # first ring, top tangent and rear closure. Station, half span,
    # draw, keel lift and channel hollow differ between constructors.
    shape={
        'mercedes':(20,490,5.,2.,1.7),  'ferrari':(153,593,9.,4.,7.1),
        'mclaren':(173,501,11.,6.,3.2), 'redbull':(61,512,17.,8.,5.5),
        'alpine':(360,702,10.,5.,4.4),   'williams':(16,464,6.,2.,2.1),
        'rb':(72,467,9.,4.,3.7),        'haas':(137,588,8.,2.,9.4),
        'cadillac':(92,521,12.,6.,3.1)
    }
    at,window,draw,raise_line,hollow=shape[key]
    influence=.5+.5*np.cos(np.pi*min(1.,abs(x-at)/window))
    influence*=min(1.,max(0.,(x-RUNS[key][0][0])/195.))
    for j,depth,rise in [(19,.24,.36),(20,.75,.94),(21,1.,1.),
                         (22,.49,.68),(23,.064,.15)]:
        o,v=p[j]
        p[j]=(o-depth*draw*influence,v+rise*raise_line*influence)
    for j,f in [(5,.38),(6,1.),(7,.57)]:
        o,v=p[j]
        p[j]=(o,v-influence*hollow*f)
    # Retain curvature after the 1/8 mm display-grid conversion on the
    # last closure. Otherwise three neighbouring cap vertices coincide
    # on a line by the gearbox.
    if key=='alpine' and x==1525:p[0]=(p[0][0]+.25,p[0][1])
    if key=='williams' and x==1511:p[12]=(p[12][0]-.4,p[12][1])
    return np.array([(x,yy,zz*s) for zz,yy in p])


def stations(c,s):
    assert RUNS[c.id][0][0]>c.inlet[0]+90
    return [cross(c,s,r) for r in RUNS[c.id]]
