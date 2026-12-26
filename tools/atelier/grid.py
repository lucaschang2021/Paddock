"""2026 exhibition studies. Values are authored in mm, not manufacturer specifications.

The order is the persistent paint atlas order (see surface.glsl). The named profile
stations are the starting point for the CAD and the two real-time renderers.
"""
from dataclasses import dataclass
from edition import TRACK


@dataclass(frozen=True)
class Car:
    id: str
    team: str
    code: str
    number: str
    base: str
    second: str
    trim: str
    printing: tuple[str, str, str]
    special: str
    signature: str
    # Factory paint recipe: 0 enamel, 1 satin, 2 flake, 3 pearl, 4 interference, 5 chrome
    finish: int
    gloss: int
    # Nose sections: tip width, front-axle width, axle roof height, front wing sweep, tip rise
    nose: tuple[int, int, int, int, int]
    # Side inlet: x, inside, outside, floor, roof, lip projection (positive = lower lip)
    inlet: tuple[int, int, int, int, int, int]
    # Control stations aft of the inlet: outside, bottom, crown, undercut, channel depth
    shoulders: tuple[tuple[int, int, int, int, int], ...]
    # Roll intake width, height, triangularity, dividers, louvre count, fin style
    cooling: tuple[int, int, float, int, int, str]
    # Rear wing centre height, bow, sweep, pylon spacing, winglet angle, spoke design
    aero: tuple[int, int, int, int, int, str]
    wheelbase: int = 3390

    @property
    def front(self):
        return 1745 - self.wheelbase

    def wake_profiles(self,s=1):
        """From front to rear, X, lower/upper Y, half thickness and Z (mm)."""
        split = self.id in ('mclaren','redbull','williams','audi','alpine')
        high = 376 if self.id in ('haas','ferrari','rb') else 345
        for i in range(2 if split else 1):
            low = 123 if i==0 else 246
            top = 231 if split and i==0 else high
            yield [(-999+27*i,low,top-72,11,691*s),(-883+28*i,low,top,14,726*s),
                   (-591,low+6,top-8,12,749*s),(-302,low+53,top-26,7,724*s)]


