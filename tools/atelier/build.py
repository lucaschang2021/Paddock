"""Generate native Metal and the self-contained WebGL viewer from the same surfaces."""
from pathlib import Path
from base64 import b64encode
from hashlib import sha256
import gzip
import json
import math
import struct
import sys
from comparison import insert_comparison, insert_film
from grid import GRID
from lights import panels, detail_panels, panel_axes, wet_sources, inspection_panels

here = Path(__file__).resolve().parent
app = here.parents[1]/'Paddock'
assets = app/'Resources'
surface = (here/'surface.glsl').read_text(encoding='utf-8')
for module in ('wings','finishes','liveries','wet'):
    surface = surface.replace(f'#include "{module}.glsl"', (here/f'{module}.glsl').read_text(encoding='utf-8'))


def dimensions(mm):
    return 'vec3('+','.join(f'{v*.001:.3f}' for v in mm)+')'


sections = []
for index,car in enumerate(GRID):
    front = dimensions((car.front,*car.nose[3:]))
    rear = dimensions(car.aero[:3])
    test = f'if(team<{index}.5)' if index+1<len(GRID) else ''
    sections.append(f'{test}return rear?{rear}:{front};')
surface = surface.replace('// TEAM_SECTIONS','\n    '.join(sections))


def shader_vector(values):
    return f'vec{len(values)}('+','.join(f'{v:.6f}' for v in values)+')'


# The same four control sections as the CAD/mesh. Only the inner face
# can be seen from a sidepod, so use Z minus the local half-thickness.
def wake_boards():
    def rows(board):
        return [shader_vector((x*.001,y0*.001,y1*.001,(z-half)*.001)) for x,y0,y1,half,z in board]

    shared = {}
    for i,car in enumerate(GRID):
        for board in car.wake_profiles():
            shared.setdefault(tuple(rows(board)),[]).append(i)
    for stations,members in shared.items():
        condition=' || '.join('team=='+str(i)+'.' for i in members)
        yield 'if('+condition+')coverage=max(coverage,wakeBoard(p,r,width,'+','.join(stations)+'));'


surface = surface.replace('// WAKE_PROFILES','\n    '.join(wake_boards()))


def fixture_groups():
    # Match the Lambertian area of each Cycles emitter at camera exposure.
    groups = {}
    for lamp in (*panels(),*detail_panels()):
        scale = 2.**-1.7/(math.pi*math.prod(lamp.size))
        power = tuple(x*scale for x in lamp.power)
        active = [i for i,x in enumerate(lamp.power) if x]
        gate = ('weights.x','front','overhead')[active[0]] if len(active)==1 else ''
        groups.setdefault(gate,[]).append((lamp,power))
    return groups


def panel_reflections(groups):
    # Metal folds the fixed emitter transforms at build time.
    for gate,lights in groups.items():
        if gate:
            yield f'if({gate}>.0)'+'{'
        for lamp,power in lights:
            args = ','.join(map(shader_vector,(lamp.source,lamp.aim,lamp.axis,lamp.size)))
            scale = f'{shader_vector(lamp.colour)}*dot(weights,{shader_vector(power)})'
            yield ('    ' if gate else '')+f'panel+={scale}*projectedBox(r,p,b,n,{args});'
        if gate:
            yield '}'


def browser_panels(groups):
    # A single projection loop keeps first-open ANGLE shader compilation
    # smaller. Upload the identical fixtures once as five vec4s per lamp.
    values = []
    for lights in groups.values():
        for lamp,power in lights:
            x,y,_ = panel_axes(lamp)
            values.extend((*lamp.source,lamp.size[0],*x,lamp.size[1],*y,0,*power,0,*lamp.colour,0))
    return json.dumps(values,separators=(',',':')),len(values)//4


def wet_lamp_rows():
    """Pack four sample locations per instruction group, in wet_floor.py order."""
    layer = 0
    for side in (1,-1):
        back,strip = wet_sources(side)
        for lamp in (back,strip):
            x,y,z = panel_axes(lamp)
            haze = lamp is back
            extent = lamp.size[0] if haze else lamp.size[1]
            axis = tuple(c*extent for c in (x if haze else y))
            rows = (-.25,.25) if haze else (0.,)
            energy = lamp.power[1]*2.**-1.7/(math.pi*4*len(rows))
            colour = tuple(c*energy for c in lamp.colour)
            for row in rows:
                centre = tuple(p+v*lamp.size[1]*row for p,v in zip(lamp.source,y))
                args = ','.join(map(shader_vector,(centre,axis,z)))
                yield (f'beam+={shader_vector(colour)}*wetRow(p,view,roughScale,{args},'
                       f'{"true" if haze else "false"},WET(vec3(floorUV,{(layer+.5)/6:.8f})));')
                layer += 1


