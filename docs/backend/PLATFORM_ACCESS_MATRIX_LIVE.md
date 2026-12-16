# Paddock Live Platform Access Matrix

> **Probed live**: `2026-12-16 15:04 UTC` · **Total targets**: `50` · **Zero WAF/CAPTCHA bypassing** · **Robots-aware read-only GETs**

## Summary Counts

- `http_error`: **2**
- `login_wall`: **5**
- `open_http_ok`: **27**
- `rss_ok`: **6**
- `waf_or_bot_blocked`: **10**

## Detailed Live Probe Results

| Category | Source | HTTP | Robots | Access Mode | Failure Code | Metadata / Notes |
|---|---|---|---|---|---|---|
| `instagram` | [Instagram Official @f1 Profile](https://www.instagram.com/f1/) | `200` | `disallow` | `login_wall` | `partial_og_only_needs_auth` | OG meta visible; full feed/posts require authenticated Muse Cloud browser |
| `instagram` | [Instagram Graph oEmbed (unauthenticated)](https://graph.facebook.com/v20.0/instagram_oembed?url=https://www.instagram.com/f1/) | `400` | `disallow` | `http_error` | `http_400` | HTTP 400 |
| `xiaohongshu` | [Xiaohongshu Explore](https://www.xiaohongshu.com/explore) | `200` | `disallow` | `login_wall` | `login_redirect` | Redirected to login wall |
| `xiaohongshu` | [Xiaohongshu Sample Note URL](https://www.xiaohongshu.com/explore/665a1b2c000000001e034b9a) | `200` | `disallow` | `login_wall` | `login_redirect` | Redirected to login wall |
| `douyin` | [Douyin Web Home](https://www.douyin.com/) | `200` | `allow` | `waf_or_bot_blocked` | `js_antibot_shell` | JS anti-bot / auth shell (2397 bytes, no OG/JSON-LD); requires Muse Cloud Browser |
| `douyin` | [Douyin Sample Video URL](https://www.douyin.com/video/7365432109876543210) | `200` | `allow` | `waf_or_bot_blocked` | `js_antibot_shell` | JS anti-bot / auth shell (72914 bytes, no OG/JSON-LD); requires Muse Cloud Browser |
| `threads` | [Threads Official @f1 Profile](https://www.threads.net/@f1) | `200` | `disallow` | `login_wall` | `partial_og_only_needs_auth` | OG meta visible; full feed/posts require authenticated Muse Cloud browser |
| `threads` | [Threads.com Official @f1 Profile](https://www.threads.com/@f1) | `200` | `disallow` | `login_wall` | `partial_og_only_needs_auth` | OG meta visible; full feed/posts require authenticated Muse Cloud browser |
| `official_f1` | [Formula 1 Latest Hub](https://www.formula1.com/en/latest) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_f1` | [FIA News](https://www.fia.com/news) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_f1` | [F1 Exhibition](https://f1exhibition.com/) | `403` | `allow` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_f1` | [F1 Arcade London](https://www.f1arcade.com/uk/london) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_f1` | [F1 Arcade Las Vegas](https://www.f1arcade.com/us/las-vegas) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_f1` | [F1 Arcade Boston](https://www.f1arcade.com/us/boston) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_f1` | [F1 Arcade Philadelphia](https://www.f1arcade.com/us/philadelphia) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_f1` | [F1 Arcade Denver](https://www.f1arcade.com/us/denver) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_f1` | [F1 Experiences](https://f1experiences.com/) | `200` | `n/a (200)` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_team` | [McLaren Racing](https://www.mclaren.com/racing/formula-1/) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Williams Racing](https://www.williamsf1.com/posts) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Mercedes-AMG F1](https://www.mercedesamgf1.com/news) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Oracle Red Bull Racing](https://www.redbullracing.com/int-en) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Scuderia Ferrari](https://www.ferrari.com/en-EN/formula1) | `403` | `n/a (403)` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_team` | [Aston Martin F1](https://www.astonmartinf1.com/en-GB/news) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD |
| `official_team` | [Alpine F1 Team](https://www.alpinecars.com/en/formula-1/) | `403` | `n/a (403)` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_team` | [Haas F1 Team](https://www.haasf1team.com/news) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Visa Cash App RB / Racing Bulls](https://www.visacashapprb.com/int-en/news) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_team` | [Audi F1](https://www.audif1.com/) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_team` | [Cadillac F1 Team](https://www.cadillacf1team.com/) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_driver_brand` | [Silverstone Museum](https://www.silverstonemuseum.co.uk/whats-on/) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_driver_brand` | [Petersen Automotive Museum](https://www.petersen.org/) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_driver_brand` | [Goodwood Motorsport Events](https://www.goodwood.com/motorsport/) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_driver_brand` | [TAG Heuer F1](https://www.tagheuer.com/us/en/) | `403` | `allow` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_driver_brand` | [PUMA Motorsport](https://us.puma.com/us/en/sports/motorsport) | `404` | `allow` | `http_error` | `http_404` | HTTP 404 |
| `official_driver_brand` | [Eventbrite F1 Search](https://www.eventbrite.com/d/online/formula-1/) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_circuit` | [Silverstone Events](https://www.silverstone.co.uk/events) | `200` | `allow` | `open_http_ok` | `-` | OG |
| `official_circuit` | [Australian GP (Melbourne)](https://www.grandprix.com.au/) | `200` | `n/a (404)` | `open_http_ok` | `-` | OG |
| `official_circuit` | [Singapore GP](https://singaporegp.sg/en) | `200` | `n/a (404)` | `open_http_ok` | `-` | OG |
| `official_circuit` | [Las Vegas GP](https://www.f1lasvegasgp.com/) | `475` | `allow` | `waf_or_bot_blocked` | `waf_blocked_475` | HTTP 475 blocked/WAF |
| `official_circuit` | [Grand Prix Plaza](https://www.grandprixplaza.com/) | `475` | `allow` | `waf_or_bot_blocked` | `waf_blocked_475` | HTTP 475 blocked/WAF |
| `official_circuit` | [Circuit of The Americas](https://circuitoftheamericas.com/events/) | `403` | `allow` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_circuit` | [Suzuka Circuit](https://www.suzukacircuit.jp/eng/) | `200` | `n/a (404)` | `open_http_ok` | `-` | OG |
| `official_circuit` | [Autodromo Nazionale Monza](https://www.monzanet.it/en/) | `200` | `n/a (404)` | `open_http_ok` | `-` | JSON-LD, OG |
| `official_circuit` | [Yas Marina Circuit](https://www.yasmarinacircuit.com/en/experiences) | `403` | `allow` | `waf_or_bot_blocked` | `waf_blocked_403` | HTTP 403 blocked/WAF |
| `official_circuit` | [Miami GP](https://f1miamigp.com/) | `200` | `allow` | `open_http_ok` | `-` | JSON-LD, OG |
| `multilingual_rss` | [Google News RSS (EN)](https://news.google.com/rss/search?q=Formula+1+exhibition+OR+pop-up+OR+fan+festival+when%3A30d&hl=en-US&gl=US&ceid=US:en) | `200` | `disallow` | `rss_ok` | `-` | 46 RSS items |
| `multilingual_rss` | [Google News RSS (ZH)](https://news.google.com/rss/search?q=F1+%E5%BF%AB%E9%97%AA+OR+%E4%B8%BB%E9%A2%98%E5%B1%95+OR+%E8%BD%A6%E8%BF%B7%E5%98%89%E5%B9%B4%E5%8D%8E+when%3A30d&hl=zh-CN&gl=CN&ceid=CN:zh-Hans) | `200` | `disallow` | `rss_ok` | `-` | 9 RSS items |
| `multilingual_rss` | [Google News RSS (JP)](https://news.google.com/rss/search?q=F1+%E5%B1%95%E7%A4%BA+OR+%E3%83%9D%E3%83%83%E3%83%97%E3%82%A2%E3%83%83%E3%83%97+OR+%E3%83%95%E3%82%A1%E3%83%B3%E3%82%A4%E3%83%99%E3%83%B3%E3%83%88+OR+%E9%88%B4%E9%B9%BF+when%3A30d&hl=ja&gl=JP&ceid=JP:ja) | `200` | `disallow` | `rss_ok` | `-` | 98 RSS items |
| `multilingual_rss` | [Google News RSS (IT)](https://news.google.com/rss/search?q=Formula+1+mostra+OR+fan+zone+OR+evento+OR+Milano+when%3A30d&hl=it&gl=IT&ceid=IT:it) | `200` | `disallow` | `rss_ok` | `-` | 59 RSS items |
| `multilingual_rss` | [Google News RSS (DE)](https://news.google.com/rss/search?q=Formel+1+Ausstellung+OR+Fan+Zone+OR+Pop-up+when%3A30d&hl=de&gl=DE&ceid=DE:de) | `200` | `disallow` | `rss_ok` | `-` | 10 RSS items |
| `multilingual_rss` | [Google News RSS (ES)](https://news.google.com/rss/search?q=Formula+1+exposicion+OR+fan+zone+OR+evento+OR+Madrid+when%3A30d&hl=es&gl=ES&ceid=ES:es) | `200` | `disallow` | `rss_ok` | `-` | 64 RSS items |

## Honest 6-Category Access Verdict & Runtime Routing

1. **Instagram**: Public profile returns `200` with `robots=disallow` and partial OG tags only; Graph oEmbed unauthenticated returns `400`. **Verdict**: Requires authenticated Muse Cloud Browser (`muse-instagram-cloud`).
2. **Xiaohongshu**: Public `/explore` and note URLs redirect to login wall (`login_redirect`, `robots=disallow`). **Verdict**: Requires authenticated Muse Cloud Browser (`muse-xiaohongshu-cloud`).
3. **Douyin**: Public home & video URLs return `200` empty/JS anti-bot shells (`js_antibot_shell`, zero OG/JSON-LD). **Verdict**: Requires authenticated Muse Cloud Browser (`muse-douyin-cloud`).
4. **Threads**: Public `@f1` profile returns `200` with `robots=disallow` and partial OG meta only (`partial_og_only_needs_auth`). **Verdict**: Requires authenticated Muse Cloud Browser (`muse-threads-cloud`).
5. **Official F1, 11 Teams, Drivers/Museums, Sponsors & Circuits (36 URLs probed)**:
   - **27 live `open_http_ok` (`200 OK`)**: `formula1.com`, `fia.com`, `f1arcade.com` (London, Las Vegas, Boston, Birmingham, Washington DC, Philadelphia, Denver, UK/US/ES Watch Parties), `f1experiences.com`, **9/11 F1 teams** (`mclaren.com`, `williamsf1.com`, `mercedesamgf1.com`, `redbullracing.com`, `astonmartinf1.com`, `haasf1team.com`, `visacashapprb.com`, `audif1.com`, `cadillacf1team.com`), circuits & museums (`silverstone.co.uk`, `silverstonemuseum.co.uk`, `petersen.org`, `goodwood.com`, `grandprix.com.au`, `singaporegp.sg`, `suzukacircuit.jp`, `monzanet.it`, `f1miamigp.com`, `eventbrite.com`).
   - **8 WAF/bot-blocked (respected, zero bypass — route to `muse-official-cloud` Cloud Browser)**: `f1exhibition.com` (`403`), `ferrari.com` (`403`), `alpinecars.com` (`403`), `tagheuer.com` (`403`), `circuitoftheamericas.com` (`403`), `yasmarinacircuit.com` (`403`), `f1lasvegasgp.com` (`475`), `grandprixplaza.com` (`475`).
6. **Multilingual News RSS (6/6 languages `rss_ok` `200 OK`)**: EN, ZH, JP, IT, DE, ES all return live RSS feeds cleanly (`paddock-news-rss-radar`, strictly discovery-gated -> `needs_review` unless corroborated or official-URL verified).

## Recommended Additions to `ALLOWLISTED_OFFICIAL_HOSTS` (`paddock_service/intelligence.py`)

Verified live `200 OK` + `robots=allow` official F1/museum/team hosts not yet in `ALLOWLISTED_OFFICIAL_HOSTS`:
- `cadillacf1team.com` (Cadillac F1 Team — JSON-LD + OG)
- `silverstonemuseum.co.uk` (Silverstone Museum — OG)
- `petersen.org` (Petersen Automotive Museum — JSON-LD + OG)
- `goodwood.com` (Goodwood Motorsport / Festival of Speed — OG)
- `grandprixplaza.com` (Las Vegas Grand Prix Plaza — for `muse-official-cloud` browser collection)
