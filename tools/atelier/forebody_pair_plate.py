"""Read the two registered views and dispose of verified sources only."""
from pathlib import Path

from PIL import Image
from forebody_joint_plate import sha, get, publish, write_json, remove_sources
from forebody_match_photos import plates


def pairs(work,code,prefix,keys,publish_final,measure=None):
    profile = work/'profile'
    author = Path(__file__).resolve().parent
    refs = plates(work,code,pixels=False)
    proofs,frames,notes,report = {},{},{},{}
    signature = None
    for key in keys:
        source = refs[key]
        with Image.open(work.parent/'shared/reference'/source['photo']) as f:
            im = f.convert('RGB').crop(source['rect'])
        proofs[key] = [im]
        samples = [measure(key,im,True)] if measure else []
        for i in range(2):
            file = profile/f'{prefix}-{key}-{i}.png'
            note = file.with_suffix('.json')
            data = get(note)
            assert not note.is_symlink() and not file.is_symlink()
            assert sha(file) == data['sha256']
            frames[file.name] = data['sha256']
            notes[note.name] = sha(note)
            cfg = data['signature']
            assert cfg['iteration']==i and cfg['key']==key and cfg['code']==code
            assert {k:v for k,v in cfg['info'].items() if k!='png'} == source
            assert all(sha(author/name)==h for name,h in cfg['sources']['authors'].items())
            if signature is None:
                signature = cfg['sources']
            assert signature == cfg['sources']
            if i:
                assert all(cfg[k]==stock[k] for k in ('rig','mesh','mode','slot','info','sources'))
            else:
                stock = cfg
            if publish_final:
                assert cfg['mode']=='print' and cfg['rig']['samples']>=96
            with Image.open(file) as f:
                layer = f.convert('RGB')
            assert list(layer.size)==[cfg['rig'][k] for k in ('width','height')]
            assert layer.width*im.height==layer.height*im.width
            proofs[key].append(layer)
            if measure:
                samples.append(measure(key,layer,False))
        report[key] = dict(samples=samples,rig=stock['rig'],info=source,mesh=stock['mesh'],
                           before=stock['material'],after=cfg['material'])
    return proofs,frames,notes,report,signature


def deliver(work,name,code,chart,sheet,cells,frames,notes,report,sources):
    profile = work/'profile'
    target = work/'audit'/(name+'.webp')
    receipt = work/'checks'/(name+'.json')
    assert not target.exists() and not receipt.exists()
    book = dict(code=code,file=target.name,cells=cells,shots=report,frames=frames,
                sources=sources,chart=sha(Path(chart)),packing=sha(Path(__file__)),dimensions=list(sheet.size))
    book['sha256'] = publish(target,sheet)
    write_json(receipt,book)
    assert get(receipt)['sha256']==sha(target)
    assert all(sha(profile/p)==h and not (profile/p).is_symlink() for p,h in notes.items())
    remove_sources(profile,frames)
    for p in notes:
        (profile/p).unlink()
