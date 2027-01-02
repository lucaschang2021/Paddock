"""Generate native Metal and the self-contained WebGL viewer from the same surfaces."""
from pathlib import Path
from base64 import b64encode
from hashlib import sha256
import gzip
import json
import math
import os
import struct
import sys
from comparison import insert_comparison, insert_film, KEYS
from closeups import paint_camera, orbit_distance
from grid import GRID
from edition import ASSETS, RESOURCES, TRACK
from forebody_planform_lacquer import shader as exhibition_print
from lights import panels, detail_panels, panel_axes, wet_sources, inspection_panels, concrete_panels

here = Path(__file__).resolve().parent
app = here.parents[1]/'Paddock'
assets = ASSETS
surface = (here/'surface.glsl').read_text(encoding='utf-8')
assert surface.count('// REGISTERED_NOSE_PRINT') == 1
surface = surface.replace('// REGISTERED_NOSE_PRINT',exhibition_print())
for module in ('wings','cone','microsurface','finishes','liveries','wet','floor','track'):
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
def wake_boards(track):
    def rows(board):
        return [shader_vector((x*.001,y0*.001,y1*.001,(z-half)*.001)) for x,y0,y1,half,z in board]

    shared = {}
    for i,car in enumerate(GRID):
        if track:
            from track_boards import profiles
            boards=profiles(car)
        else:
            boards=car.wake_profiles()
        for j,board in enumerate(boards):
            if track:
                from forebody_blade_shadow import reflected
                board=reflected(car,j)
            shared.setdefault(tuple(rows(board)),[]).append(i)
    for stations,members in shared.items():
        condition=' || '.join('team=='+str(i)+'.' for i in members)
        # Accumulate adjacent patches to keep soft reflected edges
        # complementary on the shared station of a curved panel.
        terms=[]
        j=0
        while j+3<len(stations):
            terms.append('wakeBoard(p,r,width,'+','.join(stations[j:j+4])+')')
            j+=3
        for k in range(j,len(stations)-1):
            terms.append('wakePanel(p,r,width,'+','.join(stations[k:k+2])+')')
        yield 'if('+condition+')coverage=max(coverage,'+'+'.join(terms)+');'


def wake_source():
    # Studio and Track use distinct vane layouts. A Metal pipeline can
    # switch atlases at draw time, regardless of which viewer was built last.
    track='\n        '.join(wake_boards(True))
    studio='\n        '.join(wake_boards(False))
    if not studio or not track or studio==track:
        raise ValueError('Incomplete wake-board populations')
    return 'if(trackEdition){\n        '+track+'\n    }else{\n        '+studio+'\n    }'


from forebody_rail_grid import rail_source,CODES
from forebody_brow_grid import finish_source,brow_source
from forebody_wall_grid import validate as check_wing_art
from forebody_datum_livery import shader as fitted_arch
if surface.count(fitted_arch())!=1:
    raise ValueError('Update the A526 station and rail projection in track.glsl')
from forebody_silver import shader as mercedes_foils
if surface.count(mercedes_foils()) != 1:
    raise ValueError('Update the W17 cover in track.glsl from forebody_silver.shader')
check_wing_art(surface)
if any(surface.count(generate())!=1 for generate in (finish_source,brow_source)):
    raise ValueError('Regenerate the front films and impressions from forebody_brow_grid.py')
assert CODES==tuple(c.code.replace(' ','-')for c in GRID)
if surface.count(rail_source())!=1:
    raise ValueError('Regenerate the rail impressions in track.glsl from forebody_rail_grid.py')
surface = surface.replace('// WAKE_PROFILES',wake_source())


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


