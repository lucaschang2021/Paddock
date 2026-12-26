"""The mirrored wolf motif shared by both W17 print sets."""
import random
from math import pi,cos,sin
from PIL import Image,ImageDraw


def wolf_print():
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
    return wolf
