"""Paddock open-wheel study, in metres. Authoring only. +Y up, -X forward."""
from pathlib import Path
import math, struct
import numpy as np
from scipy.interpolate import PchipInterpolator
from embreex.rtcore_scene import EmbreeScene
from embreex.mesh_construction import TriangleMesh

ROOT=Path(__file__).resolve().parents[2]/"Paddock"/"Resources"
parts=[]
faces=[]
count=0
def unit(x):
    return x / np.maximum(1e-12,np.linalg.norm(x,axis=-1,keepdims=True))
def sp(x,n):
    return np.sign(x)*np.abs(x)**n
def skin(p,m,wrap=True):
    global count
    a,b,_=p.shape
    u=np.gradient(p,axis=0)
    v=np.roll(p,-1,axis=1)-np.roll(p,1,axis=1) if wrap else np.gradient(p,axis=1)
    normal=unit(np.cross(v,u))
    if wrap and (normal*(p-p.mean(axis=1,keepdims=True))).sum()<0: normal*=-1
    ids=np.arange(a*b).reshape(a,b)+count
    if wrap: ids=np.column_stack((ids,ids[:,0]))
    i,j,k,h=ids[:-1,:-1],ids[:-1,1:],ids[1:,1:],ids[1:,:-1]
    faces.append(np.stack([i,j,k,k,h,i],axis=-1).reshape(-1,3))
    parts.append(np.c_[p.reshape(-1,3),normal.reshape(-1,3),np.full(a*b,m)])
    count+=a*b
def loft(m,rows,n=32,power=.72,k=4,axis=0):
    # x, bottom, crown, half breadth, lateral offset
    rows=np.array([tuple(r)+(0,)*(5-len(r)) for r in rows])
    t=np.arange(len(rows))
    samples=PchipInterpolator(t,rows)(np.linspace(0,len(rows)-1,(len(rows)-1)*k+1))
    x,low,high,w,z=samples.T[:,:,None]
    a=np.arange(n)*(math.tau/n)
    pts=np.stack(np.broadcast_arrays(x,(high+low)/2+(high-low)/2*sp(np.sin(a),power),
                                   z+w*sp(np.cos(a),power)),axis=-1)
    if axis==2:pts=pts[:,:,[2,1,0]]
    if axis==1:pts=pts[:,:,[1,0,2]]
    skin(pts,m)
    for i in [0,-1]:
        end=pts[i]
        mid=end.mean(axis=0)
        skin(np.stack([end,mid+(end-mid)*.001]),m)
def rod(m,start,end,r,r2=None,n=10,squash=1):
    a,b=np.array(start),np.array(end)
    axis=unit(b-a)
    v=unit(np.cross(axis,[0,1,0] if abs(axis[1])<.98 else [1,0,0]))
    w=np.cross(axis,v)
    t=np.arange(n)[:,None]*math.tau/n
    ring=v*np.cos(t)+w*np.sin(t)*squash
    r2=r2 if r2 is not None else r
    skin(np.stack([a+ring*r,b+ring*r2]),m)
    for p,radius in ((a,r),(b,r2)):skin(np.stack([p+ring*radius,p+ring*.00005]),m)
def line(m,path,r,n=12):
    p=PchipInterpolator(range(len(path)),path)(np.linspace(0,len(path)-1,4*(len(path)-1)+1))
    d=unit(np.gradient(p,axis=0))
    v=unit(np.cross(d,[0,1,0]))
    w=np.cross(d,v)
    t=np.arange(n)[None,:,None]*math.tau/n
    skin(p[:,None,:]+r*(v[:,None,:]*np.cos(t)+w[:,None,:]*np.sin(t)),m)
def box(m,x,y,z,l,h,w):
    r=min(.009,h*.24,l*.16,w*.3)
    loft(m,[(x-l/2,y-h/2+r,y+h/2-r,w/2-r,z),(x-l/2+r,y-h/2,y+h/2,w/2,z),
          (x+l/2-r,y-h/2,y+h/2,w/2,z),(x+l/2,y-h/2+r,y+h/2-r,w/2-r,z)],12,.35,1)
