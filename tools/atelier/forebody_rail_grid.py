"""Print and shader coordinates for the measured Halo bands.

Use one table for Cycles, WebGL and Metal. No extra sampler, UV seam
or mesh attribute on the phone. The side strips are opaque ink masks.
Full-colour logos use two adjacent swatches (RGB on black + coverage)
to preserve the lacquer underneath without touching the tyre alpha.
"""
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
RECIPES=json.loads((HERE/'forebody_bridge.json').read_bytes())
CODES=('W17','SF-26','MCL40','RB22','AMR26','A526','FW48','VCARB-03','VF-26','R26','MAC-26')


def plates(code):
    jobs=RECIPES[code]['labels'].copy()
    if code=='FW48':
        # The flag is horizontal on the tab. Its ordinate is absolute.
        jobs.append(['sainz',-68.,734.,83.,13.4,None])
    if code=='MAC-26':
        jobs.append(['cadillac',736.,746.,56.,22.,'131418'])
    for i,data in enumerate(jobs):
        name,cx,rise,w,h,rgb,*mode=data
        if code=='W17':
            u,v,a,b=-495.,-52.,246.,62.
        elif i==0:
            u,v,a,b=-386.,0.,442.,142.
        elif len(jobs)==2:
            u,v,a,b=386.,0.,442.,142.
        else:
            u,v,a,b=386.,(45. if i==1 else -45.),442.,74.
        if rgb is None:
            delta=round(b*.5)+2
            b=delta-8
            v+=.5*delta
        else:delta=0
        left=1424+u-.5*a
        top=2840-v-.5*b
        assert 784<left and left+a<2064 and 2744<top and top+b+delta<2936
        assert left+a<1270 or left>1578
        yield name,(cx,rise,w,h),rgb,mode==['in'],(left,top,a,b),delta


def impress(board,code):
    from press import source
    from PIL import Image
    for name,box,rgb,inside,(left,top,w,h),dy in plates(code):
        if name=='sainz':
            from forebody_bridge_art import BOXES
            with Image.open(HERE/'BridgePrint.png')as sheet:pixel=sheet.crop(BOXES[name])
        else:pixel=source(name)
        x=left+.5*w-1424
        y=2840-top-.5*h
        mask=Image.new('RGBA',pixel.size,'white')
        mask.putalpha(pixel.getchannel('A'))
        board.box('000000',x,y-.5*dy,w+12,h+dy+10)
        board.place(pixel if dy else mask,x,y,w,h)
        if dy:board.place(mask,x,y-dy,w,h)


def vector(values):
    return 'vec%d('%len(values)+','.join(f'{x:.7f}'for x in values)+')'


def rail_source():
    """Directly embedded in track.glsl so the standalone tools can use it too."""
    rows=['// BEGIN RAIL IMPRESSIONS',
          '// Generated from forebody_bridge.json by forebody_rail_grid.py.',
          'float hoopCentre(float team,float u){',
          '    vec4 line=vec4(0.);',
          '    float last=0.;']
    for n,code in enumerate(CODES):
        a,b,c,d,e=RECIPES[code]['arc']
        rows.append(f'    if(team=={n}.){{line={vector([a,b,c,d])}; last={e:.7f};}}')
    rows.extend(['    return line.x+u*(line.y+u*(line.z+u*(line.w+u*last)));',
                 '}',
                 'vec3 railLetters(vec3 p,vec3 n,float team,float rise,vec3 coat,TEX_ARG){',
                 '    float side=sign(p.z);',
                 '    float facing=n.z*side;',
                 '    float centre=-p.x;',
                 '    vec4 place=vec4(0.,0.,1.,1.);',
                 '    vec4 tile=vec4(0.,0.,1.,1.);',
                 '    vec3 dye=vec3(1.);',
                 '    float maskOffset=0.;',
                 '    float flip=1.;'])
    for n,code in enumerate(CODES):
        for name,(cx,v,w,h),rgb,inside,tile,dy in plates(code):
            lower=(cx-w*.5)*.001
            upper=(cx+w*.5)*.001
            sign='<' if inside else '>'
            limit='-.04' if inside else '.04'
            rows+=[f'    if(team=={n}.&&facing{sign}{limit}&&centre>{lower:.6f}&&centre<{upper:.6f}){{ // {name}',
                   '        place='+vector([q*.001 for q in (cx,v,w,h)])+';',
                   '        tile='+vector(tile)+';']
            if rgb:
                rows.append('        dye='+vector([x/255. for x in bytes.fromhex(rgb)])+';')
            else:rows.append('        maskOffset=%.1f;'%dy)
            if inside:rows.append('        flip=-1.;')
            if name in ('sainz','cadillac'):rows.append('        rise=p.y;')
            rows.append('    }')
    rows+=['    if(tile.z<2.)return coat;',
           '    vec2 st=vec2(.5+flip*side*(p.x+place.x)/place.z,.5-(rise-place.y)/place.w);',
           '    if(rect(st)<=0.)return coat;',
           '    vec3 ink=PLATE(tile.xy,tile.zw,st);',
           '    float weight=smoothstep(.04,.27,facing*flip);',
           '    if(maskOffset>.0){',
           '        float coverage=PLATE(tile.xy+vec2(0.,maskOffset),tile.zw,st).r;',
           '        return mix(coat,clamp(ink+coat*(1.-coverage),vec3(0.),vec3(1.)),weight);',
           '    }',
           '    return mix(coat,dye,weight*ink.r);',
           '}',
           '// END RAIL IMPRESSIONS']
    return '\n'.join(rows)


if __name__=='__main__':
    print(rail_source())
