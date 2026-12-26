"""Separate fixed and moving illumination before the display transform.

The car, optics, camera and background are stationary. Every light path
starts at either an original emitter (including the world and emissive
surfaces) or a strip on the arch. Cycles traces both sets with all bounces.
Cache the static integral as scene-linear RGB. The Blender compositor
adds the moving integral before exposure and AgX. The packed scene remains
self-contained and can also render both groups together normally.
"""
from hashlib import sha256
import json

import bpy


def constant_light(scene,arch,folder,samples,signature):
    image=folder/'constant.exr'
    receipt=folder/'constant.json'
    if image.is_file() and receipt.is_file():
        previous=json.loads(receipt.read_text(encoding='utf-8'))
        if previous=={'capture':signature,'image':sha256(image.read_bytes()).hexdigest()}:
            return image
    for ob in arch:
        ob.hide_render=True
    scene.frame_set(1)
    r=scene.render
    cfg=r.image_settings
    old_samples=scene.cycles.samples
    threshold=scene.cycles.adaptive_threshold
    scene.cycles.samples=samples
    scene.cycles.adaptive_threshold=.009
    cfg.file_format='OPEN_EXR'
    cfg.color_depth='32'
    cfg.color_mode='RGB'
    cfg.exr_codec='ZIP'
    partial=folder/'constant.partial.exr'
    r.filepath=str(partial)
    bpy.ops.render.render(write_still=True)
    partial.replace(image)
    receipt.write_text(json.dumps(dict(capture=signature,image=sha256(image.read_bytes()).hexdigest()))+'\n',
                       encoding='utf-8')
    cfg.file_format='PNG'
    cfg.color_depth='8'
    cfg.color_mode='RGB'
    cfg.compression=14
    scene.cycles.samples=old_samples
    scene.cycles.adaptive_threshold=threshold
    for ob in arch:
        ob.hide_render=False
    return image


def combine_linear(scene,arch,folder,samples,signature):
    path=constant_light(scene,arch,folder,samples,signature)
    fixed=bpy.data.images.load(str(path),check_existing=False)
    assert tuple(fixed.size)==(scene.render.resolution_x,scene.render.resolution_y)
    assert fixed.colorspace_settings.name=='Linear Rec.709'
    for ob in scene.objects:
        if ob.type=='LIGHT':
            ob.hide_render=ob not in arch
    for material in bpy.data.materials:
        if material.node_tree:
            for shader in material.node_tree.nodes:
                if shader.type=='BSDF_PRINCIPLED':
                    socket=shader.inputs['Emission Strength']
                    assert not socket.is_linked
                    socket.default_value=0.
                elif shader.type=='EMISSION':
                    raise ValueError('Unsupported emissive material: '+material.name)
    scene.world=None
    tree=bpy.data.node_groups.new('Atelier • linear light groups','CompositorNodeTree')
    scene.compositing_node_group=tree
    tree.interface.new_socket(name='Image',in_out='OUTPUT',socket_type='NodeSocketColor')
    moving=tree.nodes.new('CompositorNodeRLayers')
    slab=tree.nodes.new('CompositorNodeImage')
    slab.image=fixed
    add=tree.nodes.new('ShaderNodeMix')
    add.data_type='RGBA'
    add.blend_type='ADD'
    add.clamp_result=False
    add.inputs[0].default_value=1.
    output=tree.nodes.new('NodeGroupOutput')
    tree.links.new(slab.outputs['Image'],add.inputs[6])
    tree.links.new(moving.outputs['Image'],add.inputs[7])
    tree.links.new(add.outputs[2],output.inputs['Image'])
    scene.render.use_compositing=True
    bpy.context.view_layer.update()
    print('Static studio exposure',samples,'samples, 32-bit float,',path,flush=True)
