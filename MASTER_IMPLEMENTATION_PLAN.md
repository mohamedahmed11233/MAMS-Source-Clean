# Master implementation plan

The current user instruction defines exactly ten sequential approval-gated phases. Implement one phase per execution; stop after its report. Explicit user approval is required before starting the next phase. Original files remain authoritative evidence for requirements not superseded by the current instruction.

## Sources and precedence

- Current master implementation prompt: stack, ten phases, phase gates, SHA-256, separate workflow states, protected media and no metadata leakage.
- `MAMS_Requirements_Specification.docx`: FR/NFR/P identifiers; full text preserved in `docs/ORIGINAL_SPECIFICATION_EXTRACT.txt`.
- `requirements and plan.md`: Arabic requirements, additions and earlier 40-phase plan.
- `New Text Document.txt`: original Arabic concept, recurring schedule and legacy scan requirements.
- `logo/`: six reference artwork files; preserved; no chosen identity yet.
- Source hashes: `docs/SOURCE_INVENTORY.md`. No requirement is discarded merely because it is absent from the shorter roadmap.

## Execution and completion policy

For each phase: explain objectives/tasks, inspect dependencies, implement only authorized scope, test implemented features, fix failures, update docs/progress, report features/files/database/endpoints/tests/issues/remaining work, then STOP. Tests and documentation are required in every phase. Unverified acceptance remains pending; no claim of completion on implementation alone.

## Phase 1 — Project Foundation

Dependencies: None.

Inspect and read all sources; preserve and map every requirement; create Django/DRF with PostgreSQL; configure Redis, Celery worker and beat; Vue 3/Vite, Pinia, Router, Axios, Tailwind; Arabic RTL; Docker Compose development; generated environment secrets; liveness/readiness; backend/frontend tests; architecture, structure, setup and progress documentation.

Completion: Backend and frontend start; PostgreSQL and Redis connect; live health checks pass; task round-trip succeeds; setup documented.

## Phase 2 — Authentication & Users

Dependencies: 1.

Extend the foundational custom User; login/logout API and UI; profile and password management; Administrator/Editor/Viewer roles; create/edit/deactivate users and assign roles; backend role enforcement; user management interfaces; authentication and unauthorized-access tests. Enable authenticated Django Admin backoffice.

Completion: Users authenticate; roles and unauthorized rejection verified; APIs and interfaces work; tests pass.

## Phase 3 — Core Database & Business Logic

Dependencies: 2.

Assets with filename/storage reference/type/checksum/size/resolution/duration/capture/upload/modified dates/uploader/notes; categories and tags (many-to-many); projects with recurring_occasion, ongoing, one_time and active/archived lifecycle; occurrences, recurring schedule definitions; optional visitor name/rank/organization/internal-external information; versions, authors/changelog; photographer/editor assignments; reusable many-to-many asset links across projects, occurrences and versions; validation, transactional services, serializers, CRUD endpoints, indexes and model/API tests. Preserve skipped occurrences without conflating delivery with production.

Completion: All relationships, reusable assets, validation, CRUD and indexes verified; tests pass.

## Phase 4 — Media Management

Dependencies: 3.

Single/bulk drag-and-drop upload; file validation and large-file/chunked handling; centralized NAS/shared-folder storage adapter; SHA-256 and duplicate warnings without deleting existing files; metadata/EXIF extraction including capture date; FFmpeg thumbnails; image and browser-compatible video previews; authorized download/preview; integrity verification; storage/upload error recovery; async processing and tests. Implement authorized allowlisted local-network folder scan/import of existing media without manual re-upload, with duplicate checks and audit integration in Phase 8. Preserve audio and editing-project-file indexing requirements; exact supported formats require agreement before validation rules are finalized.

Completion: Uploads/storage/metadata/thumbnails/duplicates/authorized previews and downloads tested; scan/import verified on fixtures.

## Phase 5 — Search & Library

Dependencies: 4.

Grid/list media library; asset detail and related/linked assets (byte equality is not visual similarity); PostgreSQL full-text filename/tags/category/uploader/notes search; date and capture-date filters, type, project/type, uploader, advanced facets; project asset browsing; pagination and query optimization; result highlighting; permission-aware search/library and performance tests.

Completion: Browsing/search/filters/detail work; permissions enforced; library target 500 assets within 3 seconds measured on representative LAN data.

Execution checkpoint (2026-11-26): Phase 5 implementation and local PostgreSQL/frontend/HTTP
verification passed; see `docs/PHASE_5_REPORT.md`. Representative LAN, browser paint/thumbnail
timing and rendered visual acceptance remain pending; this criterion is preserved, not waived.