def wheel(m,x,z,s,profile,n=72):
    a=np.arange(n)*math.tau/n
    pts=np.array([np.stack(np.broadcast_arrays(x+r*np.cos(a),.36+r*np.sin(a),z+s*d),axis=-1)
                  for r,d in profile])
    skin(pts,m)
# Material IDs. 0 woven carbon, 1 shell, 2 sidepod, 3 engine cover, 4 accent,
# 5 tyres, 6 rim, 7 alloy, 8 dark opening, 9 wing, 10 tail, 11 halo,
# 12 red lamp, 13 fin, 14 tyre wall, 15 rear end plate, 16 floor contact.
# Monocoque with a rising keel and the cockpit cut out of the top.
loft(1,[(-2.557,.16,.19,.022),(-2.54,.153,.219,.068),(-2.505,.154,.244,.092),
 (-2.45,.162,.268,.104),(-2.24,.218,.338,.112),(-1.94,.277,.423,.122),
 (-1.6,.326,.515,.141),(-1.25,.35,.585,.169),(-.996,.323,.637,.204),
 (-.81,.201,.656,.242),(-.68,.115,.66,.263),(-.56,.077,.478,.283),
 (.41,.07,.438,.308),(.85,.08,.397,.266),(1.41,.142,.335,.171),(1.96,.184,.368,.11)],64,.50,6)
rod(6,(-1.17,.589,0),(-1.185,.803,0),.004,.0025)
for y in [.759,.789]:rod(7,(-1.222,y,0),(-1.18,y,0),.002)
loft(0,[(-.934,.639,.666,.051),(-.905,.64,.673,.063),(-.77,.64,.657,.05)],20,.53)
box(8,-.936,.653,0,.004,.015,.088)
loft(8,[(-.62,.417,.509,.135),(-.47,.419,.563,.223),(.11,.416,.536,.23),(.29,.413,.589,.20)],28)
loft(0,[(.048,.44,.667,.145),(.129,.438,.714,.17),(.237,.449,.68,.181)],22,.5)
# Sculpted shark fin, roll hoop, intake and exhaust.
loft(3,[(.096,.321,.650,.207),(.166,.24,.774,.275),(.30,.188,.931,.315),
 (.43,.181,.972,.304),(.60,.15,.948,.277),(.98,.152,.794,.226),
 (1.44,.161,.59,.172),(1.76,.179,.504,.135),(2.035,.241,.436,.109)],56,.9,6)
loft(13,[(.40,.547,.973,.042),(.54,.53,.974,.026),(.78,.511,.944,.018),
 (1.1,.414,.886,.012),(1.472,.388,.835,.01),(1.50,.392,.829,.01),(1.59,.398,.528,.009)],16,.31)
loft(3,[(.161,.793,.934,.123),(.183,.778,.959,.144),(.34,.755,.977,.14),
 (.50,.75,.959,.109),(.68,.75,.867,.067)],40,.76)
loft(8,[(.155,.799,.929,.113),(.164,.79,.936,.117)],32,.76)
rod(6,(.15,.797,0),(.15,.935,0),.006)
for sign in [-1,1]:rod(6,(.15,.795,.066*sign),(.15,.933,.046*sign),.004)
box(0,.299,1.009,0,.067,.076,.051)
box(0,.298,1.058,0,.098,.039,.257)
for z in [-.124,.124]: box(6,.298,1.058,z,.092,.039,.012)
rod(0,(.298,1.071,0),(.298,1.1,0),.003)
rod(7,(1.96,.376,0),(2.167,.393,0),.059,.054,32)
rod(8,(2.165,.393,0),(2.17,.393,0),.047,n=32)
box(0,2.102,.227,0,.23,.158,.116)
for i in range(5):box(12,2.22,.183+.021*i,0,.01,.012,.069)
# Ground-effect channels and diffuser.
loft(0,[(-1.16,.048,.074,.291),(-.99,.042,.086,.682),(-.77,.039,.096,.74),
 (.31,.037,.084,.752),(1.25,.04,.091,.684),(1.4,.058,.095,.464),
 (1.74,.09,.142,.38),(2.15,.215,.243,.45)],28,.21)
loft(21,[(-1.14,.043,.06,.095),(-1.034,.028,.064,.145),
         (.5,.026,.059,.145),(1.27,.028,.061,.145),(1.51,.046,.091,.138)],20,.21,4)
