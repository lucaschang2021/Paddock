"""Observed side graphics for the 2026 circuit study. Each flank has its own print.

Artwork and coordinates are authored here in the same axes as the body stations.
Image rows 0 / 832 correspond to -Z / +Z. A decal on an angled shoulder may be
deliberately foreshortened here so the installed print reads at a natural width.
"""
from PIL import Image, ImageColor, ImageChops, ImageDraw
from print_frame import Board,W,K
from press import source
from forebody_marks import transfer,reading_order

DARK='141519'
WHITE='f5f5f2'


def reverse_mark(key,col):
    # TWG's angular monogram has translucent yellow cut-outs within the
    # black diamond. Preserve the internal openings on either inverse flank.
    mark=source(key)
    ink=Image.new('RGBA',mark.size,ImageColor.getrgb('#'+col))
    alpha=ImageChops.multiply(mark.getchannel('A'),ImageChops.invert(mark.getchannel('G')))
    ink.putalpha(alpha)
    return ink


def ox(coloured):
    # Keep the darker inside edges. The blue car uses an ivory hairline
    # where the white car carries a yellow one.
    ink=source('bull')
    red=source('bull','ed101e')
    outside=source('bull','ffb608' if coloured else 'fafaef')
    edge=ink.getchannel('G').point(lambda p:min(255,p*1.42))
    return Image.composite(outside,red,edge)


def racing_number(b,c,x=1370,y=769,w=169,h=122,col=W,edge=K):
    b.number(c,x,y,w,h,col,edge,'bi',6)


def mercedes(b,c):
    silver,black,teal=c.base,c.second,c.trim
    b.poly('16171d',(-452,425),(619,442),(1460,320),(1480,256),(924,207),(-360,269))
    # Lower edge of the foil. The turquoise pinstripe under its four
    # rounded islands turns up just ahead of the last S of PETRONAS.
    b.poly('028f8a',(1192,337),(995,349),(765,363),(398,387),(98,390),
           (-52,403),(-122,426),(-265,557),(-327,583),(-571,625),(-438,658),
           (-290,643),(-239,612),(-124,491),(-71,462),(60,449),(298,432),
           (590,407),(869,369),(1162,347))
    b.line(teal,7,(1090,343),(847,369),(615,400),(281,434),(-42,456),
           (-105,481),(-224,600),(-336,628),(-587,650))
    islands=[
        ((920,364),(819,376),(807,381),(768,431),(660,504),(683,515),(756,509),
         (782,496),(874,399)),
        ((755,391),(636,409),(594,427),(535,488),(444,547),(468,552),
         (561,539),(599,525),(699,434)),
        ((568,421),(317,441),(282,453),(217,519),(120,583),(219,588),(312,572),
         (371,541),(486,456)),
        ((257,449),(50,465),(3,487),(-47,531),(-143,598),(-190,633),(-28,626),
         (75,605),(156,539))]
    for island in islands:b.poly('b6b9bf',*island)
    # Silver side of the nose stays visible below the shoulder of the tub.
    b.poly(silver,(-3036,158),(-2434,347),(-1532,531),(-1153,633),(-839,652),
           (-707,607),(-833,494),(-1322,493),(-1718,453),(-2318,302),(-2831,148))
    b.line(teal,11,(-2839,166),(-2098,367),(-1532,497),(-1178,604),(-804,632))
    b.art('amg',-1010,525,342,34,'090a0c',-.7)
    b.art('petronastext',422,362,738,104,W,1.8)
    b.art('amd',-127,755,133,42,W,8)
    racing_number(b,c,1375,750,128,94,black,'3b7375')
    b.art('iwc',-2198,381,168,45,W,-17)
    b.art('einhell',-2596,273,161,31,W,-16)
    b.art('snapdragon',2151,794,397,61,W)
    b.art('crowdstrike',2218,672,286,40,W)
    b.art('petronastext',2191,393,156,25,W)
    b.art('primax',2212,362,145,24,W)
    b.art('nu',-726,678,79,37,W)