def browser_panels(groups):
    # A single projection loop keeps first-open ANGLE shader compilation
    # smaller. Upload the identical fixtures once as five vec4s per lamp.
    values = []
    for lights in groups.values():
        for lamp,power in lights:
            x,y,_ = panel_axes(lamp)
            floor = concrete_panels()
            tile = floor.index(lamp) if lamp in floor else -1
            values.extend((*lamp.source,lamp.size[0],*x,lamp.size[1],*y,tile,*power,0,*lamp.colour,0))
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
plate = (here/'plate.glsl').read_text(encoding='utf-8')
slab_loop="""for(int i=0;i<panelCount;i++){
        int k=i*5;
        float intensity=mix(panelBank[k+3].x,panelBank[k+3].z,overhead);
        if(intensity>.0){
            vec4 src=panelBank[k],dx=panelBank[k+1];
            lobes=concreteLamp(q,v,alpha2,src.xyz,dx.xyz,panelBank[k+2].xyz,vec2(src.w,dx.w),vec4(.0));
            reflected+=panelBank[k+4].xyz*intensity*(lobes.x*diffuse+lobes.y);
        }
    }"""
plate = plate.replace('// CONCRETE_PANELS',slab_loop)
ray = (here/'ray.glsl').read_text(encoding='utf-8')
secondary = (here/'secondary.glsl').read_text(encoding='utf-8')

# The iOS library is shared between both editions. Source-only checks must
# not materialise the viewer or require a complete photographic collection.
if len(sys.argv)!=2:
    raise SystemExit('build.py <path.html> | --metal-only | --check-metal')
