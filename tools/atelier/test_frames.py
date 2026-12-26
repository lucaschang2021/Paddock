"""Removable SF-26, W17, VF-26 and R26 test apparatus for the Bahrain photo cameras.

Hand-fitted to the visible rake frames in the February 2026 testing
photographs. Probe dimensions, wiring and support geometry are estimates in
millimetres, not sensor specifications. Independent of the racing chassis.
"""
import math
from mathutils import Vector

from photography import material,node,wire,noise,remap
from microfinish import vec


def metal(name,colour,gloss,metallic):
    m,t,b=material(name)
    wire(t,b,'Base Color',(*colour,1.))
    wire(t,b,'Metallic',metallic)
    p=node(t,'NewGeometry').outputs['Position']
    pulled=vec(t,'MULTIPLY',p,(.063,1.,1.))
    fuzz=noise(t,pulled,779.,1.82,.477)
    wire(t,b,'Roughness',remap(t,fuzz,gloss-.063,gloss+.071))
    return m


class Frame:
    """Batch individual revolved tubes into separately editable systems."""
    def __init__(self,label,m):
        self.name=label
        self.points=[]
        self.faces=[]
        self.material=m
        self.components=0
        self.soft=[]

    def tube(self,start,end,r,*,tip=None,n=10,wall=0.,rim=0.,smooth=False):
        # Shells close over the bore rather than capping a pressure port.
        p=Vector(start)
        q=Vector(end)
        axis=(q-p).normalized()
        x=axis.orthogonal().normalized()
        y=axis.cross(x)
        tip=r if tip is None else tip
        k=len(self.points)
        if rim:
            if rim*2.>=min(r,tip,(p-q).length) or (wall and rim*2.>=wall):
                raise ValueError('No land remaining on the lip')
            # A short lead-in chamfer and a matching chamfer on the
            # inside leave a narrow polished annulus around a physical bore.
            rings=[(p,r-rim),(p+axis*rim,r),(q-axis*rim,tip),(q,tip-rim)]
            if wall:
                rings.extend([(q,tip-wall+rim),(q-axis*rim,tip-wall),
                              (p+axis*rim,r-wall),(p,r-wall+rim)])
        else:
            rings=[(p,r),(q,tip)]
            if wall:
                rings.extend([(q,tip-wall),(p,r-wall)])
        for pos,radius in rings:
            for j in range(n):
                a=j*math.tau/n
                self.points.append((pos+(x*math.cos(a)+y*math.sin(a))*radius)*.001)
        for h in range(len(rings) if wall else len(rings)-1):
            if smooth and (h in (1,5) if rim else h in (0,2)):
                self.soft.extend(range(len(self.faces),len(self.faces)+n))
            for j in range(n):
                a=k+h*n
                b=k+((h+1)%len(rings))*n
                u=(j+1)%n
                self.faces.append((a+j,a+u,b+u,b+j))
        if not wall:
            self.faces.append([k+b for b in reversed(range(n))])
            self.faces.append([k+n*(len(rings)-1)+b for b in range(n)])
        self.components+=1

    def finish(self,stage,label):
        ob=stage.mesh(label+' • '+self.name,self.material,self.points,self.faces)
        if self.soft:
            faces=ob.data.polygons
            for j in self.soft:faces[j].use_smooth=True
        ob['Machined lengths']=self.components
        return ob


def takeoffs(body):
    # Anchor each support to the closest point of the actual car. Restrict
    # to monocoque, pod and floor so an upright never becomes a hard point.
    from mathutils.bvhtree import BVHTree
    surfaces=[]
    for i in (0,3,4,7):
        for ob in body.children[i].objects:
            if ob.type!='MESH' or not ob.name.split(' • ')[-1].startswith(('Livery','Twill')):
                continue
            positions=[v.co for v in ob.data.vertices]
            triangles=[tuple(f.vertices) for f in ob.data.polygons]
            surfaces.append(BVHTree.FromPolygons(positions,triangles,all_triangles=True))
    if not surfaces:raise ValueError('Missing panels for the test frame')
    cache={}
    def attach(p):
        if p not in cache:
            query=Vector(p)*.001
            q,n,_,offset=min((s.find_nearest(query) for s in surfaces),key=lambda e:e[3])
            if offset>.42:raise ValueError('Rake attachment outside body')
            cache[p]=q*1000.
        return cache[p]
    return attach


