# Architecture

The application runs on an internal office host and serves LAN browsers. Core runtime
features must work without public cloud services or internet connectivity. Development
downloads packages and images; disconnected deployments need pre-staged dependencies.
No CDN fonts or scripts are used.

```mermaid
flowchart LR
    Browser[LAN browser / Arabic RTL Vue] --> Proxy[Same-origin proxy]
    Proxy --> API[Django REST Framework]
    API --> PG[(PostgreSQL metadata)]
    API --> Redis[(Redis broker and results)]
    Redis --> Worker[Celery worker / FFmpeg]
    Beat[Celery beat] --> Redis
    API -. Phase 4 .-> NAS[Private mounted NAS media]
    Worker -. Phase 4 .-> NAS
    Backup[Phase 8 separate backup storage] -.-> PG
    Backup -.-> NAS
```

## Implemented foundation

Django 5.2 LTS/DRF on Python 3.12 uses PostgreSQL exclusively. Redis carries Celery jobs
and results in separate logical databases. A smoke task verifies worker round trips;
beat starts without business schedules. Vue 3 uses Vite, Pinia, Vue Router, Axios and
Tailwind's Vite plugin. JavaScript keeps initial setup small and supports incremental modules.

The browser calls relative `/api/` URLs. Vite forwards them to Django, avoiding broad
CORS configuration. Session authentication is configured with authenticated-by-default
API permissions and CSRF middleware. Phase 2 adds session login/logout, profile/password
management and Administrator/Editor/Viewer roles. Public routes are sanitized GET health,
session/CSRF bootstrap and CSRF-protected login. Django Admin provides read-only account inspection.
No unauthenticated static media route exists. NAS paths, credentials and raw exceptions
are never returned by health endpoints.