for x in [-.939,-.27,.621,1.229]:
    for z in [-.094,.094]:
        rod(7,(x,.022,z),(x,.045,z),.031,n=22)
        rod(6,(x,.021,z),(x,.024,z),.012,n=8)
for s in [-1,1]:
    for z in [.29,.46,.63]:
        loft(0,[(-.89,.043,.06,.007,z*s),(-.548,.026,.061,.009,z*s),
            (.812,.023,.062,.008,(z-.06)*s),(1.405,.043,.084,.006,z*.61*s)],10,.48)
for z in np.linspace(-.42,.42,9):
    loft(0,[(1.67,.072,.137,.005,z*.77),(2.135,.082,.236,.005,z)],8,.28)
# Multi-element airfoils with curved centres and swept tips.
def blade(m,x,y,chord,span,rise,sweep,lift):
    rows=[]
    for z in np.linspace(-span,span,53):
        t=abs(z/span)
        b=y+rise*t**2.5
        c=chord*(1-.14*t*t)
        r=[]
        for f in [0,.04,.13,.29,.55,.79,.96,1,.95,.76,.46,.28,.10,.02]:
            upper=len(r)<8
            camber=f**1.48*lift*(.84+.16*t)
            h=(.022 if upper else -.009)*math.sqrt(max(.01,4*f*(1-f)))
            r.append((x+sweep*t*t+c*f,b+camber+h,z))
        rows.append(r)
    skin(np.array(rows),m)
def front(z,f):
    q=abs(z)/.693
    x=-2.66+.264*(math.sqrt(q*q+.058)-.241)+(.46-.091*q*q)*f
    y=.073+.092*(1-math.cos(math.pi*q))*.5+(.076+.042*q*q)*f**1.56
    return x,y,z
for i,(start,stop) in enumerate([(0,.446),(.422,.734),(.707,1)]):
    rows=[]
    for z in np.linspace(-.693,.693,99):
        row=[]
        for j,f in enumerate([0,.025,.12,.33,.6,.82,.95,1,.96,.74,.46,.21,.065,.012]):
            x,y,_=front(z,start+f*(stop-start))
            camber=(.013 if j<8 else -.006)*math.sqrt(4*f*(1-f))
            row.append((x,y+i*.0085+camber,z))
        rows.append(row)
    skin(np.array(rows),9)
blade(10,2.041,.668,.329,.527,.051,-.022,.115)
blade(10,2.304,.785,.155,.53,.023,-.009,.127)
blade(0,2.045,.284,.231,.436,.036,0,.066)
rod(11,(-.624,.626,0),(-.46,.817,0),.019,.013,16)
line(11,[(.192,.681,-.246),(-.12,.784,-.259),(-.336,.824,-.22),(-.456,.83,-.105),
         (-.471,.83,0),(-.456,.83,.105),(-.336,.824,.22),(-.12,.784,.259),(.192,.681,.246)],.031,20)