def ferrari(stage,body):
    attachment=takeoffs(body)
    satin=metal('Tunnel • satin aluminium',(.479,.511,.544),.285,.832)
    polished=metal('Probe • polished stainless',(.556,.594,.604),.167,.937)
    dark=metal('Sensor • carbon',(.015,.019,.026),.269,.42)
    cable=metal('Hose • neoprene',(.007,.011,.015),.592,0.)
    collar=metal('Coupling • nickel',(.298,.319,.333),.294,.727)
    for side in (-1,1):
        beams=Frame('Mounting tubes',dark)
        space=Frame('Stays',satin)
        pitots=Frame('Pressure tubes',polished)
        ferrules=Frame('Compression joints',collar)
        hoses=Frame('Lines',cable)
        def joint(i,j):
            # At speed the outer end is swept behind the inboard stay.
            return Vector((-1089+14*i+7*j,(511+98*i+2.8*j)*side,144+122*j-3.7*i))
        for j in range(7):
            for i in range(8):
                p=joint(i,j)
                if i<7:
                    line=beams if j in (0,3,6) else space
                    line.tube(p,joint(i+1,j),5.54 if line is beams else 2.84)
                if j<6:
                    line=beams if i in (0,4) else space
                    line.tube(p,joint(i,j+1),5.19 if line is beams else 3.14)
                if (i+j*2)%4==1 and i<7 and j<6:
                    space.tube(p,joint(i+1,j+1),2.01)
                # A clip and two ferrules hold the open-ended probe. The
                # small-bore stainless tube projects into the oncoming flow.
                def at(u):return p+Vector((u,0.,0.))
                ferrules.tube(at(-19),at(23),7.11,n=8)
                pitots.tube(at(-84-(i%2)*17),at(-17.),3.57,tip=4.68,wall=.83,n=10)
                beams.tube(at(17.),at(53.),5.42,tip=4.12)
                ferrules.tube(at(-32.),at(-20.),6.18,n=6)
                ferrules.tube(at(36.),at(44.),6.71,n=6)
                cable_end=at(53.)
                for dx,dy,dz in ((27,1,-3),(38,1,-11),(45,2,-18),(48,3,-34),(49,3,-56)):
                    new=at(51.)+Vector((dx,dy*side,dz))
                    hoses.tube(cable_end,new,2.56,n=6)
                    cable_end=new
                # Route the bundle down each upright and across the lower rail.
                k=joint(i,j-1) if j else joint(max(i-1,0),j)
                hoses.tube(cable_end,k+Vector((100,0,-53)),2.85,n=6)
                if j==0 and i:
                    hoses.tube(p+Vector((100,0,-53)),k+Vector((100,0,-53)),4.15,n=7)
                if j%2==0:
                    beams.tube(at(4),at(4)+Vector((93,0,-51)),3.48,n=7)
        foot=(-1154,292*side,121)
        upper=(-788,374*side,614)
        lower=(-707,501*side,124)
        for i,j,target,r in [(0,0,foot,8.92),(4,0,foot,7.8),(7,0,lower,6.23),(0,2,foot,6.31),
                              (0,6,upper,7.75),(4,6,upper,6.67),(0,3,upper,8.16),
                              (0,0,lower,7.32),(0,4,(-993,202*side,503),8.16)]:
            dest=attachment(target)
            s=joint(i,j)
            direction=(s-dest).normalized()
            beams.tube(s,dest-direction*1.67,r)
            ferrules.tube(dest+direction*27,dest-direction*2.46,r*1.38,tip=r*2.04)
        foot_link=joint(0,0)+Vector((100.,0.,-53.))
        hoses.tube(foot_link,attachment(lower),6.4,n=9)
        for frame in (beams,space,pitots,ferrules,hoses):
            frame.finish(stage,'Left' if side==1 else 'Right')
    stage.group['Use']='Removable sensor frames, Bahrain test, photo pose'
    stage.group['Probes per side']=56


# Rear-wheel test rigs. Coordinates are in Blender order, in millimetres.
# The projected rows constrain width and height. The station ahead of
# the rear axle and the concealed fittings are construction estimates.
# Each row is a height, inner and outer offsets, and number of intervals.
def rails(team):
    if team=='mercedes':
        rows=[
            (914-60*j,lo,hi,n)
            for j,(lo,hi,n) in enumerate([
                (126,596,8),(177,808,11),(177,876,12),(300,941,11),
                (363,941,10),(402,941,9),(402,941,9),(472,941,8),
                (520,941,7),(536,941,7),(558,941,6),(593,941,6),
                (618,941,5),(633,941,5)])]
        return 1027,rows
    if team=='audi':
        rows=[(1056,0,662,11),(978,64,729,11),(900,134,729,10),
              (822,178,729,9),(744,233,789,9)]
        rows.extend((666-76*k,532,836-2*k,5) for k in range(8))
        return 1131,rows
    if team=='haas':
        return 856,[(529,496,857,7),(476,495,858,7),
                    (430,693,856,3),(374,695,852,3),
                    (327,688,850,3),(267,667,845,3),
                    (215,646,822,3),(160,626,814,3)]
    raise ValueError('No measured rear rake for '+team)