The initial AbstractUser migration was created in Phase 1. Phase 2 adds the role field,
database role constraint and a migration aligning existing superusers. User serializers
reject privilege injection. Account mutation services use transactions and ordered
administrator row locks, preventing self-lockout and removal of the last active administrator.
Session/CSRF credentials stay in HttpOnly cookies and masked CSRF tokens stay in browser
memory. Password hash changes invalidate other sessions; the initiating self-service
password-change session is refreshed. Django groups do not grant API roles.
See [Django's guidance](https://docs.djangoproject.com/en/5.2/topics/auth/customizing/#using-a-custom-user-model-when-starting-a-project).

Liveness checks the API process. Readiness executes `SELECT 1` and Redis `PING`,
returns HTTP 503 on failure and bounds dependency timeouts. It does not verify worker,
scheduler, backup or NAS. Worker acceptance uses a separate integration test.

## Core model foundation

Phase 3 introduces `assets` and `projects` Django apps. Nine domain models plus five
many-to-many join tables hold metadata, projects, schedules, occurrences, visitors,
versions and assignments. API views delegate writes to atomic validated record services.
Normal model saves also run `full_clean`; database checks/unique constraints protect
local invariants. Version allocation takes a project row lock. Parent identities are
stable and related records use PROTECT to prevent destructive cascades.

Core reads are scoped before counts/detail lookup. A minimal `is_sensitive` boundary
restricts classified assets/taxonomy/projects to Administrators, with child records
inheriting project visibility. Related IDs are scoped on input and output; hidden links
are preserved during editor updates. Detailed object access remains Phase 8.
Taxonomy changes are Administrator-only; other core writes permit Editors/Administrators;
Viewers are read-only. Domain Admin pages are inspection-only. DELETE awaits recycle
retention in Phase 8; project archiving is a separate status update.

See [core data model and API](docs/CORE_DATA_MODEL.md) for the ERD, field rules, endpoint
contract and intentionally deferred processing/workflow features.

## Domain boundaries and later phases

Phase 4 implements private local/mounted storage through MediaStore. Uploads are staged,
stream hashed and validated, written under exclusive UUID keys, verified and committed as
assets before Celery is notified. Same-classification duplicate lookup is permission-scoped
and checks the existing bytes; inaccessible duplicates never disclose IDs/names. Original
files are not overwritten or deleted. Streaming uploads and range delivery use bounded buffers.

Celery claims processing with a token/lease, rechecks integrity, extracts whitelisted
metadata and generates JPEG derivatives using FFmpeg. Queue/processing failures retain
the original and expose sanitized states for retry. SHA-256 detects byte changes, not visual
similarity. Import jobs read only operator-allowlisted roots and preserve legacy source files.
The UI's upload queue uses direct or resumable chunk sessions and real API progress.
See [media operations](docs/MEDIA_MANAGEMENT.md) for limits, endpoints and recovery behavior.

Phase 5 uses PostgreSQL `simple` full-text configuration for Arabic/English tokens, a matching
functional GIN index on filename/notes, and permission-scoped EXISTS lookups for taxonomy and
uploader matches. Sensitive label text is never denormalized into a public asset search vector.
Project membership covers all five existing asset association paths without M2M row multiplication.
Library reads select the uploader and prefetch visible taxonomy; pagination requires four SQL
queries regardless of the number of assets on a page. No file reads/FFmpeg work run during search.
Scoped detail/context and paginated related/option endpoints reuse the same visibility policy.
See [search/library contract](docs/SEARCH_LIBRARY.md) for date and ranking semantics.

The Vue library uses Pinia with stale-response protection, URL filters and guarded routes.
Highlighting interpolates escaped text segments rather than rendering database/user-supplied HTML.
Original and preview requests still pass through Phase 4 authenticated delivery handlers.

Filesystem and database commits are separate failure domains: compensation removes only
newly allocated unreferenced files after known rollback, and retains bytes on uncertain
commit status. Process crashes can leave orphans; automatic original deletion is not used
as a cleanup shortcut. Full storage reconciliation and data-protection operations remain Phase 8.

- Reusable assets use many-to-many project/occurrence/version links. SHA-256 denotes
  byte equality; duplicate checks must never delete originals or reveal inaccessible assets.
- Recurring occasions produce independent occurrences; ongoing projects accumulate updates;
  one-time projects need no recurrence.
- Project archive, production, approval and delivery/presentation remain separate states.
  Latest uploaded, latest approved and presented versions are independent references.
- Permission scope applies before search, duplicates, previews and metadata serialization
  from their first implementation. Phase 8 adds granular controls and full audit coverage.
- Capture dates need explicit timezone handling; schedules use Africa/Cairo.
- API and workers share private configured storage through the Phase 4 adapter.
  Development volumes are not physical NAS acceptance or backups.
- Archive differs from recycle/delete. Phase 8 backs up database and media at least daily
  to physically separate storage, with retention and tested recovery.

## Deployment boundary

Phase 8 centralizes resource policy in `core/access.py` and `security` models. Unrestricted
public records retain role defaults; restricted/sensitive records require an explicit grant
or Administrator role. Grants separate metadata, edit, original download and derivative preview.
Project children inherit project access; assets retain independent access for reuse. Native
video previews that stream original bytes require download as well as preview capability.

Validated models have active/default and all-record managers plus deleted_at. Normal APIs hide
recycled records/ancestors, while protected recovery uses explicit all-record access. Recycle
retention is at least 30 days; references and version identities prevent unsafe permanent purge.
Audit middleware/signals attribute requests and domain changes, retaining IDs/changed-field names
and grant decisions without passwords, hashes, filenames, raw paths, payloads or search terms.

A PostgreSQL advisory write barrier coordinates application mutations, ingestion and processing
with verified pg_dump/media snapshots. Restore only creates a new isolated database and empty
media target, never overwriting live storage. Hourly protection sweeps monitor capacity, make
at least one daily configured backup, expire owned snapshots safely and purge eligible recycle
entries. Separate physical destination/OS access controls remain operator acceptance tasks.
See [security/data protection contract](docs/SECURITY_DATA_PROTECTION.md).

Phase 7 derives calendar projections from visible recurrence definitions without writing on GET.
Occurrence generation uses project/schedule locks and a unique schedule/date slot, preserving
manual/skipped records. Celery beat queues an idempotent automation sweep every ten minutes;
the task generates today through 45 days ahead, computes recipient-specific reminders/overdue
notifications and builds capture-date proposals. Read-time visibility is reapplied to calendar,
notifications, prior references and capture records. No hidden label/path is copied into a
public notification. Explicit opt-in enables conservative same-day automatic linking; ambiguity
retains review proposals. Prior assets are reused by reference, never copied or overwritten.
See [calendar automation contract](docs/CALENDAR_AUTOMATION.md) for time and delivery semantics.

Phase 6 workflow commands live in `projects/workflow_services.py`; scoped read/actions and
strict command serializers live in `workflow_api.py`. Project-first row locks serialize version,
review and delivery mutations. Version/delivery revisions reject stale writes; production uses
the expected prior status. State and append-only workflow activities commit atomically.
`VersionReview` preserves each decision; `Delivery` pins its exact approved review. Summary
markers derive independently and recurring scope always selects an occurrence. Submission
freezes content and records private original SHA-256/size, rechecked for approval/delivery.
No derivative readiness is substituted for byte integrity, and no original is deleted.

Vue workflow state rejects stale reads and does not automatically repeat failed writes.
Reusable asset picker/uploader, review panel and image/video comparison use real protected APIs.
Workflow history is separate from Phase 8 general audit. See [workflow operations](docs/WORKFLOW.md).

Compose is development only: runserver/Vite with loopback published ports. Production
Gunicorn/Nginx, internal HTTPS, host firewall and real LAN/NAS acceptance belong to
Phase 10. No default accounts, production users or existing project data are created by migrations.

Tool integration follows [Vite's Node requirements](https://vite.dev/guide/)
and [Tailwind's Vite integration](https://tailwindcss.com/docs/installation/using-vite).
