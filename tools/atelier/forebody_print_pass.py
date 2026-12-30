"""Rebuild the small, independently replaceable device livery sheets.

Only the selected staging directory is writable. Existing stage files
are required to match the last issued receipt. The active installation
and the editable photography library are never modified here.
"""
from pathlib import Path
from hashlib import sha256
from argparse import ArgumentParser
import io,json
import numpy as np
from PIL import Image
from track_marks import plate,tyre,check,PRINTED,CATALOGUE
from grid import GRID
from edition import TRACK
from forebody_rail_grid import plates,CODES,rail_source
from forebody_brow_art import POCKET,GAP,CELL,WIDTH,FRONT,SIDE,DISTAL,DIE,POST,post_box,post_mask,post_ids,DRIVER,DRIVER_TILE
from forebody_brow_grid import brow_source,finish_source

HERE=Path(__file__).resolve().parent


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def inputs():
    src=('track_marks.py','forebody_marks.py','nose_print.py','flanks.py','forebody_script_line.py','CadillacLine.png',
         'wing_print.py','press.py','print_frame.py','forebody_rail_grid.py',
         'forebody_bridge_art.py','forebody_bridge.json','forebody_wake.py',
         'forebody_brow_grid.py','forebody_brow_art.py','forebody_brow_lacquer.py','BrowPrint.png',
         'NosePrint.png','CrestPrint.png','FalconPrint.png','ForebodyPrint.png','CircuitPrint.png','BridgePrint.png',
         'impressions.json','BahrainPrint.png','bahrain_print.py','forebody_print_pass.py')
    return {k:sha(HERE/k)for k in src}


def frame(c,code,rubber,stock):
    PRINTED.clear()
    PRINTED.update(('pirelli','pzero'))
    picture=plate(c,rubber)
    assert picture.size==(4096,3072) and picture.mode=='RGBA'
    # No decal may compromise the tyre's separate coverage channel.
    with Image.open(stock)as before:
        assert before.size==picture.size and before.mode==picture.mode
        a=np.asarray(before)
        b=np.asarray(picture)
        assert np.array_equal(a[:,:,3],b[:,:,3])
        delta=(a!=b).any(2)
        n=int(delta.sum())
        assert 250<n<.12*delta.size,(code,n)
    details={}
    for name,location,tint,reverse,(x,y,w,h),dy in plates(code):
        window=picture.crop((round(x),round(y+dy),round(x+w),round(y+dy+h)))
        mask=np.asarray(window)
        assert np.array_equal(mask[:,:,0],mask[:,:,1])and np.array_equal(mask[:,:,0],mask[:,:,2])
        pixels=int(np.count_nonzero(mask[:,:,0]>126))
        assert 60<pixels<.94*h*w,(name,pixels)
        assert name in PRINTED or name=='sainz'
        details[name]=dict(position=list(location),inside=reverse,pixels=pixels)
    x,y,w,h=POCKET
    ink=b[y:y+h,x:x+w,:3]
    coverage=b[y+GAP:y+GAP+h,x:x+w,:3]
    assert (coverage==coverage[:,:,:1]).all()
    assert (ink<=coverage).all() and not np.any(b[y:y+GAP+h,x:x+w,3]!=255)
    count=int(np.count_nonzero(coverage[:,:,0]>0))
    assert (count>80)==(code in FRONT or code in DISTAL)
    if code not in FRONT and code not in DISTAL:assert count==0
    with Image.open(DIE)as master:
        top=CELL*CODES.index(code)
        row=master.crop((0,top,WIDTH,top+234)).resize((w,h),Image.Resampling.LANCZOS)
        assert np.array_equal(np.asarray(row.getchannel('A')),coverage[:,:,0])
    for tag in post_ids(code):
        # A post can be visible on one side while its letters disappear
        # on the reverse face. The Blender and Track masks must coincide.
        i,j,p,q=post_box(tag)
        X,Y,_,_=POST[tag][5]
        with Image.open(DIE)as master:
            stamp=master.crop((i,j,i+p,j+q)).getchannel('A')
        assert np.array_equal(np.asarray(stamp),np.asarray(post_mask(picture.crop((X,Y,X+p,Y+q)))))
    if code=='AMR26':
        X,Y,W,H=DRIVER_TILE
        i,j,p,q=DRIVER
        with Image.open(DIE)as master:
            upper=np.asarray(master.crop((i,j,i+p,j+q)).getchannel('A'))
        assert np.array_equal(upper,b[Y:Y+H,X:X+W,1])
        assert np.count_nonzero(upper>125)>2000
        PRINTED.update(('aston','aramco','valvoline','valvolineicon','cognizant','boss'))
    # The lateral and frontal films may use different lockups from the
    # old sheet. Keep the complete provenance of each projected die.
    for entries in (FRONT,SIDE,DISTAL):
        if code in entries and entries[code][0]!='stripes':PRINTED.add(entries[code][0])
    if code=='W17':PRINTED.update(('crowdword','falcon'))
    if code=='FW48':PRINTED.add('atlword')
    assert PRINTED.issubset(CATALOGUE)
    def coordinates(rows):
        return list(rows[code])if code in rows else None
    brow=dict(front=coordinates(FRONT),side=coordinates(SIDE),distal=coordinates(DISTAL),heel=json.loads(json.dumps([POST[k]for k in post_ids(code)])),pixels=count)
    buffer=io.BytesIO()
    picture.save(buffer,format='PNG',compress_level=6)
    payload=buffer.getvalue()
    with Image.open(io.BytesIO(payload))as sample:
        assert np.array_equal(np.asarray(sample),b)
    return payload,dict(baseline=sha(stock),file=sha256(payload).hexdigest(),
                        changed=n,rail=details,brow=brow,sources=sorted(PRINTED))


