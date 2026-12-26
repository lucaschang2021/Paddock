"""Close-range surface detail for the circuit collection in Cycles.

R is lacquer coverage (or film), G substrate roughness and B metallic in each
paint's physical map. Printed composite has separate fibre, ink and clear
layers. Object coordinates are in metres. Nothing here depends on the camera.
"""
import math
import bpy
from photography import arithmetic as op, node, noise, remap, split, tinted, wire
from microfinish import cells,linked,ramp,vec


def blend(t,f,a,b):
    block=node(t,'MixRGB')
    for k,val in enumerate((f,a,b)):wire(t,block,k,val)
    return block.outputs[0]


def relief(t,base,height,depth,strength,label):
    b=node(t,'Bump',label=label)
    for k,v in [('Normal',base),('Height',height),('Distance',depth),('Strength',strength)]:wire(t,b,k,v)
    return b.outputs[0]


def tread(t,b,p):
    # Mould release gives way to darker scuffed bands. Small rubber pickup
    # has its own normal. Sidewall lettering must remain on the smooth mould.
    n=node(t,'NewGeometry').outputs['Normal']
    side=op(t,'ABSOLUTE',split(t,n)[1])
    contact=ramp(t,side,.17,.85,1.,0.)
    direction=vec(t,'MULTIPLY',p,(.36,3.64,.36))
    grain=noise(t,direction,16.9,3.7,.68)
    scuff=ramp(t,grain,.169,.834,.035,.995)
    gloss=ramp(t,grain,.23,.74,.058,-.043)
    filament=vec(t,'MULTIPLY',p,(.49,4.34,.49))
    tear=noise(t,filament,154.,3.4,.68)
    dust=cells(t,p,244.,'Rubber pickup • flecks and torn edges')
    chip=ramp(t,dust['Distance'],.093,.33,1.,0.)
    chips=op(t,'MULTIPLY',chip,ramp(t,tear,.394,.674,0.,1.))
    v=op(t,'ADD',remap(t,scuff,.32,.91),op(t,'MULTIPLY',chips,4.12))
    dye=linked(b,'Base Color')
    g=tinted(t,dye,v)
    wire(t,b,'Base Color',blend(t,contact,dye,g))
    # Worn rubber is smoother across the turned-over portion of the
    # slick. The moulded sidewall and the ground patch are both darker.
    shoulder=op(t,'MULTIPLY',ramp(t,side,.018,.234),ramp(t,side,.43,.74,1.,0.))
    sheen=op(t,'ADD',remap(t,contact,.182,.071),op(t,'MULTIPLY',shoulder,.139))
    wire(t,b,'Specular IOR Level',sheen)
    slope=op(t,'MULTIPLY',contact,op(t,'ADD',gloss,remap(t,chips,.058,-.125)))
    slope=op(t,'SUBTRACT',slope,op(t,'MULTIPLY',shoulder,.157))
    wire(t,b,'Roughness',op(t,'ADD',linked(b,'Roughness'),slope))
    height=op(t,'ADD',chips,remap(t,tear,-.18,.21))
    wire(t,b,'Normal',relief(t,linked(b,'Normal'),height,.00085,op(t,'MULTIPLY',contact,.92),
                            'Scrub, pickup and graining'))


def layup(t,coord):
    # A 2/2 weave advances by one tow on each pick. The diagonal comes
    # from that offset, so keep the yarn directions close to the vehicle
    # axes. Rotating both by 45 degrees cancels the bias on a flat floor.
    x,y,z=split(t,coord)[:]
    u=op(t,'ADD',x,op(t,'MULTIPLY',z,-.48))
    v=op(t,'ADD',y,op(t,'MULTIPLY',z,.98))
    pitch=1./.00321
    wave=remap(t,noise(t,coord,7.64,1.19,.41),-.312,.312)
    a=op(t,'ADD',op(t,'MULTIPLY',u,pitch),wave)
    d=op(t,'ADD',op(t,'MULTIPLY',v,pitch),op(t,'MULTIPLY',wave,-.66))
    phase=op(t,'SUBTRACT',op(t,'FLOOR',a),op(t,'FLOOR',d))
    warp=op(t,'LESS_THAN',op(t,'FRACT',op(t,'MULTIPLY',phase,.25)),.5)
    tow=op(t,'ADD',a,op(t,'MULTIPLY',warp,op(t,'SUBTRACT',d,a)))
    curve=op(t,'SINE',op(t,'MULTIPLY',op(t,'FRACT',tow),math.pi))
    strands=op(t,'SINE',op(t,'MULTIPLY',tow,math.tau*5))
    height=op(t,'ADD',curve,op(t,'MULTIPLY',strands,.049))
    return warp,curve,height


