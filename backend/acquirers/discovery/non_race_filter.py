"""2-Stage Non-Race F1 Activity Precision Filter (EN + CJK, $0 default).

Stage 1 (deterministic, zero-cost, offline-safe):
  - Requires BOTH a genuine Formula 1 entity/ecosystem signal AND a genuine
    non-race public activity signal (fan zone, pop-up, exhibition, merch drop,
    watch party, driver appearance, showrun, simulator activation, etc.).
  - Hard-rejects on-track race reports, qualifying/FP recaps, TV broadcast
    guides, driver transfer/contract gossip, non-F1 motorsport series
    (MotoGP/NASCAR/IndyCar/motorcycles), and unrelated corporate/hotel PRs.
  - Extracts structured metadata (`event_kind`, `activity_category`, canonical
    `city`, explicit `start_date`/`end_date` with zero fabrication,
    `booking_url`, `official_announcement_url`, `confidence`, `filter_reasons`).

Stage 2 (optional zero-cost LLM enrichment hook):
  - Activated ONLY when `enable_llm=True` AND either `OPENAI_COMPAT_API_KEY` or
    `GEMINI_API_KEY` is configured in the environment.
  - Strictly skipped cleanly when unconfigured or offline; never blocks Stage 1
    and never fabricates missing dates.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)

# ---------------------------------------------------------------------------
# F1 Entity / Ecosystem Signals (EN + CJK)
# ---------------------------------------------------------------------------
_F1_ENTITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("formula_1", re.compile(r"\bformula\s*(?:1|one)\b", re.IGNORECASE)),
    ("f1_word", re.compile(r"(?<![a-z0-9])f1(?![a-z0-9])", re.IGNORECASE)),
    ("f1_cjk", re.compile(r"(?:一级方程式|F1中国大奖赛|F1大奖赛|F1上海|F1车迷|F1展|F1快闪|F1观赛)", re.IGNORECASE)),
    ("f1_brand", re.compile(r"\b(?:f1\s+arcade|f1\s+exhibition|f1\s+experiences|f1\s+academy|f1\s+live|f1\s*75|paddock\s+club)\b", re.IGNORECASE)),
    ("f1_team", re.compile(
        r"\b(?:scuderia\s+ferrari|mercedes-amg\s+petronas|mercedes\s+f1|mclaren\s+(?:f1|racing)|"
        r"oracle\s+red\s+bull|red\s+bull\s+racing|williams\s+(?:f1|racing)|atlassian\s+williams|"
        r"aston\s+martin\s+(?:aramco|f1)|bwt\s+alpine|alpine\s+f1|haas\s+f1|moneygram\s+haas|"
        r"sauber\s+(?:f1|motorsport)|audi\s+(?:revolut\s+)?f1|visa\s+cash\s+app\s+r(?:b|acing\s+bulls)|"
        r"racing\s+bulls|cadillac\s+f1|w50\s+live)\b",
        re.IGNORECASE,
    )),
    ("f1_team_cjk", re.compile(r"(?:法拉利车队|梅赛德斯车队|迈凯伦车队|红牛车队|威廉姆斯车队|阿斯顿马丁车队|哈斯车队|阿尔派车队|索伯车队|奥迪F1)")),
    ("f1_driver", re.compile(
        r"\b(?:max\s+verstappen|lewis\s+hamilton|charles\s+leclerc|lando\s+norris|"
        r"oscar\s+piastri|george\s+russell|kimi\s+antonelli|fernando\s+alonso|"
        r"carlos\s+sainz|alex(?:ander)?\s+albon|yuki\s+tsunoda|zhou\s+guanyu|guanyu\s+zhou|"
        r"valtteri\s+bottas|sergio\s+p[eé]rez|oliver\s+bearman|ollie\s+bearman|"
        r"pierre\s+gasly|esteban\s+ocon|nico\s+h[uü]lkenberg|gabriel\s+bortoleto|"
        r"liam\s+lawson|isack\s+hadjar|franco\s+colapinto|jack\s+doohan|lance\s+stroll)\b",
        re.IGNORECASE,
    )),
    ("f1_driver_cjk", re.compile(r"(?:维斯塔潘|汉密尔顿|勒克莱尔|诺里斯|皮亚斯特里|拉塞尔|安东内利|阿隆索|塞恩斯|阿尔本|角田裕毅|周冠宇|博塔斯|佩雷兹|贝尔曼)")),
    ("f1_venue", re.compile(
        r"\b(?:silverstone\s+(?:museum|circuit)|yas\s+marina\s+circuit|suzuka\s+circuit|"
        r"marina\s+bay\s+street\s+circuit|las\s+vegas\s+grand\s+prix\s+plaza|"
        r"autodromo\s+nazionale\s+monza|circuit\s+of\s+the\s+americas|"
        r"shanghai\s+international\s+circuit|yasalam)\b",
        re.IGNORECASE,
    )),
    ("f1_venue_cjk", re.compile(r"(?:上海国际赛车场|上赛场|银石博物馆|铃鹿赛道)")),
    # Generic "Grand Prix" only counts if not invalidated by non-F1 motorsport rejectors.
    ("grand_prix", re.compile(r"\bgrand\s+prix\b", re.IGNORECASE)),
)

# ---------------------------------------------------------------------------
# Non-Race Public Activity Signals (EN + CJK)
# ---------------------------------------------------------------------------
_ACTIVITY_PATTERNS: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    # (signal_name, event_kind, activity_category, regex)
    (
        "f1_arcade",
        "watch_party",
        "f1_arcade_event",
        re.compile(r"\b(?:f1\s+arcade|f1arcade)\b", re.IGNORECASE),
    ),
    (
        "f1_exhibition",
        "popup",
        "f1_exhibition",
        re.compile(
            r"\b(?:f1®?\s+exhibition|formula\s+(?:1|one)®?\s+exhibition|w50\s+live|"
            r"grand\s+prix\s+plaza|f1\s+x\s+exhibition)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "driver_appearance",
        "popup",
        "driver_appearance",
        re.compile(
            r"(?:\b(?:driver\s+appearance|meet\s+(?:and|&)\s+greet|meet\s+fans|"
            r"fan\s+q&a|driver\s+q&a|signing\s+session|autograph\s+session|"
            r"member\s+day|driver\s+stage|live\s+q&a)\b|"
            r"车手见面会|签售会|车手亮相|粉丝问答|车手互动)",
            re.IGNORECASE,
        ),
    ),
    (
        "watch_party",
        "watch_party",
        "team_fan_event",
        re.compile(
            r"(?:\b(?:watch\s*[- ]?party|viewing\s+party|live\s+screening|"
            r"race\s+screening|gp\s+screening|watch\s+live\s+motorsport|"
            r"big-?screen\s+broadcast)\b|"
            r"观赛派对|观赛活动|线下观赛|大屏观赛)",
            re.IGNORECASE,
        ),
    ),
    (
        "popup_store",
        "merch_drop",
        "popup_store",
        re.compile(
            r"(?:\b(?:pop-?up\s+(?:store|shop|boutique|experience|retail|space)?|"
            r"popup\s+(?:store|shop)|flagship\s+(?:pop-?up|launch|store\s+event)|"
            r"capsule\s+collection|merch(?:andise)?\s+drop|limited[\s-]+edition\s+drop|"
            r"champions(?:hip)?\s+drop|apparel\s+drop)\b|"
            r"快闪店|快闪空间|快闪活动|快闪|联名首发|限定发售|周边发售|主题店)",
            re.IGNORECASE,
        ),
    ),
    (
        "fan_festival_showrun",
        "popup",
        "team_fan_event",
        re.compile(
            r"(?:\b(?:fan\s*zone|fanzone|fan\s+festival|fan\s+fest|fan\s+forum|"
            r"fan\s+village|fan\s+event|fan\s+experience|citywide\s+celebrations?|"
            r"show\s*run|demo\s+run|road\s*show|street\s+demo|live\s+fan\s+event|"
            r"fan\s+meetup|fan\s+meet-?up|paddock\s+live)\b|"
            r"车迷嘉年华|车迷活动|粉丝见面会|车迷区|路演|巡演|车迷节|粉丝嘉年华)",
            re.IGNORECASE,
        ),
    ),
    (
        "sponsor_activation",
        "popup",
        "sponsor_activation",
        re.compile(
            r"(?:\b(?:sponsor\s+activation|brand\s+activation|fan\s+activation|"
            r"pit\s+wall\s+lounge|sim(?:ulator)?\s+suite|sim(?:ulator)?\s+(?:activation|challenge|lounge)|"
            r"hospitality\s+pop-?up|trackside\s+lounge|lego\s+(?:f1|formula\s+1)\s+(?:build|tour|experience)|"
            r"heineken\s+0\.0\s+.*(?:festival|lounge|zone)|"
            r"tag\s+heuer\s+.*(?:boutique|pop-?up|exhibition)|"
            r"peroni\s+.*house)\b|"
            r"品牌活动|模拟器挑战|模拟器体验|体验区|主题打卡|联名活动)",
            re.IGNORECASE,
        ),
    ),
    (
        "themed_exhibition",
        "popup",
        "themed_exhibition_collab",
        re.compile(
            r"(?:\b(?:immersive\s+exhibition|heritage\s+exhibition|museum\s+exhibition|"
            r"mixed-?reality\s+exhibition|special\s+exhibition|exhibition\s+(?:opens|opening|tickets|dates|tour)|"
            r"art\s+exhibition|design\s+exhibition|collab(?:oration)?\s+(?:showcase|exhibition|drop)|"
            r"christmas\s+at\s+silverstone\s+museum|"
            r"mostra\s+.*(?:f1|formula\s*1)|formel\s*1\s+ausstellung|"
            r"exposici[oó]n\s+.*(?:f1|f[oó]rmula\s*1)|"
            r"exhibition)\b|"
            r"主题展|特展|展览|博物馆展|快闪展|车展特展|F1展示|展示イベント|企画展|ポップアップ)",
            re.IGNORECASE,
        ),
    ),
)

# ---------------------------------------------------------------------------
# Hard Negative Rejectors (Pure Race News, Broadcast Guides, Non-F1, Corporate PR)
# ---------------------------------------------------------------------------
_HARD_NEGATIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "on_track_session_report",
        re.compile(
            r"(?:\b(?:fp[123]|free\s+practice\s*[123]?|qualifying\s+(?:results?|report|recap|highlights)|"
            r"sprint\s+(?:shootout|qualifying|race\s+result)|pole\s+position|fastest\s+lap|"
            r"lap\s+times?|race\s+(?:results?|report|recap|highlights|winner|pace|analysis)|"
            r"grand\s+prix\s+(?:results?|report|recap|highlights)|"
            r"grid\s+penalty|time\s+penalty|stewards['’]?\s+(?:decision|verdict|investigation)|"
            r"pit\s+(?:stop\s+)?strategy|tyre\s+strategy|tire\s+strategy|undercut|"
            r"position\s+swap|driver\s+ratings|power\s+rankings|starting\s+grid|"
            r"post-?race\s+(?:interview|reaction|verdict)|bittersweet\s+end|"
            r"claims?\s+p[1-9]|finishes?\s+p[1-9]|podium\s+finish|wins?\s+the\s+.*grand\s+prix)\b|"
            r"排位赛|练习赛|正赛战报|冲刺赛|杆位|罚时|发车顺位|进站策略|正赛成绩)",
            re.IGNORECASE,
        ),
    ),
    (
        "transfer_or_gossip",
        re.compile(
            r"(?:\b(?:transfer\s+rumou?rs?|contract\s+(?:rumou?rs?|extension|talks|renewal)|"
            r"silly\s+season|seat\s+rumou?rs?|driver\s+market|team\s+orders|"
            r"explains?\s+(?:late\s+)?position|feud|penalty\s+points)\b|"
            r"转会传闻|续约传闻|席位争夺)",
            re.IGNORECASE,
        ),
    ),
    (
        "tv_broadcast_or_betting_guide",
        re.compile(
            r"(?:\b(?:how\s+to\s+watch|live\s+stream(?:ing)?|tv\s+channel|tv\s+schedule|"
            r"broadcast\s+schedule|what\s+time\s+(?:is|does)\s+.*(?:race|qualifying|grand\s+prix)|"
            r"fantasy\s+f1|betting\s+odds|expert\s+picks|predictions?)\b|"
            r"直播入口|电视转播|几点开始|赛程时间表)",
            re.IGNORECASE,
        ),
    ),
    (
        "past_recap_or_review_or_non_event",
        re.compile(
            r"(?:\b(?:took\s+place\s+in|concluded|wrapped\s+up|was\s+held\s+in|"
            r"filled\s+with\s+formula\s+1\s+fans|we\s+checked\s+out|"
            r"i['’]ve\s+tried|this\s+is\s+what\s+it['’]s\s+really\s+like|"
            r"top\s+finds\s+from|targets?\s+formula\s+1\s+exhibition|"
            r"raise\s+concerns\s+over|free\s+padel)\b|"
            r"已圆满落幕|圆满收官|已收官|已结束|F1之外|之外的单座赛车)",
            re.IGNORECASE,
        ),
    ),
    (
        "corporate_hotel_pr_or_unrelated",
        re.compile(
            r"(?:\b(?:tapestry\s+collection|curio\s+collection|hilton\s+opens|hotel\s+opens|"
            r"quarterly\s+earnings|earnings\s+call|financial\s+results|shareholder\s+meeting|"
            r"died\s+peacefully|obituary|in\s+memory\s+of|stem\s+education\s+interns|"
            r"school\s+program|career\s+fair|now\s+hiring|job\s+opening|"
            r"movers\s*&\s*shakers|which\s+f1\s+circuits\s+offer\s+the\s+best)\b|"
            r"^\s*photograph\s*:)",
            re.IGNORECASE,
        ),
    ),
)

_B2B_PR_OR_LOOKBOOK_RE = re.compile(
    r"\b(?:announces?\s+long-?term\s+partnership|named\s+official\s+partner|"
    r"extends?\s+partnership|partners?\s+with\s+f1(?:\s+arcade)?|"
    r"signs?\s+(?:multi-?year\s+)?(?:sponsorship|partnership)|"
    r"taps?\s+.*?\s+for\s+capsule\s+collection|"
    r"unveils?\s+.*?\s+capsule\s+collection|launches?\s+[‘'\"][^’'\"]+[’'\"]\s+collection)\b",
    re.IGNORECASE,
)

_B2B_PARTNERSHIP_TITLE_RE = re.compile(
    r"\b(?:partners?\s+with\s+(?:f1(?:\s+arcade)?|formula\s+1|[a-z0-9-]+\s+f1)|"
    r"named\s+official\s+partner|announces?\s+long-?term\s+partnership|"
    r"extends?\s+partnership|signs?\s+(?:multi-?year\s+)?(?:sponsorship|partnership))\b",
    re.IGNORECASE,
)

_GP_WEEKEND_EVENT_RE = re.compile(
    r"\b(?:grand\s+prix|race\s+weekend|race\s+week|gp\s+weekend)\b",
    re.IGNORECASE,
)

_URL_DATE_RE = re.compile(r"/(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?:/|$|[?#_-])")

_PHYSICAL_PUBLIC_EVENT_RE = re.compile(
    r"(?:\b(?:pop-?up\s+(?:store|shop|boutique|space|event)|fan\s*zone|fanzone|"
    r"fan\s+festival|fan\s+forum|fan\s+event|exhibition|show\s*run|demo\s+run|"
    r"watch\s*[- ]?party|screening|meet\s+(?:and|&)\s+greet|driver\s+appearance|"
    r"tickets?\s+(?:on\s+sale|available|alert|go\s+on\s+sale)|rsvp|free\s+entry)\b|"
    r"快闪店|快闪空间|快闪活动|车迷嘉年华|车迷活动|主题展|特展|展览|观赛派对|车手见面会|开放预约|购票)",
    re.IGNORECASE,
)

_NON_F1_SERIES_RE = re.compile(
    r"\b(?:motogp|moto2|moto3|nascar|indycar|indy\s*500|superbike|wsbk|"
    r"motorcycle|motorcyclists?|ducati|suzuki|yamaha|ahrma|wrc|rally|"
    r"formula\s+e|wec|imsa|horse\s+racing|tour\s+de\s+france|cycling)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Canonical City Extraction (EN + CJK)
# ---------------------------------------------------------------------------
_CITY_ALIASES: tuple[tuple[str, str], ...] = (
    ("上海", "Shanghai"),
    ("shanghai", "Shanghai"),
    ("伦敦", "London"),
    ("london", "London"),
    ("waterloo", "London"),
    ("银石", "Silverstone"),
    ("silverstone", "Silverstone"),
    ("沃金", "Woking"),
    ("woking", "Woking"),
    ("伯明翰", "Birmingham"),
    ("birmingham", "Birmingham"),
    ("慕尼黑", "Munich"),
    ("munich", "Munich"),
    ("münchen", "Munich"),
    ("奥伯豪森", "Oberhausen"),
    ("oberhausen", "Oberhausen"),
    ("阿姆斯特丹", "Amsterdam"),
    ("amsterdam", "Amsterdam"),
    ("马德里", "Madrid"),
    ("madrid", "Madrid"),
    ("巴塞罗那", "Barcelona"),
    ("barcelona", "Barcelona"),
    ("米兰", "Milan"),
    ("milan", "Milan"),
    ("milano", "Milan"),
    ("蒙扎", "Monza"),
    ("monza", "Monza"),
    ("马拉内罗", "Maranello"),
    ("maranello", "Maranello"),
    ("摩纳哥", "Monaco"),
    ("monaco", "Monaco"),
    ("monte carlo", "Monaco"),
    ("东京", "Tokyo"),
    ("東京", "Tokyo"),
    ("tokyo", "Tokyo"),
    ("铃鹿", "Suzuka"),
    ("鈴鹿", "Suzuka"),
    ("suzuka", "Suzuka"),
    ("新加坡", "Singapore"),
    ("singapore", "Singapore"),
    ("marina bay", "Singapore"),
    ("阿布扎比", "Abu Dhabi"),
    ("abu dhabi", "Abu Dhabi"),
    ("yas island", "Abu Dhabi"),
    ("yas marina", "Abu Dhabi"),
    ("迪拜", "Dubai"),
    ("dubai", "Dubai"),
    ("墨尔本", "Melbourne"),
    ("melbourne", "Melbourne"),
    ("迈阿密", "Miami"),
    ("miami", "Miami"),
    ("拉斯维加斯", "Las Vegas"),
    ("las vegas", "Las Vegas"),
    ("费城", "Philadelphia"),
    ("philadelphia", "Philadelphia"),
    ("丹佛", "Denver"),
    ("denver", "Denver"),
    ("washington d.c", "Washington, D.C."),
    ("washington dc", "Washington, D.C."),
    ("奥斯汀", "Austin"),
    ("austin", "Austin"),
    ("纽约", "New York"),
    ("new york", "New York"),
    ("波士顿", "Boston"),
    ("boston", "Boston"),
    ("华盛顿", "Washington"),
    ("washington, dc", "Washington"),
    ("washington dc", "Washington"),
    ("丹佛", "Denver"),
    ("denver", "Denver"),
    ("费城", "Philadelphia"),
    ("philadelphia", "Philadelphia"),
    ("洛杉矶", "Los Angeles"),
    ("los angeles", "Los Angeles"),
    ("亚特兰大", "Atlanta"),
    ("atlanta", "Atlanta"),
    ("芝加哥", "Chicago"),
    ("chicago", "Chicago"),
    ("dearborn", "Dearborn"),
    ("蒙特利尔", "Montreal"),
    ("montreal", "Montreal"),
    ("墨西哥城", "Mexico City"),
    ("mexico city", "Mexico City"),
    ("圣保罗", "Sao Paulo"),
    ("sao paulo", "Sao Paulo"),
    ("são paulo", "Sao Paulo"),
    ("布宜诺斯艾利斯", "Buenos Aires"),
    ("buenos aires", "Buenos Aires"),
    ("巴林", "Bahrain"),
    ("bahrain", "Bahrain"),
    ("吉达", "Jeddah"),
    ("jeddah", "Jeddah"),
    ("巴库", "Baku"),
    ("baku", "Baku"),
    ("赞德沃特", "Zandvoort"),
    ("zandvoort", "Zandvoort"),
    ("斯皮尔伯格", "Spielberg"),
    ("spielberg", "Spielberg"),
    ("多哈", "Doha"),
    ("lusail", "Doha"),
    ("吉隆坡", "Kuala Lumpur"),
    ("kuala lumpur", "Kuala Lumpur"),
    ("香港", "Hong Kong"),
    ("hong kong", "Hong Kong"),
    ("北京", "Beijing"),
    ("beijing", "Beijing"),
    ("深圳", "Shenzhen"),
    ("shenzhen", "Shenzhen"),
    ("成都", "Chengdu"),
    ("chengdu", "Chengdu"),
    ("维也纳", "Vienna"),
    ("vienna", "Vienna"),
    ("巴黎", "Paris"),
    ("paris", "Paris"),
    ("布鲁塞尔", "Brussels"),
    ("brussels", "Brussels"),
)

# ---------------------------------------------------------------------------
# Explicit Date Extraction (EN + ISO + CJK, ZERO fabrication of missing years)
# ---------------------------------------------------------------------------
_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_MONTH_PAT = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_EN_DM_RANGE_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:-|–|—|to)\s*(\d{{1,2}})(?:st|nd|rd|th)?\s+"
    rf"({_MONTH_PAT})\s+(20\d{{2}})\b",
    re.IGNORECASE,
)
_EN_MD_RANGE_RE = re.compile(
    rf"\b({_MONTH_PAT})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:-|–|—|to)\s*"
    rf"(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b",
    re.IGNORECASE,
)
_EN_SINGLE_DMY_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_PAT})\s+(20\d{{2}})\b",
    re.IGNORECASE,
)
_EN_SINGLE_MDY_RE = re.compile(
    rf"\b({_MONTH_PAT})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d{{2}})\b",
    re.IGNORECASE,
)
_CJK_RANGE_SAME_MONTH_RE = re.compile(
    r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?\s*(?:-|–|—|~|至|到)\s*(\d{1,2})\s*日"
)
_CJK_RANGE_CROSS_MONTH_RE = re.compile(
    r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?\s*(?:-|–|—|~|至|到)\s*"
    r"(?:(20\d{2})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*日"
)
_CJK_SINGLE_RE = re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_CJK_MD_NO_YEAR_RE = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日")
_EN_MD_NO_YEAR_RE = re.compile(rf"\b({_MONTH_PAT})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.IGNORECASE)
_EN_DM_NO_YEAR_RE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_PAT})\b", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")

_BOOKING_HOST_MARKERS: tuple[str, ...] = (
    "eventbrite.",
    "feverup.",
    "universe.com",
    "ticketmaster.",
    "dice.fm",
    "seetickets.",
    "f1arcade.com",
    "f1exhibition.com",
    "f1experiences.com",
    "tickets.",
    "book.",
    "shop.",
    "damai.cn",
    "maoyan.com",
)


@dataclass(frozen=True, slots=True)
class NonRaceFilterResult:
    """Structured precision filter output for one candidate web/RSS/news item."""

    accepted: bool
    event_kind: str
    activity_category: str
    city: str | None
    start_date: date | None
    end_date: date | None
    booking_url: str | None
    official_announcement_url: str | None
    confidence: float
    filter_reasons: tuple[str, ...]
    matched_f1_signals: tuple[str, ...] = ()
    matched_activity_signals: tuple[str, ...] = ()
    rejected_signals: tuple[str, ...] = ()
    stage2_enriched: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "event_kind": self.event_kind,
            "activity_category": self.activity_category,
            "city": self.city,
            "start_date": self.start_date.isoformat() if self.start_date else None,
            "end_date": self.end_date.isoformat() if self.end_date else None,
            "booking_url": self.booking_url,
            "official_announcement_url": self.official_announcement_url,
            "confidence": round(self.confidence, 4),
            "filter_reasons": list(self.filter_reasons),
            "matched_f1_signals": list(self.matched_f1_signals),
            "matched_activity_signals": list(self.matched_activity_signals),
            "rejected_signals": list(self.rejected_signals),
            "stage2_enriched": self.stage2_enriched,
        }


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def extract_city_canonical(text: str) -> str | None:
    """Extract canonical English city name from EN/CJK text without fabrication."""
    lowered = text.lower()
    for token, canonical in _CITY_ALIASES:
        if token.isascii():
            if re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", lowered):
                return canonical
        else:
            if token in lowered:
                return canonical
    return None


def extract_explicit_dates(
    text: str,
    *,
    reference_date: date | None = None,
) -> tuple[date | None, date | None]:
    """Extract explicit (start_date, end_date) without fabricating missing dates.

    When `reference_date` (e.g. an article's RSS `<pubDate>`) is supplied, an
    explicit month+day mention (`July 23` / `23 July` / `7月23日`) may anchor to
    `reference_date.year` (or `+1` if wrapping across year-end). Bare month/season
    phrases (`in August`, `this summer`) ALWAYS return `(None, None)`.
    """
    if not text:
        return None, None

    m_cjk_cross = _CJK_RANGE_CROSS_MONTH_RE.search(text)
    if m_cjk_cross:
        y1, mo1, d1, y2, mo2, d2 = m_cjk_cross.groups()
        s = _safe_date(int(y1), int(mo1), int(d1))
        e = _safe_date(int(y2 or y1), int(mo2), int(d2))
        if s and e and e >= s:
            return s, e

    m_cjk_same = _CJK_RANGE_SAME_MONTH_RE.search(text)
    if m_cjk_same:
        y1, mo1, d1, d2 = m_cjk_same.groups()
        s = _safe_date(int(y1), int(mo1), int(d1))
        e = _safe_date(int(y1), int(mo1), int(d2))
        if s and e and e >= s:
            return s, e

    m_cjk_single = _CJK_SINGLE_RE.search(text)
    if m_cjk_single:
        y1, mo1, d1 = m_cjk_single.groups()
        s = _safe_date(int(y1), int(mo1), int(d1))
        if s:
            return s, s

    m1 = _EN_DM_RANGE_RE.search(text)
    if m1:
        d1, d2, mon_s, yr_s = m1.groups()
        mon = _MONTH_MAP[mon_s.lower()]
        s = _safe_date(int(yr_s), mon, int(d1))
        e = _safe_date(int(yr_s), mon, int(d2))
        if s and e and e >= s:
            return s, e

    m2 = _EN_MD_RANGE_RE.search(text)
    if m2:
        mon_s, d1, d2, yr_s = m2.groups()
        mon = _MONTH_MAP[mon_s.lower()]
        s = _safe_date(int(yr_s), mon, int(d1))
        e = _safe_date(int(yr_s), mon, int(d2))
        if s and e and e >= s:
            return s, e

    m3 = _EN_SINGLE_DMY_RE.search(text)
    if m3:
        d1, mon_s, yr_s = m3.groups()
        s = _safe_date(int(yr_s), _MONTH_MAP[mon_s.lower()], int(d1))
        if s:
            return s, s

    m4 = _EN_SINGLE_MDY_RE.search(text)
    if m4:
        mon_s, d1, yr_s = m4.groups()
        s = _safe_date(int(yr_s), _MONTH_MAP[mon_s.lower()], int(d1))
        if s:
            return s, s

    iso_hits = _ISO_DATE_RE.findall(text)
    if iso_hits:
        parsed: list[date] = []
        for y_s, mo_s, d_s in iso_hits:
            dt = _safe_date(int(y_s), int(mo_s), int(d_s))
            if dt:
                parsed.append(dt)
        if parsed:
            start_d = parsed[0]
            end_d = parsed[-1] if parsed[-1] >= start_d else start_d
            return start_d, end_d

    if reference_date is not None:
        # Resolve explicit Month+Day (never bare month) relative to article pubDate
        candidates_md: list[tuple[int, int]] = []
        for mo_s, d_s in _CJK_MD_NO_YEAR_RE.findall(text):
            candidates_md.append((int(mo_s), int(d_s)))
        if not candidates_md:
            for mon_s, d_s in _EN_MD_NO_YEAR_RE.findall(text):
                candidates_md.append((_MONTH_MAP[mon_s.lower()], int(d_s)))
        if not candidates_md:
            for d_s, mon_s in _EN_DM_NO_YEAR_RE.findall(text):
                candidates_md.append((_MONTH_MAP[mon_s.lower()], int(d_s)))
        resolved: list[date] = []
        for mo, dy in candidates_md:
            cand = _safe_date(reference_date.year, mo, dy)
            if cand is None:
                continue
            # If article published in Nov/Dec mentions Jan/Feb, anchor to next year
            if cand < reference_date - timedelta(days=30):
                next_yr = _safe_date(reference_date.year + 1, mo, dy)
                if next_yr is not None and (next_yr - reference_date).days <= 365:
                    cand = next_yr
            resolved.append(cand)
        if resolved:
            start_d = resolved[0]
            end_d = resolved[-1] if resolved[-1] >= start_d else start_d
            return start_d, end_d

    return None, None


def _extract_booking_url(text: str, source_url: str) -> str | None:
    candidates: list[str] = []
    if source_url.startswith("https://"):
        candidates.append(source_url)
    for raw in _URL_RE.findall(text):
        cleaned = raw.rstrip(".,;:!?")
        if cleaned.startswith("https://") and cleaned not in candidates:
            candidates.append(cleaned)
    for cand in candidates:
        host = (urlsplit(cand).hostname or "").lower()
        if any(marker in host for marker in _BOOKING_HOST_MARKERS):
            return cand
    return None


def _clean_https_url(url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    if cleaned.startswith("https://") and len(cleaned) <= 2048:
        return cleaned
    return None


def extract_url_publication_date(url: str | None) -> date | None:
    """Extract an explicit /YYYY/MM/DD/ or /YYYY-MM-DD/ publication date from a URL path."""
    if not url:
        return None
    m = _URL_DATE_RE.search(url)
    if not m:
        return None
    yr, mo, dy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (2015 <= yr <= 2035):
        return None
    try:
        return date(yr, mo, dy)
    except ValueError:
        return None


class NonRacePrecisionFilter:
    """2-stage F1 non-race activity filter (Stage 1 deterministic + Stage 2 optional LLM)."""

    def evaluate_stage1(
        self,
        title: str,
        summary: str = "",
        *,
        url: str = "",
        organizer: str = "",
        published_date: date | None = None,
        as_of_date: date | None = None,
        max_article_age_days: int | None = None,
    ) -> NonRaceFilterResult:
        """Deterministic EN + CJK precision filter (zero external calls)."""
        title_clean = " ".join((title or "").split())
        summary_clean = " ".join((summary or "").split())
        organizer_clean = " ".join((organizer or "").split())
        content_blob = f"{title_clean} {summary_clean}".strip()
        full_blob = f"{content_blob} {organizer_clean}".strip()

        official_url = _clean_https_url(url)
        booking_url = _extract_booking_url(content_blob, url)
        city = extract_city_canonical(full_blob)

        # Fallback / tighten published_date using explicit /YYYY/MM/DD/ in article URL
        url_pub_date = extract_url_publication_date(url)
        effective_published_date: date | None = published_date
        if url_pub_date is not None:
            if effective_published_date is None or url_pub_date < effective_published_date:
                effective_published_date = url_pub_date

        start_d, end_d = extract_explicit_dates(
            content_blob, reference_date=effective_published_date
        )

        if not title_clean:
            return NonRaceFilterResult(
                accepted=False,
                event_kind="other",
                activity_category="other",
                city=city,
                start_date=start_d,
                end_date=end_d,
                booking_url=booking_url,
                official_announcement_url=official_url,
                confidence=0.0,
                filter_reasons=("empty_title",),
            )

        # 1. Detect F1 entity signals (check content first; organizer can corroborate F1 context)
        f1_signals: list[str] = []
        for name, pat in _F1_ENTITY_PATTERNS:
            if pat.search(full_blob):
                f1_signals.append(name)

        explicit_f1 = any(
            sig in f1_signals
            for sig in ("formula_1", "f1_word", "f1_cjk", "f1_brand", "f1_team", "f1_team_cjk")
        )

        # 2. Check non-F1 motorsport series
        rejected: list[str] = []
        if _NON_F1_SERIES_RE.search(content_blob) and not explicit_f1:
            rejected.append("non_f1_motorsport_series")

        # 3. Check hard negative patterns (pure race reports, gossip, TV guides, hotel PRs)
        for neg_name, neg_pat in _HARD_NEGATIVE_PATTERNS:
            if neg_pat.search(content_blob):
                rejected.append(neg_name)

        # 3b. Reject generic B2B sponsorship PR / online-only lookbooks lacking a physical public event
        if (
            _B2B_PARTNERSHIP_TITLE_RE.search(title_clean)
            and not _PHYSICAL_PUBLIC_EVENT_RE.search(title_clean)
        ) or (
            _B2B_PR_OR_LOOKBOOK_RE.search(content_blob)
            and not _PHYSICAL_PUBLIC_EVENT_RE.search(content_blob)
        ):
            rejected.append("generic_b2b_pr_or_lookbook")

        # 3c. Recency, past-GP weekend & expired-event checks when temporal context is provided
        if as_of_date is not None:
            effective_end = end_d or start_d
            if effective_end is not None and effective_end < as_of_date - timedelta(days=1):
                rejected.append("event_already_ended")
            elif effective_end is None:
                if (
                    effective_published_date is not None
                    and max_article_age_days is not None
                    and (as_of_date - effective_published_date).days > max_article_age_days
                ):
                    rejected.append("stale_article_age")
                elif (
                    _GP_WEEKEND_EVENT_RE.search(content_blob)
                    and effective_published_date is not None
                    and (as_of_date - effective_published_date).days > 10
                ):
                    rejected.append("past_gp_weekend_event")
                elif (
                    as_of_date.month == 12
                    and re.search(r"\blas\s+vegas\s+(?:grand\s+prix|gp)\b", content_blob, re.I)
                    and str(as_of_date.year + 1) not in content_blob
                ):
                    rejected.append("past_gp_weekend_event")

        # 4. Detect genuine non-race public activity signals (strictly in content, not organizer!)
        activity_signals: list[str] = []
        chosen_kind = "other"
        chosen_category = "other"
        for sig_name, kind_val, cat_val, act_pat in _ACTIVITY_PATTERNS:
            if act_pat.search(content_blob):
                activity_signals.append(sig_name)
                if chosen_category == "other":
                    chosen_kind = kind_val
                    chosen_category = cat_val

        # Guard: if the ONLY F1 signal is bare "grand_prix" without explicit F1 context
        # and there is a non-F1 series or no strong F1 signal, require explicit F1 signal.
        has_strong_f1 = any(sig != "grand_prix" for sig in f1_signals) or (
            "grand_prix" in f1_signals and not _NON_F1_SERIES_RE.search(full_blob)
        )

        reasons: list[str] = []
        if not has_strong_f1:
            reasons.append("missing_f1_entity_signal")
        if not activity_signals:
            reasons.append("missing_non_race_activity_signal")
        if rejected:
            reasons.extend(f"rejected:{r}" for r in rejected)

        # Allow a genuine physical watch-party / exhibition / pop-up even if title says
        # "Abu Dhabi Grand Prix Watch Party" (note: "grand prix watch party" does NOT hit
        # on_track_session_report, whereas "grand prix result" DOES and stays rejected!).
        accepted = bool(has_strong_f1 and activity_signals and not rejected)

        confidence = 0.0
        if accepted:
            confidence = 0.55
            if explicit_f1:
                confidence += 0.15
            if len(activity_signals) >= 2:
                confidence += 0.10
            if city is not None:
                confidence += 0.08
            if start_d is not None:
                confidence += 0.07
            if booking_url is not None:
                confidence += 0.05
            confidence = min(0.99, confidence)
            reasons.append("stage1_accepted")

        return NonRaceFilterResult(
            accepted=accepted,
            event_kind=chosen_kind if accepted else "other",
            activity_category=chosen_category if accepted else "other",
            city=city,
            start_date=start_d,
            end_date=end_d,
            booking_url=booking_url,
            official_announcement_url=official_url,
            confidence=confidence,
            filter_reasons=tuple(reasons),
            matched_f1_signals=tuple(f1_signals),
            matched_activity_signals=tuple(activity_signals),
            rejected_signals=tuple(rejected),
            stage2_enriched=False,
        )

    @staticmethod
    def _stage2_config_from_env() -> tuple[str, str, str, str] | None:
        """Return (provider, endpoint_url, api_key, model) or None when unconfigured."""
        compat_key = os.environ.get("OPENAI_COMPAT_API_KEY", "").strip()
        if compat_key:
            base = (
                os.environ.get("OPENAI_COMPAT_BASE_URL", "https://api.openai.com/v1")
                .strip()
                .rstrip("/")
            )
            model = os.environ.get("OPENAI_COMPAT_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
            return ("openai_compat", f"{base}/chat/completions", compat_key, model)

        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if gemini_key:
            model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
            endpoint = (
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            )
            return ("gemini_openai_compat", endpoint, gemini_key, model)

        return None

    async def evaluate(
        self,
        title: str,
        summary: str = "",
        *,
        url: str = "",
        organizer: str = "",
        published_date: date | None = None,
        as_of_date: date | None = None,
        max_article_age_days: int | None = None,
        enable_llm: bool = False,
        http_client: httpx.AsyncClient | None = None,
    ) -> NonRaceFilterResult:
        """Run Stage 1 deterministic filter, plus optional Stage 2 LLM enrichment if configured."""
        stage1 = self.evaluate_stage1(
            title,
            summary,
            url=url,
            organizer=organizer,
            published_date=published_date,
            as_of_date=as_of_date,
            max_article_age_days=max_article_age_days,
        )
        if not stage1.accepted or not enable_llm:
            return stage1

        cfg = self._stage2_config_from_env()
        if cfg is None:
            return stage1

        _provider, endpoint, api_key, model = cfg
        prompt = (
            "Classify whether this item is a real public NON-RACE Formula 1 fan/brand/exhibition/"
            "pop-up/watch-party/driver-appearance event (NOT a race report, qualifying recap, "
            "contract rumor, or TV guide). Return ONLY strict JSON with keys: "
            "is_non_race_f1_event (bool), event_kind (popup|merch_drop|watch_party|other), "
            "activity_category (driver_appearance|team_fan_event|sponsor_activation|popup_store|"
            "f1_exhibition|f1_arcade_event|themed_exhibition_collab|other), city (string or null), "
            "start_date (YYYY-MM-DD or null, NEVER guess), end_date (YYYY-MM-DD or null, NEVER guess).\n"
            f"Title: {title}\nSummary: {summary[:600]}\nOrganizer: {organizer}\nURL: {url}"
        )
        body = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": "Strict zero-fabrication F1 non-race event classifier."},
                {"role": "user", "content": prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        owns_client = http_client is None
        client = http_client if http_client is not None else httpx.AsyncClient(timeout=12.0)
        try:
            resp = await client.post(endpoint, json=body, headers=headers)
            if resp.status_code >= 400:
                return stage1
            content = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                return stage1

            llm_ok = bool(parsed.get("is_non_race_f1_event", True))
            if not llm_ok:
                return NonRaceFilterResult(
                    accepted=False,
                    event_kind="other",
                    activity_category="other",
                    city=stage1.city,
                    start_date=stage1.start_date,
                    end_date=stage1.end_date,
                    booking_url=stage1.booking_url,
                    official_announcement_url=stage1.official_announcement_url,
                    confidence=0.0,
                    filter_reasons=(*stage1.filter_reasons, "stage2_rejected_llm"),
                    matched_f1_signals=stage1.matched_f1_signals,
                    matched_activity_signals=stage1.matched_activity_signals,
                    rejected_signals=(*stage1.rejected_signals, "stage2_llm_negative"),
                    stage2_enriched=True,
                )

            valid_kinds = {"popup", "merch_drop", "watch_party", "other"}
            valid_cats = {
                "driver_appearance",
                "team_fan_event",
                "sponsor_activation",
                "popup_store",
                "f1_exhibition",
                "f1_arcade_event",
                "themed_exhibition_collab",
                "other",
            }
            kind_val = str(parsed.get("event_kind") or stage1.event_kind)
            if kind_val not in valid_kinds:
                kind_val = stage1.event_kind
            cat_val = str(parsed.get("activity_category") or stage1.activity_category)
            if cat_val not in valid_cats:
                cat_val = stage1.activity_category

            llm_city = parsed.get("city")
            resolved_city = (
                str(llm_city).strip()[:120]
                if isinstance(llm_city, str) and llm_city.strip()
                else stage1.city
            )

            # Never let LLM overwrite a Stage 1 explicit date with invalid format
            start_d = stage1.start_date
            end_d = stage1.end_date
            if start_d is None and isinstance(parsed.get("start_date"), str):
                try:
                    start_d = date.fromisoformat(parsed["start_date"].strip())
                except ValueError:
                    start_d = None
            if end_d is None and isinstance(parsed.get("end_date"), str):
                try:
                    cand_end = date.fromisoformat(parsed["end_date"].strip())
                    if start_d is None or cand_end >= start_d:
                        end_d = cand_end
                except ValueError:
                    end_d = start_d
            if start_d is not None and end_d is None:
                end_d = start_d

            return NonRaceFilterResult(
                accepted=True,
                event_kind=kind_val,
                activity_category=cat_val,
                city=resolved_city,
                start_date=start_d,
                end_date=end_d,
                booking_url=stage1.booking_url,
                official_announcement_url=stage1.official_announcement_url,
                confidence=min(0.99, stage1.confidence + 0.08),
                filter_reasons=(*stage1.filter_reasons, "stage2_enriched"),
                matched_f1_signals=stage1.matched_f1_signals,
                matched_activity_signals=stage1.matched_activity_signals,
                rejected_signals=stage1.rejected_signals,
                stage2_enriched=True,
            )
        except Exception:  # noqa: BLE001
            # Clean fallback to Stage 1 on any network/parse issue
            return stage1
        finally:
            if owns_client:
                await client.aclose()


_DEFAULT_FILTER = NonRacePrecisionFilter()


def is_verified_f1_non_race(
    title: str,
    summary: str = "",
    *,
    url: str = "",
    organizer: str = "",
) -> bool:
    """Fast Stage 1 boolean predicate replacing loose keyword matching."""
    return _DEFAULT_FILTER.evaluate_stage1(
        title, summary, url=url, organizer=organizer
    ).accepted


__all__ = [
    "NonRaceFilterResult",
    "NonRacePrecisionFilter",
    "extract_city_canonical",
    "extract_explicit_dates",
    "is_verified_f1_non_race",
]