## Phase 6 — Production Workflow

Dependencies: 3–5.

Independent production, approval and delivery state; version upload/history/numbering/changelog/author/assets; latest uploaded versus latest approved versus presented version; version comparison where applicable and visual project timeline/before-after; approval Pending/Approved/Rejected/Changes Requested; reviewer/time/comments; delivery recipient/time/status and internal presentation to leadership; workflow audit history; transactional transitions and tests.

Completion: History, comparison, approvals and delivery work; statuses remain independent; latest upload never implies approval/delivery; tests pass.

Execution checkpoint (2026-11-27): Phase 6 implemented and locally verified; Administrator-only
reviews explicitly confirmed by the user. Submitted content is immutable; new content requires
a new version. Delivery pins the exact approval, and reopening preserves historical decisions.
See `docs/PHASE_6_REPORT.md` and `docs/WORKFLOW.md`. STOP before Phase 7 approval.

## Phase 7 — Calendar & Automation

Dependencies: 3–6.

Calendar for past/upcoming recurring events, occurrences and deadlines; weekly Friday, monthly, every 2–3 months, custom intervals and manual irregular visits; occurrence generation/tracking including skipped state; carry-forward previous assets/tags/intro as references; reminders (including Thursday for Friday), dashboard/in-app notifications and configurable schedules, optional email pending decision; overdue visit alerts; Celery/beat scheduling and idempotency; authorized capture-date auto-linking and suggestion review; tests.

Completion: Calendar, repeat generation without duplicates, references, reminders and background jobs tested.

Execution checkpoint (2026-11-27): Phase 7 implemented and locally tested, including a real
Celery worker with test-only memory transport. Live Redis/beat and representative LAN acceptance
remain pending. Same-local-day capture proposals default to manual review; explicit opt-in is
conservative and avoids ambiguous days. See `docs/PHASE_7_REPORT.md`. STOP before Phase 8.

## Phase 8 — Security & Data Protection

Dependencies: 2–7.

Detailed and object-level sensitive-content permissions across every API/search/duplicate/preview/download/import path; no filename/metadata/NAS-path leakage; complete queryable action logs; reversible soft deletion, 30-day recycle retention and restore; archive separate from deletion; at least daily automated database AND media backup to physically separate storage; external destinations, retention and status; tested restore drills; capacity monitoring and configurable alerts; secure API tests, log redaction and permissions audit.

Completion: Sensitive content protected; recycle and archival separation verified; database/media restore tested; storage alerts and security tests pass.

Execution checkpoint (2026-11-27): Phase 8 implemented with per-object capabilities, scoped
reads/writes/media, redacted audit, 30-day minimum recycle, verified database/media snapshots,
isolated restore and storage alerts. User selected local test destinations pending separate
storage configuration. Real PostgreSQL dump/restore and media verification passed; physical
external destination, live Redis/beat and container acceptance remain open. See Phase 8 report.

## Phase 9 — Frontend Completion

Dependencies: 2–8.

Integrate real APIs for Dashboard (week events/reminders/recent updates/uploads/backup status), Login, User Management, Library, Asset Detail, Upload with progress/duplicate feedback, Projects List (all three types), Project Detail/overview/assets, Versions/timeline/comparison, Occurrences/visitor/assignment, Calendar, Search, Approvals, Deliveries/presentation, Admin Settings (tags/categories/users/roles/reminder/backup schedules), Activity Log, Recycle Bin, Storage and Notifications. Reusable accessible components, Arabic RTL, responsive layouts, loading/empty/error states, frontend tests. No fabricated business data.

Completion: Every required page integrated, accessible and responsive with RTL; all states and permissions covered; tests pass.

## Phase 10 — Testing & Deployment

Dependencies: 1–9.

Backend/frontend/unit/integration/permission/media/workflow/security/performance tests; large files and NAS integration; database+media backup/restore; 500-assets/3-second benchmark and growth to tens of thousands; LAN deployment on office host, production Docker/Gunicorn/Nginx and environment; HTTPS where possible, no public/cloud requirement; working-hours availability/maintenance; offline core operation; staff UAT and training; deployment, user, troubleshooting and recovery manuals; known limitations.

Completion: Critical checks pass; real NAS/LAN/restore/performance acceptance recorded; production configuration/manuals and known limitations documented.

## Specification traceability