def mount_targets(body):
    """Ray from a truss joint to the first point on the installed body."""
    from mathutils.bvhtree import BVHTree
    casings=[]
    vehicle=[]
    for k,group in enumerate(body.children):
        for ob in group.objects:
            if ob.type!='MESH':continue
            # Helmet inserts can be parented even when the chassis is at
            # rest. Inspect every surface in the same world coordinates.
            world=ob.matrix_world.copy()
            b=BVHTree.FromPolygons([world @ v.co for v in ob.data.vertices],
                                   [tuple(f.vertices) for f in ob.data.polygons])
            vehicle.append((ob.name,b))
            if k in (0,3,4,5,7):
                casings.append((ob.name,b))
    if not casings:raise ValueError('No fixed body assemblies')
    def contact(p,aim):
        d=(aim-p).normalized()
        hits=[]
        for name,surface in casings:
            hit,normal,_,dist=surface.ray_cast(p*.001,d,.970)
            if hit is not None:hits.append((dist,hit,normal,name))
        if not hits:raise ValueError(('Missed casing',p[:],aim[:]))
        dist,q,n,name=min(hits,key=lambda h:h[0])
        if dist<.019 or n.dot(d)>-.095:
            raise ValueError(('Poor seating',name,tuple(p),dist,n.dot(d)))
        return q*1000.,d,name
    def clear(frame):
        b=BVHTree.FromPolygons(frame.points,frame.faces)
        for name,ob in vehicle:
            common=b.overlap(ob)
            if common:
                p=frame.points[frame.faces[common[0][0]][0]]
                raise ValueError(('Test frame intersection',frame.name,name,len(common),p[:]))
    return contact,clear