if sys.argv[1] not in ('--check-metal','--metal-only'):
    html = (here/'preview.html').read_text(encoding='utf-8')
    html = html.replace('__PAINT_LENS__',json.dumps(dict(**paint_camera(),distance=orbit_distance(12))))
    html = html.replace('__COAT_KEYS__',json.dumps(KEYS))
    css,button = (here/'darkroom.html').read_text(encoding='utf-8').split('<!-- camera -->')
    button,dialog = button.split('<!-- settings -->')
    html = html.replace('</head>',css+'</head>',1).replace('<button id="prints"',button+'<button id="prints"',1)
    html = html.replace('<dialog id="gallery"',dialog+'<dialog id="gallery"',1)
    stills=assets/'Stills' if TRACK else RESOURCES/'AtelierStills'
    if TRACK:
        html=html.replace('2026 车模馆','2026 赛道版').replace('<small>车模馆','<small>赛道版')
        html=html.replace('<button>常规</button><button>分站设计</button>',
                          '<button>自选漆</button><button>赛道涂装</button>')
        html=html.replace('<button>特写</button></div>', '<button>特写</button><button>侧面</button><button>赛道</button><button>结构</button></div>',1)
        installed=(os.environ.get('ATELIER_DRIVE_PASS')=='installed' and
                   os.environ.get('ATELIER_BODY_PASS')=='surface')
        album='Forebody/Photos.html' if installed else 'Track/Track.html'
        html=html.replace('<button id="compareCoats"', f'<a id="albumLink" target="_blank" rel="noopener" href="{album}">摄影册</a><button id="compareCoats"',1)
    html = insert_comparison(html,stills)
    local_grid = os.environ.get('ATELIER_LOCAL_GRID') if TRACK and installed else None
    html = insert_film(html,stills,embedded=True,track=TRACK,library=local_grid)
    browser_plate=plate
    for token in ('IBL_ARG','IBL_PASS','FIELD_ARG','FIELD_PASS','LOOK_ARG','LOOK_PASS'):
        browser_plate=browser_plate.replace(','+token,'')
    html = html.replace('__PLATE__',browser_plate)
    for view in ('front','hero'):
        layer = RESOURCES/'AtelierStills'/f'{view}-stage.jpg'
        scene = b64encode(layer.read_bytes()).decode() if layer.exists() else ''
        html = html.replace('__'+view.upper()+'_SET__',scene)
    portraits = {}
    for car in json.loads((assets/'Atelier.json').read_text(encoding='utf-8')):
        stem = car['code'].replace(' ','-')
        views = ('hero','front','cockpit','feature')+(('side','angle','survey') if TRACK else ())
        images = [stills/f'{stem}-{view}.jpg' for view in views]
        if not TRACK and not images[-1].exists():
            images.pop()
        mixes = [stills/f'{stem}-mix{n}.jpg' for n in (1,2,3)]
        if len(images)==len(views) and all(p.is_file() for p in mixes):
            images.extend(mixes)
        if all(p.is_file() for p in images):
            portraits[car['id']] = [b64encode(p.read_bytes()).decode() for p in images]
    html = html.replace('__STILLS__',json.dumps(portraits,separators=(',',':')))
    html = html.replace('__LIGHTBOX__',(here/'lightbox.js').read_text(encoding='utf-8'))
    html = html.replace('__DARKROOM__',(here/'darkroom.js').read_text(encoding='utf-8'))
    html = html.replace('__VIEW__',(here/'live-view.js').read_text(encoding='utf-8'))
    html = html.replace('__PANEL_VECTORS__',str(size)).replace('__PANEL_BANK__',bank)
    gl = surface.replace(',FIELD_ARG','').replace(',FIELD_PASS','').replace(',TEX_ARG','').replace(',TEX_PASS','').replace(',IBL_ARG','').replace(',IBL_PASS','').replace(',MIRROR_ARG','')
    gl = gl.replace('// STUDIO_PANELS',web_loop).replace(',CONE_ARG','').replace(',CONE_PASS','')
    html = html.replace('__SECONDARY__',secondary.replace(',MAP_ARG','').replace(',CONE_ARG','').replace(',LOCAL_ARG',''))
    html = html.replace('__RAY_STORE__',(here/'ray.js').read_text(encoding='utf-8'))
    html = html.replace('__RAY_SHADER__',ray.replace(',RAY_ARG','').replace(',RAY_PASS',''))
    html = html.replace('__SURFACE__',gl.replace(',LOCAL_ARG',''))
    html = html.replace('__PROBE__',b64encode(gzip.compress((RESOURCES/'Atelier.ibl').read_bytes(),mtime=0)).decode())

    look = (RESOURCES/'Atelier.look').read_bytes()
    if len(look)!=32**3*4:
        raise ValueError('Run look.py to generate the display transform')
    html = html.replace('__LOOK__',b64encode(look).decode())
    response=((assets if (assets/'Atelier.coat').is_file() else RESOURCES)/'Atelier.coat').read_bytes()
    height=len(response)//(64*5*8)
    if height not in ((257,516) if TRACK else (257,)) or len(response)!=64*height*5*8:
        raise ValueError('Run coating.py to measure the lacquer and substrate')
    html = html.replace('__COATING__',b64encode(response).decode())
    # Only the native view switches series inside a running renderer. Fold these
    # constants in the browser shader before the driver compiles the art paths.
    html=html.replace('__FIT_CODE__',(here/'fit.js').read_text(encoding='utf-8') if TRACK else '')
    for token,archive in (('__FIT_BYTES__','Atelier.fit'),('__VENT_BYTES__','AMR26.fit'),
                          ('__RB_FOIL_BYTES__','RB22.fit'),('__VF_FOIL_BYTES__','VF-26.fit'),
                          ('__ALPINE_NOSE__','A526-Nose.fit'),('__AUDI_NOSE__','R26-Nose.fit'),
                          ('__CADILLAC_NOSE__','MAC-26-Nose.fit')):
        change=b64encode(gzip.compress((assets/archive).read_bytes(),mtime=0)).decode() if TRACK else ''
        html=html.replace(token,change)
    del change
    html=html.replace('__SERIES_TRACK__','true' if TRACK else 'false')
    html=html.replace('__FIELD_RADIUS__','3.0' if TRACK else '2.8')
    html=html.replace('__COATING_ROWS__',str(height))
    html = html.replace('__ASSEMBLY__',assembly).replace('__GRID__',(assets/'Atelier.json').read_text(encoding='utf-8'))
    geometry = (assets/'Atelier.mesh').read_bytes()
    lighting = (assets/'Atelier.light').read_bytes()
    trees = (assets/'Atelier.rays').read_bytes()
    if (trees[16:48]!=lighting[16:48] or struct.unpack_from('<4I',trees)!=(0x31525642,1,len(GRID)+2,2048)):
        raise ValueError('Run ray_tree.py after changing the car geometry')
    html = html.replace('__RAYS__',b64encode(gzip.compress(trees,mtime=0)).decode())
    if lighting[16:48] != sha256(geometry).digest():
        raise ValueError('Run irradiance.py after changing the mesh')
    html = html.replace('__MESH__',b64encode(gzip.compress(geometry,mtime=0)).decode())
    html = html.replace('__IRRADIANCE__',b64encode(gzip.compress(lighting,mtime=0)).decode())
    field = (assets/'Atelier.field').read_bytes()
    field_width=240 if TRACK else 224
    if (len(field)!=52+11*field_width*48*88 or field[20:52]!=lighting[16:48] or
            struct.unpack_from('<5I',field)!=(0x31464450,11,field_width,48,88)):
        raise ValueError('Run distance_field.py after changing the mesh')
    html = html.replace('__FIELD__',b64encode(gzip.compress(field,mtime=0)).decode())
    floor = (assets/'Atelier.shade').read_bytes()
    if (len(floor)!=52+11*512*256*4*4 or floor[20:52]!=lighting[16:48] or
            struct.unpack_from('<5I',floor)!=(0x324C4650,11,512,256,4)):
        raise ValueError('Run floor_light.py after changing the mesh or stage lights')
    html = html.replace('__SHADE__',b64encode(gzip.compress(floor,mtime=0)).decode())
    wet = (assets/'Atelier.wet').read_bytes()
    if (len(wet)!=52+11*256*320*6*4 or wet[20:52]!=lighting[16:48] or
            struct.unpack_from('<5I',wet)!=(0x32545750,11,256,320,6)):
        raise ValueError('Run wet_floor.py after changing the mesh or wet lamps')
    html = html.replace('__WET__',b64encode(gzip.compress(wet,mtime=0)).decode())
    plates=[]
    for i,car in enumerate(GRID if TRACK else GRID[:1]):
        path=assets/(car.code.replace(' ','-')+'.png' if TRACK else 'Insignia.png')
        image=path.read_bytes()
        dimensions=struct.unpack_from('>2I',image,16)
        if dimensions!=((4096,3072) if TRACK else (2048,2048)):raise ValueError(path)
        plates.append('<script type="application/octet-stream" id="plate-'+str(i)+'">'+
                      b64encode(image).decode()+'</script>')
    html=html.replace('__PLATES__',''.join(plates))
    Path(sys.argv[1]).write_text(html,encoding='utf-8',newline='\n')