def twill(t,b):
    # Longitudinal and transverse filaments reflect the same card at
    # different angles, under one continuous surface of clear resin.
    warp,curve,height=layup(t,node(t,'TexCoord').outputs['Object'])
    gain=op(t,'ADD',remap(t,warp,.0014,.023),op(t,'MULTIPLY',curve,.0053))
    wire(t,b,'Base Color',gain)
    wire(t,b,'Roughness',remap(t,warp,.298,.192))
    wire(t,b,'Metallic',.48)
    wire(t,b,'Specular IOR Level',.347)
    wire(t,b,'Anisotropic',.687)
    wire(t,b,'Anisotropic Rotation',op(t,'MULTIPLY',warp,.25))
    wire(t,b,'Coat Weight',.39)
    wire(t,b,'Coat Roughness',.073)
    normal=linked(b,'Coat Normal')
    wire(t,b,'Normal',relief(t,normal,height,.000136,.64,'Cured twill • tow crown'))


def enamel(t,b,p):
    # The clear layer has much lower amplitude form error than the painted
    # substrate. The lacquer highlight should travel across the pigment.
    coat=linked(b,'Coat Normal')
    res=noise(t,p,211.,2.36,.57)
    trace=noise(t,vec(t,'MULTIPLY',p,(.25,7.6,.74)),114.,2.4,.69)
    relief_map=op(t,'ADD',res,op(t,'MULTIPLY',trace,.124))
    surface=relief(t,coat,relief_map,.000038,.46,'Lacquer • levelling and flow')
    wire(t,b,'Coat Normal',surface)
    # On the dark exposed wing skins the binder reveals woven carbon.
    # The weave is suppressed under high-opacity graphics and bright paint.
    base=linked(b,'Base Color')
    dye=node(t,'RGBToBW')
    wire(t,dye,0,base)
    cover=b.inputs['Coat Weight']
    coverage=linked(b,'Coat Weight') if cover.is_linked else cover.default_value
    # Resolve the two baked composite swatches (8, 17) separately from
    # foil, black overprint, solid lacquer and ink. A blue-tinted tow can
    # be lighter than the printed black next to it. Testing luminance
    # alone put fibre relief on vinyl and hid it on the blue return.
    resin=ramp(t,coverage,.518,.563)
    resin=op(t,'MULTIPLY',resin,ramp(t,coverage,.579,.626,1.,0.))
    satin=ramp(t,coverage,.202,.246)
    satin=op(t,'MULTIPLY',satin,ramp(t,coverage,.272,.319,1.,0.))
    woven=op(t,'ADD',op(t,'MULTIPLY',resin,.86),op(t,'MULTIPLY',satin,.59))
    reveal=op(t,'MULTIPLY',woven,ramp(t,dye.outputs[0],.031,.117,1.,0.))
    dark=ramp(t,dye.outputs[0],.0027,.0135,.94,0.)
    # Satin black overprint scatters the hard edge of the key.
    vinyl=op(t,'MULTIPLY',dark,ramp(t,coverage,.074,.162,1.,0.))
    wire(t,b,'Specular IOR Level',remap(t,vinyl,.235,.108))
    warp,curve,height=layup(t,p)
    # Two-over-two diagonal. Let the tow carry a directional highlight,
    # with a nearly constant mean dye across a coarse pixel. Orient the
    # anisotropic lobe below the top coat. Never bump the clear layer.
    tilt=op(t,'SUBTRACT',op(t,'ADD',op(t,'MULTIPLY',warp,.80297),
                             op(t,'MULTIPLY',curve,.19703)),.52692)
    light=op(t,'ADD',1.,op(t,'MULTIPLY',tilt,.97))
    wire(t,b,'Anisotropic',op(t,'MULTIPLY',reveal,.582))
    wire(t,b,'Anisotropic Rotation',op(t,'MULTIPLY',warp,.25))
    width=op(t,'MULTIPLY',op(t,'MULTIPLY',tilt,reveal),.066)
    wire(t,b,'Roughness',op(t,'SUBTRACT',linked(b,'Roughness'),width))
    wire(t,b,'Base Color',blend(t,reveal,base,tinted(t,base,light)))
    speed=op(t,'MULTIPLY',reveal,.64)
    wire(t,b,'Normal',relief(t,linked(b,'Normal'),height,.000136,speed,'2 × 2 twill beneath resin'))


def finish(scene):
    if scene.get('Track finishing')==1:return
    for m in bpy.data.materials:
        if not m.node_tree or not m.users:continue
        t=m.node_tree
        b=t.nodes.get('Principled BSDF')
        if b is None:continue
        if m.name.startswith('Livery.'):
            enamel(t,b,node(t,'TexCoord').outputs['Object'])
            if (scene.get('Atelier model')=='A526' and scene.get('Atelier circuit') and
                    b.inputs['Metallic'].is_linked):
                # Follow the aluminium islands baked into the nose rather
                # than fitting discs in screen space. A shallow relief only.
                metal=ramp(t,linked(b,'Metallic'),.886,.947)
                wire(t,b,'Normal',relief(t,linked(b,'Normal'),metal,.00032,.79,
                                        'A526 • satin rim relief'))
        if m.name.startswith('Slick.'):
            tread(t,b,node(t,'TexCoord').outputs['Object'])
        if m.name=='Twill carbon':
            twill(t,b)
        if m.name=='Harness':
            wire(t,b,'Sheen Weight',.135)
    scene['Track finishing']=1
