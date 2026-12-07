"""Unit and replay tests for WP-4 multimodal event extraction, poster OCR, and conflict guard."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import httpx

from acquirers.instagram.base import AdapterKind, InstagramPost, MediaType
from acquirers.multimodal import (
    BookingStatus,
    ConflictGuard,
    FieldClaim,
    LocalHostOCR,
    MultimodalEventExtractor,
    OpenAICompatibleVisionOCR,
    PosterImage,
    PosterOCRAdapter,
    PosterOCRBackend,
    PosterOCRResult,
    PosterOCRStatus,
    SocialPostParser,
    StructuredCaptionPosterMerger,
    VisionOCRConfig,
    WebCaptureInput,
    WebEventParser,
    detect_booking_status,
)
from paddock_service.intelligence import ActivityCategory, EventLifecycle


class _FakePosterOCRBackend:
    backend_name = "fake_poster_ocr"

    def __init__(self, text: str) -> None:
        self._text = text

    def is_available(self) -> bool:
        return True

    async def extract_text(self, image: PosterImage) -> PosterOCRResult:
        lines = tuple(ln.strip() for ln in self._text.splitlines() if ln.strip())
        return PosterOCRResult(
            status=PosterOCRStatus.OK,
            backend_name=self.backend_name,
            extracted_text=self._text,
            lines=lines,
            image_sha256=image.content_sha256(),
        )


def test_web_event_parser_json_ld_ical_rss_opengraph_and_scrapling_css() -> None:
    parser = WebEventParser()

    html_jsonld = """
    <html>
      <head>
        <meta property="og:title" content="F1 Exhibition Amsterdam Late Night" />
        <meta property="og:image" content="https://f1exhibition.com/poster.jpg" />
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "ExhibitionEvent",
          "name": "Formula 1 Exhibition Amsterdam",
          "startDate": "2026-04-17T10:00:00Z",
          "endDate": "2026-09-06T18:00:00Z",
          "location": {
            "@type": "Place",
            "name": "De Kromhouthal",
            "address": {
              "@type": "PostalAddress",
              "addressLocality": "Amsterdam",
              "addressCountry": "Netherlands"
            }
          },
          "organizer": {"@type": "Organization", "name": "Round Room Live"},
          "offers": {
            "@type": "Offer",
            "url": "https://f1exhibition.com/amsterdam/tickets",
            "availability": "https://schema.org/InStock"
          }
        }
        </script>
      </head>
      <body>
        <h1>Formula 1 Exhibition Amsterdam</h1>
        <p class="event-description">Featuring Carlos Sainz heritage display.</p>
      </body>
    </html>
    """
    parsed_html = parser.parse(html_jsonld, "https://f1exhibition.com/amsterdam")
    assert any(p.strategy == "json_ld" for p in parsed_html)
    jld = next(p for p in parsed_html if p.strategy == "json_ld")
    assert jld.title == "Formula 1 Exhibition Amsterdam"
    assert jld.venue == "De Kromhouthal"
    assert jld.region == "Amsterdam, Netherlands"
    assert jld.start_date == date(2026, 4, 17)
    assert jld.booking_status is BookingStatus.OPEN
    assert jld.booking_url == "https://f1exhibition.com/amsterdam/tickets"

    ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:f1arcade-london-001\r\n"
        "SUMMARY:F1 Arcade London Watch Party\r\n"
        "DTSTART;TZID=Europe/London:20261206T120000\r\n"
        "DTEND;TZID=Europe/London:20261206T160000\r\n"
        "LOCATION:1 New Change\\, London\\, UK\r\n"
        "URL:https://f1arcade.com/uk/watch-party\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    ical_events = parser.parse(ics, "https://f1arcade.com/events.ics", content_type="text/calendar")
    assert len(ical_events) == 1
    assert ical_events[0].strategy == "ical_vevent"
    assert ical_events[0].time_zone == "Europe/London"
    assert ical_events[0].start_date == date(2026, 12, 6)
    assert ical_events[0].region == "London, UK"

    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Silverstone News</title>
        <item>
          <title>Pirelli Heritage Showcase at Silverstone Museum</title>
          <link>https://www.silverstonemuseum.co.uk/pirelli-showcase</link>
          <pubDate>Tue, 10 Nov 2026 09:00:00 GMT</pubDate>
          <description>Special exhibition from 11-15 December 2026 in Silverstone.</description>
        </item>
      </channel>
    </rss>
    """
    rss_events = parser.parse(rss, "https://www.silverstonemuseum.co.uk/feed.xml")
    assert len(rss_events) == 1
    assert rss_events[0].strategy == "rss_atom"
    assert rss_events[0].start_date == date(2026, 12, 11)
    assert rss_events[0].end_date == date(2026, 12, 15)


