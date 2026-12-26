"""Bake the independent helmet transfers from authored curves and local marks.

Requires NumPy and Pillow only for this offline authoring step. Cycles packs
the finished maps. RGB carries sRGB pigment, alpha carries metallic coverage.
The wide strip at the foot of the map belongs to the anti-glare visor tape.
Source images of the helmets are never read by this program.
"""
from argparse import ArgumentParser
from math import cos, pi, sin, tau
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from press import source


ROOT = Path(__file__).resolve().parent / 'track_helmet_art'
W, K = 'eeeef0', '0c0d11'
# In the design frame, x runs from -400 to +400 around the mould. Zero is
# the centreline and +x reads to screen right from the front. y runs down
# from the crown in millimetres. Keep eight units of guard space at the top.
S = 4096/800
TAPE = 323
EXTRA = {'admin', 'bell', 'castore', 'confluent', 'elemis', 'etoro', 'finetwork',
         'flexicar', 'kitkat', 'ln', 'paulaner', 'piquadro', 'pure', 'telcel',
         'vista', 'whatsapp'}


def rgb(h):
    return tuple(bytes.fromhex(h))


class Plate:
    def __init__(self, ground, metal=.23):
        self.image = Image.new('RGB', (4096, 2048), rgb(ground))
        self.metal = Image.new('L', self.image.size, round(255*metal))
        self.paint = ImageDraw.Draw(self.image)
        self.mask = ImageDraw.Draw(self.metal)
        self.used = set()

    def primitive(self, kind, colour, points, both=False, metal=.23, **kwargs):
        for sign in ((-1, 1) if both else (1,)):
            coords = [(round(S*(400+x*sign)), round(S*(8+y))) for x, y in points]
            getattr(self.paint, kind)(coords, fill=rgb(colour), **kwargs)
            getattr(self.mask, kind)(coords, fill=round(255*metal), **kwargs)

    def poly(self, colour, *points, both=False, metal=.23):
        self.primitive('polygon', colour, points, both, metal)

    def stripe(self, colour, width, *points, both=False, metal=.23):
        self.primitive('line', colour, points, both, metal, width=round(width*S), joint='curve')

    def box(self, colour, x, y, w, h, both=False, metal=.23):
        self.poly(colour, (x-w/2, y-h/2), (x+w/2, y-h/2), (x+w/2, y+h/2),
                  (x-w/2, y+h/2), both=both, metal=metal)

    def dot(self, colour, x, y, w, h, both=False, metal=.23):
        for side in ((-1, 1) if both else (1,)):
            cx = x*side
            self.primitive('ellipse', colour, ((cx-w/2, y-h/2), (cx+w/2, y+h/2)), metal=metal)

    def band(self, colour):
        self.box(colour, 0, TAPE, 402, 32, metal=.08)

    def sticker(self, image, x, y, width, height, both, angle, metal):
        k = min(S*width/image.width, S*height/image.height)
        image = image.resize((max(1, round(image.width*k)), max(1, round(image.height*k))),
                             Image.Resampling.LANCZOS)
        for sign in ((-1, 1) if both else (1,)):
            tag = image.rotate(sign*angle, Image.Resampling.BICUBIC, expand=True) if angle else image
            p = (round(S*(400+sign*x)-tag.width*.5), round(S*(8+y)-tag.height*.5))
            alpha = tag.getchannel('A')
            self.image.paste(tag, p, alpha)
            self.metal.paste(round(metal*255), (p[0], p[1], p[0]+tag.width, p[1]+tag.height), alpha)

    def logo(self, key, x, y, width, height, ink=None, both=False, angle=0, flip=False):
        self.used.add(key)
        if key.startswith('monster') or key.startswith('heineken'):
            # The icon and lettering use separate inks on the mould.
            root = key.partition('-')[0]
            badge = Image.open(ROOT/(root+'.png')).convert('RGBA')
            boxes = {'monster-icon': (17, 32, 108, 161), 'monster-type': (109, 58, 305, 119),
                     'heineken-icon': (98, 53, 159, 113), 'heineken-type': (46, 113, 213, 145)}
            badge = badge.crop(boxes[key])
            alpha = badge.getchannel('A')
            badge = Image.new('RGBA', badge.size, rgb(ink))
            badge.putalpha(alpha)
        elif key in EXTRA:
            badge = Image.open(ROOT/(key+'.png')).convert('RGBA')
            if ink:
                alpha = badge.getchannel('A')
                if key == 'whatsapp':
                    from PIL import ImageChops
                    white = badge.getchannel('R').point(lambda x: max(0, min(255, 4*(x-165))))
                    alpha = ImageChops.multiply(alpha, white)
                badge = Image.new('RGBA', badge.size, rgb(ink))
                badge.putalpha(alpha)
        else:
            badge = source(key, ink)
        if flip:
            badge = badge.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        self.sticker(badge, x, y, width, height, both, angle, .063)

    def legend(self, number, x, y, width, height, colour, stroke=None, weight=5, both=False, angle=0):
        # The project already uses this Windows face in print_layout.py. The
        # fallback preserves the numeric legend on non-Windows authoring hosts.
        try:
            font = ImageFont.truetype('arialbi.ttf', 200)
        except OSError:
            font = ImageFont.load_default(size=180)
        label = Image.new('RGBA', (int(font.getlength(number))+160, 320))
        draw = ImageDraw.Draw(label)
        draw.text((24, 4), number, font=font, fill='#'+colour, stroke_width=weight if stroke else 0,
                  stroke_fill='#'+(stroke or colour))
        label = label.crop(label.getbbox()).resize((round(width*S), round(height*S)),
                                                  Image.Resampling.LANCZOS)
        self.sticker(label, x, y, width, height, both, angle, .43)

    def field(self, rows, shader):
        """Apply a periodic pigment pattern in the same coordinates as the loft."""
        x = np.arange(4096, dtype='f')[None, :]/S-400
        for first in range(0, round((8+rows)*S), 80):
            y = np.arange(first, first+80, dtype='f')[:, None]/S-8
            colours, coverage = shader(x, y)
            self.image.paste(Image.fromarray(colours.astype('uint8')), (0, first))
            self.metal.paste(Image.fromarray(coverage.astype('uint8')), (0, first))

    def crown(self, draw, metallic=.36):
        # Project a horizontal dial onto the pole. This keeps large numerals
        # and crests legible at the otherwise singular top of the revolved UV.
        sheet = Image.new('RGBA', (1200, 1200))
        draw(ImageDraw.Draw(sheet))
        rgba = np.asarray(sheet)
        a = (np.arange(4096)[None, :]/4096-.5)*tau
        y = np.arange(round(63*S))[:, None]/S-8
        r = np.interp(y, [0, .4, 1.9, 6.9, 18.9, 37.9, 60.9], [0, 11, 24, 47, 75, 99, 115])
        u = np.clip(600+6*r*np.sin(a), 0, 1199).astype('i')
        v = np.clip(600+6.44*r*np.cos(a), 0, 1199).astype('i')
        ink = Image.fromarray(rgba[v, u])
        alpha = ink.getchannel('A')
        self.image.paste(ink, (0, 0), alpha)
        self.metal.paste(round(255*metallic), (0, 0, ink.width, ink.height), alpha)

    def save(self, path):
        size = (2048, 1024)
        result = self.image.resize(size, Image.Resampling.LANCZOS)
        result.putalpha(self.metal.resize(size, Image.Resampling.LANCZOS))
        result.save(path, compress_level=8)
        print(path.stem, path.stat().st_size, *sorted(self.used), flush=True)


