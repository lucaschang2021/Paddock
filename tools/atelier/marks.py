"""Original cut-paper wolf, enamel badges, race type and sidewall markings."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from math import sin,cos,pi
import json,random
root=Path(__file__).resolve().parents[2]/'Paddock'/'Resources'
rows=[
 ('mercedes','Mercedes-AMG','W17','c4cbd0','091518','00E1CC','PETRONAS','AMG','PETRONAS','63','铃鹿 · 狼纹'),
 ('ferrari','Ferrari','SF-26','e51622','aa0514','FFDB36','FERRARI','S C U D E R I A','FERRARI','16','蒙扎 · 金带'),
 ('mclaren','McLaren','MCL40','FF7700','17191c','83CDFF','McLaren','R A C I N G','McLAREN','1','摩纳哥 · 海湾'),
 ('redbull','Red Bull','RB22','243989','111b37','ed143b','ORACLE','Red Bull','Red Bull','3','斯皮尔伯格 · 日轮'),
 ('aston_martin','Aston Martin','AMR26','008373','023f37','B9EA18','aramco','ASTON MARTIN','ASTON MARTIN','14','银石 · 英伦绿'),
 ('alpine','Alpine','A526','1065ef','092d88','ff9fd2','BWT','A L P I N E','ALPINE','10','迈阿密 · 落日'),
 ('williams','Williams','FW48','1061ee','101642','f6f8ff','WILLIAMS','R A C I N G','WILLIAMS','55','银石 · 冰蓝'),
 ('rb','Racing Bulls','VCARB 03','e5eaff','1d49a9','e92943','VISA','Racing Bulls','VISA','30','铃鹿 · 空色'),
 ('haas','Haas','VF-26','f4f3f1','292a2e','ed1123','HAAS','F1 TEAM','HAAS','31','奥斯汀 · 红线'),
 ('audi','Audi','R26','aab0b5','1a1b20','ff3511','AUDI','REVOLUT','AUDI','27','蒙扎 · 钛红'),
 ('cadillac','Cadillac','MAC-26','efede7','1b1d22','d2b477','CADILLAC','FORMULA 1 TEAM','CADILLAC','11','拉斯维加斯 · 香槟')
]
# The other ten special liveries are fictional colour studies.
out=[]
atlas=Image.new('RGBA',(2048,2048),(0,0,0,0))
def text(s,rect,font='ARIALNBI.TTF'):
    x,y,w,h=rect
    face=ImageFont.truetype('C:/Windows/Fonts/'+font,155)
    a,b,c,d=face.getbbox(s)
    tile=Image.new('RGBA',(c-a,d-b))
    ImageDraw.Draw(tile).text((-a,-b),s,font=face,fill='white')
    atlas.paste(tile.resize((w,h),Image.Resampling.LANCZOS),(x,y))
for i,(id,team,code,base,second,trim,side,fin,wing,num,special) in enumerate(rows):
    out.append(dict(id=id,team=team,code=code,base=base,second=second,trim=trim,special=special,number=num))
    y=i*112
    text(side,(7,y+8,740,96))
    text(fin,(780,y+12,515,88))
    text(wing,(1330,y+11,446,90))
    text(num,(1820,y+4,202,104),'arialbi.ttf')
(root/'Atelier.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
t=Image.new('RGBA',(768,768))
d=ImageDraw.Draw(t)
yellow='#ffe32e'
for radius,wd in [(364,3),(305,3),(312,1),(261,2)]:
    d.ellipse([384-radius,384-radius,384+radius,384+radius],outline=yellow if radius!=261 else '#72747a',width=wd)
def arc(label,start,step):
    for i,ch in enumerate(label):
        f=ImageFont.truetype("C:/Windows/Fonts/arialbi.ttf",60)
        g=Image.new('RGBA',(80,80))
        ImageDraw.Draw(g).text((40,40),ch,font=f,anchor='mm',fill=yellow)
        ang=start+(i-(len(label)-1)*.5)*step
        t.alpha_composite(g.rotate(-ang,resample=Image.Resampling.BICUBIC),
            (int(344+335*sin(ang*pi/180)),int(344-335*cos(ang*pi/180))))
arc('P ZERO',0,7.8)
arc('PIRELLI',180,6.9)
for j in range(6):
    for k in (65,245):
        d.arc([53,53,715,715],k+8*j,k+8*j+4,fill=yellow,width=8)
atlas.paste(t,(0,1280))
# Vector strokes for the twin Suzuka wolves. The muzzle points to the centre of the wing.
wolf=Image.new('RGBA',(2496,1536),'#071319')
d=ImageDraw.Draw(wolf)
def poly(col,xy):
    d.polygon([(2*x,2*y) for x,y in xy],fill='#'+col)
ink='08151a'
snow='f1f4ed'
steel='738e94'
mint='00e3c4'
poly(steel,[(72,379),(270,260),(382,159),(728,73),(989,2),(931,166),(1248,59),(1020,279),(1248,282),(1093,384),(1247,468),(821,460),(995,700),(624,552),(575,683),(237,684),(112,552)])
poly(snow,[(400,194),(723,87),(965,10),(819,162),(1055,112),(879,242),(1190,197),(978,299),(1176,327),(881,396),(1050,462),(764,436),(896,589),(661,489),(565,619),(219,655),(121,535),(60,368),(241,323)])
poly(ink,[(598,145),(871,52),(753,196),(927,162),(635,340),(772,310),(492,469),(79,450),(79,378),(310,324),(362,270),(564,246),(765,110)])
poly(snow,[(68,403),(250,351),(396,304),(549,292),(385,365),(427,371),(224,428),(465,407),(343,490),(168,498)])
poly(ink,[(55,380),(179,380),(230,421),(170,473),(114,458)])
poly(ink,[(112,500),(334,445),(641,361),(502,488),(331,596),(233,623)])
poly(mint,[(330,267),(405,219),(572,206),(733,137),(562,253),(375,285)])
poly(ink,[(336,281),(371,231),(492,237),(630,193),(482,287)])
poly(snow,[(368,245),(418,264),(507,240),(424,237)])
poly('e82928',[(417,235),(451,232),(440,255),(419,259)])
for x,y,h in [(150,490,85),(209,482,36),(246,476,43),(292,461,68),(367,441,54),(428,428,38),(481,409,40)]:
    poly(snow,[(x,y),(x+37,y-14),(x+27,y+h)])
for x,y in [(219,612),(270,597),(317,574),(376,542),(427,497)]:
    poly(snow,[(x,y+10),(x+38,y-10),(x+4,y-56)])
rng=random.Random(63)
for i in range(135):
    x=rng.randint(575,1100);y=rng.randint(132,565)
    off=(y-337)*.76-82
    poly(rng.choice([steel,ink,snow,ink,snow,mint]),[(x,y),(x+rng.randrange(90,380),y+off),(x+37,y+rng.randrange(1,20))])
for i in range(22):
    x=rng.randrange(10,1200)
    poly(mint,[(x,741),(x+145,683),(x+70,731)])
atlas.paste(wolf.resize((1248,768),Image.Resampling.LANCZOS),(800,1280))
atlas.save(root/'Insignia.png',optimize=True)
