"""Long telephoto response for the Sakhir tracking camera.

The two Gaussian lobes describe slight optical spread at the sensor and
low energy forward scatter in the air. All blurs are applied to linear
radiance, before AgX highlight rolloff. The lens has one transfer function
for the whole frame. No holdout mattes or masks come from photographs.
"""


def optics(scene,team):
    tree=scene.compositing_node_group
    dest=next(n for n in tree.nodes if n.type=='GROUP_OUTPUT')
    source=dest.inputs['Image'].links[0].from_socket
    scale=scene.render.resolution_x/1200.

    def add(kind,x,y,tag):
        n=tree.nodes.new(kind)
        n.location=(x,y)
        n.label=tag
        return n

    def mix(a,b,share,x,label):
        n=add('ShaderNodeMix',x,120,label)
        n.data_type='RGBA'
        n.inputs[0].default_value=share
        tree.links.new(a,n.inputs[6])
        if isinstance(b,tuple):n.inputs[7].default_value=b
        else:tree.links.new(b,n.inputs[7])
        return n.outputs[2]

    def blur(x,width,height):
        n=add('CompositorNodeBlur',x,-260,'Optical spread')
        n.inputs['Size'].default_value=(width*scale,height*scale)
        tree.links.new(source,n.inputs['Image'])
        return n.outputs[0]

    # A short exposure retains a small directional error in panning.
    image=mix(source,blur(287,2.27,1.63),.429,536,'Long lens')
    image=mix(image,blur(602,17.3,16.1),.0195,843,'Forward scatter')
    # At small grazing angles the light in the atmospheric path takes
    # its colour from the wall and kerb. These are linear estimates.
    bias={'mercedes':(.867,.824,1.12),'audi':(1.,.874,.975),
          'williams':(1.,.718,.461),'haas':(1.,.886,1.13),
          'redbull':(.998,.783,.88),'aston_martin':(.945,.744,1.02)}
    density={'rb':.0041,'haas':.0034,'redbull':.0064,'mercedes':.0051,'audi':.0069,
             'williams':.0037,'alpine':.0061,'aston_martin':.0052,'mclaren':.0062,
             'cadillac':.0059,'ferrari':.0053}[team]
    colour=bias.get(team,(.854,.961,1.14))
    gain=2.**(-scene.view_settings.exposure)
    image=mix(image,tuple(v*gain for v in colour)+(1.,),density,1083,'Path radiance')
    dest.location=(1367,120)
    tree.links.new(image,dest.inputs['Image'])