| Original IDs | Required scope | Phases |
| --- | --- | --- |
| FR-1.1–1.4 | single/bulk upload, thumbnails, exact duplicate warnings, metadata | 3, 4 |
| FR-1.5 | multiple tags/categories | 3, 5, 9 |
| FR-1.6 | network scan/import without re-upload | 4, 8, 9, 10 |
| FR-1.7–1.8 | previews, recoverable deletion, archival | 4, 8, 9 |
| FR-2.1–2.3 | filename/tag/category/uploader/notes keyword search, filters, grid/list | 5, 9 |
| FR-3.1–3.5 | weekly/monthly/custom schedules, calendar, skipped occurrences, prior-asset references, reminders | 3, 6, 7, 9 |
| FR-4.1–4.4 | ongoing projects, versions with time/author/assets, current marker, changelog | 3, 6, 9 |
| FR-5.1–5.2 | dashboard/recent activity, accountable audit log | 6, 8, 9 |
| FR-6.1–6.3 | username/password, backend roles, admin create/edit/deactivate/assign | 2, 8, 9 |
| NFR-1 | 500 assets within 3 seconds on LAN | 5, 10 |
| NFR-2–4 | working-hours availability, intuitive UI, tens of thousands of assets | 1, 5, 9, 10 |
| NFR-5–8 | integrity/no overwrite, LAN + login, Django conventions, database AND media backups | 1–4, 8, 10 |
| P-1–P-10 | dashboard/library/detail/upload/projects/detail/calendar/search/admin/login | 2, 4–7, 9 |

## Earlier 40-phase plan mapped without parallel execution

| Earlier phases | Current phases |
| --- | --- |
| 1 requirements, 2 architecture, 3 schema, 4 environment, 5 QA | 1 foundations/QA; detailed schema in 3; open decisions tracked below |
| 6 auth; 7 assets; 8 projects; 9 occurrences; 10 versions; 11 delivery | 2; 3; 3; 3/7; 3/6; 6 |
| 12 checksum; 13 upload; 14 thumbnails; 15 full-text | 4; 4; 4; 5 |
| 16 audit; 17 recycle; 18 backup; 19 capacity; 20 permissions; 21 APIs | 6/8; 8; 8; 8; 2/8; each owning phase |
| 22 Vue; 23 design/RTL; 24 auth navigation; 25 upload widget | 1; 1/9; 2; 4/9 |
| 26 dashboard; 27 library; 28 detail; 29 projects; 30 occurrences; 31 versions; 32 calendar; 33 search; 34 delivery | 9; 5/9; 5/9; 3/9; 3/7/9; 6/9; 7/9; 5/9; 6/9 |
| 35 settings; 36 reminders; 37 capture linking/prior references; 38 scan; 39 QA; 40 LAN/training | 8/9; 7; 7; 4/8; 10; 10 |

## Decisions and unresolved requirements

- Required stack is Django/DRF/PostgreSQL/Redis/Celery and Vue 3/Vite/Pinia/Router/Axios/Tailwind. No SQLite fallback or cloud runtime. Core operation is offline once dependencies/images are staged.
- SHA-256 supersedes older MD5/SHA1 suggestions. Equality means identical bytes only; duplicate lookup must not leak inaccessible content or automatically delete files.
- Empty `AbstractUser` subclass is Phase 1 migration groundwork only, before initial migrations. All authentication, roles and admin interfaces belong to Phase 2. Session authentication with same-origin proxy is the minimal starting choice; CSRF remains enabled.
- Base data relationships planned for Phase 3 are many-to-many for reuse. No asset/business models are created in Phase 1.
- Production state, approval state and delivery state are independent. Preserve skipped occurrence lifecycle; determine detailed transitions in Phases 3/6.
- Current instruction fixes recycle retention to 30 days. Long-term archive policy/cold storage and backup rotation/off-site physical backup require business decisions in Phase 8.
- Native media/project formats, max file/batch size, scan roots and NAS credentials/path require decisions before Phase 4; treat imported existing files without destructive moves.
- Phase 6 reviewer policy confirmed 2026-11-27: Administrator only. Visitor clearance/granular object rules remain Phase 8 decisions; no rank-based access is invented.
- Auto-link date tolerance/timezone rules require Phase 7 decisions; schedules use Africa/Cairo and timezone-aware dates. Deadlines, email channel and reminder timing beyond examples are not invented.
- Future considerations retained: Elasticsearch/fuzzy search, AI tagging and cloud backup are out of v1 scope unless explicitly approved. Responsive LAN interface is required now by current prompt; remote/public/mobile application access remains undecided/outside v1.
- Local lint/format tools and pre-commit QA are retained in Phase 1. Optional Jenkins/Gitea installation is not a required dependency; no cloud CI introduced.
- No production/public exposure during foundation. HTTPS/internal reverse proxy and LAN firewall checks belong to Phase 10, despite older text saying HTTPS is unnecessary.
- Logo reference selection awaits an explicit branding decision; no external fonts/CDN needed.

