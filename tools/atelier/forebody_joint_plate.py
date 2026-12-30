"""Bind five verified Cycles exposures to one archival cockpit inspection sheet."""
from pathlib import Path
from PIL import Image,ImageFont,ImageDraw,ImageStat
import hashlib,json,sys,os

SWATCH={'W17':'#4ce1ce','SF-26':'#ff615b','FW48':'#72acff','VF-26':'#ff615b',
        'RB22':'#f5c653','VCARB-03':'#92baff','R26':'#ff5c49','MCL40':'#ff9d44',
        'MAC-26':'#d8c6aa','A526':'#ff98bc','AMR26':'#8fd6ba'}
LABEL={1:'装配状态',42:'分解视图',66:'前支柱与单体壳',83:'后支座与肩线',101:'销轴与沉孔'}
LIGHT='#f1f2f3'
GREY='#b6bac2'
INK='#111316'


def sha(path):
    with path.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()


def get(path):return json.loads(path.read_bytes())


def style(n,weight='regular'):
    name={'regular':'msyh.ttc','bold':'msyhbd.ttc','mono':'consola.ttf'}[weight]
    return ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/name),n)


def write_json(path,note):
    tmp=path.with_suffix('.writing')
    assert not tmp.exists()and not tmp.is_symlink()and not path.is_symlink()
    tmp.write_text(json.dumps(note,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf-8')
    tmp.replace(path)


def publish(dest,sheet,expected=None):
    tmp=dest.with_suffix('.pending.webp')
    assert not tmp.exists()and not tmp.is_symlink()and not dest.is_symlink()
    if dest.exists():assert expected and sha(dest)==expected
    try:
        sheet.save(tmp,format='WEBP',quality=96,method=5)
        with Image.open(tmp)as check:
            check.load()
            assert check.size==sheet.size and check.mode=='RGB'
        h=sha(tmp)
        if dest.exists():assert sha(dest)==expected
        tmp.replace(dest)
        return h
    finally:
        if tmp.is_file()and not tmp.is_symlink():tmp.unlink()


def remove_sources(folder,files):
    # Only these named, just-consumed staging frames, in the fixed proof directory.
    assert folder.name=='profile'and folder.parent.name=='latest' and not folder.is_symlink()
    for key,h in files.items():
        f=folder/key
        assert f.parent.resolve()==folder.resolve()and not f.is_symlink() and f.suffix=='.png'
        assert sha(f)==h
    for key in files:(folder/key).unlink()


def plate(models,work,code):
    assert code in SWATCH and work==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    stage=work/'profile'
    doc=models/'Checks'/'Halo.json'
    book=get(doc)
    assert sha(models/book['file'])==book['sha256']
    rec=book['cars'][code]
    assert all(sha(models/key)==h for key,h in rec['source'].items())
    out=work/'audit'/(code+'-Joint.webp')
    report=work/'checks'/(code+'-Joint.json')
    prior=get(report) if report.is_file()else {}
    if out.exists():assert prior['code']==code and prior['scene']==book['sha256']
    tile=Image.new('RGB',(3272,1868),INK)
    ink=ImageDraw.Draw(tile)
    accent=SWATCH[code]
    ink.rectangle((32,34,44,104),fill=accent)
    ink.text((70,64),code+'   /   Halo',font=style(61,'bold'),fill=LIGHT,anchor='lm')
    ink.text((3240,46),'PADDOCK    /    ATELIER      2026      +      '+str(len(rec['parts']))+' PARTS',
             font=style(34,'mono'),fill=accent,anchor='rm')
    ink.text((3240,95),'驾驶舱防护结构    ·    局部剖切    /    五个检查角度',font=style(30),fill=GREY,anchor='rm')
    files={}
    for n,k in enumerate(LABEL):
        p=stage/('Joint-%d.png'%k)
        assert p.is_file()and not p.is_symlink()
        h=sha(p)
        assert h not in files.values()
        files[p.name]=h
        with Image.open(p)as pic:
            assert pic.size==(1600,900)and ImageStat.Stat(pic).stddev[0]>5
            wide=n<2
            x=32+1608*n if wide else 32+1072*(n-2)
            y=142 if wide else 1120
            w=1600 if wide else 1064
            b=900 if wide else 599
            tile.paste(pic if wide else pic.resize((w,b),Image.Resampling.LANCZOS),(x,y))
            ink.text((x+3,y+b+34),'%02d'%(n+1),font=style(33,'mono'),fill=accent,anchor='lm')
            ink.text((x+76,y+b+33),LABEL[k],font=style(32,'bold'),fill=LIGHT,anchor='lm')
            ink.text((x+w-5,y+b+34),'F %03d'%k,font=style(27,'mono'),fill=GREY,anchor='rm')
    ink.line((32,1794,3240,1794),fill='#41444b',width=1)
    ink.text((32,1829),'图示为展模的可拆组件。销轴细节与分解距离为检查示意。',font=style(26),fill=GREY,anchor='lm')
    ink.text((3240,1829),'HALO.BLEND    /    '+book['sha256'][:12].upper(),font=style(27,'mono'),fill=GREY,anchor='rm')
    h=publish(out,tile,prior.get('sha256'))
    data=dict(code=code,file=out.name,sha256=h,frames=files,script=sha(Path(__file__)),
              scene=book['sha256'],manifest=sha(doc),dimensions=tile.size,
              components=[q['id']for q in rec['parts']],layers=rec['layers'])
    write_json(report,data)
    assert get(report)['sha256']==sha(out)
    remove_sources(stage,files)
    print('Halo sheet',code,h,flush=True)


if __name__=='__main__':
    assert __debug__
    plate(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve(),sys.argv[3])
