"""WP-4 Multimodal Event Extraction (Poster OCR + Web + Social Post Parsing + Conflict Guard)."""

from __future__ import annotations

from acquirers.multimodal.conflict_guard import (
    ConflictCheckResult,
    ConflictEvidence,
    ConflictGuard,
    FieldClaim,
    compute_evidence_sha256,
)
from acquirers.multimodal.extractor import (
    EXTRACTOR_VERSION,
    MultimodalEventExtractor,
    MultimodalExtractionResult,
    WebCaptureInput,
)
from acquirers.multimodal.poster_ocr import (
    LocalHostOCR,
    MergedMultimodalFields,
    OpenAICompatibleVisionOCR,
    PosterImage,
    PosterOCRAdapter,
    PosterOCRBackend,
    PosterOCRResult,
    PosterOCRStatus,
    StructuredCaptionPosterMerger,
    VisionOCRConfig,
)
from acquirers.multimodal.social_post_parser import (
    F1_DRIVER_ROSTER_2025_2026,
    BookingStatus,
    DateWindowResult,
    ParsedSocialEvent,
    SocialPostParser,
    classify_activity,
    detect_booking_status,
    detect_event_lifecycle,
    extract_booking_link,
    extract_date_window,
    extract_drivers,
    extract_location_and_region,
    infer_team_livery,
)
from acquirers.multimodal.web_event_parser import (
    ParsedWebEvent,
    WebEventParser,
)

__all__ = [
    "EXTRACTOR_VERSION",
    "F1_DRIVER_ROSTER_2025_2026",
    "BookingStatus",
    "ConflictCheckResult",
    "ConflictEvidence",
    "ConflictGuard",
    "DateWindowResult",
    "FieldClaim",
    "LocalHostOCR",
    "MergedMultimodalFields",
    "MultimodalEventExtractor",
    "MultimodalExtractionResult",
    "OpenAICompatibleVisionOCR",
    "ParsedSocialEvent",
    "ParsedWebEvent",
    "PosterImage",
    "PosterOCRAdapter",
    "PosterOCRBackend",
    "PosterOCRResult",
    "PosterOCRStatus",
    "SocialPostParser",
    "StructuredCaptionPosterMerger",
    "VisionOCRConfig",
    "WebCaptureInput",
    "WebEventParser",
    "classify_activity",
    "compute_evidence_sha256",
    "detect_booking_status",
    "detect_event_lifecycle",
    "extract_booking_link",
    "extract_date_window",
    "extract_drivers",
    "extract_location_and_region",
    "infer_team_livery",
]