GRID = (
    Car('mercedes', 'Mercedes-AMG', 'W17', '63', 'c4cbd0', '090a0d', '00e1cc',
        ('PETRONAS', 'AMG', 'PETRONAS'), '铃鹿 · 狼纹', '高腰悬浮侧箱', 2, 79,
        (186, 273, 508, 264, 91), (-551, 268, 649, 441, 599, 80),
        ((706, 256, 650, 105, 7), (709, 135, 648, 128, 14), (655, 118, 556, 125, 21),
         (531, 128, 485, 116, 20), (379, 174, 449, 80, 10), (223, 211, 417, 35, 2)),
        (287, 178, .08, 3, 0, 'long'), (666, 51, -22, 170, 1, 'fork')),
    Car('ferrari', 'Ferrari', 'SF-26', '16', 'e10b19', 'fbf7ee', 'ffcc26',
        ('FERRARI', 'SCUDERIA', 'FERRARI'), '蒙扎 · 金带', 'P 形进气口与阶梯背鳍', 0, 88,
        (152, 260, 488, 226, 68), (-536, 255, 645, 394, 619, -29),
        ((706, 212, 665, 90, 20), (687, 127, 636, 92, 35), (648, 99, 539, 139, 29),
         (510, 111, 449, 97, 19), (347, 142, 405, 74, 9), (211, 188, 377, 26, 2)),
        (220, 184, .75, 0, 6, 'step'), (650, 66, 28, 134, 8, 'star')),
    Car('mclaren', 'McLaren', 'MCL40', '1', 'ff7900', '141519', 'e8f7ff',
        ('McLaren', 'MASTERCARD', 'McLAREN'), '摩纳哥 · 海湾', '短轴距与长下洗坡', 1, 56,
        (149, 244, 530, 294, 100), (-510, 277, 604, 444, 603, -53),
        ((671, 244, 655, 108, 20), (678, 117, 622, 103, 29), (580, 88, 500, 111, 39),
         (478, 78, 352, 83, 24), (354, 77, 231, 53, 14), (196, 101, 214, 27, 0)),
        (301, 186, .16, 2, 4, 'step'), (678, 34, -62, 194, -12, 'blade'), 3290),
    Car('redbull', 'Red Bull', 'RB22', '3', '173fae', '061440', 'ed1839',
        ('ORACLE', 'Red Bull', 'Red Bull'), '斯皮尔伯格 · 日轮', '紧收腰线与连续背鳍', 2, 86,
        (134, 251, 536, 315, 108), (-522, 257, 617, 444, 625, 49),
        ((667, 295, 670, 97, 30), (647, 128, 640, 120, 55), (535, 99, 577, 84, 58),
         (412, 95, 372, 72, 23), (302, 121, 249, 45, 5), (198, 151, 282, 16, 0)),
        (268, 170, .39, 2, 3, 'sail'), (645, 84, -20, 0, 6, 'split')),
    Car('aston_martin', 'Aston Martin', 'AMR26', '14', '007866', '033f36', 'c4f321',
        ('aramco', 'ASTON MARTIN', 'ASTON MARTIN'), '银石 · 英伦绿', '深下切侧箱与双角气道', 3, 84,
        (213, 287, 517, 202, 79), (-572, 284, 632, 456, 614, 106),
        ((671, 304, 654, 139, 11), (654, 221, 612, 156, 9), (590, 191, 508, 143, 11),
         (460, 206, 442, 108, 8), (325, 215, 401, 62, 3), (204, 235, 377, 31, 0)),
        (228, 182, .68, 0, 9, 'cut'), (658, 51, 10, 120, 0, 'web')),
    Car('alpine', 'Alpine', 'A526', '10', '075deb', 'fa8fc4', 'fbfaff',
        ('BWT', 'ALPINE', 'ALPINE'), '迈阿密 · 落日', '宽肩凹槽与前拉杆', 4, 78,
        (174, 267, 494, 253, 73), (-601, 284, 663, 433, 639, 19),
        ((717, 230, 669, 72, 33), (734, 98, 658, 59, 67), (720, 88, 580, 56, 82),
         (583, 87, 449, 61, 70), (413, 103, 322, 44, 27), (228, 133, 283, 24, 0)),
        (302, 186, .12, 2, 8, 'short'), (670, 55, -5, 0, 12, 'blade')),
    Car('williams', 'Williams', 'FW48', '55', '1454ed', '091840', '4ce1fc',
        ('WILLIAMS', 'RACING', 'WILLIAMS'), '银石 · 冰蓝', '高侧壁与圆肩进气口', 2, 74,
        (187, 287, 522, 214, 100), (-534, 258, 653, 390, 644, 42),
        ((704, 208, 674, 63, 7), (710, 92, 666, 57, 20), (688, 84, 594, 63, 24),
         (612, 86, 494, 76, 16), (402, 95, 318, 43, 9), (223, 130, 252, 27, 0)),
        (312, 192, .05, 3, 5, 'sail'), (662, 45, -35, 154, -4, 'split')),
    Car('rb', 'Racing Bulls', 'VCARB 03', '30', 'f3f6ff', '234ac1', 'ed1644',
        ('VISA', 'Racing Bulls', 'VISA'), '铃鹿 · 空色', '水滴侧箱与宽顶进气口', 3, 81,
        (137, 262, 516, 271, 111), (-549, 273, 636, 432, 625, 15),
        ((694, 239, 651, 99, 13), (677, 134, 622, 97, 42), (602, 102, 515, 98, 48),
         (501, 93, 451, 78, 24), (321, 120, 299, 69, 9), (187, 148, 275, 14, 2)),
        (346, 198, .14, 3, 4, 'short'), (650, 74, 22, 0, -7, 'fork')),
    Car('haas', 'Haas', 'VF-26', '31', 'f3f2ef', '24262b', 'eb1327',
        ('HAAS', 'TOYOTA', 'HAAS'), '奥斯汀 · 红线', '矩形入口与陡降长侧箱', 1, 58,
        (176, 272, 502, 250, 81), (-524, 276, 643, 422, 605, -12),
        ((682, 199, 630, 67, 12), (713, 98, 625, 65, 42), (683, 83, 594, 79, 75),
         (571, 77, 480, 57, 82), (374, 80, 221, 54, 16), (210, 96, 174, 12, 2)),
        (249, 171, .53, 0, 7, 'step'), (676, 40, 3, 161, 4, 'star')),
    Car('audi', 'Audi', 'R26', '27', 'b5b9bd', '16181d', 'ff3514',
        ('AUDI', 'Revolut', 'AUDI'), '蒙扎 · 钛红', '竖置进气口与外扩腹线', 5, 67,
        (163, 247, 520, 303, 84), (-574, 269, 441, 278, 611, -8),
        ((580, 164, 641, 71, 9), (684, 98, 637, 61, 12), (640, 91, 534, 98, 23),
         (477, 80, 392, 64, 26), (347, 78, 246, 45, 6), (205, 100, 201, 18, 2)),
        (264, 188, .33, 2, 5, 'cut'), (636, 91, -56, 0, -14, 'blade')),
    Car('cadillac', 'Cadillac', 'MAC-26', '11', 'eeeae1', '15171c', 'cbac72',
        ('CADILLAC', 'FORMULA 1 TEAM', 'CADILLAC'), '拉斯维加斯 · 香槟', '宽扁入口与前拉杆', 3, 76,
        (191, 277, 487, 238, 71), (-543, 266, 667, 464, 590, 21),
        ((714, 200, 642, 85, 5), (716, 107, 617, 76, 16), (661, 88, 485, 101, 13),
         (522, 75, 367, 74, 15), (370, 74, 253, 63, 8), (208, 92, 204, 18, 1)),
        (275, 179, .24, 2, 6, 'long'), (674, 46, -25, 146, -2, 'web')),
)

if TRACK:
    from track_setup import circuit
    GRID=tuple(map(circuit,GRID))