def ferrari(b,c):
    red=c.base
    b.poly(red,(-3050,1100),(1789,1100),(1789,542),(1325,487),(1137,273),
           (959,197),(571,205),(317,218),(68,253),(-121,328),(-253,414),
           (-417,564),(-489,637),(-923,614),(-1314,539),(-1692,516),(-2861,151))
    b.poly('b5050f',(1194,496),(973,322),(567,263),(247,318),(-386,493),
           (-203,386),(124,262),(613,222),(957,221),(1036,291))
    b.poly('121216',(-463,571),(-543,607),(-802,598),(-678,493),
           (-604,406),(-275,381))
    b.poly(red,(-831,616),(-1278,600),(-1482,553),(-1456,495),
           (-1114,483),(-707,493),(-744,565))
    b.poly(WHITE,(1328,1077),(1139,841),(1043,718),(981,674),(896,643),
           (826,627),(700,615),(510,611),(77,610),(-338,614),(-203,937),(196,1152))
    b.line(W,9,(1253,961),(1056,713),(990,662),(895,631),(825,613),(711,604),(522,600),(-90,601))
    b.line('178455',4,(989,655),(889,625),(814,607),(683,599),(521,595),(-195,595))
    b.art('hp',640,842,279,272)
    b.art('shell',343,758,54,53)
    b.art('shell',72,444,287,236)
    b.art('ceva',614,363,343,96,W,7)
    b.art('unicredit',1157,554,404,71,'0a1130',2,W,6)
    b.art('uc',1399,552,69,66,red,2,W,5)
    b.art('ibm',333,678,176,64,'183f83')
    b.art('zyn',2,659,148,51,K)
    b.art('zcg',321,943,111,34,K)
    b.art('shield',-798,564,100,123)
    b.art('richardmille',-1109,555,391,34,'f5f4ef',-.7)
    b.place(transfer('omr','efeee9'),-1049,453,188,81)
    b.art('puma',-259,549,118,67,W,mirror=not b.back)
    # The white keyline is a separate transfer from the red roundel.
    # Offset along the inclined cheek, printing each side in reading order.
    x=-2171.+(48. if b.back else 0.)
    offset=-147. if b.back else 147.
    y=411.3+.286745*(x+2154.)
    b.art('unicredit',x,y,242,42,'101526',-16,W,2.68)
    b.art('uc',x+offset,y+.286745*offset,44,44,'c30914',-16,W,2.68)
    b.art('vpower',2144,774,298,55,W)
    b.art('shell',2342,781,66,61)
    b.art('peroni',2206,672,273,57,W)
    b.art('nastro',2151,630,91,15,W)
    b.art('azzurro',2255,630,102,15,W)
    b.art('00',2206,602,113,32,W)
    racing_number(b,c,1342,753,351,171,W,'8a0d18')


def mclaren(b,c):
    orange=c.base
    # Two papaya islands run up to the black intake. The upper and
    # lower diagonals are distinct at the two stepped trailing edges.
    b.poly(orange,(1716,945),(1467,937),(1319,742),(1186,697),(1034,608),
           (863,535),(748,407),(817,349),(1021,291),(1516,331))
    b.poly(orange,(1039,236),(729,337),(610,275),(509,175),(621,185),
           (918,208),(991,219))
    b.poly(K,(1571,324),(1120,298),(863,356),(645,422),(781,331),
           (1009,240),(1411,221))
    b.poly('202026',(849,379),(733,322),(418,405),(-259,604),(322,441))
    b.poly(orange,(-3070,607),(-1641,879),(374,895),(185,662),
           (-162,642),(-452,615),(-711,564),(-1249,557),(-1751,528),
           (-2455,378),(-2884,263))
    b.poly(orange,(652,872),(261,848),(189,763),(127,751),(-125,754),
           (-198,696),(-491,645),(-153,589),(126,539),(311,681),(497,731))
    b.poly('111317',(783,1047),(26,1079),(88,899),(194,892),(403,795),
           (310,763),(111,762),(563,859))
    b.poly('111317',(598,1035),(520,1029),(615,835),(676,881))
    b.poly('1b1a21',(80,746),(252,753),(344,805),(350,835),(328,854),(93,850))
    b.poly(orange,(-459,596),(-442,474),(-218,404),(-68,525),(112,575),(-166,610))
    b.poly('1a191f',(-720,591),(-452,621),(-422,609),(-426,461),(-684,417))
    b.art('allwyn',321,954,313,65,W)
    b.badge('gemini',1153,755,128,118)
    b.art('geminiword',822,765,448,98,W)
    b.art('velo',-269,528,258,73,K,2)
    b.art('okx',72,437,272,74,W,3)
    b.art('mastercard',421,349,211,115,angle=8)
    b.art('dell',1224,577,227,85,K)
    b.art('cisco',78,656,176,81,K)
    b.art('richardmille',-947,598,404,36,K,-1)
    reading_order(b,-1047,494)
    b.poly(K,(-2148,342),(-2156,546),(-2825,277),(-2825,103))
    b.art('arrow',-2349,368,212,39,W,-17)
    b.poly(orange,(1795,952),(2484,951),(2500,593),(1990,507),(1900,647))
    b.art('dropbox',2157,774,359,68,K)
    b.art('groq',2229,431,179,55,W)
    racing_number(b,c,535,801,73,76,orange,DARK)


