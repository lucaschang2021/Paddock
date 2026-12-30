"""Archive the studio side exposure with the exact same car in white primer."""
from pathlib import Path
import os
import sys
import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import sha, get, style, publish, write_json, remove_sources, SWATCH, LIGHT, GREY, INK


def side(work,code):
    dest=work/'audit'/(code+'-SideCast.webp')
    receipt=work/'checks'/(code+'-SideCast.json')
    png=work/'profile/SideCast.png'
    tmp=png.with_suffix('.json')
    photo=Path(__file__).resolve().parents[2]/'Paddock/Resources/Track/Stills'/(code+'-side.jpg')
    assert not dest.exists() and not receipt.exists() and not tmp.is_symlink() and not png.is_symlink()
    file=get(tmp)
    data=file['report']
    stamp=sha(tmp)
    assert sha(png)==file['sha256'] and data['code']==code
    # The input receipt identifies the original renderer. The plate is
    # assembled here and signed separately so labels can be revised without
    # changing any captured pixels.
    assert data['rig']['projection']=='ORTHO' and abs(data['rig']['orthoMetres']-5.91)<1.e-6
    if data['sources']['chart']!=sha(Path(__file__)):
        assert data['sources']['chart']=='47c0b150a62f4e76d10777316ceede207c2641579c0805b8ab1d526a0e24c63f'
        data['originalLayout']=data['sources']['chart']
        data['sources']['chart']=sha(Path(__file__))
    assert sha(photo)==data['sources']['mobile']
    with Image.open(photo) as a, Image.open(png) as b:
        assert a.size==(1920,1200) and b.size==(2400,1500)
        paint=a.convert('RGB')
        cast=b.convert('RGB').resize(a.size,Image.Resampling.LANCZOS)
    def contrast(box):
        p,q=[np.asarray(f.crop(box),'i') for f in (paint,cast)]
        diff=np.max(abs(p-q),-1)
        return dict(absoluteMean=round(float(diff.mean()),3),
                    fractionOver12=round(float((diff>12).mean()),6))
    # The studio wall is an exposure control. Test the two feature
    # regions independently of the rear wing and any ground reflections.
    zones=dict(background=(20,20,1900,255),halo=(885,455,1195,588),nose=(1405,522,1795,762))
    measurements={k:contrast(v) for k,v in zones.items()}
    assert measurements['background']['absoluteMean']<4.
    assert min(measurements[k]['fractionOver12'] for k in ('halo','nose'))>.012,(code,measurements)
    canvas=Image.new('RGB',(3920,956),INK)
    draw=ImageDraw.Draw(canvas)
    draw.text((30,19),code+'    /    同侧机位    ·    鼻锥与座舱',font=style(46,'bold'),fill=LIGHT)
    draw.text((2630,36),f"正交取景宽度 {data['rig']['orthoMetres']:.2f} m    /    Cycles    /    {data['rig']['samples']} 采样    /    相同曝光",font=style(30),fill=SWATCH[code])
    rects=[]
    for x,title,p in [(30,'比赛涂装',paint),(1970,'哑光白底漆',cast)]:
        draw.text((x,97),title,font=style(30),fill=GREY)
        canvas.paste(p.crop((0,308,1920,894)),(x,157))
        rects.append([x,157,1920,586])
    # Zoom reads two sub-windows of the same sheet. No second pair is stored.
    rects.extend([[x+817,157+74,1064,436] for x in (30,1970)])
    draw.text((30,786),'保持全部装车曲面、镜头、灯位和曝光一致。车身、Halo 罩壳与前后翼涂装换成哑光白，保留深色悬架、碳件、轮胎与金属紧固件。',font=style(34,'bold'),fill=LIGHT)
    draw.text((30,865),'上图用于分辨涂装与轮廓。检查被轮胎遮住的鼻锥腹面，可在审图页切换到“拆轮看鼻锥”。支座使用原装件，局部内壁试件请另见 M、N 机位。' if code!='VCARB-03' else
              '上图用于分辨涂装与轮廓。检查被轮胎遮住的鼻锥腹面，可在审图页切换到“拆轮看鼻锥”。测试场次的双侧附件请另见 H、I、J 机位。',
              font=style(29),fill=GREY)
    data.update(file=dest.name,sha256=publish(dest,canvas),cells=rects,dimensions=list(canvas.size),
                contrast=measurements,white=file['sha256'])
    write_json(receipt,data)
    assert sha(dest)==get(receipt)['sha256'] and sha(tmp)==stamp
    remove_sources(png.parent,{png.name:file['sha256']})
    tmp.unlink()
    print('Paired side',code,measurements,flush=True)


if __name__=='__main__':
    work=Path(sys.argv[1]).resolve()
    assert __debug__ and work==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    side(work,sys.argv[2])
