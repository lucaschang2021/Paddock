"""Open-sky return lights in an outdoor oblique view. Blender only.

The light directions are inferred from the vehicle normals, not from an
image. Each area light is in the world, casts shadows and is visible to
both diffuse and glossy rays. The parameter table contains no textures.
"""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
if str(HERE) not in sys.path:sys.path.insert(0,str(HERE))

from photography import fixture


RETURNS={
  "mercedes": {
    "view": "AgX",
    "target": [
      -2.2193,
      0.0093,
      0.4315
    ],
    "axis": [
      0.848,
      -0.1524,
      0.5076
    ],
    "power": {
      "Concrete return": 1.42538,
      "Overcast": 0.41593,
      "Paddock fill": 0.18,
      "Upper shoulder": 0.97776,
      "Pit opening": 0.18,
      "Pit wall return": 0.18558,
      "Canopy opening": 1.75949,
      "Canopy edge": 0,
      "Near rail": 0,
      "Far rail": 0,
      "World": 0.18
    },
    "filters": {
      "Concrete return": [
        1.08644,
        1.14083,
        0.83428
      ],
      "Overcast": [
        0.73137,
        1.13702,
        1.26764
      ],
      "Paddock fill": [
        0.76919,
        1.00841,
        1.32203
      ],
      "Upper shoulder": [
        0.99913,
        0.99997,
        1.00075
      ],
      "Pit opening": [
        0.76919,
        1.00841,
        1.32203
      ],
      "Pit wall return": [
        1.14261,
        1.01179,
        0.87007
      ],
      "Canopy opening": [
        0.73137,
        1.13702,
        1.26764
      ],
      "Canopy edge": [
        0.99913,
        0.99997,
        1.00075
      ],
      "Near rail": [
        0.99913,
        0.99997,
        1.00075
      ],
      "Far rail": [
        0.99913,
        0.99997,
        1.00075
      ]
    }
  },
  "ferrari": {
    "view": "AgX",
    "target": [
      -2.0578,
      -0.0058,
      0.4842
    ],
    "axis": [
      0.7217,
      0.3347,
      0.6059
    ],
    "power": {
      "Concrete return": 1.51709,
      "Late sun": 0.18,
      "Grandstand bounce": 1.08234,
      "Canopy opening": 0,
      "Canopy edge": 0,
      "Near rail": 3.1,
      "Far rail": 0.71971,
      "World": 0.57788
    },
    "filters": {
      "Concrete return": [
        1.04984,
        0.95721,
        0.98582
      ],
      "Late sun": [
        0.96045,
        0.99758,
        1.04328
      ],
      "Grandstand bounce": [
        1.04984,
        0.95721,
        0.98582
      ],
      "Canopy opening": [
        1.01963,
        0.95476,
        1.01634
      ],
      "Canopy edge": [
        1.26576,
        1.00947,
        0.81654
      ],
      "Near rail": [
        1.26576,
        1.00947,
        0.81654
      ],
      "Far rail": [
        1.26576,
        1.00947,
        0.81654
      ]
    }
  },
  "mclaren": {
    "view": "AgX",
    "target": [
      -1.7904,
      -0.0163,
      0.5644
    ],
    "axis": [
      0.5287,
      0.7532,
      0.3913
    ],
    "power": {
      "Concrete return": 0.18,
      "Overcast": 0.81534,
      "Paddock fill": 1.39602,
      "Grandstand bounce": 0.18029,
      "Bay": 1.27721,
      "Canopy opening": 0.84902,
      "Canopy edge": 0,
      "Near rail": 1.10908,
      "Far rail": 0,
      "World": 0.46605
    },
    "filters": {
      "Concrete return": [
        0.9828,
        1.13039,
        0.92659
      ],
      "Overcast": [
        1.1339,
        1.12081,
        0.7953
      ],
      "Paddock fill": [
        1.19234,
        0.9944,
        0.82932
      ],
      "Grandstand bounce": [
        0.9828,
        1.13039,
        0.92659
      ],
      "Canopy opening": [
        1.1339,
        1.12081,
        0.7953
      ],
      "Canopy edge": [
        0.95734,
        0.99826,
        1.03821
      ],
      "Near rail": [
        0.95734,
        0.99826,
        1.03821
      ],
      "Far rail": [
        0.95734,
        0.99826,
        1.03821
      ]
    }
  },
  "redbull": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.2756,
      -0.0048,
      0.4302
    ],
    "axis": [
      0.8062,
      0.138,
      0.5753
    ],
    "power": {
      "Concrete return": 1.82469,
      "Late sun": 0.26982,
      "Upper shoulder": 1.1646,
      "Grandstand bounce": 0.64821,
      "Canopy opening": 0.02016,
      "Canopy edge": 0.05483,
      "Near rail": 0.75793,
      "Far rail": 0.78333,
      "World": 0.52276
    },
    "filters": {
      "Concrete return": [
        1.02076,
        1.16502,
        0.87266
      ],
      "Late sun": [
        1.02858,
        1.00169,
        0.97084
      ],
      "Upper shoulder": [
        1.26405,
        1.00942,
        0.81749
      ],
      "Grandstand bounce": [
        1.02076,
        1.16502,
        0.87266
      ],
      "Canopy opening": [
        1.12164,
        1.1502,
        0.78813
      ],
      "Canopy edge": [
        1.26405,
        1.00942,
        0.81749
      ],
      "Near rail": [
        1.26405,
        1.00942,
        0.81749
      ],
      "Far rail": [
        1.26405,
        1.00942,
        0.81749
      ]
    }
  },
  "aston_martin": {
    "view": "AgX",
    "target": [
      -2.3668,
      -0.0076,
      0.4312
    ],
    "axis": [
      0.8067,
      0.0894,
      0.5841
    ],
    "power": {
      "Concrete return": 1.789,
      "Late sun": 0.19451,
      "Upper shoulder": 1.25779,
      "Grandstand bounce": 0.47341,
      "Canopy opening": 0.02605,
      "Canopy edge": 0.00022,
      "Near rail": 0.00011,
      "Far rail": 0.00671,
      "World": 0.74787
    },
    "filters": {
      "Concrete return": [
        0.85859,
        1.08062,
        1.09419
      ],
      "Late sun": [
        0.99464,
        0.99968,
        1.00566
      ],
      "Upper shoulder": [
        0.80186,
        0.99121,
        1.20913
      ],
      "Grandstand bounce": [
        0.85859,
        1.08062,
        1.09419
      ],
      "Canopy opening": [
        0.7189,
        1.10193,
        1.32474
      ],
      "Canopy edge": [
        0.80186,
        0.99121,
        1.20913
      ],
      "Near rail": [
        0.80186,
        0.99121,
        1.20913
      ],
      "Far rail": [
        0.80186,
        0.99121,
        1.20913
      ]
    }
  },
  "alpine": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.1303,
      -0.0149,
      0.4108
    ],
    "axis": [
      0.8313,
      0.2158,
      0.5123
    ],
    "power": {
      "Concrete return": 1.30572,
      "Overcast": 2.85,
      "Intermittent sun": 0.59007,
      "Canopy opening": 0,
      "Canopy edge": 0,
      "Near rail": 0,
      "Far rail": 3.1,
      "World": 0.28863
    },
    "filters": {
      "Concrete return": [
        1.19441,
        1.18123,
        0.74065
      ],
      "Overcast": [
        0.76815,
        1.16419,
        1.17895
      ],
      "Intermittent sun": [
        0.87661,
        0.99213,
        1.1483
      ],
      "Canopy opening": [
        0.76815,
        1.16419,
        1.17895
      ],
      "Canopy edge": [
        0.79004,
        0.99062,
        1.22468
      ],
      "Near rail": [
        0.79004,
        0.99062,
        1.22468
      ],
      "Far rail": [
        0.79004,
        0.99062,
        1.22468
      ]
    }
  },
  "williams": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.1298,
      0.0093,
      0.4649
    ],
    "axis": [
      0.7943,
      -0.1171,
      0.5961
    ],
    "power": {
      "Concrete return": 1.16383,
      "Overcast": 0.77964,
      "Paddock fill": 0.47072,
      "Grandstand bounce": 1.72829,
      "Canopy opening": 0,
      "Canopy edge": 0.99273,
      "Near rail": 0.23028,
      "Far rail": 0.03584,
      "World": 0.68706
    },
    "filters": {
      "Concrete return": [
        1.11117,
        1.17374,
        0.79867
      ],
      "Overcast": [
        0.95465,
        1.15614,
        0.93557
      ],
      "Paddock fill": [
        1.01483,
        0.99953,
        0.98446
      ],
      "Grandstand bounce": [
        1.11117,
        1.17374,
        0.79867
      ],
      "Canopy opening": [
        0.95465,
        1.15614,
        0.93557
      ],
      "Canopy edge": [
        0.79005,
        0.99062,
        1.22467
      ],
      "Near rail": [
        0.79005,
        0.99062,
        1.22467
      ],
      "Far rail": [
        0.79005,
        0.99062,
        1.22467
      ]
    }
  },
  "rb": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.2345,
      -0.0057,
      0.4487
    ],
    "axis": [
      0.8519,
      0.0842,
      0.5169
    ],
    "power": {
      "Concrete return": 0.29424,
      "Late sun": 1.0089,
      "Grandstand bounce": 2.68742,
      "Canopy opening": 0.01079,
      "Canopy edge": 0,
      "Near rail": 0,
      "Far rail": 0,
      "World": 0.18
    },
    "filters": {
      "Concrete return": [
        1.01029,
        1.16397,
        0.88209
      ],
      "Late sun": [
        1.1205,
        1.00685,
        0.8874
      ],
      "Grandstand bounce": [
        1.01029,
        1.16397,
        0.88209
      ],
      "Canopy opening": [
        1.12163,
        1.15021,
        0.78813
      ]
    }
  },
  "haas": {
    "view": "AgX",
    "target": [
      -2.2114,
      0.0163,
      0.4532
    ],
    "axis": [
      0.8766,
      -0.1539,
      0.456
    ],
    "power": {
      "Concrete return": 1.2911,
      "Overcast": 2.53948,
      "Paddock fill": 0.66092,
      "Rain": 0.59658,
      "Rear rain lamp": 0.96621,
      "Canopy opening": 0.14275,
      "Canopy edge": 0.90452,
      "Near rail": 0.20506,
      "Far rail": 0.97529,
      "World": 0.18
    },
    "filters": {
      "Concrete return": [
        0.9702,
        0.95339,
        1.06808
      ],
      "Overcast": [
        0.81808,
        0.96418,
        1.28177
      ],
      "Paddock fill": [
        0.80328,
        1.00702,
        1.26242
      ],
      "Canopy opening": [
        0.81808,
        0.96418,
        1.28177
      ],
      "Canopy edge": [
        1.26576,
        1.00947,
        0.81654
      ],
      "Near rail": [
        1.26576,
        1.00947,
        0.81654
      ],
      "Far rail": [
        1.26576,
        1.00947,
        0.81654
      ]
    }
  },
  "audi": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.1912,
      0.011,
      0.4874
    ],
    "axis": [
      0.8157,
      -0.2921,
      0.4993
    ],
    "power": {
      "Concrete return": 4.53,
      "Paddock fill": 3.02,
      "Late sun": 1.397,
      "Upper shoulder": 0.238,
      "Long skyline": 0.00057,
      "Canopy opening": 0,
      "Canopy edge": 0,
      "Near rail": 0.238,
      "Far rail": 0.0043,
      "World": 0.134,
      "Parapet": 0.053,
      "Distant haze": 1,
      "Stand glint": 0.035
    },
    "filters": {
      "Concrete return": [
        0.925926,
        0.939655,
        1
      ],
      "Paddock fill": [
        1.00224,
        0.99993,
        0.99763
      ],
      "Late sun": [
        0.8859,
        0.99276,
        1.13565
      ],
      "Upper shoulder": [
        0.88911,
        0.99531,
        1.10637
      ],
      "Long skyline": [
        0.88911,
        0.99531,
        1.10637
      ],
      "Canopy opening": [
        0.96466,
        1.09518,
        0.96636
      ],
      "Canopy edge": [
        0.88911,
        0.99531,
        1.10637
      ],
      "Near rail": [
        0.88911,
        0.99531,
        1.10637
      ],
      "Far rail": [
        0.88911,
        0.99531,
        1.10637
      ]
    },
    "parapet": {
      "centre": [
        3.835,
        0.85,
        5.32
      ],
      "along": [
        3.115,
        -1.411,
        -1.648
      ],
      "size": [
        5.48,
        0.121
      ]
    },
    "sun": [
      1.32,
      7.9,
      3.46
    ],
    "skylight": {
      "centre": [
        81.7,
        -20,
        24.4
      ],
      "target": [
        81.7,
        -20,
        0
      ],
      "size": [
        147.7,
        47
      ],
      "power": 187000,
      "colour": [
        0.894,
        0.965,
        1
      ],
      "along": [
        1,
        -0.269,
        0
      ],
      "spread": 0.662
    }
  },
  "cadillac": {
    "view": "Khronos PBR Neutral",
    "target": [
      -2.176,
      0.0078,
      0.4915
    ],
    "axis": [
      0.8508,
      -0.2215,
      0.4765
    ],
    "power": {
      "Concrete return": 0.89039,
      "Late sun": 0.18,
      "Upper shoulder": 0.2841,
      "Grandstand bounce": 2.6902,
      "Canopy opening": 0,
      "Canopy edge": 0.25016,
      "Near rail": 0.00003,
      "Far rail": 0,
      "World": 0.49727
    },
    "filters": {
      "Concrete return": [
        1.00923,
        1.0387,
        0.96286
      ],
      "Late sun": [
        0.89258,
        0.99321,
        1.12673
      ],
      "Upper shoulder": [
        0.91176,
        0.99631,
        1.08268
      ],
      "Grandstand bounce": [
        1.00923,
        1.0387,
        0.96286
      ],
      "Canopy opening": [
        0.95546,
        1.0375,
        1.02011
      ],
      "Canopy edge": [
        0.91176,
        0.99631,
        1.08268
      ],
      "Near rail": [
        0.91176,
        0.99631,
        1.08268
      ],
      "Far rail": [
        0.91176,
        0.99631,
        1.08268
      ]
    }
  }
}