surface = surface.replace('// STUDIO_PANELS',web_loop).replace('dFdx(','dfdx(').replace('dFdy(','dfdy(')
shader = """// Generated by tools/atelier/build.py
#include <metal_stdlib>
using namespace metal;
// Immutable per pipeline. Surface switches and arbitrary paint colours
// still flow through Orbit, including the R26 quarter-row transfer.
constant float atelierTeam [[function_constant(0)]];
constant bool atelierTrack [[function_constant(1)]];
struct Orbit {float4 eye, focus, axis, settings, base, secondary, trim, geometry, stage, inspection, tracing;};
struct SampleVertex {float4 clip [[position]];float3 p;float3 n;float2 surface;float4 lighting;};
constexpr sampler paintSampler(coord::normalized,address::clamp_to_edge,filter::linear,mip_filter::linear);
constexpr sampler studioSampler(coord::normalized,s_address::repeat,t_address::clamp_to_edge,
                                filter::linear,mip_filter::linear);
#define PROBE(uv,layer) probe.sample(studioSampler,uv,level(layer)).rgb
#define DISPLAY(uvw) displayLook.sample(paintSampler,uvw,level(0.0f)).rgb
#define CONE(uv,lod) visibilityCone.sample(paintSampler,uv,level(lod))
#define RETURNED(uv,lod) localScene.sample(paintSampler,uv,level(lod))
#define RayNode int4
#define RAY_READ(i) int4(rayMap.read(uint2(uint(i)&2047u,uint(i)>>11)))
#define WET(uvw) wetLamps.sample(paintSampler,uvw,level(0.0f))
#define FILM_TABLE(uv) opticalResponse.sample(paintSampler,uv,level(0.0f))
#define FIELD(uvw) carField.sample(paintSampler,uvw,level(0.0f)).r
#define HAZE(uv,layer) fogImage.sample(paintSampler,uv,level(layer)).rgb
#define CONTACT(uv) contact.sample(paintSampler,uv,level(0.0f))
#define READ(uv) atlas.sample(paintSampler,(uv)/2048.0f)
#define IS_TRACK (atlas.get_width()>2048u)
#define FILM_ROWS float(opticalResponse.get_height())
#define FIELD_HALF (carField.get_width()>224u?3.0f:2.8f)
#define REFLECTED(uv,layer) mirror.sample(paintSampler,uv,level(layer))
constexpr sampler nearestSurface(coord::normalized,address::clamp_to_edge,filter::nearest);
#define VISIBLE(uv) localScene.sample(nearestSurface,float2((uv).x,1.0f-(uv).y),level(0.0f))
#define GATHER(uv,layer) localScene.sample(paintSampler,float2((uv).x,1.0f-(uv).y),level(layer))
"""
# Share panel positions and quadrature for the car, tread and ground.
# Emit a constant bank on Metal. WebGL supplies the same data as uniforms.
values=json.loads(bank)
shader += f'constant int panelCount={size//5};\nconstant float4 panelBank[{size}]={{\n'
for i in range(0,size*4,4):
    shader += '    float4('+','.join(f'{v:.9e}f' for v in values[i:i+4])+'),\n'
