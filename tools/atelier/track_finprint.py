"""Circuit rear-wing prints. Nominal X and height in millimetres.

The colour breaks follow the folded outer panel. Driver-side artwork
is built separately so lettering remains readable on the other side.
"""
from PIL import Image, ImageDraw, ImageChops
from press import source
from print_frame import W, K

DARK = '0d0e13'


def _player(b):
    # Recompose the two-deck application from its original horizontal artwork.
    mark = source('player', W)
    b.place(mark.crop((72, 0, 268, 68)), 2247 if not b.back else 2199, 574, 197, 63)
    b.place(mark.crop((0, 0, 72, 59)), 2125 if not b.back else 2321, 579, 45, 38)
    b.place(mark.crop((268, 4, 342, 56)), 2223, 519, 86, 65)
    for s in (-1, 1):
        b.box(W, 2223+s*72, 521, 36, 6)


def _star():
    # The source supplies a white outline and knockout. Separate the black
    # ground, red crown and blue 0,0 return on the installed badge.
    src = source('estrella', W)
    out = Image.new('RGBA', src.size)
    draw = ImageDraw.Draw(out)
    draw.ellipse((1, 24, 318, 252), fill='#0c0e12')
    draw.ellipse((123, 1, 197, 71), fill='#141519')
    draw.ellipse((147, 11, 174, 40), fill='#d91225')
    # The bottom of the one-colour artwork is a knockout. Fill it
    # in blue but leave the light figures legible on the turning surface.
    alpha = src.getchannel('A')
    foot = Image.new('L', src.size)
    ImageDraw.Draw(foot).ellipse((6, 28, 314, 251), fill=255)
    ImageDraw.Draw(foot).rectangle((0, 0, 319, 195), fill=0)
    out.alpha_composite(src)
    out.paste('#355492', mask=ImageChops.multiply(alpha, foot))
    out.paste('#cad5f3', mask=ImageChops.multiply(ImageChops.invert(alpha), foot))
    return out


def _mobil():
    mark = source('mobil1', W).copy()
    d = ImageDraw.Draw(mark)
    d.rectangle((69, 0, 129, 68), fill=(0, 0, 0, 0))
    d.ellipse((72, 17, 126, 68), fill='#e50817')
    d.ellipse((87, 31, 111, 55), fill=(0, 0, 0, 0))
    return mark


def _cash():
    brand = source('cashapp')
    badge = source('cashapp', W).copy()
    # Preserve the negative dollar glyph in the single-ink icon.
    mask = brand.getchannel('R').crop((0, 0, 76, 75))
    counter = ImageChops.invert(mask)
    patch = badge.crop((0, 0, 76, 75))
    patch.putalpha(ImageChops.multiply(patch.getchannel('A'), counter))
    badge.paste(patch, (0, 0))
    return badge


def dress(b, c):
    # The cropped panel begins aft of the engine cover. Keep the white or
    # black base of Cadillac on the corresponding side.
    name = c.id
    ground = {'rb':'101332', 'redbull':'0c1332', 'aston_martin':'0a1716',
              'audi':c.second, 'cadillac':c.base if b.back else c.second}.get(name, DARK)
    b.poly(ground, (1839,173), (2640,173), (2640,965), (1839,965))
    if name == 'mercedes':
        b.art('snapdragon', 2213, 835, 415, 79, W)
        b.art('crowdstrike', 2219, 719, 419, 46, W)
        b.art('petronastext', 2256, 410, 127, 25, W)
        b.art('primax', 2255, 374, 120, 28, W)
    elif name == 'ferrari':
        b.art('shell', 2363 if not b.back else 2039, 803, 76, 73)
        b.art('vpower', 2161 if not b.back else 2241, 800, 314, 57, W)
        b.art('peroni', 2257, 703, 287, 57, W)
        b.art('nastro', 2335 if not b.back else 2179, 659, 130, 19, W)
        b.art('azzurro', 2187 if not b.back else 2327, 659, 137, 19, W)
        b.art('00', 2248, 622, 114, 34, W)
    elif name == 'mclaren':
        b.poly(c.base, (1897,902), (2447,932), (2444,622), (2036,543), (1933,724))
        b.art('dropbox', 2186, 828, 390, 78, K)
        b.art('groq', 2255, 420, 176, 54, W)
    elif name == 'redbull':
        b.poly('131d43', (1840,932), (2499,932), (2499,666), (1840,730))
        b.place(_mobil(), 2178, 822, 457, 101)
        _player(b)
    elif name == 'aston_martin':
        b.poly(c.base, (1843,878), (2473,906), (2473,545), (1911,479))
        b.art('coinbase', 2157, 843, 449, 85, W)
        b.art('servicenow', 2168, 601, 312, 46, W)
        b.art('arm', 1983, 897, 101, 27, W)
    elif name == 'alpine':
        b.poly(c.second, (1888,916), (2431,916), (2431,648), (1978,584), (1915,676))
        b.art('eni', 2164, 748, 416, 151, '131f50')
        word = source('indramind', W)
        b.place(word.crop((86,0,320,40)), 2267, 558, 243, 36)
        b.place(word.crop((0,0,76,40)), 2267, 509, 98, 48)
    elif name == 'williams':
        b.poly('24286e', (1842,905), (2412,905), (2412,710), (1917,602))
        b.poly('f5f5f2', (1900,605), (2412,725), (2364,418), (1955,418))
        b.art('komatsu', 2145, 858, 437, 78, W)
        b.place(_star(), 2157, 603, 300, 190)
    elif name == 'rb':
        b.poly('0a0e1a',(1858,908),(2500,958),(2500,306),(1936,306))
        b.poly('142054',(1898,949),(2408,951),(1898,767))
        b.art('visa', 2230, 804, 142, 45, W)
        bull = source('rb', W)
        b.place(bull.crop((0,0,251,215)), 2229, 696, 199, 152)
        b.place(_cash(), 2227, 598, 149, 34)
        b.art('hugo', 2228, 532, 138, 30, W)
    elif name == 'haas':
        b.poly('f5f5f2', (1910,890), (2421,890), (2421,577), (2285,309),
               (2080,313), (1929,607))
        b.art('playngocolour', 2159, 775, 404, 107)
        lion = source('singha', K)
        b.place(lion.crop((0,0,320,278)), 2215, 579, 215, 203)
        b.text('LEMON SODA', 2211, 455, 162, 24, K)
    elif name == 'audi':
        b.line(c.trim, 7, (2454,905), (2454,762), (2444,686), (2401,581), (2359,477))
    elif name == 'cadillac':
        b.art('ifs', 2181, 817, 396, 145, K if b.back else c.base)
    else:
        raise ValueError(name)