def bulls(b,c,*,prior_roll=False):
    red='de0233'
    sun='ffb815'
    small=c.id=='rb'
    if small:
        # The shoulder and the lower VISA tongue meet at a thin white
        # return beside the driver. Black surrounds the dark blue intake.
        b.box('0b0e20',0,520,6000,1600)
        b.poly(WHITE,(-3111,156),(-2222,481),(-1439,811),(-603,791),(-268,861),
               (183,1079),(1613,1042),(1547,763),(1377,711),(872,583),
               (461,522),(159,514),(-108,528),(-445,623),(-885,483),
               (-1274,493),(-1963,371))
        b.poly('1b2766',(1616,713),(1173,611),(522,491),(251,463),
               (-421,622),(-637,588),(-489,352),(-242,187),(1121,134))
        b.poly('08142d',(1640,695),(1226,639),(482,504),(213,486),
               (658,335),(1267,154),(1781,209))
        b.poly('111849',(-612,323),(-855,313),(-687,526),(-476,631),
               (-183,623),(-197,478),(427,174),(212,139))
        b.poly('090b15',(-235,541),(-389,643),(-778,629),(-662,499),
               (-587,378),(-254,306),(99,237))
        b.poly(WHITE,(-348,632),(-57,585),(213,508),(478,456),(722,388),
               (855,333),(908,276),(951,203),(924,176),(666,146),(476,158),
               (238,205),(-51,325),(-164,423))
        b.poly('191a36',(1672,762),(1184,863),(864,906),(612,1025),
               (847,1092),(1547,1047),(1762,941))
        b.art('visa',337,321,714,173,'18245e',14)
        b.oval('0c1d56',1025,450,265,97)
        b.art('fordfull',1025,418,278,143,W,4)
        b.art('hugo',-921,561,335,78,'eb0012')
        b.art('mobil',-813,433,253,68,W)
        b.art('visa',2234,819,177,40,W)
        b.art('rb',2232,694,210,166,W)
        b.art('hugo',2229,555,157,35,W)
    else:
        b.poly('0e2867',(1578,736),(998,625),(575,478),(-97,506),(-701,589),
               (-2040,444),(-2524,301),(-1209,214),(374,167),(992,283))
        b.poly('132052',(-1458,537),(-541,578),(-437,451),(-915,382),(-1214,203),
               (18,163),(382,215),(968,336),(1263,477),(1581,448),
               (1596,815),(927,718),(438,708))
        b.poly(c.base,(1171,595),(680,514),(425,512),(111,530),(-313,584),
               (55,518),(510,471))
        # The blue woven diagonal on the RB22 lies under the type.
        for row in range(8):
            for col in range(44):
                x=-455+col*27+(row%2)*12
                y=453+row*20-.055*x+.000061*x*x
                if y<477-.128*x or y>574+.079*x:continue
                hue=('18306b','163474','123e85','173470')[(row+col)%4]
                b.poly(hue,(x-13,y-7),(x-7,y-7),(x+10,y+6),(x+4,y+6))
        b.art('oracle',167,385,1008,137,W,13)
        b.art('rokt',-32,677,217,47,W)
        b.art('fordfull',1503,558,187,83,W)
        from forebody_wake import ART
        for mark,(x,y,w,h)in ART.items():
            b.art(mark,x,y,w,h,'e0dbd8' if mark=='carlyle' else 'dddde0')
        b.art('ibm',779,175,116,29,W)
        b.art('siemens',559,179,158,23,W)
        b.art('clear',334,167,129,27,W)
        b.art('mobil1',2203,796,388,84,W)
        b.art('player',2216,579,241,54,W)
    b.oval(sun,269 if small else 222,930,619 if small else 496,488)
    if small:
        # White upper strip, ink-blue return and yellow leading tip in
        # the Sakhir elevation. The bull is printed once on each cheek.
        b.poly('0a0b1a',(-1893,500),(-2047,565),(-2993,245),(-2948,126),(-1844,143))
        b.poly(sun,(-2798,306),(-2472,383),(-2296,389),(-2259,336),(-2627,242),(-2711,214))
        b.place(ox(True),746,850,926,297,9,mirror=b.back)
        b.art('cashapp',75,651,387,79)
    else:
        b.poly(sun,(-2994,119),(-2328,364),(-2129,432),(-2246,367),(-2706,211))
        b.place(ox(False),741,823,1038,273,7.5,mirror=b.back)
    # A repeat on the flank crossed the upper transfer at the shoulder.
    # Keep it solely to replay the two archived pre-roll impressions.
    if prior_roll:
        if small:
            b.place(ox(True),-2244,397,454,123,-10,mirror=b.back)
        else:
            b.art('bull',-2286,377,423,135,angle=-16,mirror=not b.back)
    b.art('redplain' if small else 'redbull',798 if small else 872,646 if small else 527,
          411 if small else 613,86 if small else 132,angle=0 if small else 3)
    racing_number(b,c,1393,789 if small else 758,255 if small else 196,137,red,W)