def russell(silver=False):
    blue = '9fddff' if silver else '65bff7'
    black = '0b1123'
    coat = 'bfc4cc' if silver else '79c4ff'
    p = Plate(coat, .69 if silver else .34)
    # The channel between both black shoulders carries the Stuttgart star.
    p.poly(black, (57, 9), (351, 14), (400, 25), (400, 51), (198, 75), (44, 87),
           (49, 48), both=True)
    p.stripe(blue, 2, (53, 42), (192, 38), (400, 42), both=True)
    p.stripe(black, 1.5, (0, 184), (53, 184), (81, 164), (197, 147), (216, 121), both=True)
    p.stripe(black, 1.5, (313, 99), (400, 89), both=True)
    p.stripe(black, 1.6, (0, 201), (55, 201), (78, 190), (193, 172), (400, 165), both=True)
    p.stripe(black, 1.4, (4, 251), (77, 238), (240, 224), (274, 212), (400, 212), both=True)
    p.poly(black, (50, 234), (73, 201), (222, 180), (191, 208), (78, 225), both=True)
    p.poly(black, (78, 195), (94, 160), (188, 148), (169, 181), (104, 191), both=True)
    p.poly(black, (-53, 254), (-33, 230), (33, 230), (53, 254), (39, 285), (-39, 285))
    # Slanted, squared racing digits drawn once and applied without
    # mirroring the reading direction on the far side of the shell.
    number = Image.new('RGBA', (870, 548))
    pen = ImageDraw.Draw(number)
    for points in (
            [(31, 3), (123, 3), (116, 33), (63, 33), (59, 48),
             (111, 48), (91, 133), (3, 133)],
            [(130, 3), (215, 3), (201, 60), (195, 68), (198, 78),
             (184, 133), (98, 133), (105, 101), (155, 101), (160, 81),
             (110, 81), (118, 49), (168, 49), (172, 33), (123, 33)],
            [(52, 78), (71, 78), (65, 102), (46, 102)]):
        path = [(4*x, 4*y) for x, y in points]
        pen.polygon(path, '#'+coat)
        pen.line(path+[path[0]], '#0e1f48', 12, joint='curve')
    p.sticker(number, 263, 130, 121, 79, True, 2, .43)
    p.logo('benz', 0, 57, 47, 38, black)
    p.logo('solera', 139, 27, 122, 15, W, both=True, angle=2)
    for x in (102, 200):
        p.logo('crowdstrike', x, 57, 84, 12, W, both=True, angle=5)
    p.logo('signify', 145, 168, 54, 11, W, both=True, angle=9)
    p.logo('akkodis', 124, 207, 88, 13, W, both=True, angle=8)
    p.logo('nu', 0, 253, 44, 24, W)
    p.logo('whatsapp', 0, 182, 22, 15, black)
    p.logo('petronastext', 357, 132, 66, 14, black, both=True)
    p.crown(lambda d: d.ellipse((309, 322, 891, 863), '#2c4980', '#101934', 18))
    p.crown(lambda d: d.polygon([(388, 490), (582, 342), (830, 420), (658, 690), (407, 723)],
                                '#00ccb6' if silver else '#ed3390'))
    p.band('e4e2db' if silver else black)
    ink = black if silver else W
    p.logo('petronastext', 0, TAPE, 137, 16, ink)
    p.logo('adidas', 94, TAPE, 30, 14, ink, both=True)
    p.logo('g42', 132, TAPE, 34, 14, ink, both=True)
    return p


