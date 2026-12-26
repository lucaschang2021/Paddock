"""Directional reflectance of the complete Atelier coating stack.

For each recipe use the studio BSDF under unit radiance. Integrate the
glossy and diffuse components independently, including the thin films.
Two black absorbing controls measure the reflection of the top coat alone.
Bare materials share an additional 16 rows of this same five-slice volume.
"""
from hashlib import sha256
import json
from pathlib import Path
from argparse import ArgumentParser
from math import sqrt
import tempfile

import bpy
import numpy as np
from photography import material, node, wire, remap

STEPS=64
LEVELS=24
FINISHES=5
TYPES=(('enamel',.39,.265,0,1.5,.86),('satin',.36,.39,0,1.5,.24),
       ('metal',.86,.278,0,1.5,.86),('pearl',.65,.232,276,1.5+(1.38-1.5)*.43,.86),
       ('flip',.77,.218,380,1.5+(1.34-1.5)*.89,.86),('chrome',.967,.126,0,1.5,.86),
       ('resin',.2,.173,0,1.5,.86),('print',.09,.281,0,1.5,.86),
       ('resin-satin',.2,.173,0,1.5,.24),('print-satin',.09,.281,0,1.5,.24))
CONTROLS=(('clear',0,.16,0,1.5,.86),('matte',0,.16,0,1.5,.24))


def surface(gloss,key,metal,rough,width,ior,strength):
    m,t,bsdf=material(key)
    if key in ('clear','matte'):
        wire(t,bsdf,'Base Color',(0.,0.,0.,1.))
        wire(t,bsdf,'Specular IOR Level',0.)
    else:
        albedo=node(t,'VertexColor',layer_name='Dye')
        wire(t,bsdf,'Base Color',albedo.outputs['Color'])
    wire(t,bsdf,'Metallic',round(metal*255)/255)
    wire(t,bsdf,'Roughness',round(rough*255)/255)
    wire(t,bsdf,'Coat Weight',strength)
    wire(t,bsdf,'Coat IOR',1.48)
    wire(t,bsdf,'Coat Roughness',.085+.27*(1.-gloss))
    wire(t,bsdf,'Thin Film Thickness',width)
    wire(t,bsdf,'Thin Film IOR',ior)
    return m


def swatches(scene,colours,angles,mats):
    verts=[]
    coloursPerVertex=[]
    h,w=len(mats)*len(colours),len(angles)
    for i in range(h):
        for j,c in enumerate(angles):
            slope=sqrt(1.-c*c)/c
            for u,v in [(0,0),(1,0),(1,1),(0,1)]:
                verts.append((j+u-w*.5,i+v-h*.5,-slope*(u-.5)))
                coloursPerVertex.append((*colours[i%len(colours)],1.))
    mesh=bpy.data.meshes.new('Optical bench')
    mesh.from_pydata(verts,[],[(i,i+1,i+2,i+3) for i in range(0,len(verts),4)])
    for m in mats:
        mesh.materials.append(m)
    for poly in mesh.polygons:
        poly.material_index=poly.index//(w*len(colours))
    attr=mesh.color_attributes.new('Dye','FLOAT_COLOR','POINT')
    attr.data.foreach_set('color',np.asarray(coloursPerVertex,dtype='f').ravel())
    mesh.update()
    patch=bpy.data.objects.new('Coatings',mesh)
    scene.collection.objects.link(patch)
    patch.visible_diffuse=patch.visible_glossy=patch.visible_shadow=False
    cam=bpy.data.cameras.new('Normal scan')
    cam.type='ORTHO'
    cam.ortho_scale=max(h,w)
    cam.clip_end=500.
    scene.camera=bpy.data.objects.new(cam.name,cam)
    scene.camera.location=(0.,0.,150.)
    scene.collection.objects.link(scene.camera)
    scene.render.resolution_x=w
    scene.render.resolution_y=h
    scene.render.resolution_percentage=100
    scene.cycles.pixel_filter_type='BOX'
    scene.cycles.filter_width=.016
    return w,h