shader += '};\n'
shader += ray.replace("vec","float").replace("RAY_ARG","texture2d<short,access::read> rayMap, float4 tracing").replace("RAY_PASS","rayMap,tracing")
shader += secondary.replace('vec','float').replace('MAP_ARG','texture2d<short,access::read> rayMap').replace(
    'CONE_ARG','texture2d<float> visibilityCone').replace('LOCAL_ARG','texture2d<float> localScene')
shader += surface.replace('FIELD_ARG','texture3d<float> carField').replace('FIELD_PASS','carField').replace("vec","float").replace("atan(","atan2(").replace(
    "TEX_ARG","texture2d<float> atlas, texture2d<float> probe, texture3d<float> contact, texture2d<float> fogImage, texture3d<float> displayLook, texture3d<float> carField, texture3d<float> opticalResponse, float4 rayPixel, texture2d<float> visibilityCone").replace("TEX_PASS","atlas,probe,contact,fogImage,displayLook,carField,opticalResponse,rayPixel,visibilityCone").replace(
    "CONE_ARG","texture2d<float> visibilityCone").replace("CONE_PASS","visibilityCone").replace(
    "IBL_ARG","texture2d<float> probe, texture2d<float> fogImage").replace("IBL_PASS","probe,fogImage").replace(
    "MIRROR_ARG","texture2d<float> mirror, texture3d<float> wetLamps, texture3d<float> displayLook").replace("LOCAL_ARG","texture2d<float> localScene").replace(
    "discard;","discard_fragment();")