## Phase 2 implementation decisions — 2026-11-26

The user explicitly approved Phase 2 despite the outstanding Docker engine acceptance issue.
The canonical role is a constrained single `User.role` field, default Viewer; superusers remain
Administrators. Groups cannot grant API roles. The initial recovery flow is administrator-assisted
password reset within the LAN, with no assumed email service. Account deactivation replaces
account deletion. Administrators cannot change their own role/active state, and the last active
administrator is retained. Django Admin is read-only for accounts so mutation guardrails are not
bypassed. This is documented behavior, not a future domain permission system.

PostgreSQL was verified using an isolated loopback native instance while Docker remained broken.
No SQLite fallback, public deployment, cloud dependency, default credentials or future-phase
asset/project models were introduced. Detailed object permissions/audit remain assigned to Phase 8.

## Phase 3 implementation decisions — 2026-11-26

Phase 3 was explicitly approved with "start next .". Assets and taxonomy live in `assets`;
project/schedule/occurrence/visitor/version/assignment records live in `projects`. Shared
validated model bases, scoped access, atomic metadata services and read-only Admin support
live in `core`. Models and APIs support audio/editing-project-file metadata as well as images/video.

Restricted assets, taxonomy and projects use a minimal Administrator-only sensitivity flag;
child scope derives from project visibility. Related IDs are filtered and hidden links are
preserved during editor updates. This is required protection for current APIs, not the
Phase 8 granular access-control implementation. Taxonomy writes are Administrator-only.

Visitors are normalized as multiple optional records per occurrence, preserving visits with
several guests/ranks. Recurrence definitions support week/month/day intervals without running
automation. Occurrence lifecycle retains planned/in_progress/done/skipped, leaving detailed
production/approval/delivery states separate for Phase 6. Versions can represent ongoing,
one-time or individual recurring outputs; numbering is scoped to project or occurrence.
Parent/version identity is immutable once created; inconsistent project-type changes are rejected.

Metadata endpoints implement create/read/update now. Destructive delete is deliberately
reserved for Phase 8 recycle retention, as required by the deletion/data-protection roadmap;
no temporary hard-delete API is introduced. This preserves the original deletion requirement
for its owning phase rather than replacing it. Project archival is independent and available.
Human-readable endpoint documentation ships now; consolidated machine-readable API documentation
remains tracked with later API/frontend consolidation (earlier plan Phase 21).

## Phase 4 implementation decisions — 2026-11-26

The user authorized Phase 4 and chose private local development storage/configurable limits.
The ignored `.env` MEDIA_ROOT was changed to `.runtime/media`, preserving credentials;
Compose explicitly retains its private `/data/media` volume. A shared-directory storage adapter,
optional NAS bind override and required-marker mode prepare actual NAS deployment without
claiming a physical NAS test. No legacy root is enabled until an operator configures an alias.

Uploads create new managed originals, verify written bytes, and never overwrite prior originals.
Visible identical duplicates reuse valid existing bytes; hidden duplicates disclose no names/IDs
and do not force a visible classification change. Filesystem/DB failure recovery prefers retained
bytes over deleting uncertain committed data. Staging cleanup is separate from Phase 8 recycle
retention and never deletes originals. Legacy importing preserves source files and copies into
managed storage; repeat scans use duplicate detection. Activity-audit integration remains Phase 8.

The initial format allowlist covers ordinary image/video/audio formats and PSD/PSB/PRPROJ/AEP/DRP
project files. Content headers/decoders are checked; opaque editing projects are not executed or
fully validated by the original editing application. Limits default to 20 GiB per file, 256 MiB
per direct file, 1 GiB per multipart batch, 8 MiB per chunk and 20 queued files, all configurable.
Only approximately 12 MiB was exercised as a large chunked transfer; production maxima/NAS require
Phase 10 acceptance. Metadata uses explicit offsets where present and TIME_ZONE for naive EXIF.

The upload interface is the minimal Phase 4 UI for real uploads/progress/errors and duplicate
feedback from the original source plan. It does not introduce the Phase 5 library or future
project/workflow pages. Video inline support is conservative and codec-dependent; unsupported
files remain authorized attachment downloads rather than being silently transcoded/replaced.