def hamilton():
    red, gold, yellow = 'b41e23', 'd79831', 'ffd524'
    p = Plate(yellow, .19)
    p.poly('f3b740', (33, 15), (61, 25), (297, 22), (317, 66), (74, 64),
           (31, 77), both=True, metal=.56)
    p.stripe(red, 2, (30, 75), (66, 61), (299, 63), (335, 46), (400, 46), both=True)
    p.stripe(red, 1.7, (33, 75), (51, 27), (61, 12), (71, 23), (301, 20), both=True)
    p.stripe(red, 2., (34, 95), (64, 82), (294, 82), (330, 106), (400, 106), both=True)
    for i in range(3):
        y = 114+33*i
        p.poly('f0b839', (68, y), (198, y-7), (312, y-15), (269, y+1), (144, y+8),
               (76, y+8), both=True, metal=.63)
        p.stripe(red, 1.8, (66, y+9), (170, y+6), (276, y-7), (313, y-21), both=True)
        for j in range((3, 3, 1)[i]):
            x = 212+19*j
            p.poly(red, (x, y-7), (x+32, y-14), (x, y-4), both=True)
            for colour, size in [(red, 7.7), (yellow, 4.5)]:
                star = [(x+sin(k*pi/5)*size*(1 if k%2 == 0 else .45),
                         y-5-j*2-cos(k*pi/5)*size*(1 if k%2 == 0 else .45)) for k in range(10)]
                p.poly(colour, *star, both=True)
    p.poly('eeb440', (60, 272), (93, 230), (74, 202), (314, 182), (392, 154),
           (400, 168), (400, 252), (144, 252), both=True, metal=.53)
    p.stripe(red, 2, (0, 258), (44, 249), (91, 186), (268, 174), (352, 133), (400, 133), both=True)
    p.stripe(red, 2, (0, 203), (70, 199), (105, 191), (317, 177), (400, 155), both=True)
    p.stripe(red, 2, (59, 273), (79, 244), (56, 219), (66, 211), (92, 241), (75, 272), both=True)
    p.stripe(gold, 3, (93, 251), (165, 247), (269, 239), (311, 229), (400, 240), both=True)
    p.logo('shield', 0, 49, 46, 41)
    p.logo('uc', 93, 45, 25, 22, both=True)
    p.logo('unicredit', 166, 45, 104, 20, K, both=True)
    p.logo('bitdefender', 172, 70, 114, 13, K, both=True)
    p.legend('44', 266, 72, 44, 14, yellow, red, 9, both=True)
    p.logo('shell', -22, 223, 15, 14)
    p.logo('vpower', 10, 223, 40, 12, K)
    p.logo('vista', 0, 243, 30, 14, K)
    p.logo('zyn', 0, 184, 32, 11, '1369a0')
    p.logo('peroni', 365, 202, 65, 20, K, both=True)
    p.band(yellow)
    p.box(W, 0, TAPE, 128, 31, metal=.035)
    p.logo('hp', 0, TAPE, 19, 19)
    p.logo('richardmille', 105, TAPE, 72, 12, K, both=True)
    p.logo('raybanplain', 157, TAPE, 26, 11, K, both=True)
    return p