def add_apertures(axis,centre):
    # Approximate a luminous patch of sky and the bright lip of a canopy.
    # A narrow companion strip is off-axis so it traces the shoulder of
    # the nose even if its centre is facing an overcast patch.
    point=Vector(centre)
    direction=Vector(axis).normalized()
    horizontal=Vector((-direction.y,direction.x,0.)).normalized()
    up=direction.cross(horizontal).normalized()
    ledge=(direction+.155*up+.157*horizontal).normalized()
    fixture('Canopy opening',point+9.5*direction,point,(7.32,3.24),1970.,
            (.825,.934,1.),along=tuple(horizontal))
    fixture('Canopy edge',point+8.7*ledge,point,(5.24,.73),490.,
            (1.,.949,.867),along=tuple(horizontal))
    # Two long, narrow breaks either side of the sky opening. Their
    # reflections follow the convex shoulders and do not wash the whole
    # deck. The same physically placed fixtures can appear in the halo,
    # tyres, carbon skins, or asphalt.
    for sign,label in [(-1.,'Near rail'),(1.,'Far rail')]:
        rail=(direction+.48*sign*horizontal+.06*up).normalized()
        rail.z=max(rail.z,.12)
        rail.normalize()
        tangent=Vector((1.,0.,.15))
        if abs(tangent.normalized().dot(rail))>.97:tangent=up
        fixture(label,point+8.54*rail,point,(5.85,.32),487.,
                (.907,.967,1.),along=tuple(tangent))


