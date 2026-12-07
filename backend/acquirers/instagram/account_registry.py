"""High-signal non-team Instagram account registry for Paddock WP-2.

Empirical Insight (Sprint 002/003):
    Official F1 team accounts are NOT the primary source of non-race fan events.
    Sponsors, regional sportswear/retail brand accounts, venues/circuits, and
    independent organizers generate the vast majority of pop-up stores, driver
    appearances, watch parties, exhibitions, and brand collabs.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from acquirers.instagram.base import AccountCategory, AdapterKind, normalize_handle
from paddock_service.intelligence import ActivityCategory


@dataclass(frozen=True, slots=True)
class CuratedInstagramAccount:
    """Metadata and polling preference for a curated F1 ecosystem Instagram account."""

    handle: str
    display_name: str
    account_category: AccountCategory
    priority: int
    tier: int
    adapter_preference: tuple[AdapterKind, ...]
    expected_event_categories: tuple[ActivityCategory, ...]
    region_focus: str
    notes: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "handle", normalize_handle(self.handle))
        if not 1 <= self.priority <= 100:
            raise ValueError(f"priority must be 1..100, got {self.priority}")
        if not 1 <= self.tier <= 5:
            raise ValueError(f"tier must be 1..5, got {self.tier}")


CURATED_INSTAGRAM_ACCOUNTS: tuple[CuratedInstagramAccount, ...] = (
    # --- Sponsors (High-signal non-race activations & driver appearances) ---
    CuratedInstagramAccount(
        handle="tagheuer",
        display_name="TAG Heuer",
        account_category=AccountCategory.SPONSOR,
        priority=94,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.POPUP_STORE,
        ),
        region_focus="Global (Monaco / Geneva / London / Miami / Las Vegas)",
        notes="Official F1 timekeeper; frequent boutique pop-ups & driver meet-and-greets.",
    ),
    CuratedInstagramAccount(
        handle="heineken",
        display_name="Heineken",
        account_category=AccountCategory.SPONSOR,
        priority=92,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global GP host cities",
        notes="Heineken 0.0 F1 city fan festivals, watch parties, and pit-wall lounges.",
    ),
    CuratedInstagramAccount(
        handle="pirelli",
        display_name="Pirelli",
        account_category=AccountCategory.SPONSOR,
        priority=88,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
        ),
        region_focus="Global (Milan / Monza / Silverstone / Las Vegas)",
        notes="Pirelli Motorsport tyre heritage exhibitions and collector edition drops.",
    ),
    CuratedInstagramAccount(
        handle="lego",
        display_name="LEGO",
        account_category=AccountCategory.SPONSOR,
        priority=91,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
        ),
        region_focus="Global (London / Shanghai / New York / Singapore)",
        notes="LEGO F1 build activations, life-size car tours, and flagship store pop-ups.",
    ),
    CuratedInstagramAccount(
        handle="puma",
        display_name="PUMA",
        account_category=AccountCategory.SPONSOR,
        priority=90,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.SPONSOR_ACTIVATION,
        ),
        region_focus="Global (Miami / Las Vegas / Milan / Shanghai)",
        notes="Ferrari & Williams motorsport capsule drops and driver appearances.",
    ),
    CuratedInstagramAccount(
        handle="adidas",
        display_name="adidas",
        account_category=AccountCategory.SPONSOR,
        priority=93,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Global (London / Miami / Berlin / Tokyo)",
        notes="Mercedes-AMG PETRONAS & Audi F1 apparel drops and flagship pop-ups.",
    ),
    CuratedInstagramAccount(
        handle="hilton",
        display_name="Hilton",
        account_category=AccountCategory.SPONSOR,
        priority=86,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Global GP host hotels",
        notes="McLaren Hilton Honors member experiences and driver Q&A evenings.",
    ),
    CuratedInstagramAccount(
        handle="kitkat",
        display_name="KitKat",
        account_category=AccountCategory.SPONSOR,
        priority=85,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.POPUP_STORE,
        ),
        region_focus="Global (LATAM / Europe / APAC)",
        notes="Official F1 chocolate partner trackside break zones and retail pop-ups.",
    ),
    CuratedInstagramAccount(
        handle="hotwheelsofficial",
        display_name="Hot Wheels",
        account_category=AccountCategory.SPONSOR,
        priority=89,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
        ),
        region_focus="Global (US / UK / Japan / Mexico)",
        notes="Formula 1 Hot Wheels collector drops and die-cast showcase booths.",
    ),
    CuratedInstagramAccount(
        handle="louisvuitton",
        display_name="Louis Vuitton",
        account_category=AccountCategory.SPONSOR,
        priority=87,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
            ActivityCategory.SPONSOR_ACTIVATION,
        ),
        region_focus="Global (Paris / Monaco / Melbourne / Shanghai)",
        notes="Official F1 Trophy Trunk exhibitions and luxury GP maison activations.",
    ),
    CuratedInstagramAccount(
        handle="peroni",
        display_name="Peroni Nastro Azzurro 0.0%",
        account_category=AccountCategory.SPONSOR,
        priority=86,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global (Italy / UK / US / Australia)",
        notes="Scuderia Ferrari HP House hospitality pop-ups and Tifosi watch events.",
    ),
    CuratedInstagramAccount(
        handle="tommyhilfiger",
        display_name="Tommy Hilfiger",
        account_category=AccountCategory.SPONSOR,
        priority=84,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Global (New York / London / Miami / Shanghai)",
        notes="Motorsport capsule pop-ups and Cadillac / driver appearance events.",
    ),
    # --- Regional Brand Accounts (Localization of drops & pop-ups) ---
    CuratedInstagramAccount(
        handle="pumamotorsport",
        display_name="PUMA Motorsport",
        account_category=AccountCategory.REGIONAL_BRAND,
        priority=95,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.SPONSOR_ACTIVATION,
        ),
        region_focus="Global motorsport hubs",
        notes="Higher event density than main @puma account for F1 pop-ups & drops.",
    ),
    CuratedInstagramAccount(
        handle="adidaslondon",
        display_name="adidas London",
        account_category=AccountCategory.REGIONAL_BRAND,
        priority=88,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="London, UK",
        notes="Oxford Street flagship F1 launches & British GP week driver appearances.",
    ),
    CuratedInstagramAccount(
        handle="pumajapan",
        display_name="PUMA Japan",
        account_category=AccountCategory.REGIONAL_BRAND,
        priority=87,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Tokyo / Suzuka, Japan",
        notes="Suzuka GP week Tokyo pop-up stores and regional motorsport releases.",
    ),
    CuratedInstagramAccount(
        handle="abudhabievents",
        display_name="Abu Dhabi Calendar",
        account_category=AccountCategory.REGIONAL_BRAND,
        priority=83,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.CONNECTOR),
        expected_event_categories=(
            ActivityCategory.TEAM_FAN_EVENT,
            ActivityCategory.SPONSOR_ACTIVATION,
        ),
        region_focus="Abu Dhabi, UAE",
        notes="Regional Yasalam / Yas Island citywide GP week fan events.",
    ),
    # --- Venues & Circuits ---
    CuratedInstagramAccount(
        handle="f1arcade",
        display_name="F1 Arcade UK",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=96,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.F1_ARCADE_EVENT,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="London & Birmingham, UK",
        notes="Official F1 Arcade watch parties, simulator leagues, and driver appearances.",
    ),
    CuratedInstagramAccount(
        handle="f1arcadeusa",
        display_name="F1 Arcade US",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=96,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.F1_ARCADE_EVENT,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Boston / Washington DC / Philadelphia / Denver / Las Vegas, US",
        notes="US F1 Arcade watch parties and grand opening / GP week sessions.",
    ),
    CuratedInstagramAccount(
        handle="f1exhibition",
        display_name="F1 Exhibition",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=97,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.F1_EXHIBITION,
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
        ),
        region_focus="Touring (London / Amsterdam / Buenos Aires / Oberhausen)",
        notes="Official touring Formula 1 Exhibition city openings and late-night sessions.",
    ),
    CuratedInstagramAccount(
        handle="ymcofficial",
        display_name="Yas Marina Circuit",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=93,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.TEAM_FAN_EVENT,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Yas Island, Abu Dhabi, UAE",
        notes="Yas Marina Circuit fan zones, track walks, and Abu Dhabi GP week events.",
    ),
    CuratedInstagramAccount(
        handle="silverstonemuseum",
        display_name="Silverstone Museum",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=92,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
            ActivityCategory.SPONSOR_ACTIVATION,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Silverstone, UK",
        notes="Seasonal F1 exhibitions, simulator suites, and GP screenings.",
    ),
    CuratedInstagramAccount(
        handle="f1nightrace",
        display_name="Marina Bay Street Circuit (Singapore GP)",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=91,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.TEAM_FAN_EVENT,
            ActivityCategory.DRIVER_APPEARANCE,
        ),
        region_focus="Marina Bay, Singapore",
        notes="Singapore GP downtown fan festivals, Orchard Road pop-ups, and driver stages.",
    ),
    CuratedInstagramAccount(
        handle="f1lasvegas",
        display_name="Las Vegas Grand Prix Plaza",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=94,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.F1_EXHIBITION,
            ActivityCategory.TEAM_FAN_EVENT,
            ActivityCategory.POPUP_STORE,
        ),
        region_focus="Las Vegas, NV, USA",
        notes="Year-round Grand Prix Plaza F1 X, F1 Drive, and Strip fan activations.",
    ),
    CuratedInstagramAccount(
        handle="cota_official",
        display_name="Circuit of The Americas",
        account_category=AccountCategory.VENUE_CIRCUIT,
        priority=89,
        tier=3,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.TEAM_FAN_EVENT,
            ActivityCategory.SPONSOR_ACTIVATION,
        ),
        region_focus="Austin, TX, USA",
        notes="COTA fan forums, Austin downtown pop-ups, and track open days.",
    ),
    # --- Independent Organizers & Museums ---
    CuratedInstagramAccount(
        handle="f1experiences",
        display_name="F1 Experiences",
        account_category=AccountCategory.INDEPENDENT_ORGANIZER,
        priority=90,
        tier=2,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global GP calendar",
        notes="Official hospitality pit-lane walks and driver Q&A evenings.",
    ),
    CuratedInstagramAccount(
        handle="petersenmuseum",
        display_name="Petersen Automotive Museum",
        account_category=AccountCategory.INDEPENDENT_ORGANIZER,
        priority=85,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
            ActivityCategory.F1_EXHIBITION,
        ),
        region_focus="Los Angeles, CA, USA",
        notes="Curated Formula 1 design/heritage exhibitions and motorsport nights.",
    ),
    CuratedInstagramAccount(
        handle="goodwoodrrc",
        display_name="Goodwood Road & Racing",
        account_category=AccountCategory.INDEPENDENT_ORGANIZER,
        priority=84,
        tier=5,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.THEMED_EXHIBITION_COLLAB,
        ),
        region_focus="West Sussex, UK",
        notes="F1 team & driver demo runs and heritage paddock gatherings.",
    ),
    # --- Lower-Priority Official Team Accounts (Explicitly secondary for non-race events) ---
    CuratedInstagramAccount(
        handle="mclaren",
        display_name="McLaren F1 Team",
        account_category=AccountCategory.OFFICIAL_TEAM,
        priority=35,
        tier=4,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.DRIVER_APPEARANCE,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global / Woking, UK",
        notes="Low non-race signal-to-noise vs sponsors/venues; mostly race-weekend content.",
    ),
    CuratedInstagramAccount(
        handle="williamsracing",
        display_name="Atlassian Williams Racing",
        account_category=AccountCategory.OFFICIAL_TEAM,
        priority=38,
        tier=4,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.F1_EXHIBITION,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global / London, UK",
        notes="Occasional fan zone pop-ups (e.g. W50 Live), otherwise race-dominated.",
    ),
    CuratedInstagramAccount(
        handle="mercedesamgf1",
        display_name="Mercedes-AMG PETRONAS F1 Team",
        account_category=AccountCategory.OFFICIAL_TEAM,
        priority=36,
        tier=4,
        adapter_preference=(AdapterKind.MUSE, AdapterKind.BUSINESS_DISCOVERY),
        expected_event_categories=(
            ActivityCategory.POPUP_STORE,
            ActivityCategory.TEAM_FAN_EVENT,
        ),
        region_focus="Global / Brackley, UK",
        notes="Primary value is corroborating @adidas / @puma drops.",
    ),
)


class InstagramAccountRegistry:
    """Queryable registry encoding high-signal non-team Instagram monitoring priorities."""

    def __init__(
        self, accounts: Iterable[CuratedInstagramAccount] = CURATED_INSTAGRAM_ACCOUNTS
    ) -> None:
        self._by_handle: dict[str, CuratedInstagramAccount] = {}
        for account in accounts:
            if account.handle in self._by_handle:
                raise ValueError(f"Duplicate curated handle: {account.handle}")
            self._by_handle[account.handle] = account

    @property
    def accounts(self) -> tuple[CuratedInstagramAccount, ...]:
        return tuple(
            sorted(self._by_handle.values(), key=lambda a: (-a.priority, a.handle))
        )

    def get(self, handle: str) -> CuratedInstagramAccount | None:
        return self._by_handle.get(normalize_handle(handle))

    def tier_for(self, handle: str, *, default_tier: int = 5) -> int:
        entry = self.get(handle)
        return entry.tier if entry is not None else default_tier

    def list_by_category(self, category: AccountCategory) -> tuple[CuratedInstagramAccount, ...]:
        return tuple(a for a in self.accounts if a.account_category is category)

    def list_high_signal(self, *, min_priority: int = 70) -> tuple[CuratedInstagramAccount, ...]:
        """Return high-signal non-team accounts (excludes OFFICIAL_TEAM by design)."""
        return tuple(
            a
            for a in self.accounts
            if a.account_category is not AccountCategory.OFFICIAL_TEAM
            and a.priority >= min_priority
        )

    def for_adapter(self, adapter_kind: AdapterKind) -> tuple[CuratedInstagramAccount, ...]:
        return tuple(a for a in self.accounts if adapter_kind in a.adapter_preference)