def norris():
    p = Plate('e4ff12')
    # Periodic isocontours produce round loops and elongated, closed islands.
    def labyrinth(x, y):
        t = x*tau/800
        u = 12*t + 1.8*np.sin(7*t-.088*y) + .62*np.cos(4*t+.134*y)
        v = .099*y + .98*np.cos(16*t-.03*y) + 1.13*np.sin(11*t+.046*y)
        f = np.sin(u) + .97*np.cos(v) + .32*np.sin(24*t-.10*y)
        dark = (np.abs(f) < .577) | ((f > 1.97) & (np.sin(2*u) > -.41))
        colours = np.where(dark[:, :, None], rgb('121417'), rgb('d3fb02'))
        return colours, np.where(dark, 58, 27)
    p.field(286, labyrinth)

    def champion(d):
        points = [(475, 427), (695, 427), (638, 715), (709, 715), (684, 804), (444, 804),
                  (463, 715), (519, 715), (554, 548), (452, 548)]
        d.polygon(points, '#dda935', '#171305', 23)
    p.crown(champion, .84)
    p.poly(K, (61, 32), (114, 12), (378, 23), (390, 53), (119, 49), (84, 109),
           (54, 114), both=True)
    p.logo('monster-type', 195, 34, 112, 23, W, both=True)
    p.logo('monster-icon', 95, 64, 32, 45, '66ce22', both=True, angle=22)
    p.dot('d3fb02', 0, 53, 91, 29)
    p.logo('okx', 0, 53, 73, 17, K)
    p.poly(K, (61, 154), (127, 154), (112, 209), (95, 255), (79, 245),
           (94, 188), (56, 188), both=True)
    p.logo('etihad', 87, 178, 44, 11, W, both=True)
    p.dot('d3fb02', 0, 235, 80, 52)
    p.logo('androidtext', 0, 228, 63, 12, K)
    p.logo('android', 0, 246, 27, 12, K)
    p.dot('d3fb02', 235, 127, 61, 72, both=True)
    p.logo('ln', 235, 127, 38, 43, K, both=True, angle=-4)
    p.logo('pure', 0, 19, 94, 20, K)
    p.band(W)
    p.box(K, 83, TAPE, 46, 29, both=True)
    p.logo('mclaren', 0, TAPE, 90, 14)
    p.logo('mastercard', 83, TAPE, 26, 16, both=True)
    p.logo('dropbox', 134, TAPE, 47, 15, K, both=True)
    return p


def verstappen():
    red, blue, navy = 'd31126', '0839ba', '0d112e'
    p = Plate('e4e5eb', .32)
    # A prismatic red crown and a silver keyline above the blue face strip.
    p.box(red, 0, 12, 810, 47, metal=.51)
    p.box(blue, 0, 116, 810, 110, metal=.53)
    p.box(blue, 0, 62, 810, 3, metal=.45)
    p.box(red, 0, 38, 810, 2, metal=.42)
    p.box('9e9fa9', 0, 68, 810, 4, metal=.85)
    p.box(blue, 0, 248, 810, 56, metal=.46)
    for i in range(35):
        x = i*23.4-405
        p.poly(['b80818', 'e90819', 'aa171c'][i%3], (x, 4), (x+34, 31),
               (x+30, 9+i%5), metal=.5)
        p.poly(['1451c4', '003094', '122e84'][i%3], (x, 74), (x+28, 109),
               (x+36, 77), metal=.49)
    p.poly('d3d8de', (-78, 20), (78, 20), (50, 108), (-50, 108), metal=.65)
    p.poly(W, (-74, 21), (74, 21), (49, 106), (-49, 106))
    p.logo('redpair', 0, 47, 81, 45)
    p.logo('heineken-type', 155, 50, 115, 16, navy, both=True)
    p.logo('heineken-icon', 231, 50, 15, 15, red, both=True)
    p.logo('00', 264, 50, 41, 14, navy, both=True)
    p.logo('fordfull', 133, 84, 45, 21, W, both=True)
    p.dot('ffbc05', 232, 124, 130, 104, both=True)
    p.box(W, 269, 191, 235, 39, both=True)
    for s in (-1, 1):
        p.logo('bull', s*283, 118, 147, 76, angle=-s*2, flip=s > 0)
    p.poly(W, (0, 168), (87, 175), (134, 189), (365, 205), (400, 225),
           (400, 259), (137, 246), (0, 284), both=True)
    p.poly(red, (0, 171), (71, 165), (134, 239), (230, 238), (144, 251),
           (89, 265), both=True, metal=.52)
    for j in range(4):
        y = 167+j*19
        p.poly(['ef1925', 'b60d1d'][j%2], (j*18, y+3), (70+j*14, y),
               (54+j*20, y+19), both=True, metal=.41+j*.04)
    p.poly(blue, (119, 198), (268, 211), (182, 228), (146, 225), both=True)
    p.logo('redbull', 236, 183, 174, 40, both=True, angle=2)
    p.logo('gate', 0, 239, 66, 34, K)
    p.band(navy)
    p.box(W, 126, TAPE, 85, 34, both=True)
    p.logo('oracle', 0, TAPE, 155, 20, W)
    p.box('080f2c', 0, 366, 401, 23)
    p.logo('tag', 79, 366, 24, 14, W, both=True)
    p.logo('mauijim', 125, 366, 40, 12, W, both=True)
    p.logo('mobil1', 126, TAPE, 53, 14, navy, both=True)
    p.crown(lambda d: d.ellipse((226, 226, 974, 974), '#b91822', '#dfdfdf', 20), .54)
    p.crown(lambda d: d.line([(415, 419), (800, 419), (649, 562), (779, 561),
                               (714, 749), (327, 749)], '#f9f7f0', 67, joint='curve'))
    return p