surface = surface.replace('// WET_LAMPS','\n        '.join(wet_lamp_rows()))
def inspection_source():
    # The three narrow lamps use the same daylight diffuser in both renderers.
    emitters = list(inspection_panels())
    assert len({p.colour for p in emitters})==1
    for lamp in emitters:
        x,y,z = panel_axes(lamp)
        assert x==(1.,0.,0.) and len(set(lamp.power))==1
        parameters = ','.join(map(shader_vector,(lamp.source,y,z,lamp.size)))
        radiance = lamp.power[0]*2.**-1.7/(math.pi*math.prod(lamp.size))
        yield f'total+=stripResponse(p,n,r,clearRay,widths,{parameters},{radiance:.7f});'


surface = surface.replace('// INSPECTION_PANELS','\n    '.join(inspection_source()))
surface = surface.replace('// INSPECTION_TINT','return '+shader_vector(next(inspection_panels()).colour)+';')
groups = fixture_groups()
bank,size = browser_panels(groups)
web_loop = """for(int i=0;i<panelCount;i++){
        int k=i*5;
        float w=dot(weights,panelBank[k+3].xyz);
        if(w>.0){
            vec4 o=panelBank[k],dx=panelBank[k+1];
            vec3 dy=panelBank[k+2].xyz;
            panel+=panelBank[k+4].xyz*w*orientedBox(r,p,b,n,o.xyz,dx.xyz,dy,cross(dx.xyz,dy),vec2(o.w,dx.w));
        }
    }"""
assembly = surface[surface.index('vec3 assemble'):surface.index('float grain3')]
surface += '\n'+(here/'reflections.glsl').read_text(encoding='utf-8')
html = (here/'preview.html').read_text(encoding='utf-8')
css,button = (here/'darkroom.html').read_text(encoding='utf-8').split('<!-- camera -->')
button,dialog = button.split('<!-- settings -->')
html = html.replace('</head>',css+'</head>',1).replace('<button id="prints"',button+'<button id="prints"',1)
html = html.replace('<dialog id="gallery"',dialog+'<dialog id="gallery"',1)
stills = assets/'AtelierStills'
html = insert_comparison(html,stills)
html = insert_film(html,stills,embedded=True)
plate = (here/'plate.glsl').read_text(encoding='utf-8')
def stage_panels(groups):
    for lights in groups.values():
        for lamp,power in lights:
            if not power[0]:
                continue
            x,y,_=panel_axes(lamp)
            args=','.join(map(shader_vector,(lamp.source,x,y,lamp.size)))
            yield f'lobes=concreteLamp(q,v,alpha2,{args});'
            yield f'reflected+={shader_vector(lamp.colour)}*{power[0]:.7f}*(lobes.x*diffuse+lobes.y);'


slab_loop="""for(int i=0;i<panelCount;i++){
        int k=i*5;
        float intensity=panelBank[k+3].x;
        if(intensity>.0){
            vec4 src=panelBank[k],dx=panelBank[k+1];
            lobes=concreteLamp(q,v,alpha2,src.xyz,dx.xyz,panelBank[k+2].xyz,vec2(src.w,dx.w));
            reflected+=panelBank[k+4].xyz*intensity*(lobes.x*diffuse+lobes.y);
        }
    }"""
html = html.replace('__PLATE__',plate.replace('// CONCRETE_PANELS',slab_loop))
plate = plate.replace('// CONCRETE_PANELS','\n    '.join(stage_panels(groups)))
for view in ('front','hero'):
    layer = stills/f'{view}-stage.jpg'
    scene = b64encode(layer.read_bytes()).decode() if layer.exists() else ''
    html = html.replace('__'+view.upper()+'_SET__',scene)
portraits = {}
for car in json.loads((assets/'Atelier.json').read_text(encoding='utf-8')):
    stem = car['code'].replace(' ','-')
    images = [stills/f'{stem}-{view}.jpg' for view in ('hero','front','cockpit','feature')]
    if not images[-1].exists():
        images.pop()
    mixes = [stills/f'{stem}-mix{n}.jpg' for n in (1,2,3)]
    if len(images)==4 and all(p.is_file() for p in mixes):
        images.extend(mixes)
    if all(p.exists() for p in images):
        portraits[car['id']] = [b64encode(p.read_bytes()).decode() for p in images]
