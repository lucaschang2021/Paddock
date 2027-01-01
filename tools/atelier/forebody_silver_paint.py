"""Registered Bahrain side graphics for the W17, including both end plates."""
from pathlib import Path
from hashlib import sha256
import bpy

from forebody_enamel import Coat, wire, TARGET
from forebody_silver import FOIL, stamp

TAG = 'Paddock • W17 silver foils'


def identity():
    return sha256(Path(__file__).read_bytes()+stamp().encode()).hexdigest()


def sections(code):
    assert code == 'W17'
    return ('Cover', 'Shoulder')


class Spoke(Coat):
    """One three-armed print, with two silver densities on each arm."""
    def __init__(self):
        g = self.g = bpy.data.node_groups.new('Metal transfer · three blades', 'ShaderNodeTree')
        for name in ('Across', 'Drop', 'Radius'):
            g.interface.new_socket(name=name, in_out='INPUT', socket_type='NodeSocketFloat')
        g.interface.new_socket(name='Silver', in_out='OUTPUT', socket_type='NodeSocketFloat')
        first = g.nodes.new('NodeGroupInput')
        end = g.nodes.new('NodeGroupOutput')
        x, y, r = list(first.outputs)[:3]
        a = self.calc('ABSOLUTE', x)
        b = self.plus(.5, y, self.mul(.8660254, a))
        c = self.mul(-1., y)
        t = self.calc('MAXIMUM', b, c)
        side = self.plus(.5, a, self.mul(-.8660254, y))
        direction = self.plus(-2., self.calc('LESS_THAN', x, 0.), 1.)
        side = self.mul(direction, side)
        cross = self.plus(self.calc('GREATER_THAN', c, b), self.sub(x, side), side)
        edge = self.plus(4.94, self.calc('ABSOLUTE', cross), t)
        shade = self.plus(.214, self.ramp(-.84, .84, cross), .418)
        value = self.mul(shade, self.ramp(1.55, -1.55, self.sub(edge, r)))
        wire(g, value, end.inputs['Silver'])
        self.layout(end)


def airbox_field(c,x,z,h):
    w=c.window
    return c.mul(w(x,.138,.912,.009),w(h,.732,.993,.01),w(z,.027,.257,.008))


# Developed W17 side bands. x, width at the lower edge, width on top,
# developed length on the skin and additional chordwise sweep (metres).
FOIL_RUNS = (
    (.881, .081, .092, .167, -.035),
    (.729, .115, .131, .211, -.050),
    (.536, .156, .161, .262, -.061),
    (.321, .161, .186, .290, -.059),
    (.088, .192, .236, .322, -.046),
)