def survey_rake(stage,body,team):
    """A demountable six-system rack on each side of the photographed car."""
    x,rows=rails(team)
    contact,clear=mount_targets(body)
    satin=metal('Rake • drawn alloy',(.481,.532,.578),.285,.762)
    steel=metal('Rake • stainless',(.639,.684,.736),.168,.899)
    tubes=metal('Rake • dark spars',(.013,.015,.018),.246,.537)
    nickel=metal('Rake • ferrules',(.381,.395,.423),.23,.811)
    conduit=metal('Rake • flexible line',(.009,.011,.016),.543,.021)
    is_w17=team=='mercedes'
    stops=[]
    for s in (-1,1):
        spars=Frame('Carriers',tubes)
        rungs=Frame('Transverse rails',satin)
        probes=Frame('Bored probes',steel)
        nuts=Frame('Ferrules',nickel)
        lines=Frame('Looms',conduit)
        feet=Frame('Mounts',tubes)
        def v(y,z,dx=0):
            return Vector((x+dx,s*y,z))
        def rail(j,f):
            z,a,b,n=rows[j]
            return v(a+(b-a)*f,z)
        def mount(start,goal,width):
            pt,d,k=contact(start,Vector(goal))
            feet.tube(start,pt+1.4*d,width,tip=width*.84,n=12)
            feet.tube(pt-15.*d,pt+1.7*d,width*1.49,tip=width*2.,n=12)
            stops.append(dict(panel=k,point=[round(t,3) for t in pt],span=round((pt-start).length,3)))
        def rivet(y,z):
            p=v(y,z)
            nuts.tube(p+Vector((-5.,0.,0.)),p+Vector((5.,0.,0.)),4.92,n=6,rim=.341)
        # Probes point forward in vehicle coordinates. Even in a close
        # inspection the front annulus has a dark bore and a polished lip.
        count=0
        for j,(height,a,b,n) in enumerate(rows):
            left,right=rail(j,0.),rail(j,1.)
            rungs.tube(left,right,2.13 if is_w17 else 2.42,n=14,smooth=True)
            start=1 if a==0 and s<0 else 0
            for i in range(start,n+1):
                p=rail(j,i/n)
                def at(dx,dz=0):return p+Vector((dx,0,dz))
                tip=at(-44 if is_w17 else -68,-2.35)
                probes.tube(tip,at(-7.),2.89 if is_w17 else 2.76,
                            tip=2.14,wall=.63,n=24,rim=.119,smooth=True)
                nuts.tube(at(-11.),at(7.),3.55,n=16,rim=.178,smooth=True)
                nuts.tube(at(-12.6),at(-8.),4.09,n=6,rim=.323)
                # Swaged tail fitting and the short boot leading to the loom.
                nuts.tube(at(3.1),at(5.2),3.928,n=12,rim=.19)
                lines.tube(at(5.95),at(9.46,-.61),2.56,tip=2.17,n=12,rim=.14,smooth=True)
                lines.tube(at(6.),at(12.,-1.),2.04,n=7)
                lines.tube(at(12.,-1.),at(14.,-5.),1.95,n=7)
                if i<n:
                    end=rail(j,(i+1)/n)
                    lines.tube(at(14.,-5.),end+Vector((14.,0.,-5.)),1.28,n=6)
                count+=1
        if is_w17:
            for ya,ja,yb,jb,r in [(128,0,188,2,2.86),(342,0,364,4,2.88),
                    (596,0,581,10,3.84),(808,1,521,8,7.13),
                    (875,2,880,13,3.61),(712,1,718,13,2.81),
                    (939,3,939,13,3.24),(415,4,485,7,3.83)]:
                truss=spars if r>4 else rungs
                truss.tube(v(ya,rows[ja][0]),v(yb,rows[jb][0]),r)
                rivet(ya,rows[ja][0])
            rungs.tube(rail(0,1.),v(600,854),3.21)
            rungs.tube(rail(1,1.),rail(3,1.),3.87)
            spars.tube(v(596,914),v(941,494),1.53)
            spars.tube(v(939,734),v(575,314),1.76)
            mount(v(177,854),(1041,82*s,715),6.87)
            mount(v(364,674),(1041,170*s,593),7.13)
            mount(v(581,314),(1078,338*s,254),8.35)
            mount(v(718,134),(1061,631*s,47),6.98)
            mount(v(521,434),(1155,392*s,241),6.48)
        elif team=='haas':
            # Two long top bridges and a short, tapering lattice outside
            # the pod. Two opposing diagonals carry the lower frames.
            for j in (0,2,3,4,5,6):
                for f in (0.,1.):
                    rungs.tube(rail(j,f),rail(j+1,f),3.6,n=8)
            rungs.tube(rail(1,1.),rail(2,1.),3.6,n=8)
            rungs.tube(v(694,476),rail(2,0.),3.6,n=8)
            for j,f in [(1,0.),(3,0.),(3,1.),(5,0.),(6,1.)]:
                a=v(733,476) if j==1 else rail(j,f)
                spars.tube(a,rail(j+1,1.-f),2.64,n=8)
            for y in (597,755):
                rungs.tube(v(y,529),v(y,476),3.31,n=8)
            mount(rail(1,0.),(872,364*s,373),6.01)
            mount(rail(2,0.),(839,536*s,405),5.37)
            mount(rail(7,0.),(860,626*s,53),6.65)
            mount(rail(7,1.),(882,528*s,39),6.13)
        else:
            spars.tube(v(207,1056),v(223,744),3.48)
            spars.tube(v(581,1056),v(575,744),3.54)
            spars.tube(v(246,744),v(587,1056),6.04)
            spars.tube(v(212,1056),v(568,744),1.97)
            spars.tube(v(232,744),v(789,744),8.28)
            spars.tube(v(657,744),v(657,134),6.67)
            spars.tube(v(538,744),v(538,134),4.06)
            rungs.tube(v(538,261),v(814,134),3.16)
            rungs.tube(v(538,134),v(815,262),3.26)
            for yy,zz in [(581,1056),(207,1056),(400,901),(575,744),(657,744)]:
                rivet(yy,zz)
            mount(v(233,744),(1103,114*s,619),9.68)
            mount(v(581,744),(1047,133*s,567),8.88)
            mount(v(538,362),(1104,278*s,154),6.55)
            mount(v(657,134),(1101,585*s,66),7.45)
        for line in (spars,rungs,probes,nuts,lines,feet):
            if line!=feet:clear(line)
            line.finish(stage,'Left' if s==1 else 'Right')
        stage.group['Ports '+('left' if s==1 else 'right')]=count
    import json
    stage.group['Mounts mm']=json.dumps(stops,ensure_ascii=False,separators=(',',':'))
    stage.group['Longitudinal station mm']=x
    stage.group['Rows']=len(rows)
    stage.group['Use']='Removable test equipment for the support photograph only'
    return dict(x=x,rows=len(rows),left=stage.group['Ports left'],right=stage.group['Ports right'],mounts=stops)