def alonso():
    blue, cyan, dark, gold, red = '064699', '16b2de', '0a2661', 'ffdc08', 'ea301e'
    p = Plate(gold, .15)
    p.box(blue, 0, 40, 810, 116, metal=.35)
    p.poly(cyan, (70, 31), (92, 21), (400, 20), (400, 54), (73, 72), both=True)
    p.stripe(gold, 6, (0, 78), (59, 78), (79, 27), (289, 14), (400, 17), both=True)
    p.stripe(gold, 4, (59, 78), (199, 59), (348, 51), (400, 32), both=True)
    p.poly(blue, (56, 78), (204, 60), (122, 133), (0, 155), both=True)
    p.poly(red, (154, 123), (216, 82), (400, 45), (400, 58), (241, 96),
           (189, 124), both=True)
    p.poly(red, (148, 154), (263, 125), (400, 74), (400, 101), (252, 146), (130, 172), both=True)
    p.poly(dark, (47, 234), (74, 197), (224, 171), (400, 110), (400, 174), (269, 210),
           (157, 235), (67, 254), both=True)
    p.poly(cyan, (49, 231), (74, 199), (219, 173), (400, 116), (400, 134),
           (204, 199), (81, 231), both=True)
    p.stripe(W, 2, (60, 232), (194, 200), (292, 168), (399, 137), both=True)
    p.poly(dark, (222, 181), (264, 157), (318, 138), (279, 214),
           (302, 255), (251, 256), both=True)
    p.stripe(gold, 2., (282, 208), (271, 237), both=True)
    p.stripe(gold, 2., (266, 219), (287, 217), both=True)
    p.poly(blue, (252, 152), (288, 133), (400, 101), (400, 120),
           (352, 164), (341, 262), (307, 200), both=True)
    p.logo('hondaicon', 0, 32, 39, 17, W)
    p.logo('aramco', 0, 59, 100, 18, W)
    p.logo('valvoline', 160, 43, 140, 19, W, both=True, angle=4)
    p.logo('maadenicon', 0, 207, 21, 13, K)
    p.logo('maaden', 0, 222, 67, 13, K)
    p.logo('cognizant', 150, 220, 107, 14, W, both=True, angle=13)
    p.logo('flexicar', 128, 204, 83, 15, W, both=True, angle=12)
    p.logo('bell', 196, 187, 46, 20, both=True, angle=10)
    p.logo('finetwork', 128, 80, 76, 12, W, both=True, angle=6)
    p.logo('aramco', 322, 35, 98, 15, W, both=True)
    p.band('0c151d')
    p.box('006b61', 0, TAPE, 155, 28, metal=.27)
    p.logo('aston', 0, TAPE, 130, 16, W)
    p.box(W, 127, TAPE, 28, 28, both=True, metal=.11)
    p.logo('elemis', 127, TAPE, 23, 9, K, both=True)
    return p


def colapinto():
    black, red, blue = '151521', 'f33548', '9bcff3'
    p = Plate('e6e7eb', .2)
    p.box(black, 0, 15, 810, 35)
    p.box(red, 0, 26, 157, 13)
    p.box(blue, 0, 118, 810, 93)
    p.box(W, 0, 113, 810, 25)
    p.poly(black, (41, 70), (190, 66), (247, 42), (302, 44), (264, 82),
           (75, 89), both=True)
    p.poly(red, (143, 81), (164, 66), (400, 57), (400, 72), (214, 78), both=True)
    p.poly(black, (293, 73), (400, 69), (400, 87), (281, 91), both=True)
    p.poly(blue, (220, 49), (247, 32), (400, 28), (400, 40), (293, 54),
           (224, 54), both=True, metal=.39)
    p.stripe('244e9d', 2.1, (316, 74), (277, 156), (115, 170), both=True)
    p.dot('e6972f', 237, 112, 12, 12, both=True, metal=.61)
    for j in range(20):
        a = j*tau/20
        p.stripe('ca7c29', .85, (237+6*cos(a), 112+6*sin(a)),
                 (237+10*cos(a), 112+10*sin(a)), both=True)
    p.poly(black, (0, 202), (153, 171), (316, 157), (400, 173),
           (400, 297), (0, 297), both=True)
    p.poly(red, (0, 196), (129, 177), (285, 160), (401, 158), (401, 176),
           (153, 192), (59, 213), (0, 214), both=True)
    p.poly(blue, (53, 252), (108, 199), (288, 175), (235, 248), both=True)
    p.poly(W, (77, 253), (117, 199), (275, 177), (231, 248), both=True)
    p.poly(red, (78, 254), (95, 230), (168, 221), (149, 252), both=True)
    p.poly(blue, (147, 251), (182, 191), (202, 184), (169, 251), both=True, metal=.53)
    p.poly(red, (232, 249), (269, 175), (312, 158), (278, 246), both=True, metal=.45)
    p.logo('moser', 0, 26, 61, 7, K)
    p.logo('bwtfull', 144, 51, 86, 23, both=True, angle=2)
    p.logo('etoro', 231, 91, 54, 13, '133461', both=True, angle=4)
    p.logo('castore', 214, 195, 35, 16, K, both=True)
    p.logo('bell', 211, 220, 48, 22, both=True)
    p.logo('claro', 124, 238, 55, 18, W, both=True, angle=5)
    p.legend('43', 324, 208, 45, 28, W, both=True)

    def facets(d):
        for i in range(24):
            for j in range(3):
                a = i*pi/12
                r = (j+1)*145
                ar = [a, a+pi/12, a+pi/24]
                pts = [(600+radius*sin(t), 600+radius*cos(t)) for radius, t in zip((r, r, r-147), ar)]
                d.polygon(pts, ('#ea3042', '#ebecf2', '#83b7ed')[(i+j) % 3])
    p.crown(facets)
    p.band(black)
    p.logo('msc', 0, TAPE, 72, 16, W)
    p.logo('eni', 113, TAPE, 46, 15, W, both=True)
    return p