def fixture_readback(scene):
    """Packed Blender lamps only. Inactive light data blocks are ignored."""
    row={}
    for ob in scene.objects:
        if ob.type!='LIGHT':continue
        lamp=ob.data
        # Rounded watts and components survive a packed file reopen.
        row[ob.name]=dict(type=lamp.type,energy=round(float(lamp.energy),4),
                          rgb=[round(float(v),5) for v in lamp.color])
    bg=scene.world.node_tree.nodes['Background']
    return dict(source=row,ambient=round(float(bg.inputs['Strength'].default_value),6))


def response(scene,view):
    if view=='AgX':
        scene.view_settings.view_transform='AgX'
        scene.view_settings.look='AgX - Medium High Contrast'
    elif view=='Khronos PBR Neutral':
        scene.view_settings.view_transform=view
        scene.view_settings.look='None'
    else:
        raise ValueError('Unsupported track camera '+view)


def illuminate(scene,correction):
    if not correction:return
    response(scene,correction['view'])
    add_apertures(correction['axis'],correction['target'])
    if 'parapet' in correction:
        # The narrow bright edge of the canopy reflects in the shoulder.
        # Centre and span are estimated from the normal field on the
        # leading and trailing portions of the loaded nose at 8 m range.
        # This is a world-space light and remains visible to all materials.
        p=correction['parapet']
        fixture('Parapet',p['centre'],correction['target'],p['size'],535.,
                (.938,.964,1.),along=p['along'])
    if 'skylight' in correction:
        # The open area of sky lights the distant stretch of tarmac.
        # Limit spread to avoid grazing spill on the rear wing lettering.
        q=correction['skylight']
        lamp=fixture('Distant haze',q['centre'],q['target'],q['size'],q['power'],
                     q['colour'],along=q['along'])
        lamp.data.spread=q['spread']
        fixture('Stand glint',(5.93,3.67,1.72),(-1.,.82,.43),(.209,2.93),530.,
                (.788,.884,1.),along=(0.,1.,0.))
    seen=set()
    for item in scene.objects:
        if item.type!='LIGHT':continue
        group=item.name.split(' • ')[0].split('.')[0]
        seen.add(group)
        if group=='Late sun' and 'sun' in correction:
            item.location=correction['sun']
            item.rotation_euler=(Vector((.2,0.,.33))-item.location).to_track_quat('-Z','Y').to_euler()
        power=correction['power'][group]
        filt=correction['filters'].get(group,(1.,1.,1.))
        rgb=[channel*factor for channel,factor in zip(item.data.color,filt)]
        normalise=max(max(rgb),1.)
        item.data.color=tuple(k/normalise for k in rgb)
        item.data.energy*=power*normalise
    if seen|{'World'}!=set(correction['power']):raise ValueError('Regroup the outdoor lights')
    bg=scene.world.node_tree.nodes['Background']
    bg.inputs['Strength'].default_value*=correction['power']['World']
    scene['Outdoor returns']=json.dumps(correction,sort_keys=True)