html = html.replace('__STILLS__',json.dumps(portraits,separators=(',',':')))
html = html.replace('__LIGHTBOX__',(here/'lightbox.js').read_text(encoding='utf-8'))
html = html.replace('__DARKROOM__',(here/'darkroom.js').read_text(encoding='utf-8'))
html = html.replace('__PANEL_VECTORS__',str(size)).replace('__PANEL_BANK__',bank)
gl = surface.replace(',TEX_ARG','').replace(',TEX_PASS','').replace(',IBL_ARG','').replace(',IBL_PASS','').replace(',MIRROR_ARG','')
gl = gl.replace('// STUDIO_PANELS',web_loop)
surface = surface.replace('// STUDIO_PANELS','\n    '.join(panel_reflections(groups)))
html = html.replace('__SURFACE__',gl.replace(',LOCAL_ARG',''))
html = html.replace('__PROBE__',b64encode(gzip.compress((assets/'Atelier.ibl').read_bytes(),mtime=0)).decode())
html = html.replace('__SHADE__',b64encode(gzip.compress((assets/'Atelier.shade').read_bytes(),mtime=0)).decode())
look = (assets/'Atelier.look').read_bytes()
if len(look)!=32**3*4:
    raise ValueError('Run look.py to generate the display transform')
html = html.replace('__LOOK__',b64encode(look).decode())
html = html.replace('__ASSEMBLY__',assembly).replace('__GRID__',(assets/'Atelier.json').read_text(encoding='utf-8'))
geometry = (assets/'Atelier.mesh').read_bytes()
lighting = (assets/'Atelier.light').read_bytes()
if lighting[16:48] != sha256(geometry).digest():
    raise ValueError('Run irradiance.py after changing the mesh')
html = html.replace('__MESH__',b64encode(gzip.compress(geometry,mtime=0)).decode())
html = html.replace('__IRRADIANCE__',b64encode(gzip.compress(lighting,mtime=0)).decode())
field = (assets/'Atelier.field').read_bytes()
if (len(field)!=52+11*224*48*88 or field[20:52]!=lighting[16:48] or
        struct.unpack_from('<5I',field)!=(0x31464450,11,224,48,88)):
    raise ValueError('Run distance_field.py after changing the mesh')
html = html.replace('__FIELD__',b64encode(gzip.compress(field,mtime=0)).decode())
wet = (assets/'Atelier.wet').read_bytes()
if (len(wet)!=52+11*256*320*6*4 or wet[20:52]!=lighting[16:48] or
        struct.unpack_from('<5I',wet)!=(0x32545750,11,256,320,6)):
    raise ValueError('Run wet_floor.py after changing the mesh or wet lamps')
html = html.replace('__WET__',b64encode(gzip.compress(wet,mtime=0)).decode())
html = html.replace('__ATLAS__',b64encode((assets/'Insignia.png').read_bytes()).decode())
Path(sys.argv[1]).write_text(html,encoding='utf-8',newline='\n')
shader = """// Generated by tools/atelier/build.py
#include <metal_stdlib>
using namespace metal;
struct Orbit {float4 eye, focus, axis, settings, base, secondary, trim, geometry, stage, inspection;};
struct SampleVertex {float4 clip [[position]];float3 p;float3 n;float2 surface;float4 lighting;};
constexpr sampler paintSampler(coord::normalized,address::clamp_to_edge,filter::linear,mip_filter::linear);
constexpr sampler studioSampler(coord::normalized,s_address::repeat,t_address::clamp_to_edge,
                                filter::linear,mip_filter::linear);
#define PROBE(uv,layer) probe.sample(studioSampler,uv,level(layer)).rgb
#define DISPLAY(uvw) displayLook.sample(paintSampler,uvw,level(0.0f)).rgb
#define WET(uvw) wetLamps.sample(paintSampler,uvw,level(0.0f))
#define FIELD(uvw) carField.sample(paintSampler,uvw,level(0.0f)).r
#define HAZE(uv,layer) fogImage.sample(paintSampler,uv,level(layer)).rgb
#define CONTACT(uv) contact.sample(paintSampler,uv,level(0.0f)).r
#define READ(uv) atlas.sample(paintSampler,(uv)/2048.0f)
#define REFLECTED(uv,layer) mirror.sample(paintSampler,uv,level(layer))
constexpr sampler nearestSurface(coord::normalized,address::clamp_to_edge,filter::nearest);
#define VISIBLE(uv) localScene.sample(nearestSurface,float2((uv).x,1.0f-(uv).y),level(0.0f))
#define GATHER(uv,layer) localScene.sample(paintSampler,float2((uv).x,1.0f-(uv).y),level(layer))
"""
shader += surface.replace("vec","float").replace("atan(","atan2(").replace(
    "TEX_ARG","texture2d<float> atlas, texture2d<float> probe, texture2d<float> contact, texture2d<float> fogImage, texture3d<float> displayLook, texture3d<float> carField").replace("TEX_PASS","atlas,probe,contact,fogImage,displayLook,carField").replace(
    "IBL_ARG","texture2d<float> probe, texture2d<float> fogImage").replace("IBL_PASS","probe,fogImage").replace(
    "MIRROR_ARG","texture2d<float> mirror, texture3d<float> wetLamps, texture3d<float> displayLook").replace("LOCAL_ARG","texture2d<float> localScene").replace(
    "discard;","discard_fragment();")