def sainz():
    navy, blue, red, yellow = '091b48', '007dc1', 'd71924', 'f7ba18'
    p = Plate(navy, .4)
    p.dot(blue, 0, 134, 351, 236, metal=.51)
    p.poly(red, (52, 85), (157, 26), (286, 28), (400, 14), (400, 256),
           (0, 273), (0, 247), (71, 232), (44, 180), both=True, metal=.38)
    p.poly('9d111f', (63, 91), (191, 31), (237, 40), (342, 170), (269, 253),
           (155, 233), (67, 189), both=True)
    p.poly(yellow, (68, 211), (176, 130), (214, 68), (400, 65), (400, 90), (256, 101),
           (216, 165), (282, 253), (195, 253), (131, 213), both=True, metal=.39)
    p.poly('ff8823', (115, 196), (218, 122), (201, 177), (244, 242), both=True, metal=.61)
    p.poly(red, (65, 180), (207, 65), (103, 134), both=True)
    p.stripe('e69213', 2.5, (104, 237), (222, 246), (277, 208), (400, 184), both=True)
    p.logo('atlassian', 0, 46, 39, 29, W)
    p.logo('atlword', 0, 71, 82, 13, W)
    p.logo('atlword', 175, 22, 142, 19, W, both=True)
    p.logo('komatsu', 325, 18, 129, 15, W, both=True)
    p.dot(navy, 174, 207, 70, 58, both=True)
    p.logo('estrella', 174, 206, 53, 50, W, both=True, angle=12)
    p.logo('kraken', 0, 224, 79, 17, W)
    p.logo('wilkinson', 225, 175, 56, 17, both=True, angle=15)
    p.legend('55', 278, 143, 80, 43, 'af141f', 'ffcc32', 7, both=True, angle=7)
    p.crown(lambda d: d.polygon([(201, 254), (925, 195), (944, 517), (291, 506)],
                                '#e61b28'), .51)
    def rear_number(d):
        try:
            font = ImageFont.truetype('arialbi.ttf', 203)
        except OSError:
            font = ImageFont.load_default(size=186)
        d.text((594, 682), '55', anchor='mm', font=font, fill='#152c65', stroke_width=8,
               stroke_fill='#e53036')
    p.crown(rear_number)
    # The selected season helmet has a narrow, unprinted edge at the brow.
    return p


def lindblad():
    blue, navy, red, lime = '08baf5', '101936', 'fa2129', 'e4f843'
    p = Plate('e9edef', .24)
    p.dot(blue, 0, 18, 580, 62)
    p.stripe('2155bd', 4, (48, 40), (144, 61), (233, 41), (345, 14), (401, 14), both=True)
    p.poly(lime, (42, 86), (122, 68), (240, 45), (324, 41),
           (258, 59), (115, 105), (65, 107), both=True)
    p.poly(blue, (51, 163), (142, 90), (229, 54), (263, 116), (127, 205), both=True)
    p.poly(navy, (45, 182), (181, 114), (226, 64), (401, 64),
           (401, 215), (85, 226), both=True)
    p.poly('e0eaf2', (0, 146), (81, 149), (118, 204), (154, 210), (55, 248),
           (0, 247), both=True, metal=.28)
    p.poly(blue, (0, 145), (66, 150), (91, 194), (76, 196), (34, 215), (0, 219),
           both=True, metal=.35)
    p.stripe('4a6a9c', 1.7, (8, 167), (31, 182), (139, 214), (243, 178), (381, 183), both=True)
    p.stripe(lime, 4.5, (4, 210), (131, 203), (275, 183), (337, 198), (401, 157), both=True)
    p.poly(red, (0, 249), (61, 240), (92, 211), (173, 231), (63, 268), (0, 270), both=True)
    p.poly(navy, (76, 208), (133, 207), (219, 193), (176, 219), (91, 227), both=True)
    p.logo('confluent', 134, 213, 74, 13, W, both=True, angle=6)
    p.poly(navy, (0, 264), (185, 230), (326, 217), (400, 241),
           (400, 288), (0, 288), both=True)
    p.poly(navy, (-57, 4), (-33, 100), (33, 100), (57, 4))
    p.dot('ffc108', 226, 105, 118, 104, both=True)
    for s in (-1, 1):
        p.logo('bull', s*283, 109, 145, 76, angle=-s*4, flip=s > 0)
    p.logo('redbull', 225, 178, 172, 41, both=True, angle=8)
    p.logo('visa', 0, 28, 43, 10, W)
    p.logo('rb', 0, 53, 36, 34, W)
    p.logo('cashapp', 0, 77, 31, 7, W)
    p.logo('fordblue', 131, 48, 50, 21, both=True)
    p.logo('hugo', 137, 71, 43, 11, red, both=True, angle=6)

    def number(d):
        d.arc((162, 90, 1038, 1010), 180, 357, '#ff6c27', 51)
        d.arc((222, 130, 978, 915), 178, 361, '#eff5f7', 24)
        d.polygon([(308, 700), (532, 325), (606, 325), (558, 566), (632, 556),
                   (608, 630), (533, 640), (512, 750), (415, 770), (442, 647)],
                  '#fcdb22', '#16367c', 15)
        d.polygon([(661, 385), (790, 315), (850, 315), (771, 735), (653, 749), (705, 438)],
                  '#fcdb22', '#16367c', 15)
    p.crown(number)
    p.band(W)
    p.logo('cashapp', 0, TAPE, 83, 16)
    p.logo('mobil1', 116, TAPE, 60, 13, navy, both=True)
    return p


