"""Unaltered reference, control and corrugated wrap under two lighting banks.

Measurements are made before WebP encoding. Keep the three full crops and
calibration rectangles with a clear record of the residuals.
"""
from pathlib import Path
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

from forebody_joint_plate import style, LIGHT, GREY, INK
from forebody_pair_plate import pairs, deliver

REF_SIZE = {'K':(576,288), 'L':(891,489)}
TRACES = {
    'K': ((290,79,380,139), (301,79,385,139), (79,88,259,146), (69,88,250,145)),
    'L': ((253,193,421,212), (212,195,377,217), (515,239,854,311), (536,235,876,312))
}


def chip(im, rect):
    return np.asarray(im.crop(rect),float)


def median(pixels):
    return np.median(pixels.reshape(-1,3),axis=0).round(2).tolist()


def ribs(im):
    # Restrict the search to the illuminated sleeve. Choose its uninterrupted
    # copper section, excluding the red helmet and sand in the background.
    r,g,b = np.median(chip(im,(242,103,428,133)),axis=0).T
    indices = np.where((r>1.30*g)&(r>1.70*b)&(r>48)&(g>6))[0]+242
    assert len(indices) >= 50
    section = max(np.split(indices,np.flatnonzero(np.diff(indices)>6)+1),key=len)
    left, right = int(section.min()), int(section.max())+1
    assert left<340<right and right-left>60
    s = chip(im,(left+2,86,right-2,139))[:,:,0].mean(0)
    level = np.convolve(np.pad(s,5,mode='edge'),np.ones(11)/11,'valid')
    a = abs(np.fft.rfft(s-level,n=1024))
    top = np.argmax(a[74:144])+74
    return dict(interval=[left,right],width=right-left,period=round(1024/top,3),
                contrast=round(2*float(a[top])/len(s),3))


def measure(key,image,reference):
    im = image.resize(REF_SIZE[key],Image.Resampling.LANCZOS)
    idx = int(not reference)
    box,letter = TRACES[key][idx],TRACES[key][idx+2]
    block = chip(im,letter).reshape(-1,3)
    lum = block.mean(1)
    white = np.median(block[lum>np.percentile(lum,95)],axis=0)
    black = np.median(block[lum<np.percentile(lum,16)],axis=0)
    assert np.all(white-black>100)
    def relative(b):
        return np.clip((chip(im,b)-black)/(white-black),0,1)*255
    p = dict(white=white.tolist(),black=black.tolist(),rgb=median(chip(im,box)),
             colour=median(relative(box)),rect=box,letters=letter)
    if key=='K':
        p['ribs'] = ribs(im)
    else:
        p['low'] = median(relative((223,303,379,344)))
        # Narrow central strip to the left of the race fitting. Both images
        # have enough visible area here to avoid the wing and its shadow.
        strip = relative((187,172,225,345) if reference else (204,172,234,345))
        luminance = strip.mean(axis=(1,2))
        response = np.convolve(luminance,np.ones(11)/11,'valid')
        p['glint'] = int(response.argmax())+177
    return p


def compare(work,publish_final):
    proofs,frames,notes,report,sources = pairs(work,'FW48','Williams','KL',publish_final,measure)
    for key in 'KL':
        samples = report[key]['samples']
        for i,p in enumerate(samples):
            print(key,i,'raw',np.rint(p['rgb']).astype(int),'norm',np.rint(p['colour']).astype(int),
                  'low',np.rint(p.get('low',[])).astype(int), p.get('ribs',p.get('glint')),flush=True)
    if not publish_final:
        return
    sheet = Image.new('RGB',(3540,1800),INK)
    draw = ImageDraw.Draw(sheet)
    cells = {}
    accent = '#ef9b64'
    def label(x,y,text,n=29,fill=LIGHT,bold=False):
        font = style(n,'bold' if bold else 'regular')
        assert x+draw.textlength(text,font=font)<sheet.width-28
        draw.text((x,y),text,font=font,fill=fill)
    label(30,22,'FW48    /    进气口包边与碳纤维下沿',46,LIGHT,True)
    label(2190,33,'同镜头、同灯光、同车身网格    ·    实拍仅用于比较',32,accent)
    for i,s in enumerate(('实拍局部','原铜色包覆','调整纹距、色泽与包边')):
        label(30+i*1164,109,s,32,GREY)
    for key,top,h in [('K',172,576),('L',815,632)]:
        for i,src in enumerate(proofs[key]):
            x = 30+i*1164
            tile = src.resize((1152,h),Image.Resampling.LANCZOS)
            sheet.paste(tile,(x,top))
            cells[key+str(i)]=[x,top,*tile.size]
    a,b,c = [m['ribs'] for m in report['K']['samples']]
    label(30,758,'侧照    /    竖纹间距    '+ '        '.join(f"{m['period']:.2f}" for m in (a,b,c))+
          '   px          铜色可见宽度    '+'        '.join(str(m['width']) for m in (a,b,c))+'   px',26)
    marks = report['L']['samples']
    label(30,1472,'比赛视角    /    高光位置    '+'        '.join(str(m['glint']) for m in marks)+
          '    px          以裁切框上边为原点，数值越大，反射越靠下。',28)
    label(30,1550,'表面工艺    /    '+f"{report['K']['before']['pitch']*1000:.1f} → {report['K']['after']['pitch']*1000:.1f} mm"+'    纹距按侧照推算。保留独立镜筒、碳纤维支座与比赛单侧横件。',34,accent,True)
    label(30,1637,'三列均按实拍、原材质、新材质排列。量测用同一分辨率，侧照 576 × 288，赛道 891 × 489。单独曝光两个角度，每组内仅改变同一处材质。',28)
    label(30,1700,'两张照片的光照和背景不同。赛道照另用高光附近的窄区估计反射位置。材质为视觉推定，凹凸由着色器模拟，未改变结构件尺寸。',27,GREY)
    deliver(work,'FW48-LightStudy','FW48',__file__,sheet,cells,frames,notes,report,sources)


if __name__=='__main__':
    folder = Path(sys.argv[1]).resolve()
    assert __debug__ and folder==Path(os.environ['ATELIER_WORK_ROOT']).resolve()/'latest'
    assert sys.argv[2] in ('check','publish')
    compare(folder,sys.argv[2]=='publish')
