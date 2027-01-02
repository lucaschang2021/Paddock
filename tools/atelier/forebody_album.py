"""A local contact sheet. Only the photo index is written, never another JPEG."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json
import os
from urllib.parse import quote

from PIL import Image


FLEET = [
    ('W17','梅赛德斯','24ccba'), ('SF-26','法拉利','f13e38'),
    ('MCL40','迈凯伦','ff870f'), ('RB22','红牛','5878eb'),
    ('AMR26','阿斯顿马丁','2aa58d'), ('A526','阿尔派','f790c0'),
    ('FW48','威廉姆斯','4b9aec'), ('VCARB-03','小红牛','afbcff'),
    ('VF-26','哈斯','e3e3e7'), ('R26','奥迪','ee563b'), ('MAC-26','凯迪拉克','b6b9bd'),
]
VIEWS = [('front','迎面'), ('angle','赛道'), ('hero','棚拍'), ('side','正侧'),
         ('cockpit','座舱'), ('feature','细节'), ('survey','高机位'),
         ('mix1','试色 01'), ('mix2','试色 02'), ('mix3','试色 03')]
HERE = Path(__file__).resolve().parent
STILLS = HERE.parents[1]/'Paddock/Resources/Track/Stills'


def signature(file):
    with file.open('rb') as stream:
        return sha256(stream.read()).hexdigest()


def make(root, motion):
    assert root.resolve()==root and root.name=='Forebody' and root.is_dir()
    manifest=root/'Checks/Stills.json'
    note=json.loads(manifest.read_bytes())
    assert note['width']==1920 and signature(HERE/'forebody_media.py')==note['tool']
    records=note['assets']
    assert len(records)==len(FLEET)*len(VIEWS)==110
    assert (root/'Mobile.html').is_file()
    folder=quote(Path(os.path.relpath(STILLS,root)).as_posix()+'/')
    fleet={}
    for car,team,tint in FLEET:
        sizes=[]
        for view,_ in VIEWS:
            name=car+'-'+view+'.jpg'
            pic=STILLS/name
            entry=records[name]
            assert entry['view']==view and not pic.is_symlink()
            assert entry['mobile']==signature(pic) and entry['tool']==note['tool']
            with Image.open(pic) as f:
                assert f.format=='JPEG' and f.width==1920 and list(f.size)==entry['size']
                sizes.append(f.height)
                f.verify()
        fleet[car]=[team,'#'+tint,sizes]
    if motion:
        movies=json.loads((root/'Checks/Mobile.json').read_bytes())['assets']
        assert len(movies)==121 and all(movies[k]==v for k,v in records.items())
        for key in fleet:
            name=key+'-light.mp4'
            assert movies[name]['mobile']==signature(STILLS/name)
            assert movies[name]['frames']==141
    book = root/'SideMarks.html'
    guide = book.read_text(encoding='utf8') if book.is_file() else ''
    marks = 'content="Paddock / Registration"' in guide and all(
        f'"code": "{key}"' in guide for key in fleet)
    payload=dict(folder=folder,views=VIEWS,fleet=fleet,lights=motion,marks=marks,source=signature(manifest))
    raw=json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    assert '<' not in raw and '>' not in raw
    return (HERE/'forebody-album.html.in').read_text(encoding='utf8').replace('@@ALBUM@@',raw).encode('utf8')


def album(root,motion,check):
    content=make(root,motion)
    target=root/'Photos.html'
    assert len(content)<60000 and not target.is_symlink()
    if not check:
        if target.exists():
            assert b'name="generator" content="Paddock Stills"' in target.read_bytes()[:400]
        temp=target.with_suffix('.html.pending')
        assert not temp.exists() and not temp.is_symlink()
        try:
            with temp.open('xb') as f:
                f.write(content)
            assert temp.read_bytes()==content
            temp.replace(target)
        finally:
            if temp.is_file() and not temp.is_symlink():
                temp.unlink()
    assert target.read_bytes()==content
    print('110 photos',11 if motion else 0,'clips',target,len(content),'bytes')


if __name__=='__main__':
    p=ArgumentParser()
    p.add_argument('forebody',type=Path)
    p.add_argument('--motion',action='store_true')
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    assert __debug__
    album(args.forebody.resolve(),args.motion,args.check)
