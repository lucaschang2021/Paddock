"""Print stock and machined roll-hoop linings against a native crop."""
from pathlib import Path
import json
import os
import sys

import numpy as np
from PIL import Image,ImageDraw

from forebody_joint_plate import sha,get,style,publish,write_json,remove_sources,SWATCH,LIGHT,GREY,INK


def print_board(root,work,mode,report):
    code=report['code']
    high=mode=='print'
    name=code+'-Ports'+('Study' if high else 'Trial')
    dest=work/'audit'/(name+'.webp')
    file=work/'checks'/(name+'.json')
    assert not dest.exists() and not file.exists() and not dest.is_symlink() and not file.is_symlink()
    path=root/'Checks/Ports.json'
    sources=report['sources']
    assert sources['ports']==sha(path) and sources['drawing']==sha(root/'Ports.step')
    assert all(sha(root/key)==h for key,h in sources['fleet'].items())
    port=get(path)['cars'][code]
    old,new=port['before'],port['after']
    info=report['reference']
    source=work.parent/'shared/reference'/info['photo']
    assert sha(source)==info['sha']==port['sha']
    assert report['authors'][Path(__file__).name]==sha(Path(__file__))
    assert report['members'][code+'-M']['image']==report['members'][code+'-N']['image']==info['png']
    assert report['members'][code+'-N']['port']['faces']==1152
    assert info['size']==[120,80]
    with Image.open(source) as f:
        photo=f.convert('RGB').crop(info['rect'])
    profiles=work/'profile'
    frames,notes,images,difference={},{},{},{}
    for key,view in report['shots'].items():
        for index,frame in enumerate(view['frames']):
            p=profiles/f'Port-{key}-{index}.png'
            note=p.with_suffix('.json')
            assert frame['file']==p.name and sha(p)==frame['sha256'] and sha(note)==frame['receipt']
            assert get(note)==dict(sha256=frame['sha256'],signature=dict(code=code,rig=view['rig'],
                authors=report['authors'],sources=sources,index=index,view=key))
            frames[p.name]=frame['sha256']
            notes[note]=frame['receipt']
            with Image.open(p) as f:
                assert f.size==((1200,800) if high else (600,400))
                images[key+str(index)]=f.convert('RGB')
        a,b=[np.asarray(images[key+str(i)],'i') for i in range(2)]
        change=abs(b-a).max(-1)
        # Gate on actual image differences inside the registered passage,
        # not the backdrop or a reflection from the rest of the vehicle.
        corners=np.array(port['outline'])-[info['rect'][0],info['rect'][1]-port['y']]
        corners*=a.shape[1]/120.
        x,y=np.floor(corners.min(0)).astype('i')
        x1,y1=np.ceil(corners.max(0)).astype('i')
        pad=90 if high else 45
        crop=change[max(y-pad,0):y1+pad,max(x-pad,0):x1+pad]
        difference[key]=int((crop>8).sum())
        assert difference[key]>(55 if high else 10),(code,key,difference[key])
    assert len(images)==len(frames)==len(notes)==8
    cells={}
    canvas=Image.new('RGB',(3072,2186),INK)
    draw=ImageDraw.Draw(canvas)
    def text(x,y,s,n=30,colour=LIGHT,bold=False):
        font=style(n,'bold' if bold else 'regular')
        assert x+draw.textlength(s,font=font)<canvas.width-20
        draw.text((x,y),s,font=font,fill=colour)
    def tile(key,image,x,y,w):
        h=w*2//3
        assert w*2==h*3
        canvas.paste(image.resize((w,h),Image.Resampling.LANCZOS),(x,y))
        cells[key]=[x,y,w,h]
    tint=SWATCH[code]
    text(36,25,code+'    /    进气口下方的横向通道',47,LIGHT,True)
    text(1870,40,'M    原装支座             N    内壁试件    ·    外部接合面固定',30,tint,True)
    for i,(name1,title) in enumerate([('Photo','实拍局部'),('Paint0','M    原件'),('Paint1','N    内壁修订')]):
        x=36+1008*i
        text(x,116,title,29,GREY)
        tile(name1,photo if i==0 else images[name1],x,169,984)
    # Keep the same optical centre for the inspection passes.
    for i,(key,title) in enumerate([('Clay','哑光白模'),('Zebra','反射线'),('Wire','网格')]):
        x=36+1008*i
        text(x,866,title+'    /    原件',29,GREY)
        text(x+504,866,'内壁修订',29,GREY)
        for j in (0,1):
            name1=key+str(j)
            tile(name1,images[name1],x+j*504,920,480)
    pitch=10 if high else 5
    a,b=port['outline'][0]
    centre=(np.array(port['outline']).mean(0)-[info['rect'][0],info['rect'][1]-port['y']])
    centre[1]+=3.5 if code=='A526' else 0.
    cx,cy=np.rint(centre*pitch).astype(int)
    for i,name1 in enumerate(('Photo','Paint0','Paint1')):
        # All three enlarged windows come from exactly the same camera box.
        if i==0:
            src=photo.resize((120*pitch,80*pitch),Image.Resampling.LANCZOS)
        else:
            src=images[name1]
        box=(int(cx-21*pitch),int(cy-14*pitch),int(cx+21*pitch),int(cy+14*pitch))
        assert 0<=box[0]<box[2]<=src.width and 0<=box[1]<box[3]<=src.height,(code,box)
        x=36+i*1008
        text(x,1278,('实拍 · 局部放大','原装通道','修订通道')[i],28,GREY)
        tile('Detail'+str(i),src.crop(box),x,1335,984)
    text(36,2015,f"开口轮廓不重合面积    {old['mismatch']:.1f} → {new['mismatch']:.1f} px²"
          f"          内壁采样点最大位移    {port['maximumMM']:.2f} mm"
          f"          最大边界偏差    {old['edge']:.2f} → {new['edge']:.2f} px",31,tint,True)
    reason=('轮心重标定带来的高度差仍在，保留原进气道和外部安装面。' if code=='A526' else
            '外轮廓与安装界面保留，单凭此机位无法判断真实孔深。')
    text(36,2090,'用原图像素比较同一侧照中的透光范围。轮廓参与拟合，边缘读数约有 1 至 2 像素不确定性。'+reason,28)
    report.update(file=dest.name,cells=cells,dimensions=list(canvas.size),difference=difference,
                  metrics=dict(before=old,after=new),sha256=publish(dest,canvas))
    write_json(file,report)
    assert get(file)['sha256']==sha(dest)
    assert all(not p.is_symlink() and p.parent==profiles and sha(p)==h for p,h in notes.items())
    remove_sources(profiles,frames)
    for p in notes:
        p.unlink()
    print('Liner pairing',code,difference,flush=True)


if __name__=='__main__':
    root,folder=(Path(f).resolve() for f in sys.argv[1:3])
    mode=sys.argv[3]
    assert __debug__ and mode in ('test','print') and root.name=='Forebody'
    assert folder==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    print_board(root,folder,mode,json.loads(sys.stdin.buffer.read()))