class SideInk(Coat):
    """Develop the signed W17 transfers in vehicle metres before fitting the foils."""
    def __init__(self, key):
        g=self.g=bpy.data.node_groups.new('W17 / Side lettering / '+key,'ShaderNodeTree')
        g['Application']=identity()
        for direct in ('INPUT','OUTPUT'):
            for j,k in enumerate(TARGET):
                g.interface.new_socket(name=k,in_out=direct,
                    socket_type='NodeSocketFloat' if j else 'NodeSocketColor')
        start,end=g.nodes.new('NodeGroupInput'),g.nodes.new('NodeGroupOutput')
        base,*film=list(start.outputs)[:6]
        add,sub,mul,step,w,plus=self.add,self.sub,self.mul,self.ramp,self.window,self.plus
        def maximum(a,b):return self.calc('MAXIMUM',a,b)
        x,y,h=self.xyz(self.node('TexCoord','Vehicle metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        def apply(mask,colour,params,title):
            nonlocal base,film
            base=self.mix(mask,base,colour,label=title)
            film=[plus(mask,sub(v,f),f) for f,v in zip(film,params,strict=True)]
        black=(.238,.365,.426,.153,.098)
        white=(.337,.244,.209,.183,.018)
        def print_mark(name,centre,height,width,depth,climb,support,vertical=h):
            a,_=self.label(name,x,y,vertical,-centre,height,width,depth,rake=-climb)
            apply(mul(a,support),'faf9f7',white,name+' / positive')

        if key=='Shoulder':
            # Register on the angled tracking camera. With this shoulder 30 cm
            # inboard of the tyre wall a straight side lens is misleading.
            # Reconstruct five individual silver islands, with a narrow
            # black inset and a strip of turquoise converging at the rear.
            pod=mul(w(x,-.464,1.127,.009),step(.328,.349,z),step(.199,.254,h))
            fall=step(.49,1.078,x)
            turn=step(-.010,-.259,x)
            high=plus(-.080,x,add(.454,mul(.159,turn)))
            high=sub(high,mul(.019,fall))
            high=add(high,mul(.041,step(.089,.756,x),step(1.103,.818,x)))
            belt=mul(add(.029,mul(.050,step(.372,-.082,x))),step(1.161,.716,x))
            # The lower edge sweeps further down the shoulder than the top
            # edge, then meets the lip as a narrow stripe. Carry both edges
            # across the outer inlet wall before blending to the top film.
            belt=plus(.054,step(-.036,-.155,x),belt)
            belt=plus(-.094,step(-.164,-.346,x),belt)
            t=sub(h,high)
            # Develop the silver across the shoulder rather than terminating
            # a transfer on a triangle whose tangent happens to face up.
            # Blend height and lateral depth in a single projection. Using
            # a second ramp at the tangent produces a kink seen from above.
            tangent=plus(plus(-.180,x,-.130),x,.677)
            runout=sub(h,plus(-.065,x,.460))
            d=plus(.702,runout,mul(.790,sub(tangent,z)))
            # Blend into the factory intake single stripe on the top face.
            # The hand-off runs through the broad silver field, never at
            # constant X across the metallic stripe and the bare substrate.
            lane=plus(.91,d,x)
            turn_in=mul(step(.595,.629,z),step(-.410,-.366,x))
            handoff=maximum(turn_in,step(-.094,-.047,lane))
            t=add(t,mul(.164,step(.623,.487,z),step(-.111,-.305,x)))
            outside=mul(pod,handoff,step(.668,.638,h))
            heel=mul(w(x,.456,.958,.012),w(z,.213,.364,.019),step(.613,.587,h))
            outside=maximum(outside,heel)
            apply(outside,'0d1016',(.344,.213,.185,.169,.141),'Black side ground')
            water=mul(outside,step(.0010,-.0010,t),step(-.001,.001,add(t,belt)))
            apply(water,'008881',(.326,.224,.159,.182,.269),'Turquoise / tapered ribbon')

            # aft-most to forward-most. Each station describes the lower
            # centre, width and shear along the developed surface.
            inner=plus(-.041,step(.13,.596,x),.404)
            bright=0.
            for centre,foot,run,head,lean in FOIL_RUNS:
                height=mul(1./(head-.008),sub(d,.008))
                width=plus(height,run-foot,foot)
                loc=plus(lean,height,centre)
                flow=plus(-.91,d,sub(loc,x))
                edge=sub(self.calc('ABSOLUTE',flow),mul(.5,width))
                if centre==FOIL_RUNS[-1][0]:
                    edge=sub(mul(-1.,flow),mul(.5,width))
                inset=maximum(maximum(sub(.007,t),sub(d,head)),sub(inner,z))
                radius=.019
                a,b=maximum(0.,add(radius,edge)),maximum(0.,add(radius,inset))
                outside_dist=self.calc('SQRT',plus(a,a,mul(b,b)))
                corner=add(sub(outside_dist,radius),
                           self.calc('MINIMUM',maximum(add(radius,edge),add(radius,inset)),0.))
                bright=maximum(bright,step(.001,-.001,corner))
            apply(mul(outside,bright),'929cae',(.295,.221,.141,.167,.651),'Five brushed foils')
            print_mark('petronastext',.419,.355,.738,.092,.024,pod)

            # The line of type sits immediately below the top tangent.
            # Compensate the small change in lateral depth along the rail.
            rail=mul(w(z,.256,.412,.009),w(h,.565,.731,.012),w(x,-.045,.724,.012))
            apply(rail,'0e1015',(.328,.207,.153,.171,.098),'Cowl return')
            centre=plus(-.038,step(.18,.623,x),.375)
            vertical=add(plus(.35,sub(centre,z),.656),mul(.84,sub(h,.656)))
            print_mark('teamviewer',.464,.656,.482,.052,.018,rail,vertical)
        else:
            cap=airbox_field(self,x,z,h)
            apply(cap,'0e1015',(.307,.235,.189,.139,.132),'Engine lacquer')
            # Keep the calibrated panes on the wall. The adjoining word spans
            # the roll hoop and the more steeply flared removable cover.
            # Use the sign of the physical bank to keep both impressions
            # upright, and place the i/c gap across the change of tangent.
            v=plus(.136,sub(.116,z),mul(.90,sub(h,.899)))
            side=self.calc('SIGN',y)
            dx=sub(x,plus(-.047,side,.429))
            bend=step(.383,.445,x)
            tail=step(.478,.638,x)
            first=step(0.,1.,side)
            wall=sub(plus(.0035,step(.321,.420,x),.016),mul(.0095,step(.442,.642,x)))
            seam=sub(step(.250,.410,x),step(.431,.597,x))
            shift=plus(first,sub(plus(-.015,seam,-.013),wall),wall)
            lift=plus(-.005,tail,plus(.004,mul(first,sub(1.,bend)),.909))
            span=sub(plus(-.023,tail,.130),z)
            rise=plus(plus(.08,bend,.921),sub(h,lift),mul(plus(.21,bend,.110),span))
            lifted=plus(.58,sub(rise,v),v)
            front=step(.432,.379,x)
            leg=plus(first,sub(step(.426,.475,x),front),front)
            line=plus(plus(-.121,leg,1.),lifted,mul(-.003,bend,sub(1.,tail)))
            ms,_=self.label('ms',sub(dx,shift),y,line,0.,0.,.317,.055)
            cap=mul(cap,step(.054,.076,z))
            apply(mul(ms,cap),'faf9f7',white,'Microsoft / positive')
            u=mul(side,dx)
            corona=mul(cap,w(u,.183,.269,.0008),w(v,-.039,.039,.0008))
            a=step(.2255,.2265,u)
            b=step(-.0005,.0005,v)
            squares=self.mix(b,self.mix(a,'ffb900','00a4ef'),self.mix(a,'7fba00','f25022'))
            bars=maximum(w(u,.2235,.2285,.0005),w(v,-.0023,.0023,.0005))
            apply(mul(corona,sub(1.,bars)),squares,white,'Microsoft / panes')
            print_mark('solera',.689,.765,.306,.038,.011,cap)
            dx=mul(side,sub(x,.689))
            ymark=plus(.011,sub(x,.689),h)
            twin,_=self.label('solera',dx,1.,ymark,.311,.765,.306,.038)
            apply(mul(cap,twin,w(dx,-.212,-.155,.001)),'faf9f7',white,'SOLERA / tail')
        for p,q in zip(end.inputs,[base,*film]):
            wire(g,q,p)
        self.layout(end)


class Substrate(Coat):
    """Select obsolete ink on the old print, not the reshaped body.

    The engine chart on the 8192 atlas is symmetric about U=4352.
    The rear wordmark ends at row 3194. The next row of obsolete
    transfers begins at 3203. Protect the ends of SOLERA at row 3848.
    Clean the carrier in all channels before applying the new foil.
    """
    def __init__(self, key):
        g = self.g = bpy.data.node_groups.new('W17 / Clean stock / '+key, 'ShaderNodeTree')
        g.interface.new_socket(name='Colour', in_out='INPUT', socket_type='NodeSocketColor')
        g.interface.new_socket(name='Release', in_out='OUTPUT', socket_type='NodeSocketFloat')
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        band, mul, sub, ramp = self.window, self.mul, self.sub, self.ramp
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Registered print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192.,sub(1.,v))
            field = mul(ramp(598.,594.,d),band(row,3198.,3908.,1.5))
            protect = mul(band(d,181.,263.,1.),ramp(3840.,3844.,row))
            erase = mul(field,sub(1.,protect))
            # The original lettering has a faint navy rectangle behind it.
            # Only neutralise the carrier. Preserve the ink and its fringe.
            r,_,_ = self.xyz(start.outputs[0])
            backing = mul(band(row,2853.,3198.,1.5),band(d,71.,244.,1.),ramp(.013,.0063,r))
            # Two residual underlines from the original transfer, on the
            # inner edge of the lettering. They follow different tapers.
            def sliver(lo,hi,offset,slope):
                centre = self.plus(slope,sub(row,3000.),offset)
                return mul(band(row,lo,hi,.75),band(sub(d,centre),-5.,5.,1.))
            right = mul(ramp(.532,.535,u),sliver(2949.,3000.,107.,.1606))
            left = mul(ramp(.532,.529,u),sliver(3074.,3126.,104.65,.2568))
            mask = self.calc('MAXIMUM', self.calc('MAXIMUM',erase,backing), self.add(left,right))
        else:
            # The two rails occupy different charts. Match the original
            # print in the exposed section, clear of the sidepod graphics.
            x,y,h = self.xyz(self.node('TexCoord', 'Body metres').outputs['Object'])
            z = self.calc('ABSOLUTE', y)
            mask = mul(band(x,.676,1.571,.006),band(h,.47,.894,.007),
                       ramp(.721,.758,self.plus(.167,z,x)),band(z,.155,.320,.011))
        if key=='Cover':
            # A separate diffuse branch detects the cyan mirror enamel.
            # Retire the old panes before it sees the cover colour.
            x,y,h=self.xyz(self.node('TexCoord','Airbox blank / m').outputs['Object'])
            mask=self.calc('MAXIMUM',mask,airbox_field(self,x,self.calc('ABSOLUTE',y),h))
        wire(g, mask, end.inputs['Release'])
        self.layout(end)

    def clean(self, tree):
        plates = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image and
                  'circuit' in n.image.name.lower() and n.outputs[0].is_linked]
        assert len(plates) >= 2, [n.image.name for n in plates]
        ink = next(n for n in plates if 'circuit.png' in n.image.name.lower())
        assert any('circuit-rm.png' in n.image.name.lower() for n in plates)
        release = tree.nodes.new('ShaderNodeGroup')
        release.node_tree = self.g
        release.label = 'Registered unprinted stock'
        release.location = ink.location.x+265., ink.location.y+238.
        coord = tree.nodes.new('ShaderNodeCombineXYZ')
        coord.location = ink.location.x-440., ink.location.y-280.
        # A uniform 50 px square in both atlases (12/12/15 and 232/60/13).
        coord.inputs[0].default_value = 4135.5/8192.
        coord.inputs[1].default_value = 1.-3275.5/8192.
        for n in plates:
            assert list(n.image.size)==[8192,8192], n.image.name
            plugs = [l.to_socket for l in n.outputs[0].links]
            clean = tree.nodes.new('ShaderNodeTexImage')
            clean.image = n.image
            clean.label = 'Graphite sample'
            clean.location = n.location.x-227., n.location.y-192.
            clean.hide = True
            wire(tree,coord.outputs[0],clean.inputs[0])
            mix = tree.nodes.new('ShaderNodeMixRGB')
            mix.location = n.location.x+263., n.location.y-34.
            mix.label = 'Bare graphite / '+n.image.name
            for i, source in enumerate((release.outputs[0], n.outputs[0], clean.outputs[0])):
                wire(tree,source,mix.inputs[i])
            for plug in plugs:
                wire(tree,mix.outputs[0],plug)
        wire(tree,ink.outputs[0],release.inputs[0])