def aston(b,c):
    green=c.base
    lime=c.trim
    b.poly(green,(-2950,210),(-2465,528),(-1544,781),(-616,797),(206,1241),
           (1635,930),(1608,457),(1109,477),(612,436),(-194,565),(-895,398),
           (-1560,421))
    b.poly('003c3a',(1614,789),(1172,701),(836,663),(459,703),
           (273,771),(-188,804),(-287,713),(-225,609),(258,598),(1158,610))
    b.poly('004649',(-2935,214),(-1954,485),(-1363,487),(-653,470),
           (-213,465),(-167,311),(-910,321),(-1741,341))
    b.poly('055055',(-794,304),(-593,452),(-358,346),(53,288),
           (298,234),(662,151),(413,143),(-108,152),(-466,240))
    # The faint lozenge pattern follows the swept foil on the
    # underside of the green shoulder and forward lip.
    for i in range(30):
        for j in range(5):
            x=-837+i*27+(j%2)*13
            y=258-.128*x+17*j
            if y>437 or (x>-194 and y>340):continue
            b.poly('0c5752',(x-9,y),(x-2,y+7),(x+10,y),(x+2,y-6))
    b.poly(K,(-693,595),(-518,625),(-312,617),(21,569),(337,508),
           (646,442),(1067,389),(1610,388),(1413,147),(988,181),(560,226),
           (240,295),(-276,405),(-564,493))
    b.poly(lime,(-318,595),(-242,606),(-89,592),(94,562),(271,522),
           (449,483),(296,507),(88,553),(-74,581))
    # Small stretched lozenges appear only in the thin metallic band.
    for i in range(22):
        x=45+i*18
        y=575-.228*x
        b.poly('105343',(x-5,y),(x-1,y+4),(x+5,y),(x+1,y-4))
    b.poly(lime,(-153,289),(-372,328),(-652,364),(-1072,422),(-1477,458),
           (-1126,398),(-602,341),(-376,312))
    b.art('aramco',291,448,826,124,W,14)
    b.art('boss',-294,565,180,48,W,5)
    b.art('cohere',82,687,243,38,W,6)
    b.art('aston',1194,794,423,39,W)
    b.art('honda',1140,605,302,42,W)
    b.text('POWERED BY',1140,639,252,17,W,'r')
    b.art('maaden',587,772,422,53,W)
    b.art('maadenicon',603,831,118,57,W)
    b.art('coreweave',338,873,309,46,W,-7)
    b.art('coreweaveicon',116,953,135,62,W)
    b.art('valvoline',1136,487,273,42,W)
    b.art('valvolineicon',1324,501,119,70)
    b.art('pepperstoneicon',-849,579,45,39,W)
    b.art('pepperstone',-1003,579,247,31,W)
    b.art('wings',-991,482,376,90,'c2c5c5')
    # Both source files contain a stacked lockup. At the front of the
    # car only the lower inscription fits on the narrow exposed return.
    coin=source('coinpayments',W)
    b.place(coin.crop((0,133,320,166)),-2638,307,226,25,-20)
    b.poly(green,(1801,937),(2435,950),(2440,539),(1946,489))
    b.art('coinbase',2131,779,324,58,W)
    b.art('servicenow',2196,535,229,31,W)
    b.art('arm',1978,883,115,32,W)
    # ProForce is typeset from Aramco's two-line retail SVG. The small
    # blue cross beside it is a separate hand-drawn racing mark.
    b.art('proforce',941,334,289,61,W,-4)
    x=775 if not b.back else 1107
    b.box('327bdf',x,314,22,5)
    b.box('327bdf',x,314,5,22)
    b.art('ukg',418,205,91,31,W)
    b.art('proofpoint',214,201,173,26,W)
    b.number(c,1322,855,123,55,W,green)


