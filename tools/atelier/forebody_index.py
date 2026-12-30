"""Verified file bindings shared by the capture, encoder and audit."""
import json
from hashlib import sha256

read=lambda p:json.loads(p.read_bytes())
digest=lambda p:sha256(p.read_bytes()).hexdigest()

def signals(root,code):
    files=root/'Checks'
    record=read(files/(code+'-Display.json'))
    assert record['sha256']==digest(root/record['file']) and record['binary']==digest(root/record['buffer'])
    assert (root/record['original']).stem==code
    record['installed']=record['sha256']
    approval=files/(code+'-Front-Ready.json')
    if approval.is_file():
        locked=read(approval)
        assert locked['parent']==record['sha256']
        for name,sha in locked['files'].items():
            assert name in (code+'-Front'+ext for ext in ('.gltf','.step','.blend'))
            assert sha==digest(root/name)
        assert set(locked['files'])=={code+'-Front'+ext for ext in ('.gltf','.step','.blend')}
        meta=files/(code+'-Front.json')
        assert locked['manifest']==digest(meta)
        rev=read(meta)['display']
        assert rev['parent']==record['sha256'] and locked['files'][rev['file']]==rev['sha256']
        record['front']=locked
        record['installed']=rev['sha256']
    elif code=='MCL40':
        rev=read(files/'MCL40-Nose.json')['display']
        assert rev['parent']==record['sha256'] and rev['sha256']==digest(root/rev['file'])
        record['installed']=rev['sha256']
    return record

def lens_file(root,code):
    fresh=(root/'Checks'/(code+'-Front-Ready.json')).is_file()
    edition=code+('-Front-Scene' if fresh else '-Nose-Scene'if code=='MCL40'else '-Finish')
    deck=read(root/'Checks'/(edition+'.json'))
    assert deck['sha256']==digest(root/deck['file'])
    if fresh:
        spec=signals(root,code)
        assert spec['front']['files'][deck['file']]==deck['sha256']
        assert deck['sources'][code+'-Front.gltf']==spec['installed']
        assert deck['sources'][code+'-Finish.blend']==read(root/'Checks'/(code+'-Finish.json'))['sha256']
    elif code=='MCL40':
        spec=signals(root,code)
        assert deck['sources']['MCL40-Nose.gltf']==spec['installed']
        assert deck['sources']['MCL40-Finish.blend']==read(root/'Checks'/'MCL40-Finish.json')['sha256']
    return deck