def ocon():
    red, shade, ivory = 'd01923', '960811', 'ffe1c7'
    p = Plate(red, .43)
    p.poly('ee2b25', (-48, 20), (48, 20), (42, 75), (-42, 75), metal=.32)
    for x in (35, 43):
        p.stripe(ivory, 1.5, (6, 79), (x, 71), (x+5, 13), (109, 5), (201, 28), both=True)
    for y, size in ((21, 2.4), (73, 2), (81, 1)):
        p.stripe(ivory, size, (42, y+1), (176, y-8), (249, y-21), (400, y-11), both=True)
    p.poly(shade, (70, 221), (159, 162), (264, 170), (374, 90),
           (245, 205), (153, 195), (112, 239), both=True, metal=.56)
    p.stripe(W, 2.2, (42, 281), (73, 194), (176, 121), (278, 111), (316, 93),
             (277, 96), (243, 77), (402, 68), both=True)
    p.stripe(ivory, 1.5, (62, 264), (71, 196), (134, 140), (159, 170),
             (275, 162), (344, 116), (297, 174), (343, 210), (400, 212), both=True)
    p.stripe(ivory, 1.8, (0, 204), (76, 199), (120, 187), (163, 186), (205, 194), both=True)
    p.stripe(W, 1.6, (44, 274), (162, 257), (270, 247), (402, 221), both=True)
    p.logo('haas', 0, 56, 60, 20, W)
    p.logo('gr', 143, 46, 76, 26, both=True, angle=5)
    p.logo('ic', 0, 179, 32, 12, W)
    p.logo('playngo', 0, 251, 52, 11, W)
    p.dot(W, 259, 115, 63, 57, both=True)
    p.logo('h', 259, 115, 54, 44, red, both=True)
    p.logo('orion', 145, 223, 76, 19, W, both=True, angle=8)
    p.logo('bell', 211, 215, 43, 20, both=True, angle=6)
    p.logo('gr', 0, 230, 58, 20)
    p.legend('31', 325, 173, 69, 43, W, shade, 8, both=True)

    def tower(d):
        d.ellipse((262, 254, 938, 935), outline='#f98e76', width=14)
        for s in (-1, 1):
            d.line([(600, 264), (600+s*50, 526), (600+s*163, 788), (600+s*80, 740),
                    (600+s*36, 634), (600, 312)], '#f7dcc0', 13, joint='curve')
        for y, w in ((462, 51), (618, 99), (678, 128)):
            d.line([(600-w, y), (600+w, y)], '#fbd9cd', 14)
    p.crown(tower)
    p.band('b9121a')
    p.logo('haas', 0, TAPE, 82, 15, W)
    p.logo('singha', 117, TAPE, 55, 19, W, both=True)
    return p


