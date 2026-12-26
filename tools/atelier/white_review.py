"""Assemble the private offline inspection desk. Images stay in their original folders."""
import json
from pathlib import Path
import sys

from white_audit import PLATES, OVERVIEWS

NAMES=('正侧','正前','正顶','前 45°','后 45°','鼻锥','前悬架','侧箱','座舱','机盖','尾翼','扩散器','底板','轮毂','鼻梁接口','卡钳','滚架','尾灯','腰线','作动器')
TEAMS=('梅赛德斯','法拉利','迈凯伦','红牛','阿斯顿·马丁','Alpine','威廉姆斯','小红牛','哈斯','奥迪','凯迪拉克')


def build(dest):
    script=Path(__file__).resolve()
    root=script.parents[2]
    index=json.loads((root/'assets_ref/index.json').read_bytes())['teams']
    notes=[r.split('|')[3].strip() for r in (root/'audit_report.md').read_text(encoding='utf-8').splitlines()
            if ' · ' in r and r.startswith('| ') and len(r.split('|'))==5]
    assert len(notes)==len(index)==len(TEAMS)
    records=json.loads((script.parent/'side_review.json').read_bytes())
    cameras={}
    for title,(k,(_,_,_,aspect)) in zip(NAMES,PLATES.items()):
        w=1736 if k in ('side','top') else 1400
        cameras[k]=[title,w/round(w/aspect),k not in OVERVIEWS or k=='fore45',w]
    teams=[]
    for label,note,(identity,t) in zip(TEAMS,notes,index.items()):
        code=t['model']
        name=code+'.json'
        b=json.loads((dest/'before'/name).read_bytes())
        assert b['team']==identity
        a=json.loads((dest/'after'/name).read_bytes()) if (dest/'after'/name).is_file() else {}
        done=[]
        for key,view in b['views'].items():
            if key not in a.get('views',{}):continue
            if view['cameraAndLight']!=a['views'][key]['cameraAndLight']:raise ValueError(key)
            done.append(key)
        teams.append(dict(code=code,label=label,base=b['wheelbaseMM'],notes=note,done=done,
                         repair=records[identity]['changes'][-2:],
                         before=round(b['widthMM'],2),after=round(a.get('widthMM',0),2),
                         original=(dest/'original'/name).exists(),profile=t['profile'],refs=t['photographs']))
    html=script.with_suffix('.html').read_text(encoding='utf-8')
    for key,item in (('TEAMS',teams),('VIEWS',cameras)):
        html=html.replace('__'+key+'__',json.dumps(item,ensure_ascii=False,separators=(',',':')))
    (dest/'Review.html').write_text(html,encoding='utf-8')
    print('Before',len(cameras)*len(teams),'compared',sum(len(t['done']) for t in teams))


if __name__=='__main__':
    build(Path(sys.argv[1]))
