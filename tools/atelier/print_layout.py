"""Geometry and tyre lettering shared by the workshop and race liveries."""
from math import pi,sin,cos
from PIL import Image,ImageDraw,ImageFont
from closeups import closeup
from colourways import colours


def record(i,car):
    return dict(id=car.id,team=car.team,year="2026",code=car.code,base=car.base,second=car.second,
        trim=car.trim,special=car.special,number=car.number,signature=car.signature,finish=car.finish,gloss=car.gloss,
        wheelbase=car.wheelbase,sweep=car.nose[3],wingHeight=car.aero[0],wingBow=car.aero[1],row=i,
        closeup=closeup(car.id), **colours(car.id))


def sidewall():
    t=Image.new('RGBA',(768,768))
    d=ImageDraw.Draw(t)
    yellow='#f9f8ec'
    for radius,wd in [(350,2),(285,3),(289,1),(261,2)]:
        d.ellipse([384-radius,384-radius,384+radius,384+radius],outline=yellow if radius!=261 else '#72747a',width=wd)
    def arc(label,start,step,size=48,radius=315,colour=yellow):
        for i,ch in enumerate(label):
            f=ImageFont.truetype("C:/Windows/Fonts/arialbi.ttf",size)
            g=Image.new('RGBA',(80,80))
            ImageDraw.Draw(g).text((40,40),ch,font=f,anchor='mm',fill=colour)
            ang=start+(i-(len(label)-1)*.5)*step
            t.alpha_composite(g.rotate(-ang,resample=Image.Resampling.BICUBIC),
                (int(344+radius*sin(ang*pi/180)),int(344-radius*cos(ang*pi/180))))
    arc('P ZERO',180,7.2)
    arc('PIRELLI',0,6.2,45,311)
    d.arc([45,45,723,723],250,290,fill=yellow,width=7)
    arc('ROTATION',319,2.42,15,312,'#979793')
    arc('P ZERO',42,3.07,19,312,'#a7a6a1')
    arc('18',226,4.5,25,314,'#b4b4ad')
    for j in range(23):
        k=121+j*.74
        d.arc([57,57,711,711],k,k+(.27 if j%3 else .52),fill='#9a9993',width=26)
    for j in range(6):
        for k in (65,245):
            d.arc([53,53,715,715],k+8*j,k+8*j+4,fill=yellow,width=8)
    return t
