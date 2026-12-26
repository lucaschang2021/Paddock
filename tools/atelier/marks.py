"""Generate the garage's shared print atlas."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from math import sin,cos,pi
import json,random
from print_layout import record, sidewall
from wolf_print import wolf_print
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
    out.append(record(i,car))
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
atlas.paste(sidewall(),(0,1280))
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
wolf=wolf_print()
atlas.paste(wolf.resize((1248,768),Image.Resampling.LANCZOS),(800,1280))
atlas.save(root/'Insignia.png',optimize=True)