def alpine(b,c):
    pink=c.second
    navy='131f50'
    b.poly(c.base,(-3010,172),(-789,751),(507,978),(977,967),(1555,820),
           (1518,305),(1013,217),(395,144),(-224,179),(-449,364),(-908,417))
    b.poly('14366a',(-2770,186),(-1289,597),(-24,664),(487,580),(1011,525),
           (1142,292),(1010,155),(577,130),(-12,151),(-524,256),(-977,397))
    b.poly('1056bd',(1501,543),(1176,414),(915,246),(799,166),(184,142),
           (-302,225),(-451,364),(-421,576),(358,505),(975,556))
    b.poly(pink,(-3050,171),(-2166,470),(-1488,664),(-547,702),
           (-235,813),(-511,648),(-743,566),(-1466,570),(-2058,440))
    b.poly(navy,(1679,1071),(695,1014),(958,909),(1349,653),
           (1193,622),(1406,445),(1688,440))
    b.poly('101630',(1720,603),(1332,497),(1016,454),(505,469),
           (-136,577),(-574,572),(-189,557),(698,449),(1044,407),(1332,383))
    b.poly(pink,(826,408),(1217,736),(1461,610),(1233,398),(945,400))
    b.art('alpine',1159,535,385,173,W,-9,mirror=not b.back)
    b.art('alpine',226,899,105,51,W,-8,mirror=not b.back)
    b.art('bwt',441,345,751,239,pink,0,'121734',8)
    sig=source('msc',W)
    word=sig.crop((round(sig.width*.299),0,sig.width,sig.height))
    b.place(word,-292,457,276,108)
    b.art('msccompass',-89,459,94,94,W)
    b.art('eni',798,806,492,151,W)
    b.art('avature',335,636,248,35,W)
    b.art('modo',28,637,166,54,W)
    b.poly('12316a',(-690,598),(-1024,593),(-1465,536),(-1173,475),(-714,504))
    b.art('moser',-917,539,253,25,W)
    b.art('jaaq',708,127,108,36,W)
    b.art('trakracer',550,131,167,24,W)
    b.art('mission',346,131,167,24,W)
    b.art('delphi',142,135,145,25,W)
    b.poly(pink,(1857,902),(2501,913),(2468,609),(2003,566))
    b.art('eni',2192,752,368,119,navy)
    b.art('indramind',2206,509,237,39,W)
    racing_number(b,c,1411,742,199,159,W,navy)