rod(6,(-.517,.518,0),(-.405,.582,0),.022)
box(0,-.398,.592,0,.048,.124,.203)
box(8,-.369,.601,0,.009,.06,.095)
for i in range(10):box([4,20,12][i//4],-.367,.642,-.044+i*.01,.006,.005,.008)
for s in [-1,1]:
    line(5,[(-.40,.642,.086*s),(-.38,.617,.114*s),(-.39,.549,.103*s),(-.398,.54,.084*s)],.013)
    for j in range(3):
        rod([4,12,20][j],(-.38,.62-j*.021,.071*s),(-.368,.62-j*.021,.071*s),.008)
    line(6,[(-.244,.554,.022*s),(-.092,.565,.071*s),(.019,.63,.103*s),(.049,.659,.105*s)],.017)
    box(7,-.215,.565,.03*s,.032,.01,.026)
    line(0,[(-.248,.557,.023*s),(-.221,.569,.13*s),(-.16,.589,.20*s)],.016)
    rod(6,(-.249,.546,0),(-.249,.574,0),.029,n=18)
    rod(12,(-.249,.573,0),(-.249,.576,0),.013,n=18)
    loft(1,[(-.78,.214,.621,.057,.179*s),(-.621,.217,.659,.066,.197*s),
         (-.343,.231,.625,.05,.236*s),(.034,.238,.665,.056,.244*s),
         (.245,.234,.709,.075,.218*s),(.492,.219,.607,.088,.193*s)],32,.64)
    loft(2,[(-.548,.404,.576,.164,.453*s),(-.464,.325,.621,.205,.458*s),
         (-.282,.198,.641,.248,.45*s),(-.073,.125,.635,.263,.435*s),
         (.22,.097,.597,.28,.411*s),(.517,.096,.549,.262,.389*s),
         (.868,.093,.486,.222,.367*s),(1.14,.092,.469,.176,.314*s),
         (1.494,.107,.476,.113,.224*s),(1.723,.187,.438,.055,.147*s)],56,.645,6)
    loft(8,[(-.565,.456,.576,.153,.439*s),(-.54,.425,.588,.18,.451*s)],32,.45)
    loft(2,[(-.579,.575,.59,.168,.443*s),(-.57,.574,.61,.184,.447*s),
         (-.485,.565,.623,.202,.45*s),(-.213,.532,.628,.2,.446*s)],32,.45)
    line(0,[(-.553,.586,.244*s),(-.555,.582,.535*s),(-.558,.568,.61*s),
             (-.558,.514,.612*s),(-.557,.498,.55*s),(-.553,.422,.309*s)],.009)
    rod(0,(-.536,.577,.49*s),(-.512,.719,.511*s),.007)
    rod(0,(-.521,.62,.207*s),(-.521,.687,.303*s),.014,.011)
    rod(0,(-.521,.687,.295*s),(-.524,.689,.587*s),.011,.008,12,.53)
    box(18,-.521,.718,.553*s,.094,.057,.179)
    box(6,-.472,.718,.555*s,.008,.043,.149)
    box(4,-.521,.746,.567*s,.069,.006,.146)
    for j in range(4):
        z=s*(.309+j*.123)
        loft(0,[(-1.075,.082,.159,.006,z),(-.955,.084,.234,.008,z+.044*s),
         (-.704,.082,.141,.006,z+.067*s)],8,.29)
    loft(19,[(-.95,.155,.265,.013,.695*s),(-.88,.167,.339,.014,.728*s),
        (-.534,.19,.332,.012,.747*s),(-.283,.21,.237,.006,.708*s)],12,.35)
    loft(17,[(-2.59,.102,.149,.009,.713*s),(-2.519,.101,.262,.012,.702*s),
        (-2.315,.101,.345,.012,.695*s),(-2.08,.119,.399,.009,.691*s),
        (-2.015,.119,.411,.007,.693*s),(-1.992,.121,.394,.005,.692*s)],18,.36)
    loft(0,[(s*z,y-.007,y+.007,width,cx) for z,y,width,cx in [
        (.686,.16,.219,-2.25),(.729,.109,.246,-2.285),(.817,.108,.25,-2.304),
        (.876,.157,.24,-2.291),(.925,.159,.219,-2.284),(.966,.116,.182,-2.286)]],20,.35,5,2)
    for z in [.135,.263,.379,.512,.631]:
        x,y,_=front(z,.435)
        rod(7,(x-.032,y,.0+s*z),(x+.014,y+.031,s*z),.003)
    rod(0,(-2.511,.098,.14*s),(-2.375,.244,.083*s),.008)
    rod(0,(-2.208,.204,.59*s),(-2.106,.343,.581*s),.005)
    rod(20,(-2.112,.34,.581*s),(-2.1,.352,.581*s),.009)
    loft(15,[(2.018,.677,.832,.012,.522*s),(2.064,.562,.891,.013,.523*s),
        (2.264,.346,.911,.012,.529*s),(2.447,.645,.929,.012,.531*s),
        (2.463,.722,.902,.008,.531*s)],20,.30)
    rod(0,(1.894,.309,.086*s),(2.242,.658,.086*s),.026,.021,12)
    box(12,2.46,.79,.527*s,.008,.162,.012)
    # Axle centres, brake ducts, upper and lower wishbones, tie rods and pushrods.
    for x,z,width in [(-1.645,.815,.305),(1.745,.792,.38)]:
        back=x>0
        for y,dy,q in [(.31,.248,.384),(.457,.457,.242),(.334,.324,.26)]:
            for k in ([-1,1] if y!=.334 else [-1]):
                mount=y if back else (.335+.051*k if y<.4 else .441+.056*k)
                rod(0,(x+k*q,mount,.048*s),(x+k*.043,dy,(z-.105)*s),.033,.021,12,.32)
        rod(6,(x+(-.23 if back else .258),.382,.098*s),(x,.173,(z-.11)*s),.016,.012)
        rod(6,(x,.36,.106*s),(x,.36,.747*s),.029 if back else .016)
        box(0,x-.097,.36,.59*s,.144,.238,.073)
        box(8,x-.17,.36,.59*s,.01,.18,.062)
        d=width/2
        wheel(5,x,z*s,s,[(.223,-d+.007),(.254,-d),(.303,-d-.004),(.334,-d+.003),
          (.349,-d+.015),(.357,-d+.034),(.36,-d+.061),(.36,0),(.36,d-.061),
          (.357,d-.034),(.349,d-.015),(.334,d-.003)])
        wheel(14,x,z*s,s,[(.334,d-.003),(.314,d+.002),(.281,d+.004),(.245,d+.002),(.222,d-.008)])
        wheel(6,x,z*s,s,[(.215,-d),(.23,-d),(.23,d-.003),(.227,d+.003),(.21,d+.004),(.201,d-.003),(.2,-d)])
        wheel(7,x,z*s,s,[(.21,d+.003),(.216,d+.006),(.221,d+.003)])
        wheel(8,x,z*s,s,[(.003,d-.067),(.206,d-.067),(.205,-d+.001),(.003,-d+.001)])
        wheel(6,x,z*s,s,[(.165,d-.011),(.179,d+.002),(.194,d+.003),(.20,d-.004)])
        for j in range(6):
            a=j*math.pi/3
            rod(6,(x+.046*math.cos(a),.36+.046*math.sin(a),(z+d-.014)*s),
                (x+.183*math.cos(a+.11),.36+.183*math.sin(a+.11),(z+d-.023)*s),.023,.013,12)
        wheel(7,x,z*s,s,[(.025,d+.008),(.045,d+.009),(.051,d+.002),(.052,d-.021)])
        rod(20,(x,.36,(z+d)*s),(x,.36,(z+d+.015)*s),.039,n=12)
        for i in range(10):
            a=i*math.tau/10
            u=x+.039*math.cos(a)
            v=.36+.039*math.sin(a)
            rod(6,(u,v,(z+d+.009)*s),(u,v,(z+d+.018)*s),.007,n=6)
        rod(8,(x,.36,(z+d+.014)*s),(x,.36,(z+d+.018)*s),.018,n=16)
# Offline vertex occlusion. Each shader uses two-sided normals.
verts=np.vstack(parts).astype('<f4')
idx=np.vstack(faces).astype('<u4')
scene=EmbreeScene()
mesh=TriangleMesh(scene,verts[:,:3].copy(),idx.astype('int32'))
ao=np.zeros(count)
rng=np.random.default_rng(128)
p=verts[:,:3].copy()
normals=verts[:,3:6]
for _ in range(72):
    direction=unit(normals+unit(rng.normal(size=p.shape))).astype('f')
    result=scene.run((p+normals*.0025).astype('f'),direction,query='DISTANCE')
    ao+=np.clip(1-result/.68,0,1)
ao=np.maximum(.20,1-ao/72)
# Ground cutout for an analytic penumbra.
skin(np.array([[[-4.,-.009,-2.3],[-4.,-.009,2.3]],[[4.,-.009,-2.3],[4.,-.009,2.3]]]),16,False)
verts=np.c_[np.vstack(parts),np.r_[ao,[1]*4]].astype('<f4')
idx=np.vstack(faces).astype('<u4')
assert np.isfinite(verts).all() and idx.max()<count
print(len(verts),'vertices',len(idx),'triangles',ao.mean())
(ROOT/'Atelier.mesh').write_bytes(struct.pack('<4I',0x50444631,1,count,idx.size)+verts.tobytes()+idx.tobytes())
