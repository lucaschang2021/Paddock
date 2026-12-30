"""Procedural surface relief in the coordinates of the existing silver roundel.

The W17 atlas axes are longitudinal and cross-car. The 185 by 131 mm
ellipse compensates for the angle of the panel and is already in the
printing plate. Only the surface response changes. No replacement mesh,
camera-space glint, emissive decal, or image texture is required.
"""
from photography import node,wire,arithmetic,split
from microfinish import ramp
from track_finish import blend

def silver_badge(t,p,foil=False,*,ink=False):
    import bpy
    def get(k):
        v=p.inputs[k]
        return v.links[0].from_socket if v.is_linked else v.default_value
    def op(name,a,b):return arithmetic(t,name,a,b)
    def mul(a,b):return op('MULTIPLY',a,b)
    def add(a,b):return op('ADD',a,b)
    def sub(a,b):return op('SUBTRACT',a,b)
    def larger(a,b):return op('MAXIMUM',a,b)
    def smaller(a,b):return op('MINIMUM',a,b)
    def mag(a):return op('ABSOLUTE',a,0.)
    def disk(r,a,b):return ramp(t,r,a,b,1.,0.)
    x,y,z=split(t,node(t,'TexCoord',label='Nose plate • 153 mm').outputs['Object'])
    u=mul(add(x,2.733),1./.0925)
    v=mul(y,1./.0655)
    radius=op('SQRT',add(mul(u,u),mul(v,v)),0.)
    core=disk(radius,.995,1.026)
    mask=mul(ramp(t,z,.211,.224),core)
    # The three spokes share the original mark's 120 degree symmetry.
    # Split each face along its ridge. The raised lip turns down onto
    # a dark gasket just inside the printed keyline.
    slope=-8.
    for a,b in ((1.,0.),(-.5,.866025404),(-.5,-.866025404)):
        length=add(mul(u,a),mul(v,b))
        edge=mag(sub(mul(v,a),mul(u,b)))
        fold=mul(.168,sub(.923,length))
        distance=smaller(sub(fold,edge),add(length,.064))
        slope=larger(slope,distance)
    ring=sub(.047,mag(sub(radius,.946)))
    face=larger(ring,slope)
    metal=ramp(t,face,-.012,.012)
    bottom=blend(t,ramp(t,radius,.74,.891),(.037,.049,.074,1.),(.006,.01,.018,1.))
    silver=blend(t,ramp(t,face,.004,.03),(.146,.157,.183,1.),(.89,.905,.92,1.))
    if foil:
        # A stamped aluminium transfer has diffuse pigment between the
        # polished flakes. Keep the underlying soft reflection at the rim.
        silver=blend(t,ramp(t,face,.0001,.022),(.49,.553,.631,1.),(.91,.955,.994,1.))
        bottom=blend(t,ramp(t,radius,.71,.894),(.092,.136,.189,1.),(.009,.021,.046,1.))
    base=blend(t,metal,bottom,silver)
    # The black launch graphic and the stamped race foil have different
    # substrates. The former keeps the original black print and silver field.
    if not ink:
        wire(t,p,'Base Color',blend(t,mask,get('Base Color'),base))
        for k,lo,hi in [('Metallic',.69,.97),('Coat Weight',.4,.12),
                            ('Specular IOR Level',.44,.5),('Coat Roughness',.22,.13),('Roughness',.29,.152)]:
            if foil:
                hi={'Metallic':.215,'Roughness':.227,'Specular IOR Level':.37}.get(k,hi)
            now=get(k)
            wire(t,p,k,add(now,mul(mask,sub(add(lo,mul(hi-lo,metal)),now))))
    height=larger(mul(1.48,larger(0.,ring)),mul(.79,larger(0.,slope)))
    bump=node(t,'Bump',label='Embossed foil • shoulder and three ridges')
    wire(t,bump,'Height',mul(mask,add(.06,mul(7.1,height))))
    wire(t,bump,'Strength',.91)
    wire(t,bump,'Distance',.00013 if ink else .00078 if foil else .00134)
    n=get('Normal')
    if isinstance(n,bpy.types.NodeSocket):wire(t,bump,'Normal',n)
    wire(t,p,'Normal',bump.outputs['Normal'])
    wire(t,p,'Coat Normal',bump.outputs['Normal'])