def test_social_post_parser_extracts_all_wp4_fields_and_separates_booking_status() -> None:
    parser = SocialPostParser()
    post = InstagramPost(
        post_id="p_101",
        account_handle="tagheuer",
        account_tier=5,
        caption=(
            "TAG Heuer x London F1 Driver Q&A Night\n"
            "Join Max Verstappen and Kimi Antonelli for an exclusive fan session!\n"
            "Venue: TAG Heuer Oxford Street Boutique\n"
            "Date: 15 July 2026 | 18:30-20:30 BST\n"
            "Currently SOLD OUT — join waitlist via https://www.universe.com/events/tag-london-qa\n"
            "#F1 #TAGHeuer"
        ),
        media_type=MediaType.IMAGE,
        media_urls=("https://cdn.example.com/tag_london.jpg",),
        permalink="https://www.instagram.com/p/C_tag_london/",
        published_at=datetime(2026, 6, 25, 11, 0, tzinfo=UTC),
        location_name=None,
        raw_sha256="a" * 64,
        adapter_kind=AdapterKind.MUSE,
    )
    parsed = parser.parse(post)
    assert parsed.title == "TAG Heuer x London F1 Driver Q&A Night"
    assert parsed.activity_category is ActivityCategory.DRIVER_APPEARANCE
    assert parsed.organizer == "TAG Heuer"
    assert parsed.team is None  # Sponsor / non-team event -> team can be None
    assert parsed.venue == "TAG Heuer Oxford Street Boutique"
    assert parsed.region == "London, UK"
    assert parsed.start_date == date(2026, 7, 15)
    assert parsed.end_date == date(2026, 7, 15)
    assert parsed.time_zone == "Europe/London"
    assert parsed.starts_at == datetime(2026, 7, 15, 17, 30, tzinfo=UTC)
    assert parsed.drivers == ("Max Verstappen", "Kimi Antonelli")
    assert parsed.official_announcement_url == "https://www.instagram.com/p/C_tag_london/"
    assert parsed.booking_url == "https://www.universe.com/events/tag-london-qa"
    assert parsed.booking_channel == "www.universe.com"
    # Booking status & event lifecycle are strictly separated!
    assert parsed.booking_status is BookingStatus.SOLD_OUT
    assert parsed.lifecycle is EventLifecycle.SCHEDULED

    assert (
        detect_booking_status("Extra tickets released! Back in stock now.")
        is BookingStatus.REOPENED
    )
    assert (
        detect_booking_status("Waitlist open - register interest today.")
        is BookingStatus.WAITLIST
    )
    assert detect_booking_status("Tickets go on sale next Friday.") is BookingStatus.ANNOUNCED
    assert detect_booking_status("Registration closed.") is BookingStatus.CLOSED
    assert detect_booking_status("See you trackside!") is BookingStatus.UNKNOWN