def hulkenberg():
    red, grey, pearl = 'ff3919', '666871', 'dcdddf'
    p = Plate(pearl, .26)
    p.box(grey, 0, 41, 152, 134, metal=.69)
    p.box(K, 74, 52, 2, 124, both=True)
    p.box(red, 71, 52, 1.8, 124, both=True)
    p.box(grey, 0, 6, 806, 27, metal=.76)
    p.stripe(red, 2., (0, 20), (95, 15), (306, 16), (402, 20), both=True)
    p.stripe(red, 1.5, (0, 86), (71, 83), (207, 47), (298, 51), (401, 72), both=True)
    p.poly('18191d', (46, 167), (77, 122), (213, 89), (226, 94), (199, 109),
           (96, 182), (76, 210), both=True, metal=.63)
    p.poly('ab1720', (102, 116), (217, 99), (194, 128), (113, 162), both=True, metal=.65)
    p.legend('HULKENBERG', 219, 190, 265, 58, pearl, 'c92321', 3, both=True, angle=16)
    p.stripe(K, 1., (84, 50), (122, 51), (107, 62), (145, 67),
             (300, 65), (284, 44), (397, 90), both=True)
    p.box(pearl, 167, 187, 90, 23, both=True)
    p.box(red, 21, 81, 27, 4, both=True, metal=.23)
    p.poly(red, (0, 161), (38, 162), (14, 200), (0, 204), both=True, metal=.2)
    p.logo('revolut', 0, 62, 119, 25, K)
    p.logo('nexo', 190, 34, 131, 20, K, both=True)
    p.box(pearl, 153, 67, 64, 21, both=True)
    p.logo('perk', 153, 66, 55, 15, K, both=True)
    p.logo('piquadro', 263, 93, 91, 11, K, both=True, angle=-4)
    p.box(pearl, 179, 226, 89, 17, both=True)
    p.logo('admin', 179, 226, 84, 12, K, both=True)
    p.box(pearl, 266, 129, 95, 24, both=True)
    p.logo('castrol', 266, 129, 91, 19, both=True)
    p.logo('revolut', 167, 187, 85, 19, K, both=True)
    p.logo('visit', 63, 229, 36, 24, K, both=True, angle=-4)
    p.logo('adidas', 0, 217, 35, 24, K)
    p.logo('rings', 0, 250, 65, 20, K)
    p.legend('27', 365, 232, 48, 31, pearl, red, 6, both=True, angle=7)

    def twin(d):
        for x in (361, 659):
            d.rectangle((x, 50, x+178, 1143), '#fe3f22')
    p.crown(twin, .36)
    p.logo('paulaner', 0, 25, 71, 26)
    p.box(red, 22, 45, 30, 3, both=True, metal=.32)
    p.band('dedee0')
    for x in (0, 102):
        p.logo('rings', x, TAPE, 54, 16, K, both=bool(x))
    return p


def perez():
    carbon, lime, silver = '111216', 'd0f815', 'ccced4'
    p = Plate(carbon, .44)
    p.box(lime, 0, 10, 808, 49, metal=.21)
    p.poly(lime, (0, 161), (92, 142), (64, 224), (35, 246), (0, 250), both=True)
    p.poly(lime, (82, 112), (143, 67), (392, 51), (400, 72),
           (206, 86), (130, 108), both=True)
    p.poly(lime, (44, 270), (112, 216), (309, 188), (248, 223), (302, 241),
           (183, 238), (82, 266), both=True)
    for i in range(3):
        y = 102+12*i
        p.poly(silver, (152, y), (234-i*7, y-14), (227-i*7, y-10), (157, y+3), both=True, metal=.83)
    p.stripe(silver, 1.6, (36, 266), (110, 215), (261, 189), (302, 179), (401, 181), both=True)
    p.stripe(silver, 1.4, (59, 87), (109, 43), (187, 39), (324, 42), (401, 19), both=True)
    p.stripe(silver, 1.9, (67, 217), (91, 151), (196, 132), (237, 87),
             (352, 103), (401, 75), both=True)
    p.stripe(lime, 2, (63, 210), (117, 173), (203, 156), (236, 98), (311, 85), both=True)
    p.stripe(silver, 2, (18, 35), (61, 43), (73, 77), (120, 57), (211, 54),
             (288, 51), (379, 43), (402, 36), both=True)
    p.logo('cadillac', 0, 56, 65, 25, silver)
    p.logo('cadword', 0, 80, 90, 10, silver)
    p.logo('cadword', 196, 47, 114, 9, W, both=True)
    p.logo('twg', 266, 110, 73, 16, W, both=True)
    p.logo('telcel', 273, 139, 68, 21, W, both=True)
    p.logo('mercadolibre', 197, 184, 78, 20, W, both=True, angle=7)
    p.logo('kitkat', 184, 219, 42, 20, both=True, angle=7)

    def pixels(d):
        for i in range(34):
            a = i*tau/34
            for k in range(2+i%3):
                r = 310+47*k
                x, y = 600+r*cos(a), 600+r*sin(a)
                d.rectangle((x, y, x+24+7*(i%2), y+26), '#23332a')
        for i, col in enumerate(('#1b765a', '#e9e6d9', '#c71230')):
            d.arc((81, 81, 1119, 1119), 196+i*47, 243+i*47, col, 59)
    p.crown(pixels)
    p.band(carbon)
    p.logo('cadword', 0, TAPE, 109, 13, W)
    p.logo('tommy', 98, TAPE, 46, 12, both=True)
    p.logo('jimbeam', 146, TAPE, 39, 12, W, both=True)
    return p


RECIPES = {'W17': russell, 'SF-26': hamilton, 'MCL40': norris, 'RB22': verstappen,
           'AMR26': alonso, 'A526': colapinto, 'FW48': sainz, 'VCARB-03': lindblad,
           'VF-26': ocon, 'R26': hulkenberg, 'MAC-26': perez, 'W17-Silver': lambda: russell(True)}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT)
    parser.add_argument('--code', nargs='+', choices=list(RECIPES))
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    for code in options.code or RECIPES:
        RECIPES[code]().save(options.output/(code+'.png'))
