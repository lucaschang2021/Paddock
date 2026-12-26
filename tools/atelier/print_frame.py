"""Drawing primitives for scale vehicle artwork in millimetres.

Coordinates are centred at the chosen body origin and y increases upwards.
On the opposite flank only placement is flipped. Type and asymmetric badges
are redrawn facing the reader. All artwork is generated without photographs.
"""
from functools import lru_cache
from math import cos,sin,pi,radians
from pathlib import Path
import os
from PIL import Image,ImageDraw,ImageFont,ImageColor,ImageOps,ImageFilter

FONTS=dict(b='arialbd',i='arialbi',n='ARIALNB',ni='ARIALNBI',r='arial',
           small='seguisb',blk='seguibl',bi='seguibli',speed='calibriz',
           impact='impact',classic='timesbd',serif='times',script='georgiaz',
           light='calibril',italic='ariali',tech='bahnschrift',title='calibrib')

W='f9f9f6'
K='0c0c10'
T='00000000'


def rgb(col):
    if col is None or isinstance(col,tuple):
        return col
    return ImageColor.getrgb('#'+col) if len(col) in (3,6,8) else ImageColor.getrgb(col)


@lru_cache(maxsize=48)
def font(name):
    folder=Path(os.environ.get('ATELIER_FONTS','C:/Windows/Fonts'))
    return ImageFont.truetype(str(folder/(FONTS[name]+'.ttf')),234)


class Board:
    """An antialiased local drawing plane. Angles are in degrees."""
    def __init__(self,w,h,fill=T,*,sx=1.,ox=None,oy=None,back=False,aa=2):
        self.w,self.h=w,h
        self.aa=aa
        self.canvas=Image.new('RGBA',(w*aa,h*aa),rgb(fill))
        self.pen=ImageDraw.Draw(self.canvas)
        self.ox=ox if ox is not None else w*.5
        self.oy=oy if oy is not None else h*.5
        self.xscale=sx
        self.unit=abs(sx)*aa
        self.back=back

    def finish(self):
        return self.canvas.resize((self.w,self.h),Image.Resampling.LANCZOS)

    def at(self,x,y):
        u=self.ox+x*self.xscale
        if self.back:
            u=self.w-u
        return (round(u*self.aa), round(self.oy*self.aa-y*self.unit))

    def line(self,col,weight,*path):
        self.pen.line([self.at(*p) for p in path],fill=rgb(col),
                      width=max(1,round(weight*self.unit)),joint='curve')

    def poly(self,col,*path,edge=None,weight=2):
        self.pen.polygon([self.at(*p) for p in path],fill=rgb(col))
        if edge:
            self.line(edge,weight,*path,path[0])

    def box(self,col,x,y,w,h,r=0,stroke=0):
        cx,cy=self.at(x,y)
        a,b=(round(t*self.unit*.5) for t in (w,h))
        self.pen.rounded_rectangle((cx-a,cy-b,cx+a,cy+b),radius=round(self.unit*r),
            fill=None if stroke else rgb(col),outline=rgb(col) if stroke else None,
            width=max(1,round(self.unit*stroke)))

    def oval(self,col,x,y,w,h=None,stroke=0):
        cx,cy=self.at(x,y)
        a,b=(round(t*self.unit*.5) for t in (w,h or w))
        self.pen.ellipse((cx-a,cy-b,cx+a,cy+b),fill=None if stroke else rgb(col),
                         outline=rgb(col) if stroke else None,width=max(1,round(self.unit*stroke)))

    def place(self,art,x,y,w,h,angle=0,mirror=False,edge=None,stroke=2):
        # Type always faces the spectator, but its slope follows the livery.
        width=max(1,round(self.unit*w))
        height=max(1,round(self.unit*h))
        tile=art.resize((width,height),Image.Resampling.LANCZOS)
        if edge:
            r=max(1,round(stroke*self.unit))
            tile=ImageOps.expand(tile,r+1)
            back=Image.new("RGBA",tile.size,rgb(edge))
            back.putalpha(tile.getchannel("A").filter(ImageFilter.MaxFilter(2*r+1)))
            tile=Image.alpha_composite(back,tile)
        if mirror:
            tile=tile.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if angle:
            tile=tile.rotate(-angle if self.back else angle,resample=Image.Resampling.BICUBIC,expand=True)
        u,v=self.at(x,y)
        self.canvas.alpha_composite(tile,(u-tile.width//2,v-tile.height//2))

    def art(self,key,x,y,w,h=None,col=None,angle=0,edge=None,stroke=2,mirror=False):
        """Print a verified shape, optionally using a solid vinyl or a keyline."""
        from press import source
        ink=source(key,col)
        height=h if h is not None else w*ink.height/ink.width
        self.place(ink,x,y,w,height,angle,mirror,edge,stroke)

    def text(self,label,x,y,w,h,col=W,style='b',angle=0,edge=None,weight=6):
        face=font(style)
        line=weight if edge else 0
        u,v,r,b=face.getbbox(label,stroke_width=line)
        img=Image.new('RGBA',(r-u+4,b-v+4))
        ImageDraw.Draw(img).text((2-u,2-v),label,font=face,fill=rgb(col),stroke_width=line,
                                 stroke_fill=rgb(edge or col))
        self.place(img,x,y,w,h,angle)

    def badge(self,key,x,y,w,h=None,angle=0,colour=W,mirror=False):
        from emblems import make
        self.place(make(key,colour),x,y,w,h or w,angle,mirror)

    def number(self,car,x,y,w,h,col=W,edge=K,style='bi',angle=0):
        self.text(car.number,x,y,w,h,col,style,angle,edge,10)


def serrations(canvas,first,last,top,bottom,steps,width,lean,colour):
    for i in range(steps):
        x=first+(last-first)*i/max(1,steps-1)
        canvas.poly(colour,(x,top),(x+width,top),(x+width+lean,bottom),(x+lean,bottom))
