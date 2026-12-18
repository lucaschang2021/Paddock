# F1 Global Event Radar sources

Sprint 001 captured one official race-weekend announcement and checked independent publisher pages for the race and two local fan events. The registry below is a design input for ingestion. All recurring collection is disabled. The iOS edition continues to load its four bundled examples.

## Source registry

The backend intelligence lead owns registry entries and fetch policy. The named publisher owns the listed facts. Each URL identifies a specific candidate or captured page. An entry does not enroll other paths, hosts or commerce partners.

| Source ID | Publisher and coverage | Authority for these facts | Sprint evidence | Proposed revisit when enabled |
| --- | --- | --- | --- | --- |
| `fia-f1-calendar` | FIA, global championship calendar | Governing body for planned round dates and venue | HTTP 200 and retained row from the [2026 announcement](https://www.fia.com/news/fia-and-formula-1-announce-2026-calendar) | At publication and on a calendar amendment. Treat this dated announcement as historical. |
| `formula1-race-page` | Formula 1, official championship event page | Promoter schedule, session days, official race title | Read the [Abu Dhabi round page](https://www.formula1.com/en/racing/2026/united-arab-emirates) to corroborate dates | Daily during race week, weekly otherwise |
| `yas-marina-events` | Yas Marina Circuit, Abu Dhabi | Circuit-hosted experiences and local promoter referrals | Candidate only. [Circuit event page](https://www.yasmarinacircuit.com/en/formula1) | Weekly during the published season |
| `mercedes-team-events` | Mercedes-AMG PETRONAS F1 Team, team appearances and fan activations | First-party announcements for this team | Candidate only. [Team site](https://www.mercedesamgf1.com/) | Daily when an activation is announced |
| `mercedes-team-store` | Official Mercedes team store, merchandise releases | Store-specific launch windows and offer details | Candidate only. [Team store](https://shop.mercedesamgf1.com/) | Daily for announced drops |
| `f1-arcade-uk` | F1 Arcade, UK venue watch parties | Organizer for its individual local events and offers | Read the [Yas Island watch-party listing](https://f1arcade.com/uk/watch-parties/yas-island) and the [London venue page](https://f1arcade.com/uk/london) | Daily for named upcoming events |
| `f1-experiences` | F1 Experiences, race-weekend ticket and travel packages | Operator for its own packages and date ranges | Candidate only. [Package directory](https://f1experiences.com/) | Weekly until a specific package is announced |

The first deployment would need source-specific access and reuse review, fetch method, path scope, locale and timezone tests. Start with public static documents or a publisher feed where available. Prefer conditional GET when supported. A host's published limits and Retry-After take precedence over the proposed cadence. A blocked or incomplete response records a fetch outcome and retains the last observation. It cannot cancel an event.

Each observation carries a registry ID, evidence URL, retrieval time and source-scoped event key. A calendar correction creates a further observation of the same weekend. For fan events include the organizer's venue identity. Third-party tips may suggest a primary-source URL for review. A merchant's package dates or a watch party's start time apply only to that offer or local event.

## First direct acquisition

On 2026-12-01 at 06:01:23 UTC a single PowerShell HTTPS GET returned the FIA calendar announcement with status 200, media type `text/html; charset=utf-8`, and 89,576 body bytes. The retained season heading, three column names and one table row identify the **Abu Dhabi race weekend, December 4–6, 2026 inclusive, at Yas Marina**. The publisher labels the second column “Country” and supplies “Abu Dhabi”. The extractor treats that value as the meeting label. [FIA source](https://www.fia.com/news/fia-and-formula-1-announce-2026-calendar)

The original 2025 announcement establishes the planned dates. On December 1 the official race page independently listed practice on December 4 and the race on December 6. It supplies the sponsored race name. The FIA observation stores calendar days. Booking time, team, media, price and UTC start remain unknown. The stable source key `f1-2026-abu-dhabi` combines season and meeting label and survives a date change. [Official F1 race page](https://www.formula1.com/en/racing/2026/united-arab-emirates)

The sandbox's first request failed DNS lookup. A permitted read of the publisher's robots file returned 200 and a ten-second crawl delay. After that interval one cURL request failed its TLS handshake. A normal system HTTPS request then succeeded with the research user agent and redirect following disabled. The request used no browser or FlowTracer runtime. The fixture retains byte offsets and SHA-256 digests of the captured response body and extracts. Full-body playback was also verified against the temporary source file during this run. [FIA crawl rules](https://www.fia.com/robots.txt) · [Captured facts and bytes](fia-2026-abu-dhabi.json)

## Venue event cross-check

The publisher page read during this session, recorded at 06:08 UTC on December 1, listed separate London and Birmingham watch parties for December 6, both from 12:00 to 15:00 local time. The London offer began at GBP 39 and Birmingham at GBP 29. The London venue page independently confirms the local time. Model these as two venue-specific occurrences linked to one race. The price is a starting offer observed that day. The pages do not establish a booking-opening instant. This check used the web reader, which supplied page text without original HTTP bytes. [F1 Arcade listing](https://f1arcade.com/uk/watch-parties/yas-island) · [London venue](https://f1arcade.com/uk/london)

## Reproduce

Run the Python 3 standard-library verifier from the repository root. It hashes the checked-in excerpts, decodes them, reads the calendar cells and compares the result with the stored observation.

```shell
python docs/backend/sources/verify_capture.py
```

To repeat the live experiment on Windows, check the current publisher rules, then issue one GET after the stated crawl delay. The command uses a fresh temporary path. Supply the Python executable available on your host.

```powershell
$fiaUrl = 'https://www.fia.com/news/fia-and-formula-1-announce-2026-calendar'
$fiaPath = Join-Path ([IO.Path]::GetTempPath()) ("paddock-fia-" + [guid]::NewGuid() + ".html")
Invoke-WebRequest -Uri $fiaUrl -UserAgent 'Paddock-Sprint-001-research/1.0' -MaximumRedirection 0 -TimeoutSec 30 -OutFile $fiaPath
python docs/backend/sources/verify_capture.py --extract $fiaPath
```

With an exact copy of the original capture, `--response <path>` also checks the whole-body hash, re-finds the season table, and verifies each fragment's bytes and offset. A newer page may contain the same observation with a different body hash. A changed table layout or ambiguous meeting row fails extraction and requires review.