class Transfer(Coat):
    def __init__(self, code, key):
        g = self.g = bpy.data.node_groups.new('W17 / Foil / '+key, 'ShaderNodeTree')
        g['Application'] = identity()
        for kind in ('INPUT', 'OUTPUT'):
            for j, field in enumerate(TARGET):
                g.interface.new_socket(name=field, in_out=kind,
                                       socket_type='NodeSocketColor' if not j else 'NodeSocketFloat')
        control = g.interface.new_socket(name='Transfer', in_out='INPUT', socket_type='NodeSocketFloat')
        control.min_value, control.max_value, control.default_value = 0., 1., 1.
        start, end = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput')
        plate=self.node('Group','Single flank impression',node_tree=SideInk(key).g)
        for name in TARGET:
            wire(g,start.outputs[name],plate.inputs[name])
        colour,*film=[plate.outputs[k] for k in TARGET]
        add, sub, mul, ramp, band = self.add, self.sub, self.mul, self.ramp, self.window
        xyz = self.node('TexCoord', 'Body metres').outputs['Object']
        x, y, h = self.xyz(xyz)
        z = self.calc('ABSOLUTE', y)
        # Mask out the ridge and the neighbouring wordmarks. Both body
        # panels share one continuous developed-height field. Keep the
        # original ink and material outputs beyond the transfer.
        run = self.plus(.167, z, x)
        # On the new surface the wordmark is displaced relative to
        # the old projection. Reserve its actual UV silhouette.
        rear = 0.
        if key == 'Cover':
            u,v,_ = self.xyz(self.node('TexCoord', 'Rear print').outputs['UV'])
            d = self.calc('ABSOLUTE', sub(mul(8192.,u),4352.))
            row = mul(8192., sub(1.,v))
            r,_,_ = self.xyz(colour)
            rear = mul(band(d,71.,244.,1.), band(row,2853.,3198.,1.5),
                       ramp(.011,.125,r))
        upper = mul(band(x, .399, .911), band(h, .736, 1.15))
        # The outboard end of the TeamViewer block and the lower row of
        # foil stars share a station. Exclude the complete painted rail.
        rail = mul(band(x, .193, .721), band(h, .574, .715), ramp(.246, .256, z))
        upper = self.calc('MAXIMUM', upper, rail)
        if key == 'Shoulder':
            edge = ramp(.137, .169, z)
        else:
            edge = ramp(.024, .038, z)
        region = mul(band(x, .676, 1.507, .006), band(h, .492, .894, .007),
                     ramp(.721, .758, run), ramp(.32, .304, z),
                     edge, sub(1., rear), sub(1., upper), start.outputs['Transfer'])
        X = mul(1000., x)
        T = self.plus(-800., h, mul(600., z))
        unit = Spoke().g
        value = 0.
        for i, (centre, drop, radius) in enumerate(FOIL):
            s = self.node('Group', 'Silver foil / '+str(i+1), node_tree=unit)
            wire(g, sub(X, float(centre)), s.inputs[0])
            wire(g, sub(T, float(drop)), s.inputs[1])
            wire(g, float(radius), s.inputs[2])
            value = self.calc('MAXIMUM', value, s.outputs['Silver'])
        silver = ramp(.02, .39, value)
        pigment = self.mix(value, colour, 'f9faff', label='Split silver print')
        result = self.mix(region, colour, pigment, label='Clear at the edges')
        wire(g, result, end.inputs[0])
        # Only the silver arms receive a new binder. Between them the
        # original lacquer and its reflections continue uninterrupted.
        foil = (.307, .381, .291, .164, .556)
        mask = mul(region, silver)
        for j, (old, flash) in enumerate(zip(film, foil, strict=True)):
            wire(g, self.plus(mask, sub(flash, old), old), end.inputs[j+1])
        self.layout(end)


