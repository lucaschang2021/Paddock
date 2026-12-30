"""Reopen the standalone forebody files, independent of any mobile bake."""
from argparse import ArgumentParser
from pathlib import Path
from hashlib import sha256
import os
import json

os.environ.setdefault('ATELIER_SERIES','track')
import numpy as np
from assembly import shared,specific
from grid import GRID
from forebody_mould import use
from forebody_checks import number
from forebody_sight import measure_glb
from edition import TRACK
import contacts
from verify import reimport
from track_resource_check import step_entry
from track_glb_check import check_glb


def dimensions(c,part,manifest,file):
    assert manifest==step_entry(c,part,file.name)
    parts,record=reimport(file,c,part)
    z=[p[6] for p in parts if p[2].startswith('Slick ')]
    assert len(z)==4 and max(abs(h) for h in z)<.01, (c.code,z)
    assert record[4]<=1900.001 and record[6]<=3400.001,(c.code,record)
    assert min(p[6] for p in parts)>-.01
    return dict(sha256=sha256(file.read_bytes()).hexdigest(),solids=record[2],
                length=record[3],width=record[4],height=record[5],wheelbase=record[6],
                tyreContactZ=z,minimumZ=min(p[6] for p in parts))


def model_file(c,part,file,sight):
    from sculpt import part_mesh
    n=sum(len(part_mesh(p)[1]) for p in part)
    report=check_glb(file,c,n)
    visible=measure_glb(c,file)
    for field in ('misses','blocked','intrusionPx','newLeaksPx','newBlocksPx'):
        assert visible[field]==sight[field],(c.code,field)
    report.update(missed=visible['missPx'],blocked=visible['blockedPx'])
    return report


def connections(c,part):
    rec=contacts.inspect(c,.12)
    assert rec['parts']==len(part) and rec['componentCount']==1,rec
    return rec


def main(root,mode,codes):
    assert TRACK and __debug__
    master=json.loads((root/'Inspection.json').read_bytes())
    step=json.loads((root/'Grid.json').read_bytes())
    assert len(step)==len(GRID)==len(master)
    report={}
    from forebody_mould import inspection_edition
    with use(inspection_edition()):
        common=shared()
        for i,c in enumerate(GRID):
            code=c.code.replace(' ','-')
            if codes and code not in codes:continue
            part=common+specific(c)
            if mode=='Dimensions':row=dimensions(c,part,step[i],root/(code+'.step'))
            elif mode=='Surfaces':row=model_file(c,part,root/(code+'.glb'),master[code]['sight'])
            elif mode=='Connections':row=connections(c,part)
            else:raise ValueError(mode)
            report[code]=row
            print(mode,code,row.get('solids',row.get('triangles',row.get('connected'))),flush=True)
    if codes:
        assert set(report)==set(codes)
        print(json.dumps(report,ensure_ascii=False,default=number,allow_nan=False)[:520])
        return
    assert len(report)==len(GRID)
    (root/(mode+'.json')).write_text(json.dumps(report,indent=1,ensure_ascii=False,default=number,allow_nan=False),encoding='utf8')


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('mode',choices=('Dimensions','Connections','Surfaces'))
    p.add_argument('--only',nargs='+')
    args=p.parse_args()
    main(args.root,args.mode,args.only)
