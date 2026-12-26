"""Frame and scene conventions shared by Blender, the player and validation."""
from comparison import KEYS
from grid import GRID

FPS=30
COUNT=141


def station(frame):
    assert 0<=frame<COUNT
    return (frame-70)/20.


def cases(root,track=False):
    for car in GRID:
        stem=car.code.replace(' ','-')
        lens='hero' if track else 'feature'
        yield stem,root/'Studio'/(stem+'-'+lens+'.blend')
    if track:return
    for key in KEYS:
        yield key,root/'Studio'/'Finishes'/key/'W17-paint.blend'


def original_capture(archive,name,parameters):
    """Recognise only an exact match to a retained capture manifest."""
    from hashlib import sha256
    import json
    entries=json.loads(archive.read_bytes())
    matches=[x for x in entries if x['name']==name]
    if len(matches)!=1:raise ValueError('Missing or ambiguous capture '+name)
    item=matches[0]
    if (item['frames']!=COUNT or item['parameters']!=json.loads(parameters)
            or item['constant']['capture']!=sha256(parameters.encode()).hexdigest()):
        raise ValueError('Different camera, lights or capture settings for '+name)
    return item['encoded']