def williams(b,c):
    royal,sky=c.base,c.trim
    b.poly(royal,(1665,533),(1684,1008),(0,1051),(-1665,660),(-1935,423),
           (-989,506),(-351,484),(581,524),(1060,437))
    b.line(sky,24,(-1752,525),(-1102,612),(-612,606))
    b.poly('096fca',(1229,650),(783,616),(243,609),(-530,606),(-710,470),
           (-365,313),(126,224),(548,237),(1041,388))
    b.poly(sky,(992,458),(658,481),(210,557),(-426,584),(-389,555),(184,501))
    b.poly('106ede',(1669,627),(907,869),(531,905),(16,860),
           (334,832),(848,802),(1329,627))
    b.poly('131b28',(1660,693),(1254,601),(893,549),(901,521),
           (1223,382),(1580,299))
    b.poly(WHITE,(1220,318),(1140,394),(1013,449),(808,462),(614,494),
           (386,434),(148,353),(-59,293),(104,226),(215,198),
           (679,195),(979,204),(1119,242))
    b.line('10141c',12,(1084,447),(826,468),(623,494),(598,494),
           (252,395),(6,311),(-42,295))
    b.poly('0d1726',(-1066,594),(-727,613),(-492,601),(-119,585),
           (256,547),(532,503),(713,474),(429,549),(113,588),
           (-427,624),(-974,628))
    b.poly('10151e',(-762,596),(-1349,589),(-1621,511),
           (-1293,331),(-670,274),(-505,439),(-575,578))
    b.poly('162657',(-698,589),(-1363,585),(-1745,537),(-1588,657),(-664,699))
    b.poly('0e141c',(781,1043),(161,1071),(-62,875),(-3,803),(636,809))
    for x in range(41,225,20):
        b.box('ca5724' if x%60==1 else 'f29442',x,902,19,186,4)
        b.line('eea26a',2,(x-7,833),(x-7,961))
    b.art('atlassian',919,818,191,145,W)
    b.art('atlword',937,694,794,86,W)
    b.art('barclays',-109,481,536,77,W)
    b.art('komatsu',656,307,707,111,'20266c')
    b.art('duracell',478,905,264,44,W)
    b.art('kraken',313,679,286,45,W)
    b.art('claude',-79,681,257,47,W)
    b.art('gulf',1168,446,184,173)
    b.art('brillio',-891,599,154,61,'dfdfdf',-.917)
    b.art('stephens',-999,487,379,99,'eeeef4')
    # Small Gulf roundel behind the visible FIA crest on the left cheek.
    if not b.back:b.art('gulf',-1389,489,114,103,angle=1.83)
    # VAST is on the top deck. The flank mark seen behind the front
    # wheel in the test-day photograph is NorthMark Compute & Cloud.
    b.art('nmc2',-2143,368,154,66,W,-15)
    b.art('fia',-1724,463,81,55,W,-11)
    b.art('wilkinson',1357,815,199,63,W)
    b.poly('24286e',(1821,944),(2410,981),(2395,693),(1896,661))
    b.poly(WHITE,(1845,643),(2390,740),(2390,421),(1926,420))
    b.art('komatsu',2116,802,328,67,W)
    b.art('estrella',2154,552,183,142,'101727')
    # The Bahrain side photograph carries a sponsor on this fin. The number sits on the nose.


def haas(b,c):
    red=c.trim
    # The leading black of HAAS sits on an unbroken white panel. The
    # carbon lower edge returns underneath, clear of the logotype.
    b.poly(c.base,(1758,551),(1595,1100),(-1303,977),(-2981,224),
           (-2034,274),(-1461,422),(-944,401),(-625,428),(-322,314),
           (125,202),(567,147),(831,126),(1105,169),(1322,235),(1480,485))
    # The GR on the fin uses only the two letter shapes in the Toyota
    # master. Take out the separator and the two backing rectangles.
    panel=source('gr')
    for box,x,level,ink,width in [((18,62,153,144),1285,757,K,512),
                                 ((152,62,287,144),818,854,red,492)]:
        channel=panel.crop(box)
        mask=ImageChops.multiply(channel.getchannel('G'),channel.getchannel('A'))
        mask=mask.point(lambda p:max(0,min(255,round((p-27)*255/228))))
        # Trim the two diagonal slivers of the bounding keyline.
        strip=[(0,0),(13,0),(0,48)] if ink==K else [(134,27),(134,82),(119,82)]
        ImageDraw.Draw(mask).polygon(strip,fill=0)
        letter=Image.new('RGBA',mask.size,'#'+ink)
        letter.putalpha(mask)
        # The open R always follows the G. Opposite flanks swap their
        # stations and elevations together, keeping both glyphs readable.
        if b.back:
            x,level=2103-x,1611-level
        b.place(letter,x,level,width,212,11.6)
    b.poly(red,(-2862,223),(-1302,614),(-615,672),(-392,648),(-856,598),(-1532,540))
    b.poly('17181b',(1622,606),(1214,626),(785,614),(760,621),(422,625),(-113,632),
           (-152,605),(492,530),(790,501),(1273,498),(1613,493))
    b.poly(red,(1563,573),(777,592),(753,604),(445,608),(-98,611),(-175,597),
           (217,551),(572,511),(718,488),(796,497),(1106,468),
           (1242,393),(1564,420))
    b.poly(c.base,(899,105),(744,346),(654,417),(542,473),(401,513),
           (192,558),(-42,585),(-210,596),(-288,502),(-341,373),
           (115,210),(572,126))
    b.line('868688',2,(723,481),(522,498),(340,518),(197,532))
    b.poly('121216',(21,706),(334,713),(561,1024),(17,1067))
    b.poly(red,(41,842),(426,842),(542,1045),(21,1048))
    b.art('haas',297,396,1147,237,'101116',11.3)
    b.box(WHITE,-445,516,154,135)
    b.art('fix',-445,515,137,111,K)
    badge=source('ruckus',W)
    b.place(badge.crop((97,45,320,94)),360,944,215,42)
    b.place(badge.crop((0,0,97,96)),186,944,56,48)
    b.art('orion',-942,519,326,124,angle=-.46)
    b.art('ucm',-1369,415,218,54,W,-9)
    b.poly('111115',(-1812,527),(-2144,539),(-2919,305),(-2999,120),(-1902,114))
    b.art('fia',-2086,395,78,53,W,-15)
    b.art('ucm',-2324,359,217,47,W,-14)
    b.poly(WHITE,(1786,993),(2525,967),(2470,288),(2181,337),(1950,580))
    b.art('playngocolour',2179,768,369,84)
    b.art('singha',2191,538,149,137,K)
    b.place(panel.crop((0,0,297,155)),2084,651,112,61)