shader += plate.replace('vec','float')
shader += """
vertex SampleVertex paddockCarVertex(uint id [[vertex_id]], device const short4 *stream [[buffer(0)]],
                                    constant Orbit &u [[buffer(1)]], device const uchar4 *energy [[buffer(2)]]) {
    if(u.stage.z<-.5) {
        float2 xy=float2(id==1 ? 3.0 : -1.0,id==2 ? 3.0 : -1.0);
        return {float4(xy,0.99999,1.0),float3(xy,0.0),float3(0.0,1.0,0.0),float2(0.0),float4(0.0)};
    }
    float4 a=float4(stream[id*2]),b=float4(stream[id*2+1]);
    float group=floor(b.z/32.0);
    float3 p=a.xyz/8000.0;
    if(b.z==16.0)p.xz*=2.0;
    if(group==8.0 || group==9.0)p.x+=u.geometry.x;
    float3 forward=normalize(u.eye.xyz-u.focus.xyz);
    float3 local=assemble(p,group,u.geometry.z);
    if(u.stage.z>.5)local.y=.005-local.y;
    float3 q=local-u.eye.xyz;
    float z=-dot(q,forward);
    float w=mix(z,length(u.eye.xyz-u.focus.xyz),u.geometry.w);
    float4 clip=float4(dot(q,u.axis.xyz)*u.eye.w,dot(q,cross(forward,u.axis.xyz))*u.focus.w,
                      mix(z*1.001-.1,z*.5,u.geometry.w),w);
    float4 flux=float4(energy[id])/255.0;
    return {clip,p,float3(a.w,b.xy)/32767.0,float2(b.z,b.w/32767.0),flux*flux*float4(6.,6.,6.,4.)};
}
fragment float4 paddockCarFragment(SampleVertex in [[stage_in]],constant Orbit &u [[buffer(1)]],
                                    texture2d<float> atlas [[texture(0)]], texture2d<float> probe [[texture(1)]],
                                    texture2d<float> mirror [[texture(2)]], texture2d<float> contact [[texture(3)]],
                                    texture2d<float> fogImage [[texture(4)]],
                                    texture2d<float> localScene [[texture(5)]], texture3d<float> displayLook [[texture(6)]],
                                    texture3d<float> carField [[texture(7)]],
                                    texture3d<float> wetLamps [[texture(8)]]) {
    if(u.stage.z<-.5) {
        float3 samplePoint=stageProjection(in.p.xy,u.eye,u.focus,u.axis.xyz,u.stage.w);
        float4 background=float4(atlas.sample(paintSampler,samplePoint.xy).rgb,1.0)*samplePoint.z;
        if(u.stage.w<.5&&samplePoint.z<.9999){
            float4 slab=beyondPlate(in.p.xy,u.eye,u.focus,u.axis.xyz);
            float3 logLight=clamp(log2(1.+256.*slab.rgb)/14.,float3(.0),float3(1.));
            background+=float4(DISPLAY((logLight*31.+.5)/32.),1.)*((1.-samplePoint.z)*slab.a);
        }
        return background;
    }
    float3 eye=viewpoint(in.p,u.eye,u.focus,u.geometry,u.stage);
    float code=round(in.surface.x),group=floor(code/32.0);
    float4 arch=u.inspection;
    if(u.geometry.z>.0){
        float3 shift=assemble(in.p,group,u.geometry.z)-in.p;
        eye-=shift;
        arch.xyz-=shift;
    }
    float tag=code-group*32.0;
    if(u.stage.z==.25 && tag==16.0) discard_fragment();
    float rig=studioRig(u.axis.w,u.eye.xyz,u.focus.xyz);
    float4 hit=nearby(in.p,normalize(in.n),u.eye,u.focus,u.axis,u.geometry,u.stage,tag,localScene);
    float4 paintColor=paint(in.p,normalize(in.n),eye,tag,in.surface.y,u.settings,
        u.geometry,u.base.xyz,u.secondary.xyz,u.trim.xyz,float2(u.secondary.w,u.trim.w),rig,in.lighting,hit,arch,atlas,probe,contact,fogImage,displayLook,carField);
    if(u.stage.z==.25)return float4(paintColor.rgb,axialDepth(in.p,u.eye,u.focus));
    return reflection(paintColor,in.p,eye,tag,in.clip.xy*u.stage.xy,u.stage,mirror,wetLamps,displayLook);
}
"""
(app/'UI'/'Atelier.metal').write_text(shader,encoding='utf-8',newline='\n')