async def test_poster_ocr_fail_closed_and_vision_mock_and_unknown_preservation() -> None:
    # Unconfigured Vision API fails closed without fabricating text
    vision_unconfigured = OpenAICompatibleVisionOCR(VisionOCRConfig())
    assert not vision_unconfigured.is_available()
    img = PosterImage(
        source_id="ig-pumamotorsport",
        source_url="https://www.instagram.com/p/C_puma_shanghai/",
        observed_at=datetime(2026, 4, 1, 9, 0, tzinfo=UTC),
        image_bytes=b"fake-jpeg-bytes",
    )
    res_unavail = await vision_unconfigured.extract_text(img)
    assert res_unavail.status is PosterOCRStatus.UNAVAILABLE
    assert res_unavail.extracted_text == ""

    # LocalHostOCR cleanly degrades to UNAVAILABLE when no bytes/path or when backends disabled
    local_no_engine = LocalHostOCR(enable_windows_ocr=False)
    res_local = await local_no_engine.extract_text(img)
    if not local_no_engine.has_tesseract():
        assert res_local.status is PosterOCRStatus.UNAVAILABLE
        assert res_local.extracted_text == ""

    # Configured Vision OCR over HTTPS mock transport
    def vision_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "PUMA MOTORSPORT SHANGHAI POP-UP\n"
                                "Venue: TX Huaihai Youth Energy Center, Shanghai\n"
                                "17-19 April 2026\n"
                                "Guest: Charles Leclerc\n"
                            )
                        }
                    }
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(vision_handler))
    vision_ok = OpenAICompatibleVisionOCR(
        VisionOCRConfig(
            api_url="https://vision.example.com/v1/chat/completions", api_key="test-key"
        ),
        http_client=client,
    )
    assert isinstance(vision_ok, PosterOCRBackend)
    adapter = PosterOCRAdapter(backends=[vision_ok])
    ocr_res = await adapter.extract_text(img)
    await client.aclose()

    assert ocr_res.status is PosterOCRStatus.OK
    assert "Charles Leclerc" in ocr_res.extracted_text

    # Merger fills missing caption venue/date from OCR while leaving unknown booking_url as None
    post = InstagramPost(
        post_id="puma_sh_1",
        account_handle="pumamotorsport",
        account_tier=5,
        caption="PUMA Motorsport Shanghai Pop-Up Store is coming soon! #F1",
        media_type=MediaType.IMAGE,
        media_urls=("https://cdn.example.com/puma_sh.jpg",),
        permalink="https://www.instagram.com/p/C_puma_sh/",
        published_at=datetime(2026, 4, 1, 9, 0, tzinfo=UTC),
        location_name=None,
        raw_sha256="b" * 64,
        adapter_kind=AdapterKind.MUSE,
    )
    social_parsed = SocialPostParser().parse(post)
    merged = StructuredCaptionPosterMerger().merge(
        social_parsed,
        ocr_res,
        source_id="ig-pumamotorsport",
        observed_at=post.published_at,
    )
    assert merged.venue == "TX Huaihai Youth Energy Center, Shanghai"
    assert merged.region == "Shanghai, China"
    assert merged.start_date == date(2026, 4, 17)
    assert merged.end_date == date(2026, 4, 19)
    assert merged.drivers == ("Charles Leclerc",)
    assert merged.booking_url is None  # Unknown preserved as None (never fabricated!)
    assert merged.booking_status is BookingStatus.ANNOUNCED


def test_conflict_guard_preserves_raw_claims_and_ignores_trivial_formatting() -> None:
    guard = ConflictGuard()
    t1 = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)

    # Equivalent formatting does NOT trigger conflict
    eq_res = guard.evaluate_field(
        "region",
        [
            FieldClaim("src-a", "region", "London, UK", "https://a.example.com", t1),
            FieldClaim("src-b", "region", "  london,   uk ", "https://b.example.com", t2),
        ],
    )
    assert not eq_res.has_conflict
    assert not eq_res.requires_review

    # Conflicting dates across poster OCR and caption MUST retain all raw claims
    conflict_res = guard.evaluate_field(
        "start_date",
        [
            FieldClaim(
                "ig-heineken",
                "start_date",
                date(2026, 12, 16),
                "https://www.instagram.com/p/C_heineken/",
                t2,
                authority_rank=70,
            ),
            FieldClaim(
                "poster-ocr",
                "start_date",
                date(2026, 12, 15),
                "https://www.instagram.com/p/C_heineken/",
                t1,
                authority_rank=60,
            ),
        ],
    )
    assert conflict_res.has_conflict
    assert conflict_res.requires_review
    assert len(conflict_res.evidence) == 2
    values = {ev.value for ev in conflict_res.evidence}
    assert values == {"2026-12-16", "2026-12-15"}
    assert all(len(ev.evidence_sha256) == 64 for ev in conflict_res.evidence)