def audi(b,c):
    silver,black,red=c.base,c.second,c.trim
    # Both flanks, gallery blades and outer shoulder use this one
    # station frame. The red wedge meets the black engine cover without
    # a silver leak at the transition between two independent shells.
    b.poly(silver,(449,136),(444,928),(460,1044),(-296,1043),
           (-2634,451),(-2970,170),(-1350,328),(-591,176),(-318,142))
    b.poly(red,(454,174),(453,426),(433,517),(421,686),
           (563,643),(757,572),(923,513),(1053,459),(1117,416),
           (1135,384),(1133,169))
    # The pressed blades carry a continuous red leading face sweeping
    # from the sidewall up to the diagonal break in the black field.
    for i in range(6):
        x=536+i*67
        y=657-22*i
        b.poly(red,(x-14,y+2),(x+19,y-7),(x+16,y-93),(x-23,y-91))
    b.line('bb1009',1.7,(1113,333),(897,445),(642,558),(437,628))
    b.line('a21917',1.9,(1102,194),(852,315),(632,426),(437,505))
    b.poly('19191d',(444,178),(-104,178),(-231,192),(-216,117),(383,87),(681,122))
    b.line('363437',1.9,(-284,183),(-303,323),(-286,429),(-287,533),(-276,612))
    # The Dzus access cover at the end of the wordmark is a separate part.
    b.box('212125',294,724,281,143,52,stroke=3)
    b.art('rings',633,842,281,88,'f72621')
    # The sloping highlight is part of the shoulder, not the text.
    # Trace the strokes on the registered sidepod, leaving the seal free.
    if b.back:
        # The capital R reaches the top of the print on this side.
        # Keep it off the access cover without moving the actual latch.
        b.art('revolut',105,473,564,128,K,.65)
    else:
        b.art('revolut',114,476,618,139,K,.81)
    b.art('castrol',-8,665,267,48,K)
    b.art('visit',221,923,173,111,K)
    b.art('bp',1378,796,164,88,'70c351')
    b.art('nexo',-1008,551,398,76,'080809')
    b.art('elevenlabs',-2611,292,252,30,K,-19)
    b.art('fia',-2039,380,92,62,K,-9)
    b.line(red,9,(2429,912),(2429,636),(2339,413))
    racing_number(b,c,1123,749,129,95,'8c8d93',K)


