"""The two-colour break is one line through the Cadillac letters.

Manual cubic controls in the enlargement of the oblique/side reference.
Black above, white below on the dark flank. No photograph is sampled
during generation. The six counters remain separate closed contours.
"""
from pathlib import Path
from functools import lru_cache
import hashlib

# Trace units; Y grows down and the uninterrupted paint break is Y=218.
LEFT,TOP,RIGHT,BOTTOM=78,126,846,306
BREAK=218
CENTER=1016.
SPLIT=585.+.014*(1000.-CENTER)
SPAN=550.
SCALE=SPAN/(RIGHT-LEFT)
RAKE=.014
HEIGHT=(BOTTOM-TOP)*SCALE
DIE=Path(__file__).with_name('CadillacLine.png')

# The 'C' terminal, upstroke and bottom loop all share this boundary.
FIELD=[
    (LEFT,218),(128,218),
    (138,218,139,216,137,208),
    (123,170,188,140,241,146),
    (235,154),
    (201,150,129,187,180,211),
    (207,183,287,134,331,141),
    (374,148,335,197,273,215),
    (245,224,222,226,199,225),
    (176,256,176,281,196,280),
    (232,279,262,237,312,211),
    (332,201,345,199,370,207),
    (329,253),
    (319,267,335,266,347,251),
    (373,224,405,193,440,204),
    (476,166),(498,166),(424,253),
    (413,266,429,265,442,251),
    (482,202),(505,202),(466,251),
    (457,264,478,268,499,243),
    (493,234,528,181,559,168),
    (586,156,596,182,524,236),
    (505,250,506,269,541,258),
    (549,255,556,249,560,243),
    (553,235,589,183,620,168),
    (647,156,659,182,585,236),
    (564,252,573,276,608,243),
    (635,216,662,191,713,205),
    (672,252),
    (662,265,677,264,692,246),
    (724,207,759,183,780,202),
    (795,216,767,243,757,239),
    (746,234,787,207,764,207),
    (746,207,700,269,738,263),
    (758,261,780,234,795,218),
    (RIGHT,218),(RIGHT,BOTTOM),(LEFT,BOTTOM)]
COUNTERS=[
    [(210,216),(242,214,342,181,337,155),
     (332,142,258,164,210,216)],
    [(337,212),(347,212,300,263,285,263),
     (269,263,323,212,337,212)],
    [(432,212),(423,223,390,262,377,262),
     (361,262,411,208,432,212)],
    [(519,233),(526,216,557,178,572,174),
     (582,174,560,201,519,233)],
    [(580,233),(588,214,621,177,633,174),
     (644,174,617,207,580,233)],
    [(681,210),(691,210,645,261,630,261),
     (615,261,664,210,681,210)]]
DOT=[(500,184),(503,174,525,171,524,184),
     (521,199,496,200,500,184)]


def outline(poles):
    p=poles[0]
    yield p
    for segment in poles[1:]:
        if len(segment)==6:
            a,b,c,d,e,f=segment
            for j in range(1,33):
                t=j/32
                s=1-t
                yield (s**3*p[0]+3*s*s*t*a+3*s*t*t*c+t**3*e,
                       s**3*p[1]+3*s*s*t*b+3*s*t*t*d+t**3*f)
        else:
            assert len(segment)==2
            yield segment
        p=segment[-2:]


@lru_cache(maxsize=1)
def film():
    """Single-channel coverage. A grey sample is edge AA, never opacity."""
    from PIL import Image,ImageDraw
    k=6
    out=Image.new('L',((RIGHT-LEFT)*k,(BOTTOM-TOP)*k),0)
    pen=ImageDraw.Draw(out)
    for shape in [FIELD,DOT,*COUNTERS]:
        p=[(round((x-LEFT)*k),round((y-TOP)*k)) for x,y in outline(shape)]
        pen.polygon(p,fill=255 if shape in (FIELD,DOT)else 0)
    return out.resize((out.width//3,out.height//3),Image.Resampling.LANCZOS)


def pigment(board,high,low):
    """The light and dark flanks carry readable opposite-polarity lettering."""
    # Use the same reader direction as the original art on the shoulder.
    def position(x,y):
        offset=(x-(LEFT+RIGHT)/2)*SCALE*(1 if board.back else -1)
        return -CENTER+offset,SPLIT+(BREAK-y)*SCALE+RAKE*offset
    def strokes(shape):
        return [position(x,y) for x,y in outline(shape)]
    board.poly(low,*strokes([(LEFT,TOP),(RIGHT,TOP),(RIGHT,BOTTOM),(LEFT,BOTTOM)]))
    for shape in [FIELD,DOT,*COUNTERS]:
        board.poly(high if shape in (FIELD,DOT)else low,*strokes(shape))


if __name__=='__main__':
    import io
    data=io.BytesIO()
    film().save(data,format='PNG')
    content=data.getvalue()
    if DIE.exists():
        assert DIE.read_bytes()==content
    else:
        with DIE.open('xb')as fp:fp.write(content)
    print(DIE.name,len(content),hashlib.sha256(content).hexdigest())