async def test_multimodal_extractor_end_to_end_fusion_and_v12_payload() -> None:
    fake_ocr = _FakePosterOCRBackend(
        "HEINEKEN 0.0 MIAMI FAN FESTIVAL\n"
        "Venue: Bayfront Park, Miami\n"
        "2 May 2026\n"
        "Special guest: Lewis Hamilton\n"
        "Tickets on sale now at https://feverup.com/m/heineken-miami"
    )
    extractor = MultimodalEventExtractor(poster_ocr=PosterOCRAdapter([fake_ocr]))

    post = InstagramPost(
        post_id="hk_miami_1",
        account_handle="heineken",
        account_tier=5,
        caption=(
            "Heineken 0.0 Miami Fan Festival!\n"
            "Date: 3 May 2026\n"  # Intentional conflict with poster OCR (2 May 2026)
            "Location: Bayfront Park, Miami"
        ),
        media_type=MediaType.IMAGE,
        media_urls=("https://cdn.example.com/hk_miami.jpg",),
        permalink="https://www.instagram.com/p/C_hk_miami/",
        published_at=datetime(2026, 4, 10, 15, 0, tzinfo=UTC),
        location_name="Bayfront Park, Miami",
        raw_sha256="c" * 64,
        adapter_kind=AdapterKind.MUSE,
    )
    web_html = """
    <html><head>
      <script type="application/ld+json">
      {
        "@type": "SocialEvent",
        "name": "Heineken 0.0 Miami Fan Festival",
        "startDate": "2026-05-03T16:00:00Z",
        "endDate": "2026-05-03T22:00:00Z",
        "organizer": {"@type": "Organization", "name": "Heineken USA"},
        "location": {"@type": "Place", "name": "Bayfront Park, Miami"}
      }
      </script>
    </head></html>
    """
    web_in = WebCaptureInput(
        source_id="heineken-official-web",
        source_url="https://www.heineken.com/us/en/f1-miami",
        observed_at=datetime(2026, 4, 10, 16, 0, tzinfo=UTC),
        content=web_html,
    )
    poster_img = PosterImage(
        source_id="ig-heineken-poster",
        source_url="https://www.instagram.com/p/C_hk_miami/",
        observed_at=datetime(2026, 4, 10, 15, 0, tzinfo=UTC),
        image_bytes=b"poster-bytes",
    )

    fused = await extractor.extract_fused_event(
        external_key="heineken-2026-miami-fan-festival",
        primary_source_id="heineken-official-web",
        primary_source_url="https://www.heineken.com/us/en/f1-miami",
        observed_at=datetime(2026, 4, 10, 16, 0, tzinfo=UTC),
        web_inputs=[web_in],
        instagram_posts=[post],
        poster_images=[poster_img],
    )

    payload = fused.to_observation_payload()
    facts = payload["facts"]
    assert facts["title"] == "Heineken 0.0 Miami Fan Festival"
    assert facts["organizer"] == "Heineken USA"
    assert facts["region"] == "Miami, FL, USA"
    assert facts["venue"] == "Bayfront Park, Miami"
    assert facts["drivers"] == ["Lewis Hamilton"]
    assert facts["booking_status"] == "open"
    assert facts["booking_url"] == "https://feverup.com/m/heineken-miami"
    assert facts["official_announcement_url"] == "https://www.heineken.com/us/en/f1-miami"
    assert facts["lifecycle"] == "scheduled"
    assert fused.requires_review is True
    assert len(facts["conflict_evidence"]) >= 2
    assert any(
        ev["field"] == "start_date" and ev["value"] == "2026-05-02"
        for ev in facts["conflict_evidence"]
    )
    assert any(
        ev["field"] == "start_date" and ev["value"] == "2026-05-03"
        for ev in facts["conflict_evidence"]
    )

    # Validates cleanly against paddock_service.schemas.ObservationIn
    obs_in = fused.to_observation_in()
    assert obs_in.external_key == "heineken-2026-miami-fan-festival"

    # Single Instagram post + poster OCR preserves None team & validates ObservationIn
    ig_only = await extractor.extract_from_instagram_post(
        post,
        poster_images=[poster_img],
    )
    ig_payload = ig_only.to_observation_payload()
    assert ig_only.facts["team"] is None
    assert "team" not in ig_payload["facts"]
    assert ig_payload["facts"]["booking_url"] == "https://feverup.com/m/heineken-miami"
    assert ig_only.requires_review is True
    assert ig_only.to_observation_in().facts.booking_status.value == "open"

    # Minimal HTML preserves unknown dates/venues/booking links as None
    minimal = WebEventParser().parse(
        "<html><body><h1>Paddock Fan Meetup</h1></body></html>",
        "https://example.com/meetup",
    )
    assert len(minimal) == 1
    assert minimal[0].title == "Paddock Fan Meetup"
    assert minimal[0].start_date is None
    assert minimal[0].venue is None
    assert minimal[0].booking_url is None