# The bridge, vanes and both sets of end plates have independent
# material slots. Register on the visible wall, leaving the reverse,
# horizontal wing elements, carbon weave and hardware unchanged.
GRID_TAG = 'W17 / Bahrain side registration'
FACES = {'Nose': ('amg', 'einhell'), 'Arch': ('amd', 'bonvoy', 'crowdstrike', 'nu'),
         'Weave': ('ineos',),
         'Floor': ('signify',), 'Foreplane': ('iwc', 'ms'),
         'Aft': ('snapdragon', 'crowdstrike', 'petronastext', 'primax')}


class FacePrint(Coat):
    def __init__(self, key):
        g=self.g=bpy.data.node_groups.new(GRID_TAG+' / '+key,'ShaderNodeTree')
        g['Application']=identity()
        for direct in ('INPUT','OUTPUT'):
            for j,k in enumerate(TARGET):
                g.interface.new_socket(name=k,in_out=direct,
                    socket_type='NodeSocketFloat' if j else 'NodeSocketColor')
        start,end=g.nodes.new('NodeGroupInput'),g.nodes.new('NodeGroupOutput')
        base,*film=list(start.outputs)[:6]
        add,sub,mul,step,w,plus=self.add,self.sub,self.mul,self.ramp,self.window,self.plus
        x,y,h=self.xyz(self.node('TexCoord','Vehicle metres').outputs['Object'])
        z=self.calc('ABSOLUTE',y)
        side=self.calc('SIGN',y)
        nx,ny,nh=self.xyz(self.node('NewGeometry','Side normal').outputs['Normal'])
        across=self.calc('ABSOLUTE',ny)

        def lay(mask,colour,params,title):
            nonlocal base,film
            base=self.mix(mask,base,colour,label=title)
            film=[plus(mask,sub(v,f),f) for f,v in zip(film,params,strict=True)]

        def rect(a,b,lo,hi,limit):
            return mul(w(x,a,b,.004),w(h,lo,hi,.002),limit)

        def word(name,X,H,W,D,climb,limit,dye='f7f7f4'):
            a,_=self.label(name,x,y,h,-X,H,W,D,rake=-climb)
            lay(mul(a,limit),dye,white,name+' / one positive')

        black=(.321,.261,.227,.167,.118)
        white=(.323,.224,.165,.185,.023)
        if key=='Nose':
            # Register the slanted rear edge to the cockpit. The narrow
            # turquoise line above the aluminium panel stays uninterrupted.
            u=mul(-1.,x)
            flank=step(.124,.168,z)
            panel=rect(-1.479,-.672,.444,.642,flank)
            shelf=plus(.012,sub(u,1.14),h)
            split=step(-.0013,.0013,sub(u,plus(1.02,sub(h,.481),.704)))
            stock=mul(panel,split,w(shelf,.481,.577,.0015))
            lay(panel,'0e1014',black,'Black tub')
            lay(stock,'b0b4bb',(.301,.287,.274,.156,.617),'Silver / AMG tongue')
            pin=mul(panel,step(.789,.861,u),w(shelf,.594,.631,.0015))
            lay(pin,'038e88',(.298,.277,.205,.144,.343),'AMG / cyan return')
            word('amg',-1.008,.529,.342,.034,-.005,flank,'07090a')
            # Preserve the silver nose spine above the curved black chin.
            flank=mul(step(.069,.078,z),step(.25,.48,across))
            # Stay in the visible strip above the endplate in a true side
            # view as well as at the test-lens azimuth.
            t=mul(add(x,2.36),1./.49)
            crest=-.008551
            for value in (-.005318,.021888,.01691,-.037135,.14029,.415083):
                crest=plus(crest,t,value)
            drop=sub(crest,h)
            sheet=mul(step(-2.766,-2.692,x),step(-2.339,-2.402,x),step(.052,.068,z))
            lift=mul(step(-2.774,-2.703,x),step(-2.366,-2.437,x))
            # Erase the factory atlas word underneath the new one. The
            # upper mask follows the tapered ribbon instead of cutting a
            # rectangular notch through it at each end of the decal.
            rise=step(-2.696,-2.229,x)
            start=plus(-.005,rise,.024)
            finish=plus(.006,rise,.041)
            start=plus(lift,sub(.010,start),start)
            finish=plus(lift,sub(.019,finish),finish)
            carbon=mul(sheet,step(-.001,.001,sub(drop,finish)),step(.124,.103,drop))
            tape=mul(sheet,step(.001,-.001,sub(drop,finish)),step(-.001,.001,sub(drop,start)))
            lay(carbon,'111318',black,'Chin / clear backing')
            lay(tape,'02bcb2',(.271,.222,.162,.151,.291),'Chin / continuous return')
            # On the test car, the black cheek carries just the type,
            # pixels 62..219 of the master. Re-centre the type on each
            # side before following the chin. Exclude the square device.
            run = add(x,2.593)
            length = .243
            delta = sub(run,mul(side,length*31/157))
            letter = plus(-.353,run,sub(h,.285))
            a,_ = self.label('einhell',delta,y,letter,0.,0.,length*219/157,.064)
            bounds = w(run,-length/2-.0001,length/2+.0001,.0003)
            lay(mul(a,bounds,flank),'f7f7f4',white,'einhell / word only')
        elif key=='Floor':
            outside=step(.709,.743,z)
            body=rect(-.891,-.43,.212,.316,outside)
            lay(body,'101116',(.343,.242,.152,.203,.095),'Bargeboard')
            word('signify',-.645,.278,.320,.074,-.003,outside)
        elif key=='Foreplane':
            outside=mul(w(z,.592,.697,.015),step(.617,.842,across))
            panel=rect(-2.759,-2.194,.116,.325,outside)
            lay(panel,'101116',black,'Endplate outer face')
            word('iwc',-2.374,.275,.243,.081,0.,outside)
            # A separate horizontal transfer on each bank, with the
            # coloured pane always to the left of the Latin word.
            dx=sub(x,plus(-.043,side,-2.473))
            ms,_=self.label('ms',dx,y,h,0.,.153,.244,.043)
            lay(mul(ms,outside),'faf9f7',white,'Endplate / Microsoft')
            u=mul(side,dx)
            pane=mul(outside,w(u,.130,.204,.0008),w(h,.118,.188,.0008))
            a,b=step(.1665,.1675,u),step(.1525,.1535,h)
            squares=self.mix(b,self.mix(a,'ffb900','00a4ef'),self.mix(a,'7fba00','f25022'))
            bars=self.calc('MAXIMUM',w(u,.165,.169,.0004),w(h,.151,.155,.0004))
            lay(mul(pane,sub(1.,bars)),squares,white,'Endplate / panes')
        elif key=='Aft':
            outside=mul(step(.405,.463,z),step(.52,.75,across))
            lay(rect(1.889,2.449,.648,.895,outside),'101115',black,'Rear endplate')
            word('snapdragon',2.225,.842,.421,.078,.005,outside)
            word('crowdstrike',2.234,.717,.399,.055,.005,outside)
            tab=mul(w(z,.338,.438,.009),step(.62,.83,across))
            lay(rect(2.129,2.400,.342,.456,tab),'101115',black,'Lower endplate')
            word('petronastext',2.250,.406,.130,.022,.01,tab)
            word('primax',2.252,.372,.119,.023,.01,tab)
        elif key=='Weave':
            # The carbon cap lies 7–9 mm above the painted arch. Follow the
            # cap's measured centre and changing tangent. No other part
            # sharing this material reaches this small volume.
            up=mul(w(x,-.453,-.338),w(z,.220,.310),step(.803,.816,h),step(.25,.50,nh))
            dx=add(x,.396)
            ridge=plus(dx,plus(-4.62,dx,.456),.266)
            along=mul(.910,plus(.456,sub(z,.266),dx))
            across=mul(.910,sub(z,ridge))
            ineos,_=self.label('ineos',along,y,across,0.,0.,.074,.0175,turn=True)
            lay(mul(ineos,up),'f7f7f4',white,'INEOS / curved shoulders')
        else:
            assert key=='Arch'
            # The outside face and the crown share an edge, not a projection.
            # The swept crest moves inboard by 13 mm over the AMD lettering.
            # Leave a narrow, unprinted band at the change of tangent.
            wall=step(.237,.252,z)
            lay(rect(-.239,-.031,.704,.821,wall),'101116',black,'Halo saddle')
            station=add(x,.126)
            crest=plus(-.092,station,.282)
            span=sub(z,crest)
            rim=sub(plus(-.080,station,.313),z)
            rise=plus(.166,station,plus(.235,rim,sub(h,.7607)))
            amd,_=self.label('amd',x,y,rise,.122,0.,.151,.037)
            lay(mul(amd,step(.013,.015,span)),'f7f7f4',white,'AMD / outer face')
            top,_=self.label('bonvoy',x,y,span,.126,0.,.128,.025,turn=True)
            ridge=step(.764,.769,plus(.175,station,h))
            lay(mul(top,ridge),'f7f7f4',white,'Marriott Bonvoy / crown')
            # Register the cockpit-facing transfers on their own upward
            # tangent. Keep the side lettering, centre star and post intact.
            deck=sub(add(x,.555),mul(1.28,z,z))
            up=mul(step(.804,.815,h),step(.20,.39,nh))
            # The painted lip is a tapered arc wrapping the centre saddle.
            crown=mul(up,step(.150,.136,z))
            edge=mul(crown,w(deck,-.012,.051,.002))
            lay(edge,'0e1014',black,'Inside carbon / clean lip')
            width=plus(-.012,step(.090,.145,z),.0135)
            band=sub(width,self.calc('ABSOLUTE',sub(deck,.003)))
            lay(mul(crown,step(-.0006,.0006,band)),'02b9b1',
                (.346,.166,.128,.282,.064),'Turquoise arc / outer lip')
            # The transparent master includes the falcon below the baseline.
            inside,_=self.label('crowdstrike',y,-1.,sub(.032,deck),0.,0.,.178,.022)
            lay(mul(inside,edge),'f7f7f4',white,'CrowdStrike / cockpit rim')
            foot=step(.050,.025,z)
            lay(rect(-.893,-.705,.654,.742,foot),'101116',black,'Centre post')
            word('nu',-.802,.685,.087,.044,0.,foot)

        for p,q in zip(end.inputs,[base,*film]):
            wire(g,q,p)
        self.layout(end)