def run(loc,installed):
    assert __debug__ and TRACK and tuple(c.code.replace(' ','-')for c in GRID)==CODES
    glsl=(HERE/'track.glsl').read_text(encoding='utf8')
    assert all(glsl.count(f())==1 for f in (rail_source,brow_source,finish_source))
    stage=loc/'pack'
    note=loc/'checks'/'DrivePigments.json'
    assert stage.is_dir()and not stage.is_symlink()and stage!=installed
    assert stage.resolve().parent==loc and note.parent.resolve().parent==loc
    assert not note.is_symlink() and not note.with_suffix('.pending').exists()
    count=check()
    prior=read(note)if note.is_file()else dict(cars={})
    active=prior['cars'].copy()
    sources=inputs()
    # On a resumed pass the full set is redrawn from the canonical
    # artwork. A previous stage is only an input guard, never a cache hit.
    if 'pending'in prior:assert set(prior['pending'])==set(sources)
    rubber=tyre()
    def write(row):
        tmp=note.with_suffix('.pending')
        with tmp.open('x',encoding='utf8')as out:
            json.dump(row,out,indent=1,allow_nan=False)
        assert read(tmp)==row and not note.is_symlink()
        tmp.replace(note)
    for code,car in zip(CODES,GRID,strict=True):
        path=stage/(code+'.png')
        stock=installed/path.name
        old=active.get(code,{})
        assert not path.is_symlink()and stock.is_file()and not stock.is_symlink()
        if old:assert sha(stock)==old['baseline']
        if path.exists():assert sha(path)==old['file']
        payload,record=frame(car,code,rubber,stock)
        assert json.loads(json.dumps(record,allow_nan=False))==record
        replace=record['file']!=old.get('file')or not path.exists()
        if replace:
            tmp=path.with_suffix('.pending')
            with tmp.open('xb')as out:out.write(payload)
            assert sha(tmp)==record['file']
            if path.exists():assert sha(path)==old['file']and path.stat().st_nlink==1
            tmp.replace(path)
        assert sha(path)==record['file']and sha(stock)==record['baseline']
        active[code]=record
        # Keep the previous validated receipt live during a provenance-
        # only check. An interrupted redraw needs a checkpoint only when
        # the actual bytes on disk have changed.
        if replace:write(dict(cars=active,pending=sources))
        print('Plate',code,record['changed'],list(record['rail']),flush=True)
    assert set(active)==set(CODES)and inputs()==sources
    keys=set().union(*(v['sources']for v in active.values()))
    write(dict(cars=active,sources=sources,references={k:CATALOGUE[k]for k in sorted(keys)}))
    print(len(keys),'artwork regions,',count,'distinct library sources',flush=True)


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('stage',type=Path)
    p.add_argument('installed',type=Path)
    opt=p.parse_args()
    run(opt.stage.resolve(),opt.installed.resolve())
