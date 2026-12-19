"""Generate the garage's shared print atlas."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from math import sin,cos,pi
import json,random
from closeups import closeup
from colourways import colours
from grid import GRID
root=Path(__file__).resolve().parents[2]/'Paddock'/'Resources'
small_print = [
    ('AMG','PETRONAS'),('hp','Shell'),('Google','OKX'),('Ford','Mobil 1'),
    ('HONDA','aramco'),('ALPINE','BWT'),('Atlassian','GULF'),('VISA','CASH APP'),
    ('TOYOTA','HAAS'),('Revolut','AUDI'),('CADILLAC','TWG')
]
out=[]
atlas=Image.new('RGBA',(2048,2048),(0,0,0,0))
def text(s,rect,font='ARIALNBI.TTF'):
    x,y,w,h=rect
    face=ImageFont.truetype('C:/Windows/Fonts/'+font,155)
    a,b,c,d=face.getbbox(s)
    tile=Image.new('RGBA',(c-a,d-b))
    ImageDraw.Draw(tile).text((-a,-b),s,font=face,fill='white')
    atlas.paste(tile.resize((w,h),Image.Resampling.LANCZOS),(x,y))
for i,car in enumerate(GRID):
    side,fin,wing=car.printing
    num=car.number
    out.append(dict(id=car.id,team=car.team,year="2026",code=car.code,base=car.base,second=car.second,
        trim=car.trim,special=car.special,number=num,signature=car.signature,finish=car.finish,gloss=car.gloss,
        wheelbase=car.wheelbase,sweep=car.nose[3],wingHeight=car.aero[0],wingBow=car.aero[1],row=i,
        closeup=closeup(car.id), **colours(car.id)))
    y=i*80
    font=('ARIALNBI.TTF','timesbd.ttf','arialbi.ttf','arialbd.ttf','arialbd.ttf','arialbd.ttf',
          'ARIALNB.TTF','arialbi.ttf','arialbi.ttf','arialbd.ttf','timesbd.ttf')[i]
    text(side,(7,y+8,740,64),font)
    text(fin,(780,y+12,515,56),'arialbd.ttf' if i!=10 else 'timesbd.ttf')
    text(wing,(1330,y+11,446,58),font)
    for j,label in enumerate(small_print[i]):
        text(label,(751+j*232,893+i*34,211,25),'arialbd.ttf')
    face=ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf",168)
    a,b,c,d=face.getbbox(num)
    digits=Image.new("RGBA",(c-a+16,d-b+16))
    ImageDraw.Draw(digits).text((8-a,8-b),num,font=face,fill=(0,0,0,0) if i==0 else 'white',
                                stroke_width=7 if i==0 else 0,stroke_fill="white")
    atlas.paste(digits.resize((202,71),Image.Resampling.LANCZOS),(1820,y+4))
(root/'Atelier.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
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
atlas.paste(t,(0,1280))
def stamp(label,rect,font="arialbd.ttf",color="white"):
    x,y,w,h=rect
    face=ImageFont.truetype("C:/Windows/Fonts/"+font,180)
    a,b,c,d=face.getbbox(label)
    tile=Image.new("RGBA",(c-a,d-b))
    ImageDraw.Draw(tile).text((-a,-b),label,font=face,fill=color)
    atlas.alpha_composite(tile.resize((w,h),Image.Resampling.LANCZOS),(x,y))

for i,label in enumerate(["CROWDSTRIKE","INEOS","PIRELLI","AKKODIS","SAP","AMG"]):
    stamp(label,(8,893+i*60,288,46),"arialbd.ttf" if i!=1 else "times.ttf")
for i,label in enumerate(["TeamViewer","Syntium","PETRONAS","","SOLERA","Snapdragon"]):
    if label: stamp(label,(315,893+i*60,412,46),"ARIALNBI.TTF" if i==1 else "arialbd.ttf")
stamp("IWC",(1234,893,234,89),"timesbd.ttf")
stamp("signify",(1234,1005,235,61))
art=ImageDraw.Draw(atlas)
for i,color in enumerate(["#f44b20","#8ed234","#19abed","#ffbc07"]):
    x,y=315+23*(i%2),1073+23*(i//2)
    art.rectangle((x,y,x+20,y+20),fill=color)
stamp("Microsoft",(369,1073,356,46))
art.rectangle((8,1013,297,1021),fill="white")
art.rectangle((8,1021,28,1058),fill="white")
art.polygon([(1492,923),(1622,923),(1554,1004),(1492,1004)],fill="#0d1114")
stamp("SAP",(1497,939,91,54))
art.ellipse((1650,902,1802,1054),outline="#141820",width=8)
art.ellipse((1654,906,1798,1050),outline="#ffffff",width=3)
for i in range(3):
    angle=i*2*pi/3
    tip=(1726+74*sin(angle),978-74*cos(angle))
    for sign,color in [(1,"#15191c"),(-1,"white")]:
        art.polygon([(1726,978),tip,(1726+9*sign*cos(angle),978+9*sign*sin(angle))],fill=color)
art.polygon([(1841,975),(1909,897),(2012,897),(1943,978)],fill="#009d90",outline="white",width=6)
art.ellipse((1832,941,1954,1063),fill="#009d90",outline="white",width=6)
art.ellipse((1851,960,1935,1044),outline="white",width=6)
art.line([(1909,901),(1957,954)],fill="white",width=6)
art.polygon([(1510,1105),(1632,1158),(1703,1169),(1652,1146),(1780,1177),(1807,1203),(1786,1160),(1670,1119)],fill="white")
art.polygon([(1574,1158),(1662,1206),(1729,1215),(1684,1186),(1779,1190)],fill="white")
# Hand-drafted charging silhouette and small cockpit display.
art.polygon([(1232,1197),(1251,1202),(1266,1186),(1255,1162),(1280,1173),(1303,1150),
    (1322,1146),(1343,1158),(1367,1160),(1394,1150),(1428,1159),(1444,1151),
    (1456,1125),(1466,1119),(1460,1150),(1446,1166),(1428,1174),(1442,1191),
    (1462,1206),(1467,1222),(1450,1215),(1433,1202),(1416,1199),(1394,1186),
    (1379,1192),(1354,1194),(1330,1208),(1347,1221),(1344,1234),(1315,1213),
    (1296,1233),(1264,1237),(1253,1246),(1243,1246),(1256,1226),(1284,1218),
    (1298,1202),(1289,1198),(1272,1214),(1254,1213)],fill="white")
stamp("N",(1490,1233,43,35))
stamp("000  /  PIT",(1549,1240,246,21))
stamp("P ZERO",(1825,1233,202,30))
# One side of a single continuous face. Text is projected separately on both wings.
wolf=Image.new("RGBA",(2496,1536),"#07090d")
d=ImageDraw.Draw(wolf)
rng=random.Random(63)
def poly(col,xy):
    d.polygon([(2*x,2*y) for x,y in xy],fill=col)
def ellipse(x,y,w,h,col):
    d.ellipse(((x-w)*2,(y-h)*2,(x+w)*2,(y+h)*2),fill=col)
ink="#07090d"
snow="#e2e6ea"
red="#d60c16"
poly("#949da6",[(0,39),(378,6),(480,180),(835,354),(505,571),(0,704)])
for i in range(4300):
    x=rng.uniform(111,949)
    y=rng.uniform(max(0,(x-421)*.45),min(632,709-x*.19))
    length=rng.uniform(26,209)*(1-.43*x/950)
    dy=rng.uniform(-.92,-.15)*length+(x-600)*.057
    if x<378 and y<330:dy=-1.35*length
    width=rng.uniform(.8,17)
    tone=int(max(5,min(244,rng.gauss(232-.26*(x-240),93))))
    poly((tone,tone+3,tone+7),[(x,y),(x+length*.42,y+dy*.35-width),(x+length,y+dy),(x+length*.45,y+dy*.41+width*.22)])
for i in range(420):
    x=rng.uniform(145,518)
    y=rng.uniform(431,630)
    poly(rng.choice([snow,"#c5c7cf","#757981",ink]),[(x,y),(x+5,y),(x+rng.uniform(-8,100),y-rng.uniform(39,138))])
poly(ink,[(140,0),(219,31),(418,0),(493,191),(459,274),(391,316),(238,419),(204,296)])
poly(snow,[(222,379),(244,193),(284,145),(406,59),(433,26),(448,155),(431,235),(364,290)])
poly(ink,[(233,357),(255,195),(302,142),(422,65),(439,179),(414,242),(357,282)])
poly(red,[(392,103),(419,76),(424,131)])
poly(red,[(247,336),(248,293),(281,313)])
ellipse(335,220,77,71,"#fcfbef")
ellipse(335,221,70,65,ink)
ellipse(334,221,63,60,"#ffa600")
for i in range(370):
    a=rng.random()*2*pi
    r=rng.uniform(16,51)
    poly(rng.choice(["#ffcf30","#ffed6b","#b7600d"]),[(334+r*cos(a),221+r*sin(a)),(338+r*cos(a),220+r*sin(a)),(334+59*cos(a),221+56*sin(a))])
ellipse(321,231,20,20,"#fff4c9")
ellipse(321,231,16,17,ink)
ellipse(331,221,4,4,"white")
poly(ink,[(0,408),(149,376),(233,460),(172,527),(0,589)])
ellipse(393,559,78,65,ink)
ellipse(389,562,68,56,red)
ellipse(397,568,66,53,ink)
poly(ink,[(0,633),(182,621),(358,554),(383,598),(270,716),(0,768)])
ellipse(66,582,163,115,red)
ellipse(66,574,166,112,"#ced3d9")
for i in range(109):
    x=rng.uniform(0,213)
    y=624-x*x*.0014+rng.uniform(-31,32)
    ellipse(x,y,4,3,"#62686e")
    ellipse(x,y-2,3,2,"white")
for x,y,w,h in [(9,704,62,67),(89,696,65,77),(164,674,73,87),(250,651,69,96)]:
    poly(snow,[(x,y),(x+w,y-10),(x+w*.52,y+h),(x+w*.29,y+h-7)])
    poly("#999fa7",[(x+w*.7,y),(x+w,y-10),(x+w*.52,y+h)])
atlas.paste(wolf.resize((1248,768),Image.Resampling.LANCZOS),(800,1280))
atlas.save(root/'Insignia.png',optimize=True)