if __name__=='__main__':
    from track_studio import setup,arguments,digest
    from light_basis import record
    import track_weather
    # Isolate trials from published settings and from the original light fit.
    path=Path(sys.argv.pop(sys.argv.index('--study')+1))
    sys.argv.remove('--study')
    measure='--measure' in sys.argv
    if measure:sys.argv.remove('--measure')
    trial=None
    if '--fixture-test' in sys.argv:
        trial=Path(sys.argv.pop(sys.argv.index('--fixture-test')+1))
        sys.argv.remove('--fixture-test')
    initial='--initial' in sys.argv
    if initial:sys.argv.remove('--initial')
    if initial and measure:raise ValueError('Select a single exposure')
    neutral='--neutral' in sys.argv
    if neutral:sys.argv.remove('--neutral')
    opts=arguments()
    if len(opts.cars)!=1 or opts.views!=['angle'] or opts.save:raise ValueError('One test shot only')
    code=opts.cars[0]
    opts.basis=True
    scene=setup(opts,code,'angle')
    team=scene['Atelier team']
    track_weather.balance(scene,team)
    if neutral:response(scene,'Khronos PBR Neutral')
    if measure:
        data=json.loads((path/'reflected.json').read_bytes())[team]
        if data['model']!=scene['Source model SHA-256']:raise ValueError(code)
        add_apertures(data['axis'],data['target'])
        record(opts,'Road',scene)
    else:
        if initial:
            data=dict(model=scene['Source model SHA-256'],correction=None)
        else:
            data=json.loads((trial or path/(code+'-horizon.json')).read_bytes())
            if data['model']!=scene['Source model SHA-256']:raise ValueError(code)
            illuminate(scene,data['correction'])
            from track_shutter import track,check
            from track_studio import CARS
            track(scene,CARS[code])
            data['motion']=check(scene,CARS[code])
        png=opts.out/(code+'-angle.png')
        scene.render.filepath=str(png)
        bpy.ops.render.render(write_still=True)
        meta=dict(code=code,team=team,samples=opts.samples,glb=data['model'],png=digest(png),
                  width=opts.width,motion=data.get('motion'),settings=data['correction'],view=scene.view_settings.view_transform)
        png.with_suffix('.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf8')
