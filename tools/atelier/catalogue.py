"""Build an offline index of the exported interchange files and original stills."""
from html import escape
import json
from pathlib import Path
import sys
from comparison import FINISHES, KEYS, insert_comparison, insert_film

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


def captures(root):
    report=root/'Checks/Cameras.json'
    if not report.is_file():
        return ''
    angles=('全车','侧面','俯视','前翼','座舱','正面','车尾','底盘','进气口','轮毂','分解','特写')
    entries=[]
    for frame in json.loads(report.read_text(encoding='utf-8'))['captures']:
        settings=frame['settings']
        stem=escape(frame['stem'])
        path='Renders/'+escape(frame['folder'])+'/'+stem
        label=stem+' · '+angles[settings['view']]
        coating=FINISHES[settings['recipe']]+'　#'+escape(settings['colour'].upper())
        entries.append(f"""<figure><a class="frame" href="{path}-custom.png">
<img loading="lazy" src="{path}-custom.png" alt="{label}，{coating}"></a>
<figcaption><strong>{label}</strong><a href="{path}.glb" download>GLB ↓</a><a href="{path}-custom.blend" download>Blender ↓</a></figcaption>
<p>{coating}　光泽 {settings['gloss']}%</p><p class="mono">{frame['width']} × {frame['height']} px</p></figure>""")
    if not entries:
        return ''
    return ('<section class="details" id="captures" aria-labelledby="captureTitle">'
            '<div class="collection"><h2 id="captureTitle">自选机位<span class="mono">CYCLES</span></h2>'
            '<a class="quiet" href="Checks/Cameras.json" download>拍摄参数 ↓</a></div>'
            '<p class="shootNote">在展厅调整镜头和车漆后，用本机 Cycles 重新计算反射和阴影。点照片查看原图。</p>'
            '<div class="plates">'+''.join(entries)+'</div></section>')


def studies(root):
    if not (root/'Studio/Optics').is_dir():
        return ''
    figures=[]
    for view,title,description in (
            ('front','湿地正面','沿鼻锥观察银粉层和透明清漆反射的不同灯带，再放大轮胎看胎肩磨痕。'),
            ('cockpit','座舱俯视','侧光穿过防滚架，照亮安全带上的织纹和银黑侧箱交界的碳纤维。')):
        stem='Studio/Optics/W17-'+view
        if not all((root/(stem+ext)).is_file() for ext in ('.png','.blend')):
            raise ValueError(f'Incomplete W17 reference study {stem}')
        figures.append(f"""<figure><a class="frame" href="{stem}.png">
<img loading="lazy" src="{stem}.png" alt="W17 {title}，打开 4K 光追图"></a>
<figcaption><strong>{title} · 4K</strong><a href="{stem}.blend" download>Blender ↓</a></figcaption>
<p>{description}</p></figure>""")
    return '<div class="plates optics" id="optics">'+''.join(figures)+'</div>'


if __name__=='__main__':
    root = Path(sys.argv[1])
    template = (HERE/'catalogue.html').read_text(encoding='utf-8')
    template = insert_comparison(template)
    template = insert_film(template,root/'Studio')
    grid = json.loads((HERE.parents[1]/'Paddock/Resources/Atelier.json').read_text(encoding='utf-8'))
    entries = '\n'.join(article(car) for car in grid)
    html = template.replace('__MARK__',MARK).replace('__ENTRIES__',entries).replace('__CAPTURES__',captures(root))
    detail = studies(root)
    html = html.replace('__OPTICS__',detail)
    html = html.replace('__COVER_SET__','Studio/Optics' if detail else 'Studio')
    rail=(root/'Inspection.html').is_file()
    html=html.replace('__RAIL_NAV__','<a class="railLink" href="Inspection.html">检漆灯</a>' if rail else '')
    html=html.replace('__RAIL_LINK__','<a class="quiet" href="Inspection.html">11 队检漆短片 ↗</a>' if rail else '')
    compare='<a id="movingCoats" class="coatsLink" href="Inspection.html?left=satin&amp;right=metal">移动检漆灯对比 ↗</a>'
    html=html.replace('__RAIL_COMPARE__',compare if rail else '')
    section_link='<a class="quiet" href="Sections.html">侧箱截面对照 ↗</a>'
    html = html.replace('__SECTIONS_LINK__',section_link if (root/'Sections.html').is_file() else '')
    paint_link='<a class="quiet" href="Paints.html">33 款车队特调 ↗</a>'
    html = html.replace('__PAINTBOOK__',paint_link if (root/'Paints.html').is_file() else '')
    library = []
    for key,name in zip(KEYS,FINISHES):
        path = f'Studio/Finishes/{key}/W17-paint.blend'
        if (root/path).is_file():
            library.append(f'<a href="{path}" download="W17-{key}.blend">{name} ↓</a>')
    links = ('<details class="library"><summary>车漆的 Blender 工程</summary><div>'+
             ''.join(library)+'</div></details>') if len(library)==len(KEYS) else ''
    html = html.replace('__LIBRARY__',links)
    labels = ('GLOSS','SATIN','METALLIC','PEARL','IRIDESCENT','CHROME')
    studies_grid = ''.join(
        f'<figure><img src="Finishes/{key}.png" alt="{name}"><figcaption><b>{name}</b>'
        f'<span>{i:02d}　/　{label}</span></figcaption></figure>'
        for i,(key,name,label) in enumerate(zip(KEYS,FINISHES,labels),1))
    html = html.replace('__COAT_SHEET__',studies_grid)
    (root/'Index.html').write_text(html,encoding='utf-8',newline='\n')
    (root/'README.md').write_bytes((HERE/'guide.md').read_bytes())