shader += plate.replace('vec','float').replace(
    'IBL_ARG','texture2d<float> probe, texture2d<float> fogImage').replace('IBL_PASS','probe,fogImage').replace(
    'FIELD_ARG','texture3d<float> carField').replace('FIELD_PASS','carField').replace(
    'LOOK_ARG','texture3d<float> displayLook').replace('LOOK_PASS','displayLook')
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
struct ReflectionSample {
    float4 cone [[color(0)]];
    float4 triangle [[color(1)]];
};
fragment ReflectionSample paddockRayFragment(SampleVertex in [[stage_in]],constant Orbit &u [[buffer(1)]],
                                    texture2d<short,access::read> rayMap [[texture(10)]]) {
    if(round(in.surface.x)==16.)discard_fragment();
    float3 forward=normalize(u.focus.xyz-u.eye.xyz);
    float3 viewRay=mix(normalize(in.p-u.eye.xyz),forward,u.geometry.w);
    float depth=dot(in.p-u.focus.xyz,forward);
    PathSample result=traceCone(in.p,normalize(in.n),viewRay,depth,rayMap,u.tracing);
    return {result.cone,result.triangle};
}
fragment float4 paddockCarFragment(SampleVertex in [[stage_in]],constant Orbit &u [[buffer(1)]],
                                    texture2d<float> atlas [[texture(0)]], texture2d<float> probe [[texture(1)]],
                                    texture2d<float> mirror [[texture(2)]], texture3d<float> contact [[texture(3)]],
                                    texture2d<float> fogImage [[texture(4)]],
                                    texture2d<float> localScene [[texture(5)]], texture3d<float> displayLook [[texture(6)]],
                                    texture3d<float> carField [[texture(7)]],
                                    texture3d<float> wetLamps [[texture(8)]], texture3d<float> opticalResponse [[texture(9)]],
                                    texture2d<short,access::read> rayMap [[texture(10)]],
                                    texture2d<float> visibilityCone [[texture(11)]],
                                    texture2d<float,access::read> pathKey [[texture(12)]]) {
    if(u.stage.z<-.5) {
        float3 samplePoint=stageProjection(in.p.xy,u.eye,u.focus,u.axis.xyz,u.stage.w);
        float4 background=float4(atlas.sample(paintSampler,samplePoint.xy).rgb,1.0)*samplePoint.z;
        if(u.stage.w<.5&&(samplePoint.z<.9999||u.inspection.w>.5))
            background=beyondPlate(in.p.xy,u.eye,u.focus,u.axis.xyz,u.geometry.w,u.inspection,background,
                                   probe,fogImage,carField,displayLook);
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
    float4 rayPixel=float4(in.clip.xy*u.stage.xy,axialDepth(in.p,u.eye,u.focus),u.stage.z==-.25?u.tracing.w:0.);
    bool returning=u.stage.z==.25&&u.tracing.w>.5;
    float3 point=in.p,shadingNormal=normalize(in.n);
    float4 energy=in.lighting,hit=float4(.0);
    float visibility=in.surface.y;
    if(returning){
        float4 key=pathKey.read(uint2(in.clip.xy));
        if(key.x==.0&&key.y==.0)discard_fragment();
        ReturnSurface bounce=returnedSurface(key,u.geometry.x,rayMap);
        point=bounce.position;
        shadingNormal=bounce.normal;
        tag=bounce.material;
        energy=bounce.energy;
        visibility=bounce.occlusion;
        eye=in.p;
        hit.w=-2.;
    }else if(rayPixel.w>.5){
        hit=sampleReturn(rayPixel,length(fwidth(point)),.476*length(fwidth(shadingNormal)),visibilityCone,localScene);
    }else{
        hit=nearby(in.p,shadingNormal,u.eye,u.focus,u.axis,u.geometry,u.stage,tag,localScene);
    }
    float4 paintColor=paint(point,shadingNormal,eye,tag,visibility,u.settings,
        u.geometry,u.base.xyz,u.secondary.xyz,u.trim.xyz,float2(u.secondary.w,u.trim.w),rig,energy,hit,arch,atlas,probe,contact,fogImage,displayLook,carField,opticalResponse,rayPixel,visibilityCone);
    if(u.stage.z==.25)return float4(paintColor.rgb,returning?1.:axialDepth(in.p,u.eye,u.focus));
    return reflection(paintColor,in.p,eye,tag,in.clip.xy*u.stage.xy,u.stage,mirror,wetLamps,displayLook);
}
"""
# Do not compile all eleven sets of decal projections into every fragment.
# Atlas width still selects physical texture layouts in the shared probes.
row_switch='float team=bahrain?9.:settings.x;'
edition_switch='if(IS_TRACK && painted){'
assert shader.count(row_switch)==shader.count(edition_switch)==1
shader=shader.replace(row_switch,'float team=atelierTeam;')
shader=shader.replace(edition_switch,'if(atelierTrack && painted){')
native=app/'UI'/'Atelier.metal'
if sys.argv[1]=='--check-metal':
    if native.read_text(encoding='utf-8')!=shader:
        raise SystemExit('Stale Atelier.metal. Run build.py --metal-only')
    print('Current Atelier.metal',sha256(shader.encode()).hexdigest())
elif not native.exists() or native.read_text(encoding='utf-8')!=shader:
    native.write_text(shader,encoding='utf-8',newline='\n')