def measure(colours,angles,samples,threads,directory,gloss=None,materials=None,*,cell_filter=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.engine='CYCLES'
    scene.cycles.device='CPU'
    scene.render.threads_mode='FIXED'
    scene.render.threads=threads
    scene.render.use_persistent_data=True
    scene.cycles.samples=samples
    scene.cycles.use_denoising=False
    scene.cycles.use_adaptive_sampling=False
    scene.cycles.max_bounces=2
    scene.cycles.sample_clamp_indirect=0.
    scene.cycles.sample_clamp_direct=0.
    scene.cycles.seed=44
    cfg=scene.render.image_settings
    cfg.file_format='OPEN_EXR'
    cfg.color_mode='RGB'
    cfg.color_depth='32'
    mats=materials() if materials else [surface(gloss,*k) for k in TYPES+CONTROLS]
    w,h=swatches(scene,colours,angles,mats)
    if cell_filter:
        # BOX in Cycles samples the full pixel. On the taller circuit chart,
        # a ray very near a cell edge can miss both sheets at grazing angles.
        # Confine primary hits to the flat interior of each calibrated facet.
        scene.cycles.pixel_filter_type='BLACKMAN_HARRIS'
        scene.cycles.filter_width=.19
    scene.world=bpy.data.worlds.new('Unit radiance')
    if not scene.world.use_nodes:
        scene.world.use_nodes=True
    scene.world.cycles.sampling_method='NONE'
    t=scene.world.node_tree
    lamp=t.nodes.get('Background')
    wire(t,lamp,'Color',(1.,1.,1.,1.))
    # Record the BSDF component passes. Classifying rays with Light Path
    # gives a biased split for saturated colours because sampling weights
    # depend on the other closures at this hit. Separate the actual
    # contributions to the beauty pass instead.
    wire(t,lamp,'Strength',1.)
    layer=scene.view_layers[0]
    for kind in ('glossy','diffuse'):
        for suffix in ('direct','indirect','color'):
            setattr(layer,'use_pass_'+kind+'_'+suffix,True)
    tree=bpy.data.node_groups.new('Unmixed radiance','CompositorNodeTree')
    scene.compositing_node_group=tree
    scene.render.use_compositing=True
    tree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
    rl=tree.nodes.new('CompositorNodeRLayers')
    output=tree.nodes.new('NodeGroupOutput')
    tree.links.new(rl.outputs['Image'],output.inputs['Image'])
    layers=tree.nodes.new('CompositorNodeOutputFile')
    layers.format.media_type='IMAGE'
    layers.format.file_format='OPEN_EXR'
    layers.format.color_mode='RGB'
    layers.format.color_depth='32'
    layers.file_name='bench'
    layers.save_as_render=False
    def combine(a,b,op):
        node=tree.nodes.new('ShaderNodeMix')
        node.data_type='RGBA'
        node.blend_type=op
        node.clamp_result=False
        node.inputs[0].default_value=1.
        tree.links.new(a,node.inputs[6])
        tree.links.new(b,node.inputs[7])
        return node.outputs[2]
    for name in ('Glossy','Diffuse'):
        layers.file_output_items.new('RGBA',name)
        energy=combine(rl.outputs[name+' Direct'],rl.outputs[name+' Indirect'],'ADD')
        radiance=combine(energy,rl.outputs[name+' Color'],'MULTIPLY')
        tree.links.new(radiance,layers.inputs[name])
    exposures=[]
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        layers.directory=tmp
        scene.render.filepath=str(Path(tmp)/'Beauty.exr')
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        for name in ('Glossy','Diffuse','Beauty'):
            image=bpy.data.images.load(str(next(Path(tmp).glob('*'+name+'*.exr'))),check_existing=False)
            rgba=np.empty((h,w,4),dtype='f')
            image.pixels.foreach_get(rgba.ravel())
            bpy.data.images.remove(image)
            exposures.append(rgba[:,:,:3].copy())
    beauty=exposures.pop()
    missing=np.abs(beauty-exposures[0]-exposures[1]).max()
    print('pass sum',missing,flush=True)
    if missing>.0005:
        raise ValueError('The BSDF passes do not reconstruct the colour buffer')
    return np.stack(exposures).reshape(2,len(mats),len(colours),len(angles),3)


def predict(angles,colours,table):
    # Interpolate along angle, then sample each channel at the square
    # root of the incident primary. The coating is applied in scene linear.
    x=(angles-.01)/.99*(STEPS-1)
    l=np.minimum(x.astype(int),STEPS-2)
    t=x-l
    interp=table[...,l,:]*(1-t[:,None])+table[...,l+1,:]*t[:,None]
    out=[]
    for k in range(3):
        y=np.sqrt(colours[:,k])*(LEVELS-1)
        j=np.minimum(y.astype(int),LEVELS-2)
        d=(y-j)[:,None]
        out.append(interp[...,k][...,j,:]*(1-d)+interp[...,k][...,j+1,:]*d)
    return np.stack(out,axis=-1)


def probes():
    rng=np.random.default_rng(103)
    colours=np.vstack((np.array([[.1651,.295,.387],[.01,.45,.39],[.80,.10,.13]]),rng.random((29,3))**2))
    angles=np.sort(rng.uniform(.014,.999,48))
    return colours,angles


def encode(chart):
    if not np.all(np.isfinite(chart)) or chart.min()<0 or chart.max()>1.13 or (chart.sum(axis=0)>1.01).mean()>.01:
        raise ValueError('Out of range')
    # The two control layers have zero diffuse reflectance. Average them
    # across the redundant colour rows before subtracting their energy.
    if chart[1,len(TYPES):].max()>1e-5:
        raise ValueError('Control reflects diffuse energy')
    top=chart[0,len(TYPES):].mean(axis=(1,3))
    clear=top[[int(t[-1]<.5) for t in TYPES],None,:,None]
    # Cap small finite-sample overshoots for pure white near grazing.
    material=chart[:,:len(TYPES)]
    material=material/np.maximum(1.,material.sum(axis=0))[None,...]
    glossy=np.maximum(material[0]-clear,0.)
    # The diffuse fraction is spectrally neutral for grey test patches,
    # even when the specular path is coloured by interference. Keep a
    # separate diffuse response at each albedo, in the fourth channel.
    if np.max(np.ptp(material[1],axis=-1))>.001:
        raise ValueError('Diffuse fraction is not neutral')
    diffuse=material[1].mean(axis=-1,keepdims=True)
    rows=np.concatenate((glossy,diffuse),axis=-1).reshape(-1,STEPS,4)
    # The two top coats are independent of the colour under them.
    controls=np.zeros((1,STEPS,4),'f')
    controls[0,:,:2]=top.T
    return np.concatenate((rows,controls)).astype('<f2')


def split_rows(packed):
    layers=packed[:-1].reshape(len(TYPES),LEVELS,STEPS,4)
    coat=packed[-1,:,:2].T[[int(t[-1]<.5) for t in TYPES],None,:,None]
    return layers[...,:3]+coat,np.broadcast_to(layers[...,3:],layers[...,:3].shape)


HOLDOUTS=(.129,.46,.79,.913)


def evaluate(table,colours,mu,gloss,truth):
    g=gloss*(FINISHES-1)
    i=int(g)
    data=(1-(g-i))*table[i].astype('f')+(g-i)*table[i+1].astype('f')
    glossy,diffuse=split_rows(data)
    result=predict(mu,colours,np.stack((glossy,diffuse)))
    delta=result-truth[:,:len(TYPES)]
    record={'gloss':gloss}
    for name,err in zip(('glossy','diffuse','total'),(delta[0],delta[1],delta.sum(axis=0))):
        error=np.abs(err)
        stats=dict(mean=float(np.mean(error)),p99=float(np.percentile(error,99)),max=float(error.max()))
        if not (stats['mean']<.004 and stats['p99']<.02 and stats['max']<.09):
            raise ValueError((gloss,name,stats))
        record[name]=stats
    print(record,flush=True)
    return record


OTHER=(6,7,8,20,21,23,25,26)
SURFACE_LEVELS=16


def unpainted(track=False):
    from glb import FINISHES as factors
    from photography import tinted
    samples=[]
    def test(label):
        m,t,b=material(label)
        samples.append(m)
        hi=node(t,'VertexColor',layer_name='Dye')
        guide=wire(t,node(t,'SeparateXYZ'),0,hi.outputs['Color']).outputs[0]
        return t,b,guide
    # Twill, the isolated resin lobe, rubber and the two-tone brake track.
    t,b,u=test('Twill')
    resin=.39 if track else .36
    clear=.073 if track else .121
    # For the filtered Track weave, u spans a dark tow through a fully
    # returned filament crown. Its actual azimuth varies over the sheet.
    # Integrate the isotropic mean here and perturb the local basis in
    # the real-time shader, rather than baking one tangent orientation.
    wire(t,b,'Base Color',remap(t,u,.0014,.0283) if track else remap(t,u,.0006,.0006+1.08*(.035-.0006)))
    wire(t,b,'Metallic',.48 if track else .58)
    wire(t,b,'Roughness',remap(t,u,.298,.192) if track else remap(t,u,.27,.27+1.08*(.142-.27)))
    wire(t,b,'Specular IOR Level',.347 if track else .33)
    wire(t,b,'Coat Weight',resin)
    wire(t,b,'Coat Roughness',clear)
    t,b,u=test('Twill resin')
    wire(t,b,'Base Color',(0.,0.,0.,1.))
    wire(t,b,'Specular IOR Level',.0)
    wire(t,b,'Coat Weight',resin)
    wire(t,b,'Coat Roughness',clear)
    t,b,u=test('Slick')
    wire(t,b,'Base Color',(.10,.10,.10,1.))
    wire(t,b,'Specular IOR Level',.122 if track else .267)
    wire(t,b,'Roughness',remap(t,u,.28,.86))
    t,b,u=test('Track')
    wire(t,b,'Base Color',tinted(t,(.152,.147,.139,1),remap(t,u,.33,1.67)))
    wire(t,b,'Roughness',remap(t,u,.421,.203))
    wire(t,b,'Metallic',.63)
    for kind in OTHER:
        name,colour,metal,rough=factors[kind]
        t,b,u=test(name)
        if kind==26:
            colour=(.023,)*3
            wire(t,b,'Sheen Weight',.135 if track else .27)
            wire(t,b,'Sheen Roughness',.62)
        wire(t,b,'Base Color',(*colour,1.))
        wire(t,b,'Metallic',metal)
        wire(t,b,'Roughness',rough)
    return samples


def surface_samples(target,n,mu,threads,holdout):
    u=(np.arange(n)+.5)/n if holdout else np.linspace(.0,1.,n)
    raw=measure(np.tile(u[:,None],(1,3)),mu,4096 if holdout else 8192,threads,target,materials=unpainted)
    return raw


def encode_surfaces(raw):
    bank=np.zeros((5,SURFACE_LEVELS,STEPS,4),'f')
    # First two slices are indexed by yarn profile and tread roughness.
    resin=raw[0,1].mean(axis=(0,2))
    bank[0,:,:,0]=np.maximum(.0,raw[0,0].mean(-1)-resin)
    bank[0,:,:,1]=resin
    bank[0,:,:,2]=raw[1,0].mean(-1)
    bank[1,:,:,:2]=raw[:,2].mean(-1).transpose(1,2,0)
    # The track changes both in colour and roughness across a tool mark.
    bank[2:4,:,:,:3]=raw[:,3]
    # Fixed bare materials use paired rows for their two contributions.
    n=len(OTHER)
    bank[4,:n,:,:3]=raw[0,4:].mean(axis=1)
    bank[4,n:,:,:3]=raw[1,4:].mean(axis=1)
    return bank.astype('<f2')


def reconstructed_surfaces(bank):
    g,d=np.zeros((2,len(OTHER)+4,SURFACE_LEVELS,STEPS,3),'f')
    g[0]=bank[0,:,:,:2].sum(axis=-1,keepdims=True)
    d[0]=bank[0,:,:,2:3]
    g[1]=bank[0,:,:,1:2]
    g[2]=bank[1,:,:,:1]
    d[2]=bank[1,:,:,1:2]
    g[3]=bank[2,:,:,:3]
    d[3]=bank[3,:,:,:3]
    g[4:]=bank[4,:len(OTHER),None,:,:3]
    d[4:]=bank[4,len(OTHER):,None,:,:3]
    return np.stack((g,d))


def surface_check(bank,truth,angles):
    data=reconstructed_surfaces(bank.astype('f'))
    u=(angles-.01)/.99*(STEPS-1)
    base=u.astype(int)
    t=(u-base)[:,None]
    f=data[...,base,:]*(1.-t)+data[...,base+1,:]*t
    n=truth.shape[2]
    v=(np.arange(n)+.5)/n*(SURFACE_LEVELS-1)
    j=v.astype(int)
    t=(v-j)[:,None,None]
    result=f[:,:,j]*(1.-t)+f[:,:,j+1]*t
    metrics=[]
    for i,name in enumerate(('carbon','resin control','tread','disc')+OTHER):
        err=np.abs((result-truth)[:,i])
        metrics.append(dict(material=name,mean=float(err.mean()),
                            p99=float(np.percentile(err,99)),max=float(err.max())))
    return metrics


def publish(target,packed,records,report,bank,checks):
    assert packed.shape==(FINISHES,LEVELS*len(TYPES)+1,STEPS,4)
    energy=np.stack([sum(split_rows(block.astype('f'))) for block in packed])
    assert energy.min()>=0 and energy.max()<=1.001 and len(records)==len(HOLDOUTS)
    secondary=reconstructed_surfaces(bank.astype('f')).sum(axis=0)
    assert secondary.min()>=0 and secondary.max()<=1.001 and len(checks)==4+len(OTHER)
    for row in checks:
        if not (row['mean']<.002 and row['p99']<.01 and row['max']<.04):
            raise ValueError(row)
    data=np.concatenate([packed,bank],axis=1).tobytes()
    target.write_bytes(data)
    metric=dict(sha256=sha256(data).hexdigest(),engine=bpy.app.version_string,format='rgba16Float',
                size=[STEPS,LEVELS*len(TYPES)+1+SURFACE_LEVELS,FINISHES],chartSamples=8192,probeSamples=4096,
                incidenceSamples=STEPS,linearAlbedos=LEVELS,holdoutColours=32,holdoutAngles=48,
                glossLevels=FINISHES,holdoutResponse=records,
                maxUnitResponse=float(max(energy.max(),secondary.max())),
                unpainted=dict(profileLevels=SURFACE_LEVELS,holdoutProfiles=13,tests=checks),
                layers=[dict(name=key,metallic=round(m*255)/255,roughness=round(r*255)/255,
                             widthNm=nm,ior=n,coat=c) for key,m,r,nm,n,c in TYPES],
                units='unit incident radiance',passes=['Glossy','Diffuse'],coatIOR=1.48)
    if report:
        report.parent.mkdir(exist_ok=True,parents=True)
        report.write_text(json.dumps(metric,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print(target,len(data),'bytes',flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('target',type=Path,help='Atelier.coat')
    parser.add_argument('--report',type=Path)
    parser.add_argument('--threads',type=int,default=5)
    opts=parser.parse_args()
    directory=opts.target.resolve().parent
    grey=np.tile((np.linspace(0,1,LEVELS)**2)[:,None],(1,3))
    mu=np.linspace(.01,1,STEPS)
    charts=[encode(measure(grey,mu,8192,opts.threads,directory,g)) for g in np.linspace(0,1,FINISHES)]
    table=np.stack(charts)
    colours,mu=probes()
    stats=[evaluate(table,colours,mu,g,measure(colours,mu,4096,opts.threads,directory,g))
           for g in HOLDOUTS]
    basis=surface_samples(directory,SURFACE_LEVELS,np.linspace(.01,1,STEPS),opts.threads,False)
    bank=encode_surfaces(basis)
    angles=np.linspace(.013,.993,48)
    verification=surface_samples(directory,13,angles,opts.threads,True)
    publish(opts.target,table,stats,opts.report,bank,surface_check(bank,verification,angles))


if __name__=='__main__':
    main()
