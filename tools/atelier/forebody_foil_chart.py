"""One signed inspection sheet for the Mercedes print and embossed normal."""
from pathlib import Path

from PIL import Image, ImageDraw

from forebody_joint_plate import get, sha, style, write_json, publish, remove_sources, INK, LIGHT, GREY, SWATCH


def plate(work, info, labels, measure):
    folder, study, dest = (work/p for p in ('profile', 'checks', 'audit'))
    path = study/'W17-Foil.json'
    board = dest/'W17-Foil.webp'
    primary = get(study/'W17-Front.json')
    source = primary['panels']['crest']
    assert primary['current'] == info['installed']
    photo = work.parent/'shared'/'reference'/source['photo']
    assert photo.name == 'gp-mercedes-4.webp'
    assert sha(photo) == source['hash'] and sha(dest/primary['file']) == primary['sha256']
    inputs = dict(**info, sheet=sha(Path(__file__)), photograph=source['hash'], exposure=primary['sha256'])
    old = get(path) if path.exists() else None
    if old and old['sources'] == inputs and board.exists() and sha(board) == old['sha256']:
        print('Current W17 foil')
        return
    width, height = 3000, 2400
    sheet = Image.new('RGB', (width, height), INK)
    pen = ImageDraw.Draw(sheet)
    aqua = SWATCH['W17']

    def txt(x, y, s, n, col=LIGHT, weight='regular', anchor='lt'):
        pen.text((x, y), s, font=style(n, weight), fill=col, anchor=anchor)

    txt(64, 39, 'W17', 75, aqua, 'bold')
    txt(357, 53, '星徽印刷与压纹', 61, LIGHT, 'bold')
    txt(2936, 71, 'PADDOCK     /     M A T E R I A L    L A B       2026', 37, GREY, 'mono', 'rt')
    pen.line((64, 153, 2936, 153), fill='#474e56', width=2)
    txt(64, 193, '赛道实拍', 36, GREY)
    txt(1024, 193, '本版渲染', 36, GREY)
    with Image.open(photo) as original:
        a = original.crop(tuple(source['crop'])).convert('RGB')
    x, y, w, h = source['cells'][2]
    with Image.open(dest/primary['file']) as mask:
        b = mask.crop((x, y, x+w, y+h)).convert('RGB')
    for j, image in enumerate((a, b)):
        assert abs(image.width/image.height-938/836) < .003
        sheet.paste(image.resize((938, 836), Image.Resampling.LANCZOS), (64+960*j, 256))
    pen.rectangle((1984, 256, 2935, 1091), fill='#1b1f25')
    txt(2038, 312, '车标套准', 49, LIGHT, 'bold')
    txt(2038, 398, '印刷亮部与凸起区域的交并比', 37, GREY)
    files, notes, rows = {}, {}, []
    for j, label in enumerate(('调整前', '调整后')):
        tiles = []
        for k in labels:
            key = 'W17-Channel-'+str(j)+'-'+k
            note = study/(key+'.json')
            item = get(note)
            target = folder/(key+'.png')
            assert not target.is_symlink() and not note.is_symlink()
            assert item['sources'] == info and item['stage'] == j and item['name'] == k
            assert sha(target) == item['sha256']
            with Image.open(target) as img:
                assert list(img.size) == info['size']
                tiles.append(img.convert('RGB'))
            files[target.name] = item['sha256']
            notes[note] = sha(note)
        row, mask = measure(*tiles[:2])
        rows.append(row)
        tiles.append(Image.fromarray(mask))
        for i, title in enumerate(('基础色', '压纹高度', '金属度', '两层重叠')):
            x, y = 64+724*i, 1190+j*586
            txt(x, y-67, label+'   /   '+title, 35, (LIGHT, aqua)[j], 'bold')
            sheet.paste(tiles[i], (x, y))
        x = 2038+j*444
        txt(x, 523, label, 35, GREY)
        txt(x-2, 598, f"{row['iou']:.1%}", 99, (LIGHT, aqua)[j], 'mono')
    assert rows[1]['iou'] > .89 and rows[1]['iou']-rows[0]['iou'] > .23
    for i, (s, c) in enumerate([('重叠', '#68e4cc'), ('仅印刷', '#faaa6d'), ('仅凸起', '#779cff')]):
        x = 2038+i*266
        pen.ellipse((x, 794, x+28, 822), fill=c)
        txt(x+46, 791, s, 33)
    txt(2038, 905, '压纹中心向座舱方向移动 6 mm。', 37)
    txt(2038, 974, '三根辐条沿各自的中心线收口。', 37)
    txt(64, 2325, '下图为同一正交机位的独立通道。交并比衡量模型内部的套准程度，实拍仅作外观参照。', 32, GREY)
    txt(2936, 2325, '700 × 500 px    /    0.4 mm per pixel', 32, GREY, 'mono', 'rt')
    token = publish(board, sheet, old and old['sha256'])
    receipt = dict(sources=inputs, file=board.name, sha256=token, dimensions=sheet.size, channels=files,
                   criteria=dict(space='Standard sRGB', window=[101, 71, 610, 430], inkRedAbove=210, heightAbove=74),
                   rows=rows)
    write_json(path, receipt)
    assert get(path)['sha256'] == sha(board)
    remove_sources(folder, files)
    for note, value in notes.items():
        assert note.parent == study and note.suffix == '.json' and not note.is_symlink() and sha(note) == value
        note.unlink()
    print('W17 foil', rows)