def panels(sc):
    carriers={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in FACES:continue
        if key=='Weave' and not ob.name.startswith('Halo '):continue
        assert not mat.library
        carriers[mat]=key
    assert set(carriers.values())==set(FACES)
    return carriers


# Distance on the outside of the bow, raised centre, developed width and
# height. Do not move the second, inward-facing film on the camera shelf.
BOW=(.255,.005,.231,.0288)
BOW_TAG='W17 / measured CrowdStrike arc'


def arc_inputs(group):
    """Only the two UV controls of the existing outer transfer may change."""
    def upstream(node, port, op):
        source,=node.inputs[port].links
        result=source.from_node
        assert result.type=='MATH' and result.operation==op
        return result
    xy,=[q for q in group.nodes if q.label=='Develop / crowdstrike']
    u=upstream(xy,0,'MULTIPLY_ADD')
    origin=upstream(upstream(u,0,'MULTIPLY'),1,'SUBTRACT')
    v=upstream(upstream(xy,1,'MULTIPLY_ADD'),0,'MULTIPLY_ADD')
    slots=origin.inputs[1],u.inputs[1],v.inputs[2]
    assert all(not p.is_linked for p in slots)
    assert abs(v.inputs[1].default_value+1./BOW[3])<.00001
    return slots


def outer_arc(sc,register=False,previous=None):
    import forebody_brow_paint as bow
    layer=bow.group(bow.rail.arch(sc))
    def press(tree):
        node,=[n for n in tree.nodes if n.label==bow.TAG]
        return node
    s,high,width,depth=BOW
    settings=(s,-1./width,.5+high/depth)
    node=press(layer.node_tree)
    if register and BOW_TAG not in node.node_tree:
        # The scene library may also contain other lighting studies. Edit
        # a local material group only, without changing their parent graphs.
        parent=layer.node_tree.copy()
        node=press(parent)
        copy=node.node_tree.copy()
        slots=arc_inputs(copy)
        for port,prior,new in zip(slots,(.193,-1./.184,.5+.0019/.0288),settings,strict=True):
            assert abs(port.default_value-prior)<.00001
            port.default_value=new
        copy[BOW_TAG]=identity()
        node.node_tree=copy
        layer.node_tree=parent
    if register and node.node_tree[BOW_TAG]!=identity():
        # A revised nose may not alter the already measured arc. Recheck
        # the UV controls and rebind only this scene's local group.
        assert previous and node.node_tree[BOW_TAG]==previous
        assert not layer.node_tree.library and not node.node_tree.library
        assert all(abs(port.default_value-target)<.00001
                   for port,target in zip(arc_inputs(node.node_tree),settings,strict=True))
        parent=layer.node_tree.copy()
        node=press(parent)
        copy=node.node_tree.copy()
        copy[BOW_TAG]=identity()
        node.node_tree=copy
        layer.node_tree=parent
    assert node.node_tree[BOW_TAG]==identity()
    assert all(abs(port.default_value-target)<.00001
               for port,target in zip(arc_inputs(node.node_tree),settings,strict=True))
    mat=bow.rail.arch(sc)
    if GRID_TAG not in mat:
        bow.verify(sc,'W17')
        return
    # The complete car has one more group in front of Principled than
    # the bare arch. Verify the handoff through it on every channel.
    assert mat[bow.TAG]==sc[bow.TAG]==node.node_tree['Seal']==bow.seal()
    assert mat[bow.rail.TAG]==sc[bow.rail.TAG]==layer.node_tree['Plate']==bow.rail.signature()
    assert all(layer.inputs[k].default_value==1. and not layer.inputs[k].is_linked
               and node.inputs[k].is_linked for k in ('Wrap','Lettering'))
    outer,=[q for q in mat.node_tree.nodes if q.label==GRID_TAG]
    shader,=[q for q in mat.node_tree.nodes if q.type=='BSDF_PRINCIPLED']
    end,=[q for q in layer.node_tree.nodes if q.type=='GROUP_OUTPUT']
    for k in TARGET:
        assert layer.inputs[k].links[0].from_node.label==bow.rail.predecessor('W17')
        assert end.inputs[k].links[0].from_node==node and node.inputs[k].is_linked
        assert outer.inputs[k].links[0].from_node==layer and shader.inputs[k].links[0].from_node==outer
    dies=[n for n in node.node_tree.nodes if n.type=='TEX_IMAGE' and not n.label.startswith('2/2')]
    assert {n.label for n in dies}=={'benz','nu','crowdstrike'}
    assert all(not n.image.is_missing and Path(bpy.path.abspath(n.image.filepath)).resolve()==bow.DIE.resolve()
               for n in dies)


def registration(sc,groups=None,previous=None):
    outer_arc(sc,True,previous)
    if groups is None:groups={}
    for mat,key in panels(sc).items():
        if GRID_TAG in mat:
            if mat[GRID_TAG]!=identity():
                assert previous and mat[GRID_TAG]==previous
                q,=[n for n in mat.node_tree.nodes if n.label==GRID_TAG]
                assert q.node_tree['Application']==previous and not mat.library
                if key not in groups:
                    groups[key]=FacePrint(key).g
                q.node_tree=groups[key]
                mat[GRID_TAG]=identity()
            continue
        t=mat.node_tree
        p,=[n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:groups[key]=FacePrint(key).g
        q=t.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=GRID_TAG
        q.width=276.
        q.location=p.location
        p.location.x+=340.
        for n in t.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=340.
        for name in TARGET:
            socket=p.inputs[name]
            assert socket.is_linked,(key,name)
            wire(t,socket.links[0].from_socket,q.inputs[name])
            wire(t,q.outputs[name],socket)
        mat[GRID_TAG]=identity()
    sc[GRID_TAG]=identity()
    check_panels(sc)


def check_panels(sc):
    outer_arc(sc)
    assert sc[GRID_TAG]==identity()
    for mat,key in panels(sc).items():
        assert mat[GRID_TAG]==identity()
        t=mat.node_tree
        p,=[n for n in t.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in t.nodes if n.label==GRID_TAG]
        assert q.node_tree['Application']==identity()
        dies=[n for n in q.node_tree.nodes if n.type=='TEX_IMAGE']
        assert sorted(n.label for n in dies)==sorted(FACES[key])
        assert all(n.image and not n.image.is_missing for n in dies)
        for k in TARGET:
            assert q.inputs[k].is_linked and p.inputs[k].links[0].from_node==q


def apply(sc,code,groups=None):
    if groups is None:groups={}
    assert TAG not in sc
    total={}
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat.get('Finish')
        if key not in sections(code):continue
        total[key]=total.get(key,0)+1
        assert not mat.library
        if TAG in mat:
            assert mat[TAG]==identity()
            continue
        block=mat.node_tree
        p,=[n for n in block.nodes if n.type=='BSDF_PRINCIPLED']
        if key not in groups:
            groups[key]=Transfer(code,key).g
            groups[key+' stock']=Substrate(key)
        groups[key+' stock'].clean(block)
        q=block.nodes.new('ShaderNodeGroup')
        q.node_tree=groups[key]
        q.label=TAG
        q.width=274
        q.use_custom_color=True
        q.color=(.258,.198,.107)
        q.location=p.location
        p.location.x+=362.
        for n in block.nodes:
            if n.type=='OUTPUT_MATERIAL':n.location.x+=362.
        for k in TARGET:
            s=p.inputs[k]
            assert s.is_linked and s.links[0].from_node.label=='Paddock • '+key+' / '+code
            wire(block,s.links[0].from_socket,q.inputs[k])
            wire(block,q.outputs[k],s)
        mat[TAG]=identity()
    assert set(total)==set(sections(code)),(code,sc.name,total)
    sc[TAG]=identity()
    registration(sc, groups)
    assert total==check(sc,code)
    return total


def check(sc,code):
    total={}
    assert sc[TAG]==identity()
    check_panels(sc)
    for ob in sc.objects:
        if 'Original finish' not in ob:continue
        mat=ob.active_material
        key=mat['Finish']
        if key not in sections(code):
            assert TAG not in mat
            continue
        assert not mat.library and mat[TAG]==identity()
        total[key]=total.get(key,0)+1
        p,=[n for n in mat.node_tree.nodes if n.type=='BSDF_PRINCIPLED']
        q,=[n for n in mat.node_tree.nodes if n.label==TAG]
        release,=[n for n in mat.node_tree.nodes if n.label=='Registered unprinted stock']
        assert len(release.outputs[0].links)>=2 and release.inputs[0].is_linked
        assert q.node_tree['Application']==identity() and q.inputs['Transfer'].default_value==1.
        plate,=[n for n in q.node_tree.nodes if n.label=='Single flank impression']
        assert plate.node_tree['Application']==identity()
        assert all(plate.inputs[k].is_linked and plate.outputs[k].is_linked for k in TARGET)
        impressions=[n for n in plate.node_tree.nodes if n.type=='TEX_IMAGE']
        expected=['ms','solera','solera'] if key=='Cover' else ['petronastext','teamviewer']
        assert sorted(n.label for n in impressions)==expected
        assert all(n.image and not n.image.is_missing for n in impressions)
        if key=='Cover':
            assert any(n.label=='Airbox blank / m' for n in release.node_tree.nodes)
        for k in TARGET:
            assert p.inputs[k].links[0].from_node==q
            assert q.inputs[k].links[0].from_node.label=='Paddock • '+key+' / '+code
    assert set(total)==set(sections(code))
    return total
