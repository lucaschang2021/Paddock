"""Original finish studies. sRGB pigments, menu indices, gloss percent.

The three chosen colour/finish combinations are separate from the six
pigment-only switches. Neither replaces the team's livery or accent ink.
"""
import re

BOOK = {
    'mercedes': (
        ('冰川蓝银', '9db5c6', 2, 83),
        ('曜石黑', '282b35', 0, 94),
        ('孔雀青', '00ad9b', 4, 82),
        ('cf2033', 'e0d8c6', '666991')),
    'ferrari': (
        ('蒙扎绯红', 'bd142a', 3, 83),
        ('摩德纳黄', 'ffbf13', 0, 88),
        ('石榴红', '7e1831', 2, 81),
        ('f1e4c6', '28252c', 'd29754')),
    'mclaren': (
        ('日落橙', 'f75a20', 2, 85),
        ('海湾蓝', '76bde1', 1, 47),
        ('木瓜金', 'eda94e', 3, 73),
        ('202534', 'f1eadf', 'a94230')),
    'redbull': (
        ('钴蓝', '2558dd', 0, 92),
        ('午夜靛', '303674', 4, 84),
        ('日轮铜', 'b87948', 2, 78),
        ('fecc37', 'cf173c', 'c2cadd')),
    'aston_martin': (
        ('祖母绿', '00714e', 2, 87),
        ('青柠金', 'bfcb51', 3, 79),
        ('松石绿', '16847b', 5, 62),
        ('123e34', 'eee9d4', '485644')),
    'alpine': (
        ('冰峰蓝', '4c9def', 2, 77),
        ('樱粉', 'f6a0bc', 1, 48),
        ('暮光紫', '7256b8', 4, 84),
        ('1438b5', 'e6effc', 'e44587')),
    'williams': (
        ('牛津蓝', '20366f', 0, 91),
        ('冰蓝铬', '74cbef', 5, 69),
        ('海军蓝', '153e84', 2, 78),
        ('f3eee5', 'cc3751', '96acbf')),
    'rb': (
        ('云母白', 'ede6dc', 3, 88),
        ('天青蓝', '4a9ce3', 4, 76),
        ('靛蓝', '3343b5', 1, 55),
        ('b7def4', 'b02448', '2f293c')),
    'haas': (
        ('铝灰', 'adb0b6', 1, 51),
        ('熔岩红', 'd82029', 0, 93),
        ('枪灰', '484c55', 2, 81),
        ('fcf8f0', '9f393b', '262b37')),
    'audi': (
        ('钛银', '949aa3', 5, 78),
        ('火山橙', 'fa471c', 3, 89),
        ('烟晶灰', '4b4c53', 1, 56),
        ('efefec', 'df1923', '91847c')),
    'cadillac': (
        ('香槟金', 'd9b780', 2, 82),
        ('黑珍珠', '393745', 3, 88),
        ('月光银', 'c0c2cf', 5, 74),
        ('803243', 'f3eadc', '6a7285')),
}


def colours(team):
    first, second, third, accents = BOOK[team]
    mixes = [dict(name=name, color=color, recipe=recipe, gloss=gloss)
             for name,color,recipe,gloss in (first, second, third)]
    palette = [first[1], second[1], accents[0], third[1], accents[1], accents[2]]
    assert len(set(palette))==6 and all(re.fullmatch('[0-9a-f]{6}', v) for v in palette)
    assert len({entry['recipe'] for entry in mixes})==3
    assert all(0<=m['recipe']<=5 and 0<=m['gloss']<=100 for m in mixes)
    return dict(swatches=palette, mixes=mixes)
