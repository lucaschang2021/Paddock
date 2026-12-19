"""Build an offline index of the exported interchange files and original stills."""
from html import escape
import json
from pathlib import Path
import sys
from comparison import FINISHES, insert_comparison

HERE = Path(__file__).resolve().parent
MARK = ('<svg class="mark" viewBox="0 0 38 30" aria-hidden="true">'
        '<path fill-rule="evenodd" d="M0 29 12 1H30Q40 1 36 10L33 16Q31 20 25 20H14L10 29ZM17 13H25L27 8H19Z"/></svg>')


def article(car):
    stem = car['code'].replace(' ','-')
    paint = FINISHES[car['finish']]
    car = {k:escape(str(v)) for k,v in car.items()}
    return f"""<article data-stem="{stem}" data-team="{car['id']}" style="--base:#{car['base']};--second:#{car['second']};--trim:#{car['trim']}">
<a class="frame" href="Studio/{stem}-hero.png"><img src="Studio/{stem}-hero.png" alt="{car['code']} 全车，打开原尺寸光追图"></a>
<div class="title"><h3>{car['team']}</h3><div class="code">{car['code']}</div></div>
<div class="finish"><span class="paint"><i class="chip"></i>{car['special']}　{paint}</span><span class="signature">{car['signature']}</span></div>
<div class="file">
<a class="viewer" href="Paddock-Atelier.html?team={car['id']}">三维展厅</a>
<a class="format" href="STEP/{stem}.step" download>STEP</a><a class="format" href="GLB/{stem}.glb" download>GLB</a>
<a class="format" href="Studio/{stem}-hero.blend" download>Blender</a>
</div></article>"""


if __name__=='__main__':
    root = Path(sys.argv[1])
    template = (HERE/'catalogue.html').read_text(encoding='utf-8')
    template = insert_comparison(template)
    grid = json.loads((HERE.parents[1]/'Paddock/Resources/Atelier.json').read_text(encoding='utf-8'))
    entries = '\n'.join(article(car) for car in grid)
    html = template.replace('__MARK__',MARK).replace('__ENTRIES__',entries)
    (root/'Index.html').write_text(html,encoding='utf-8',newline='\n')
    (root/'README.md').write_bytes((HERE/'guide.md').read_bytes())
