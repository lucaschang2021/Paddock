"""Polychrome detail fills for monochrome press shapes."""
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw
from press import source
from print_frame import W


@lru_cache(maxsize=8)
def make(key,ink=W):
    if key=='star':
        badge=source('benz',ink).copy()
        y,x=np.indices((badge.height,badge.width))
        r=np.hypot((x+.5)/badge.width-.5,(y+.5)/badge.height-.5)
        a=np.asarray(badge.getchannel('A'))
        badge.putalpha(Image.fromarray(np.where(r<.426,a,0).astype('uint8')))
        return badge
    if key=='windows':
        canvas=Image.new('RGBA',(200,200))
        pen=ImageDraw.Draw(canvas)
        for x,y,c in [(0,0,'f25022'),(104,0,'7fba00'),(0,104,'00a4ef'),(104,104,'ffb900')]:
            pen.rectangle((x,y,x+95,y+95),fill='#'+c)
        return canvas
    if key=='gemini':
        badge=source('gemini')
        y,x=np.indices((badge.height,badge.width))
        a=np.arctan2(y-badge.height*.5,x-badge.width*.5)
        rgba=np.asarray(badge).copy()
        colours=np.array([(0,168,100),(255,193,26),(234,65,52),(69,132,246),(67,131,244),(0,168,100)])
        for k in range(3):
            rgba[:,:,k]=np.interp(a,[-3.142,-2.43,-1.59,-.24,1.78,3.142],colours[:,k])
        return Image.fromarray(rgba)
    raise KeyError(key)
