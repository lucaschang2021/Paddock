# Paddock Event Radar v1

Sprint 001 freezes the producer and reader boundaries for a later service. The Swift app still loads its four local examples. The retained FIA observation supplies the request example in the OpenAPI file. No event UUID or server receipt has been assigned to that capture. [OpenAPI specification](openapi.yaml) · [Database schema](paddock.sql) · [Acquisition evidence](../docs/backend/sources/fia-2026-abu-dhabi.json)

## Ownership and integration decisions

| Owner | Decision |
| --- | --- |
| Native client | Consume published reads eventually through `FlowTracerClient`. A stable UUID anchors bookmarks and posters. Fetch all pages before replacing a cached edition, deduplicate by ID, accept increasing revisions and retain the last complete cache on a failed refresh. Keep mock and network caches distinct. |
| Acquisition producer | Translate a permitted source observation into `POST /v1/observations`. Keep the original evidence and retrieval metadata. An existing FlowTracer producer could link a snapshot or RawItem in its own evidence store. The producer owns that adapter and its source-scoped token. |
| Paddock service | Own the registry permissions, resolution queue, review decisions, event IDs, published revisions and read projections. Use the isolated `paddock` Postgres schema. A public reader receives attributable event facts. Only an authorized source producer may submit observations and look up its receipts. |

The read contract and source-scoped ingest were reviewed separately by the frontend and backend leads before integration. Exact occurrence instants are optional fields alongside local calendar dates. A date-only reader can consume the FIA example. Dates alone cannot trigger the native booking countdown. Labels, approved cover art, team attribution, and source presentation need a remote view model before enabling network reads. The four bundled sample records remain compatible with their stored SwiftData identities. [Native mapping requirements](../docs/frontend/DESIGN_SYSTEM.md)

## Read and time semantics

The list orders by immutable event UUID, ascending. A cursor represents the last emitted UUID and the paging contract version. New IDs before an outstanding cursor will be picked up on the next refresh. Page traversal is a current view, so a client may see revisions published during a refresh. Direct lookup returns the latest published revision. Cancelled and completed entries stay addressable for saved events.

| Field | Interpretation |
| --- | --- |
| `start_date`, `end_date` | Local civil dates. The final day is inclusive. Preserve date-only values as civil dates. An end requires a known start. |
| `starts_at`, `ends_at` | Optional exact occurrence instants with UTC offsets. An end requires a start. For venue-local clocks, resolve the IANA zone and ambiguous offsets before setting an instant. If supplied, civil dates and instants must agree in the declared zone. |
| `booking_at`, `booking_channel` | Optional opening instant and booking instructions. The app shows a countdown only when an opening instant is published. |
| `observed_at` | Source retrieval time. The original scheduled announcement can predate this by months. A later fetch of old material does not supersede a newer publisher correction. |

The producer validates field lengths, URLs, permitted source paths, offset-bearing timestamps, IANA zone names and range ordering. The service repeats these checks at ingress and validates the resolved projection. Unknown optional values may be omitted or null. Missing facts carry no assertion. A reviewer can explicitly withdraw a previous fact with a reason and supporting evidence. Exact team, price, coordinates, poster and booking details are absent from the FIA example. Public pricing and media are outside this initial wire shape.

## Ingestion and entity resolution

1. Bind a producer credential to a registered, enabled source. Check the evidence URL against its policy. Read the submitted facts and digest. The submit endpoint does not visit submitted URLs. The producer retains the evidence and can reproduce its hash.
2. Hash the exact UTF-8 JSON request body. Reserve `(source_id, Idempotency-Key)` and insert the observation in one transaction. An exact retry gets the original observation ID. A different body under the same key gets 409. Fresh fetches use new keys so repeated observations can be audited. Commit before returning 202.
3. Resolve an exact `(source_id, external_key)` alias first. For an unseen key, build a shortlist from season, kind, organizer/venue, normalized place and local date overlap where the source evidence supplies them. Use the source registry’s stable key rule for recurring events. A title, changed date, shared venue or shared weekend alone cannot establish identity. A fan watch party and its parent race have separate IDs; London and Birmingham parties also have separate IDs.
4. An authoritative first-party observation can create an event when its source key identifies one occurrence and there is no competing candidate. Send cross-publisher matches, ambiguous fan events, contradicting authorities and date moves without a stable key to `needs_review`. A reviewer may bind a new alias to an existing event, create a distinct event, or reject with a reason. Prefer the governing body for race dates, venue/organizer for its own local event, and retailer for its own offer. Compare the publisher’s effective update with earlier evidence before accepting a change.
5. Serialize the match/create decision on the normalized candidate group, then lock an existing event row. Re-read aliases and candidate revisions inside the transaction. Concurrent serialization or unique-key conflicts retry from lookup. Set the observation disposition, write the alias, insert a new revision for changed public facts, attach primary and supporting evidence, and advance the current pointer atomically. A second unchanged observation can be applied to the same event without incrementing its revision. Preserve prior revisions and immutable observation inputs. A rejected or still-pending observation cannot supply a published revision.

The write service must enforce the above transactions, source authorization, immutable inputs, sequential revisions and append-only revision access with restricted database roles. The DDL enforces alias uniqueness, source-scoped retry keys, the current revision pointer, ordered ranges, and evidence belonging to the same applied event. The OpenAPI and DDL are design deliverables; the resolver and HTTP handlers remain implementation work.

## Lifecycle

| Evidence | Result |
| --- | --- |
| Accepted first-party schedule | Publish revision 1 as `scheduled`. Normalize the FIA example title from the season, meeting, and championship context. Its candidate status describes what the calendar announcement scheduled. |
| Confirmed date or venue amendment | Keep the UUID, apply the amended facts, publish the next revision. |
| Explicit postponement | Set `postponed`. Preserve the last confirmed schedule in history. Clear obsolete public times pending a replacement. A later confirmed schedule returns the event to `scheduled`. |
| Explicit cancellation or verified completion | Publish `cancelled` or `completed` with evidence. Reversal of either state requires a reviewed correction. |
| Failed fetch, missing listing, elapsed date, stale page or unconfirmed rumor | Keep the published record and history. Record fetch failure upstream or hold the new observation for review. |

## Verification

The OpenAPI 3.1 validator accepted the specification. The real request example passed JSON Schema format validation and matched the retained evidence ID, source URL, digest, acquisition timestamp, category and dates. PostgreSQL 16.16 executed the schema in a fresh disposable cluster. Two valid fixture events were accepted and eight invalid writes were refused, including three attempts to attribute another event’s evidence. The fixture transaction rolled back to zero source rows. [Constraint checks](check_constraints.sql)

To reproduce on an empty PostgreSQL 16 test database, use `psql -v ON_ERROR_STOP=1 -f contracts/paddock.sql`, then `psql -v ON_ERROR_STOP=1 -f contracts/check_constraints.sql` against the same database. Use `python -m openapi_spec_validator contracts/openapi.yaml` for OpenAPI and `python docs/backend/sources/verify_capture.py` for the retained evidence.
