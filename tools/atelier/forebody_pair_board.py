"""Assemble the clay studio pairs, keeping single-generation images only."""
import json,sys,os
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from forebody_joint_plate import style,sha,publish,write_json,get,SWATCH,LIGHT,GREY,INK

TITLES={'Keel':'前翼与鼻尖下缘','Seat':'Halo 前支柱与安装面',
        'Mouth':'鼻锥表面反射','Arc':'前支柱表面反射',
        'Grid':'鼻尖三角网格','Pillar':'支柱三角网格',
        'Deck':'鼻根、车肩与座舱围边',
        'Heel':'Halo 后支座、头枕与肩板','Flow':'支座整流罩与肩板反射'}

def grade(work,code):
    assert work==Path(os.environ['ATELIER_WORK_ROOT'])/'latest'
    source=work/'checks'/'Mould.pending.json'
    job=get(source)
    assert not source.is_symlink() and job['code']==code and job['sources']['board']==sha(Path(__file__))
    full=job['sources']['quality']=='print'
    root=work/('audit'if full else 'profile')
    base=(code+'-Continuity' if full else 'Mould-proof')
    meta=work/'checks'/(base+'.json')
    stem=root/(base+'.webp')
    order=[k for k in ('Deck','Keel','Seat','Heel','Mouth','Grid','Arc','Pillar','Flow') if k in job['views']]
    width=1536 if full else 672
    gutter=12
    h=width//2
    head=168
    pad=48
    total=head+(h+86)*len(order)+58
    img=Image.new('RGB',(3*width+2*pad+2*gutter,total),INK)
    draw=ImageDraw.Draw(img)
    last=img.width-pad
    tone=SWATCH[code]
    draw.text((pad,30),code+'   /   白模装配与曲面检查',font=style(45,'bold'),fill=LIGHT)
    draw.text((last,46),'CYCLES    /    MATCHED    /    '+str(len(order))+' PAIRS',
              fill=tone,anchor='rt',font=style(25,'mono'))
    draw.line((pad,103,last,103),fill='#4d535b',width=2)
    draw.text((pad,120),'调整前',fill=GREY,font=style(28,'bold'))
    draw.text((pad+width+gutter,120),'调整后',fill=tone,font=style(28,'bold'))
    amber='#ffad53'
    draw.text((pad+2*(width+gutter),120),'亮度与颜色变化',fill=amber,font=style(28,'bold'))
    trash=[]
    for i,key in enumerate(order):
        y=head+(h+86)*i
        row=job['views'][key]
        studio=row['studio']
        draw.text((pad,y+5),'%02d   %s'%(i+1,TITLES[key]),font=style(29,'bold'),fill=LIGHT)
        draw.text((last,y+12),'%d mm    /    %d spp'%(round(studio['span']*1000),studio['samples']),
                  font=style(23,'mono'),fill=GREY,anchor='rt')
        tiles=[]
        for j,data in enumerate(row['views']):
            p=work/'profile'/data['file']
            assert p.name=='Mould-%d-%s.png'%(j,key) and not p.is_symlink() and p.parent==work/'profile'
            tag=p.with_suffix('.json')
            token=get(tag)
            assert token['identity']['shot']==studio and token['identity']['model']==code
            assert token['identity']['sources']==job['sources'] and token['identity']['stage']==j
            assert not tag.is_symlink() and sha(p)==data['sha256']==token['image']
            with Image.open(p)as im:
                assert im.size==(studio['width'],studio['height'])
                unit=im.convert('RGB').resize((width,h),Image.Resampling.LANCZOS)
            a=np.asarray(unit,dtype=np.int16)
            assert a.std()>5.,(key,j,a.std())
            img.paste(unit,(pad+j*(width+gutter),y+58))
            tiles.append(a)
            trash.extend([(p,sha(p)),(tag,sha(tag))])
        delta=np.abs(tiles[0]-tiles[1]).max(2)
        row['changedPixels8']=int((delta>8).sum())
        row['maxChange']=int(delta.max())
        assert row['maxChange']>20,(code,key,row['maxChange'])
        # Show registration at full resolution. Neither exposure is edited.
        # Use a separate key to distinguish glare, shadows and sampling
        # from physical displacements in the measured section plots.
        strength=np.sqrt(np.clip((delta.astype('f')-8.)/64.,0.,1.))
        guide=tiles[1].mean(2,dtype='f')/255.
        field=np.array([14.,18.,25.],dtype='f')+np.array([39.,45.,50.],dtype='f')*guide[:,:,None]
        heat=field+(np.array([255.,173.,83.],dtype='f')-field)*strength[:,:,None]
        img.paste(Image.fromarray(heat.round().astype('u1')),(pad+2*(width+gutter),y+58))
    draw.text((pad,total-52),'同机位、光线、曝光与随机种子。橙色标记任一颜色通道相差超过 8 级的位置，包含阴影和反光变化。实际尺寸请见截面图。',
              font=style(22),fill=GREY)
    token=get(meta)['sha256'] if meta.exists()else None
    job.update(file=stem.name,sha256=publish(stem,img,token),dimensions=list(img.size))
    write_json(meta,job)
    for p,hsh in trash:
        assert p.parent==work/'profile'and p.name.startswith('Mould-')and not p.is_symlink()and sha(p)==hsh
        p.unlink()
    source.unlink()
    print('Compared',code,stem.name,[(k,job['views'][k]['changedPixels8'])for k in order],flush=True)


if __name__=='__main__':
    assert __debug__
    grade(Path(sys.argv[1]).resolve(),sys.argv[2])