def cadillac(b,c,*,racing=True):
    # The two flanks are inverse colourways. Three parallel satin bars
    # expand into the tail. Their interruptions follow the extractor bank.
    hi,lo=(K,c.base) if b.back else (c.base,c.second)
    grey='87888b' if b.back else '7a7b83'
    steel='46474a' if b.back else 'a1a4af'
    glow='323235' if b.back else 'c7cbd3'
    b.box(lo,0,510,6400,1400)
    # The outer end of each bar is stepped up at the vertical cover seam.
    # The centre pair then turn inwards towards the four vertical outlets.
    # Preserve a thin strip of unpainted carbon between the ribbons.
    b.poly(steel,(1577,586),(1507,646),(1368,682),(1204,713),
           (1172,713),(1172,699),(1025,711),(914,715),(911,686),
           (1033,685),(1172,677),(1172,689),(1331,662),(1485,626))
    b.poly(grey,(1555,586),(1460,627),(1350,646),(1172,663),
           (1172,649),(1041,662),(914,664),(912,645),
           (1172,620),(1172,635),(1390,613))
    b.poly(glow,(1561,551),(1437,592),(1358,602),(1172,617),
           (1172,594),(1012,610),(912,615),(909,587),(1014,582),
           (1172,565),(1172,581),(1396,569),(1490,550))
    b.poly(steel,(1492,541),(1359,552),(1172,563),(1172,534),
           (1060,542),(911,541),(909,491),(1142,498),(1172,501),
           (1172,523),(1398,521))
    b.line('2b2c31' if not b.back else 'b8b8b9',5,(1171,697),(1172,513))
    for x in (703,759,815,871):
        b.poly(grey,(x-25,701),(x-11,713),(x+4,711),(x+7,508),
               (x-21,491),(x-18,661))
        b.line(glow,4,(x+6,710),(x-1,696),(x-1,665))
    # Split from the black upper rail to the metallic tongue beside TWG.
    b.poly(grey,(1224,143),(631,448),(544,472),(386,509),(209,559),
           (-89,596),(-417,624),(-472,594),(-192,569),(18,505),
           (189,394),(511,268),(846,178))
    b.poly(steel,(697,472),(485,519),(119,633),(-119,636),(-296,618),
           (-172,601),(14,567),(280,480),(453,442),(567,445))
    b.poly(lo,(780,173),(335,379),(63,504),(-148,571),(-390,596),
           (-436,379),(-116,191),(687,161))
    b.line(hi,5,(607,405),(278,486),(23,566),(-196,613),(-439,615))
    # Terminate the new line at the two original breaks. Neither the
    # forward sweep nor the heel behind the mirror may move with the ink.
    upper=((-707,583),(-741,588.626),(-1291,580.926),(-1322,575)) if racing else ((-707,583),(-1322,575))
    b.poly(hi,*upper,(-1789,470),(-2466,348),(-3100,183),
           (-2408,395),(-1480,501),(-748,506),(-724,553))
    b.place(reverse_mark('twg',hi),243,379,764,184,21)
    b.poly(lo,(-1934,541),(-2251,529),(-2960,309),(-2953,91),(-1887,142))
    b.art('fia',-2038,397,88,60,hi,-10)
    b.art('cadillac',522,918,248,101,hi)
    b.art('core',111,674,394,41,hi)
    if racing:
        from forebody_script_line import pigment
        pigment(b,hi,lo)
    else:
        # Both flanks carry the same legible script. Cut the two inks along
        # the *painted shoulder*, after rotation, rather than slicing the glyph.
        # Sampling the local paint also works on the inverse colour scheme.
        corners=[b.at(*p)for p in ((-1262,648),(-744,516))]
        rect=tuple(min(a)for a in zip(*corners))+tuple(max(a)for a in zip(*corners))
        base=b.canvas.crop(rect)
        inks=[]
        for pigment in (K,c.base):
            b.place(source('cadscript',pigment),-1005,591,480,105,-1)
            inks.append(b.canvas.crop(rect))
            b.canvas.paste(base,rect)
        mask=base.convert('L').point([0]*128+[255]*128)
        assert mask.getextrema()==(0,255)
        b.canvas.paste(Image.composite(*inks,mask),rect)
    b.art('claro',-911,420,213,67,hi)
    b.art('ifs',2168,778,346,134,hi)


def flank(c,opposite,*,before_rear=False,prior_roll=False):
    plate=Board(4096,832,{'aston_martin':'0a1716','alpine':'111520','ferrari':'131316','rb':'101332','williams':'0b1016'}.get(c.id,c.second),sx=-.73,ox=1901.5,oy=815,back=opposite,aa=2)
    paint={'mercedes':mercedes,'ferrari':ferrari,'mclaren':mclaren,'redbull':bulls,
     'aston_martin':aston,'alpine':alpine,'williams':williams,'rb':bulls,
     'haas':haas,'audi':audi,'cadillac':cadillac}[c.id]
    if (prior_roll or before_rear) and paint is bulls:
        paint(plate,c,prior_roll=True)
    elif paint is cadillac and (before_rear or prior_roll):
        paint(plate,c,racing=False)
    else:paint(plate,c)
    if not before_rear:
        from track_finprint import dress
        dress(plate,c)
    return plate.finish()
