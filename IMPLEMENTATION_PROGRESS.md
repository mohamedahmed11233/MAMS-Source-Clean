# Implementation progress

Initialized 2026-11-26: all phases Not Started. Phase 1 execution begins only after requirements inspection and roadmap creation.

| Phase | Name | Status |
| --- | --- | --- |
| 1 | Project Foundation | In Progress — implementation ready, live acceptance blocked |
| 2 | Authentication & Users | Complete — automated verification passed |
| 3 | Core Database & Business Logic | Complete — PostgreSQL/API verification passed |
| 4 | Media Management | Complete — local storage/media verification passed |
| 5 | Search & Library | Implemented — local verification passed; representative LAN acceptance pending |
| 6 | Production Workflow | Complete — local workflow verification passed |
| 7 | Calendar & Automation | Implemented — local verification passed; live Redis/beat acceptance pending |
| 8 | Security & Data Protection | Implemented — local security/restore verified; external backup acceptance pending |
| 9 | Frontend Completion | In Progress — Pilots 1–10 verified; further screens await approval |
| 10 | Testing & Deployment | Not Started |

Current phase gate: Admin & Settings, Deliveries List and Delivery Details have local frontend verification alongside the earlier Phase 9 pilots. Visual acceptance is PC only. Further screens and phases await explicit approval. The separate Media Library refinement remains design-only. External backup destination, live beat and deployment/infrastructure acceptance remain open.

## Phase 9 Pilot 10 — Admin & Settings

### Dashboard customization follow-up

- Added persistent Admin-only Dashboard editing for section titles/visibility, shortcut names/descriptions/covers/order and selected project covers/comments/order. Existing media and project permissions apply to reads.
- Applied the Core DashboardLayout migration and added a revision-protected GET/PUT endpoint with validation and audit history.
- **289 frontend tests passed**, **56 relevant backend tests passed**, build and backend lint/system/migration checks passed. Live save/reload verified using the default layout.
- [Report and usage](docs/DASHBOARD_CUSTOMIZATION_REPORT.md).

### My Account & public System Status follow-up

- Styled the existing account and public health pages with the same RTL design system. Retained the existing account/password APIs, public health access and login presentation.
- Signed-in users see the shared shell. Health timestamps display in Taba local time. **283 frontend tests passed**, production build passed with 154 modules, and both pages were checked at 1440 × 900.
- [Report and screenshots](docs/PHASE_9_ACCOUNT_STATUS_REPORT.md).

- Implemented the supplied overview, permissions, taxonomy, storage, backup, recycle, audit and system-status compositions. Preserved user management in the shared console and existing Admin route guards.
- API-backed data only. Server configuration is read-only. Sample usage counts, backup progress and latency graphs have no backend support and are omitted.
- **283 frontend tests passed in 20 files**. Production build passed with 153 modules. Live 1440 × 900 browser checks covered all sections without horizontal overflow. No backend/schema changes.
- [Report and screenshots](docs/PHASE_9_ADMIN_SETTINGS_REPORT.md).

## Phase 9 Pilot 9 — Delivery Details

- Added the protected RTL delivery detail route, output preview and download, delivery information, per-record audit history, and pending delivery commands using the existing API.
- **276 frontend tests passed across 19 files**. Production build passed. Verified the unavailable-record state and return navigation on the live app. Verified the populated 1440 × 900 layout with an isolated fixture because the local list was empty.
- [Implementation report](docs/PHASE_9_DELIVERY_DETAILS_REPORT.md).

## Phase 9 Pilot 9 — Deliveries List

- Added the authenticated RTL `/deliveries` page with project, occurrence and version filters, a status table, protected output links and API pagination.
- New Delivery opens the existing project form after project selection. Recurring projects require the occurrence selection in that workflow. Viewer access is read-only.
- **269 frontend tests passed in 19 files**. Production build passed. Verified the empty list, filters and recurring-project handoff in the live desktop app at 1440×900. Populated rows verified with test fixtures.
- [Implementation report](docs/PHASE_9_DELIVERIES_REPORT.md).

## Phase 9 Pilot 8 — Search Results — 2026-12-02

- Applied the supplied Search composition: single hero search, actual count, existing filters with removable criteria, supported sorts, Grid/List, numbered pagination and search-only rich asset cards. Ordinary Library/related cards retain their existing mode.
- No unified entity search, multi-value filters, type-count facets, invented statuses or inline/bulk actions. ID bookmarks use truthful label fallbacks. Existing APIs/auth/media permissions unchanged.
- Verification: **262 frontend tests passed across 18 files**, including **53 Search/Library tests across 3 files**; production build **passed, 141 modules**. Primary search applies edited advanced criteria together with keywords and validates dates. No dependencies or backend changes.
- Live 1440×900 checks: real keyword/uploader search, combined type filter, no-match and Grid/List. No records or roles changed. Two-result advanced layout fits 900px without horizontal overflow; denser expanded results may scroll.
- Report/screenshots: `docs/PHASE_9_SEARCH_REPORT.md`. STOP pending approval.

## Phase 9 Pilot 7 — Calendar — 2026-12-02

### Subsequent Calendar variants refinement — 2026-12-02

- Applied the supplied expanded schedule reference: three compact rows, native recurrence radio selector, enabled switch and grouped footer actions. Retained existing saved-schedule selection/editing, API fields and object permissions.
- Viewer variant remains read-only with no schedule drawer; month/event navigation retained. Added tests for radio payloads, enabled state and losing edit permission. No backend, database or role changes.
- Latest verification: **245 frontend tests passed across 17 files**; Calendar subset **34 passed across 2 files**; production build **passed, 140 modules**. Live expanded Admin form checked at 1440×900 without horizontal overflow. Viewer verified in tests, not through account modification.
- Report/screenshot: `docs/PHASE_9_CALENDAR_VARIANTS_REPORT.md`. STOP pending approval.

### Initial Calendar implementation

- Implemented the supplied light RTL month design inside the existing shell: month arrows/picker, Cairo date/time and current-day highlighting, Monday-first adjacent dates, four event kinds and truthful current-page coverage.
- Retained schedule creation/editing, enable/disable, explicit monthly generation and Editor/Admin gating. Added retryable calendar errors and guarded stale responses/duplicate writes. No Week/Day views, assignments, event dragging, inline event mutations or fake data.
- Full frontend tests: **239 passed across 17 files**; 18 new cases plus all prior tests. Relevant Calendar tests: **28 passed across 2 files**. Final production build: **passed, 140 modules**. No dependencies added; no frontend lint command configured.
- Live browser at 1440×900: December empty/current-day state and November's real occurrence, five/six-row months, month navigation, schedule lookup and event-to-occurrence navigation checked. Both collapsed views fit 900px with no horizontal overflow. No database records were created or modified during verification.
- No backend code/API/schema/migration changes, and other screen code retained. Report/screenshots: `docs/PHASE_9_PILOT_7_REPORT.md`. STOP pending approval.

## Phase 9 Pilot 6 — Projects List — 2026-11-30

- Applied the supplied RTL Projects List reference using the existing shell: three-column white cards, type icons, lifecycle badges, sensitive lock, API count, compact Previous/Next and permitted New Project flow. Real records only; no example projects copied.
- Preserved the existing fixed 50-record backend pagination contract. Header total and displayed range use the same response. No project search/filter/sort APIs or unsupported sidebar destinations added.
- Full frontend tests: **221 passed across 16 files**, including 12 new cases. Production build: **passed, 139 modules**. No dependencies added; no lint command configured.
- Live browser at 1440×900: three equal 356px columns, 2 actual records, matching total/range, no horizontal overflow or vertical scroll; create/cancel and card-to-details/back navigation checked. No new test data created in this pilot.
- Only Projects List, its route's shell flag, tests/CSS and documentation changed. No backend, schema or Project Details implementation changes. Report: `docs/PHASE_9_PILOT_6_REPORT.md`. STOP pending approval.

## Phase 9 Pilot 5 — Project Details variants — 2026-11-30

- Implemented the supplied RTL Project Details composition in the existing shared shell: media, versions/reviews, assignments, delivery and activity tabs; recurring occurrence scope and project scope for ongoing/one-time projects.
- Direct media linking/unlinking preserves original files and off-page associations. Assignment table has four requested columns, no progress/completion. Delivery uses approved versions and existing revision checks; empty, loading, retryable error and Viewer read-only states included.
- Existing version/upload/review/comparison/reference behavior retained. Header metadata editing and confirmed archive/recycle use existing APIs. Projects List was not redesigned.
- Full frontend tests: **209 passed, 15 files** (28 new cases; all 181 prior tests retained). Production build: **passed, 138 modules**. No frontend lint command is configured; no dependencies added.
- Live browser checked at 1440×900: ongoing and recurring test projects, occurrence selection, direct link/unlink, assignment creation, draft creation/activity and disabled delivery. Empty versions/recurring views fit 900px with no horizontal overflow. Test project IDs 1/2, occurrence 1, assignment 1 and version 1 were created and retained as clearly labeled local verification records; no existing media was deleted.
- No backend code, APIs, migrations, database schema or original media bytes changed. See `docs/PHASE_9_PILOT_5_REPORT.md` for screenshots, exact scope and API limitations. STOP pending approval.

## Phase 9 Pilot 4 — Asset Details — 2026-11-30

- Implemented the supplied reference within the existing shell: real media preview and facts, metadata editor, linked-context/related/technical tabs, protected download, confirmed recycle, manual processing/integrity actions and state-only polling. No invented frame rate, asset-revision history or sample associations.
- Existing APIs/auth/CSRF, taxonomy picker and library cards reused. No backend/API/schema changes or dependencies. Live smoke on verification asset 1 preserved original values/bytes; normal save/check/processing timestamps and audit entries changed.
- Final frontend suite: **181 passed, 14 files**; production build passed. Real video/image preview, unchanged metadata save, integrity check and pending-to-ready reprocessing verified at desktop 1440×900.
- [Report and screenshot paths](docs/PHASE_9_PILOT_4_REPORT.md). Stop before any additional screen pending explicit approval.

## Phase 9 Pilot 3 — Media Library — 2026-11-30

- Implemented the approved library composition at `/library` and the existing `/search` alias, using actual permission-scoped APIs and the shared RTL shell. Existing project-assets/details/workflow presentations preserved.
- Real thumbnails, compact cards, basic/advanced filters, URL-aware header search, fixed ordering, grid/list, pagination and loading/empty/error states verified. No backend/schema/business-data changes or additional dependencies.
- Final frontend suite: **154 passed, 13 files**; production build passed. Four 267px columns, one search, 260px sidebar/64px header and no overflow in the normal 1440×900 library grid verified against the five real existing assets.
- Report and screenshot paths: [PHASE_9_PILOT_3_REPORT.md](docs/PHASE_9_PILOT_3_REPORT.md). Further screen work awaits approval.

## Phase 1 verification checkpoint — 2026-11-26

- Requirements review, ten-phase traceability, architecture and setup documentation complete.
- Django/DRF/PostgreSQL configuration, Redis/Celery worker/beat, Vue/Vite/Pinia/Router/Axios/Tailwind and Arabic RTL foundation implemented.
- Empty custom User and initial migration created as necessary migration groundwork; no Phase 2 behavior implemented.
- Backend: 15 unit tests pass; 2 live integration tests are not executed because Docker engine cannot start.
- Frontend: 12 tests pass; Vite build passes; development server returned HTTP 200.
- Django system check, migration drift check, Ruff lint/format, pip consistency and Compose validation pass. Migration drift emits database-unavailable warning; migration application is not verified.
- Runtime npm audit: zero reported advisories. Full tree: four moderate development-only transitive advisories remain (Vue test formatting dependencies); no critical advisories remain after Vitest update.
- All nine original documents/artwork files match recorded SHA-256 fingerprints.
- Docker Desktop fails before Compose with an inference-manager socket error (`dockerInference`). PostgreSQL/Redis connectivity, worker round trip, container builds and full environment acceptance remain blocked.
- Normal Django runserver startup failed on PostgreSQL connection timeout; do not mark backend startup passed.
- Automated browser inspection timed out; rendered visual/mobile inspection remains unverified. RTL routing/component behavior is covered by frontend tests.

Phase 1 is NOT accepted complete. Repair Docker Desktop, run Compose, apply migrations,
run full backend integration tests, inspect the rendered Arabic page and rerun acceptance.
This is the historical Phase 1 checkpoint. The user subsequently explicitly authorized
Phase 2 while Docker acceptance remained outstanding; that authorization did not mark
Phase 1 complete or authorize Phase 3.

Detailed report: `docs/PHASE_1_REPORT.md`.

## Phase 2 completion — 2026-11-26

- Explicit approval: user requested "start phase 2". No other phase was started.
- Implemented session login/logout, current-session bootstrap, profile edits, password change,
  administrator reset, paginated account administration and initial Administrator/Editor/Viewer roles.
- Backend enforces permissions, rejects privilege injection, protects CSRF on anonymous login
  and authenticated writes, prevents self-lockout/last-admin removal, invalidates deactivated
  and password-reset sessions and applies role changes on the next request.
- Arabic RTL login, profile/password and account-management interfaces use real APIs with
  route guards, in-memory CSRF, loading/error/empty states and expired-session handling.
- Django Admin provides authenticated read-only account inspection. Mutations use guarded services.
- PostgreSQL 17.12 official Windows binaries were downloaded and SHA-256 checked against the
  vendor checksum, then run in ignored `.runtime/postgresql-test/` on loopback 55432.
  Local database `mams_phase2` received migrations; pytest used a separate test database.
  No system database service was installed; committed `.env` was not changed.
- Backend: 59 tests passed (44 Phase 2 cases + 15 foundation cases); 2 Redis/Celery integration
  tests deselected. Migration upgrade preserves existing account IDs/data/password hashes.
- Frontend: 40 tests passed across 5 files; Vite build passed.
- Live HTTP via Vite proxy: session 200, anonymous profile 403, missing-CSRF login 403,
  invalid credentials with valid CSRF 400; native backend liveness 200.
- Django checks, real-database migration drift check, Ruff lint/format and Compose validation pass.
- Runtime npm audit: zero advisories; four inherited moderate dev-tool transitive advisories remain.
- Browser-control inspection timed out; rendered visual QA remains unverified. Docker/Redis/Celery
  end-to-end acceptance remains outstanding from Phase 1. Native PostgreSQL tests do not replace it.
- All original requirements documents/artwork remain unchanged. No default or production users created.

Report: `docs/PHASE_2_REPORT.md`. Account guide: `docs/AUTHENTICATION.md`.
Next recommended phase: Phase 3 — Core Database & Business Logic, only after explicit approval.

## Phase 3 completion — 2026-11-26

- Explicit authorization: user requested "start next ." following Phase 2 completion.
- Added assets/projects Django applications with Asset, Category, Tag, Project,
  RecurringSchedule, Occurrence, Visitor, ProjectVersion and Assignment models.
- Five many-to-many join tables support reusable assets across projects, occurrences,
  versions, categories and tags. Sources are never cloned or deleted by association changes.
- Added type/date/visitor/assignment validation, immutable parent identities, previous
  occurrence references, protected FKs, legal-value/numeric/uniqueness constraints and indexes.
- Added create/read/update metadata APIs with exact parent filters, 50-row pagination,
  role enforcement, scoped restricted records/relationships and read-only Admin inspection.
- Added transactional writes, guarded hidden-link preservation and concurrency-safe version allocation.
- Four migrations applied to the isolated PostgreSQL 17.12 development database; no seed data,
  production imports or original-file operations. Default `.env` unchanged.
- Final backend suite: 161 passed (102 Phase 3 + 59 previous-phase cases), 2 Redis/Celery tests deselected.
- Frontend: 40 passed; production bundle built. Only stale foundation-page text changed;
  no domain frontend pages were introduced.
- Authenticated real HTTP workflow passed using pytest's live server and separate test database.
  Concurrent numbering and scalar/M2M rollback tests passed.
- Django checks, real-database migration drift, Ruff lint/format and Compose validation pass.
- Runtime npm audit reports zero advisories. All nine original source/reference files match SHA-256 inventory.
- Read/create/update endpoints are available. Destructive DELETE is intentionally disabled until
  Phase 8 recycle retention. Archive is a distinct project status update, not deletion.
- No upload/metadata extraction, search library, approval/delivery actions, calendar generation,
  notifications, backups, recycle processing or granular ACLs were implemented prematurely.
- Docker's Linux engine remains unavailable; inherited Redis/Celery/container acceptance stays open.
  No new browser QA was needed for backend functionality; prior rendered UI inspection remains unverified.

Detailed model/endpoint contract: `docs/CORE_DATA_MODEL.md`.
Completion report: `docs/PHASE_3_REPORT.md`.
Next: Phase 4 — Media Management, only after explicit user approval.

## Phase 4 completion — 2026-11-26

- Explicit approval: "start next phase". Storage preference: local development storage with configurable limits.
- Implemented disk-streamed single/bulk uploads, private UUID storage, content/size validation,
  SHA-256 verification, scoped duplicate responses and original-preserving failure recovery.
- Added owner-scoped database-backed chunk sessions with offsets, retries, idempotent completion,
  cancellation/expiry cleanup restricted to temporary staging, configurable file/batch/chunk limits.
- Added Celery processing with metadata/capture date extraction, FFmpeg JPEG thumbnails/previews,
  compatible video streaming, processing/error states, leases, retries and integrity checks.
- Added permission-protected original/preview/thumbnail delivery, bounded single byte ranges,
  no-store/nosniff responses and guarded processing/integrity actions.
- Added Administrator-only alias-based legacy scan/import API and management command. Tests
  preserve legacy files and safely reuse visible duplicates. No import root enabled by default.
- Added Arabic RTL real `/upload` interface with multi-file selection, drag/drop, progress,
  chunk resumption while the page stays open, duplicate feedback and processing retries.
- Added optional NAS mount override with existing-root and sentinel checks; actual deployment
  remains local, as selected. Physical NAS not tested.
- Added one assets migration for processing/integrity fields, UploadSession, ImportJob and
  import/asset join table; applied successfully to isolated native PostgreSQL 17.12.
- Backend full suite: 195 passed (34 new Phase 4 + 161 previous), 2 live Redis/Celery tests deselected.
  Final staging/sentinel changes additionally verified by all 25 media tests.
- Frontend: 49 passed (9 new); production build passes. Real HTTP chunk/preview/range flow passes.
- Actual Celery worker executed the media task over test-only in-memory transport; production
  configuration remains Redis with no memory/eager fallback. Redis transport remains unverified.
- Actual FFmpeg/FFprobe tested with JPEG, MP4/H.264/AAC, WAV and an approximately 12 MiB chunked
  BMP transfer. Opaque project-file indexing gets basic header checks; real editor/UAT pending.
- Django checks, migration drift, Ruff lint/format, pip consistency, default/optional NAS Compose
  static validation pass. Runtime npm audit reports zero advisories.
- Only MEDIA_ROOT in ignored `.env` changed to private local `.runtime/media`; credentials preserved.
  Original nine requirement/artwork files remain unchanged by SHA-256.
- Browser inspection tool timed out; visual QA remains unverified. Docker/Redis/physical NAS,
  maximum-size 20 GiB transfer, production proxy limits and target LAN performance remain open.

Guide: `docs/MEDIA_MANAGEMENT.md`. Completion report: `docs/PHASE_4_REPORT.md`.
Next: Phase 5 — Search & Library, only after explicit user approval.

## Phase 5 implementation checkpoint — 2026-11-26

- Explicit approval: "start next phase". Implemented Search & Library only, on the existing
  Phase 2 sessions/roles, Phase 3 reusable relationships and Phase 4 private media endpoints.
- Added permission-aware PostgreSQL full-text search over filename/notes, visible tag/category
  names and uploader identity, plus filename fragments and combined validated advanced filters.
- Added capture/upload/registration date ranges with inclusive Cairo day boundaries, media
  type, project/type, uploader, taxonomy text/IDs, deterministic sorting and bounded pagination.
- Added paginated/searchable category, tag, project and uploader options; hidden taxonomy
  never influences public search matches, counts, related results or options.
- Project browsing includes direct, occurrence, version, final-output and version-output links.
  Independent EXISTS queries avoid multiplying asset rows. Private parents remain invisible.
- Added scoped asset detail labels/uploader/context, paginated related assets by visible shared
  project/taxonomy, protected media links and no-store responses. No visual similarity claim.
- Added Arabic RTL library/search, grid/list views, URL filters/back navigation, project asset
  route, image/video details, context links, escaped term highlighting and loading/empty/error states.
- Added assets migration 0004: functional GIN full-text index and upload-date/id index. Applied
  to isolated PostgreSQL 17.12. No data migration, records seeded, media import or new dependencies.
- Backend full run: 232 passed, 2 pre-existing Redis/Celery integration tests deselected. Final
  targeted library run: 38 passed, including two added shared-taxonomy/reclassification cases.
  Total new library coverage: 39 cases, including real HTTP session/search/detail/related/logout
  and 500-asset performance checks.
- Local 500-asset API benchmark (100 results/page): 0.0566 s browse, 0.0834 s Arabic full-text,
  0.0975 s project/text combination; exactly four SQL queries each. This is server-side local
  test timing, not measured office LAN, browser paint, thumbnail-transfer or NAS acceptance.
- Frontend: 63 passed (14 new); Vite build, Django system/migration drift checks, Ruff lint/format,
  pip consistency and default Compose static validation pass. Runtime npm audit: zero advisories.
- Vite returned HTTP 200 for `/library`; Codex preview queued. Browser inspection timed out,
  so rendered desktop/mobile/RTL visual acceptance remains unverified. Test servers stopped.
- Phase 1 Docker/Redis/container acceptance, physical NAS/large-file verification and Phase 10
  production/LAN testing remain open. No Phase 6 production/approval/delivery features started.
- All 10 original requirement/artwork/inventory files match their recorded SHA-256 fingerprints.

Guide: `docs/SEARCH_LIBRARY.md`. Detailed report: `docs/PHASE_5_REPORT.md`.
Next recommended phase: Phase 6 — Production Workflow, only after explicit approval.

## Phase 6 completion — 2026-11-27

- Explicit approval: "implement next phase". User confirmed Administrator-only review decisions.
- Added independent project/occurrence production states, frozen submitted versions, private
  integrity snapshots, immutable review history and explicit pending/approved/rejected/changes
  requested decisions. No upload implicitly approves or delivers a version.
- Added internal delivery/presentation records pinned to exact approvals, explicit confirmation,
  recipient/actor/time and cancellation. Reopening approval preserves prior presentations.
- Added latest uploaded/approved/presented markers per project or recurring occurrence,
  visible-only source differences, image before/after and compatible side-by-side video comparison.
- Added transactional activities, project-first locks, stale revisions and immutable history;
  verified actual-original hashes at submission/approval/delivery actions without deleting files.
- Added real Arabic workflow routes, minimal project/occurrence entry, upload/asset selection,
  version timeline, review/history, production and delivery controls with pagination/error states.
- Applied projects migration 0003 to existing native PostgreSQL. Existing rows/credentials/media
  preserved, no business fixture/account seeded; all 10 original source fingerprints unchanged.
- Full backend: 268 passed, 2 inherited Redis/Celery tests deselected. New workflow coverage: 34
  cases, including actual HTTP upload-to-presentation and separate-connection concurrency.
  Final integrity-comparison hardening verified by all 31 workflow API/model cases.
- Frontend: 80 passed (17 new), build passes. Django checks/migration drift, Ruff lint/format,
  pip consistency, static Compose validation and runtime npm audit pass (zero runtime advisories).
- Local `/workflows` returns 200; signed-in Arabic empty state visually inspected. Populated
  views/mobile UAT, physical NAS/maximum-size operations and prior Docker/Redis acceptance remain open.
- Updated the existing local development API; kept the user's frontend/PostgreSQL trial running.
  No browser QA business records were inserted. No Phase 7 automation was started.

Guide: `docs/WORKFLOW.md`. Report: `docs/PHASE_6_REPORT.md`.
Next: Phase 7 — Calendar & Automation, only after explicit approval.

## Phase 7 implementation checkpoint — 2026-11-27

- Explicit approval: "start next pahse". Implemented Calendar & Automation only.
- Added permission-scoped monthly calendar for occurrences, deadlines and authoritative recurring
  schedule projections, paginated without silently truncating the result catalog.
- Added weekly, monthly/every N months and custom-day generation, explicit local time/timezone,
  bounded horizon, DST handling and unique schedule/date slots. Manual/skipped/moved records
  remain preserved. Concurrent/repeated generation is verified without duplicate slots.
- Added configurable occurrence/schedule reminder hours, project deadline reminders/overdue
  alerts, recipient-specific notifications and read state. Private metadata is scoped before reads.
- Added prior-occurrence references and explicit reuse of existing assets/tags/categories;
  no original copies, deletions or overwrites. Capture-date suggestions require review by default.
  Explicit opt-in permits automatic linking only for an unambiguous day and matching sensitivity.
- Added real Celery automation task and 10-minute beat registration, plus operator one-shot command.
  Existing unowned schedules need an editor's update to claim ownership before unattended execution.
- Added Arabic calendar/schedule form, notifications and occurrence reference/capture-link controls.
- Applied projects migration 0004 (schedule/occurrence options, GeneratedOccurrence, Notification,
  CaptureLink). No business fixtures/accounts or original media were inserted/removed.
- Backend: 298 passed, 2 existing Redis/Celery integration tests deselected; 30 new cases include
  actual HTTP, concurrent generation and a real Celery worker over test-only in-memory transport.
- Frontend: 90 passed (10 new), build passes (121 modules). Django checks/migration drift,
  Ruff lint/format, pip consistency, Compose static validation and runtime npm audit pass.
- All 10 original source hashes unchanged. Signed-in Arabic desktop calendar visually inspected;
  populated/mobile UAT, physical NAS/LAN and real Redis/beat scheduling acceptance remain pending.
- Updated the existing local API and kept the user trial available. Calendar HTTP 200.
  No Phase 8 ACL/recycle/backup features were started.

Guide: `docs/CALENDAR_AUTOMATION.md`. Report: `docs/PHASE_7_REPORT.md`.
Next recommended: Phase 8 — Security & Data Protection, only after explicit approval.

## Phase 8 implementation checkpoint — 2026-11-27

- Explicit approval: "next phase". User selected local backup/restore verification and external
  destination configuration later; no external hardware acceptance was inferred.
- Added per-object policies and user capabilities for metadata, edit, download and preview;
  sensitive grants remain distinct from role ceilings. Admin recovery access is retained.
- Scoped searches/counts/labels/project children/assignments/related outputs and private ranges;
  native previews exposing original bytes require download as well as preview rights.
- Added immutable application audit, request attribution/correlation, actor/time/target/status,
  changed-field names and permission snapshots, without payload/search/credential/path leakage.
- Added active/all-record managers, reversible core DELETE, minimum 30-day recycle, Admin restore,
  reference-safe expired cleanup and reserved version identities/numbers. Archive stays independent.
- Added verified PostgreSQL+media snapshots, shared/exclusive write barrier, safe retention,
  fresh manual backups, daily scheduled backups, isolated non-overwriting restore and CLI procedures.
- Added capacity/configuration/stale-backup alerts and Arabic Admin protection console, asset
  recycle confirmation, private-project upload guards and stale-policy-response protection.
- Applied assets/projects 0005 and security 0001/0002. Existing live account/media data retained;
  no production asset/project fixtures were created. All 10 original source hashes unchanged.
- Full backend: 336 passed, 2 inherited Redis/Celery integration tests deselected; 38 new security,
  backup/recovery/barrier/retention and real-HTTP cases. Final full run: 270.04 s.
- Frontend: 99 passed (9 new). Production build passes. Real PostgreSQL dump/restore recovered
  a fixture record and matching original bytes into a new isolated database/media target.
- Local 500-asset benchmark: 0.136/0.1681/0.2588 s for browse/Arabic/project search, seven SQL
  queries per request including cached ACL lookup and request audit; representative LAN pending.
- Django checks/migration drift, Ruff lint/format, pip consistency, Compose/default+backup static
  configuration and runtime npm audit pass. Changed Docker image execution remains unverified.
- Signed-in Arabic protection dashboard visually inspected with real capacity and unconfigured
  backup alerts. Desktop shell works; full populated/mobile UAT remains Phase 9/10 acceptance.
- Inherited Docker/Redis/beat and physical backup destination/OS ACL/NAS recovery acceptance remain
  open. BACKUP_ROOT is deliberately blank; no unattended external backup is claimed.
- Existing local API restarted and trial retained. No Phase 9 frontend completion was started.

Guide: `docs/SECURITY_DATA_PROTECTION.md`. Report: `docs/PHASE_8_REPORT.md`.
Next recommended: Phase 9 — Frontend Completion, only after explicit approval.

## Phase 9 Pilot 1 — shared layout and Dashboard — 2026-11-27

- Explicit scope: shared RTL shell, tokens/typography and Dashboard only. Upload, Media Library
  and Project Details implementation remains unapproved.
- Added protected `/dashboard`; public `/` health and login behavior retained. Existing protected
  pages retain working content inside the shared sidebar/header.
- Dashboard reads actual scoped assets/projects/notifications and Admin backup history; no business
  fixtures, backend changes or migrations. Unsupported pins/covers/metrics were not invented.
- Bundled IBM Plex Sans Arabic 400/600 and Material Symbols subset with licenses; no npm additions.
- Frontend: 107 tests pass across 11 files; production build passes (127 modules).
- Browser: 260px sidebar, 64px header, mobile drawer/focus and no horizontal overflow verified.
  Dashboard, public health and existing workflow screenshots saved at 1440×900. Live database
  has no visible media/projects, so populated visual acceptance remains pending real data.
- Report: `docs/PHASE_9_PILOT_1_REPORT.md`. STOP pending explicit approval for further work.

## Phase 9 Pilot 2 — Upload screen — 2026-11-28

- Implemented approved standalone Upload presentation in the existing Pilot 1 shell; retained the
  embedded MediaUpload presentation, requiredSensitive prop and uploaded event for workflows.
- Added shared capture datetime, notes, paginated existing tags/categories and Admin-only sensitivity.
  Both multipart and chunk initialization use the existing backend field names.
- Kept sequential multiple-file handling; acknowledged chunk offsets, explicit completion, manual
  retry/conflict reconciliation, expiry messages and unfinished-session cancellation. No bulk endpoint,
  processing percentages/ETA, cancel-all or automatic project-linking feature was added.
- Relevant tests: 60 passed across four files. Full frontend: 132 passed across 12 files. Production
  build passes (129 modules). No configured frontend lint script; no dependencies added.
- PC browser: real upload-limits read, two PNGs and 12 MiB BMP accepted as asset IDs 1/2/3;
  invalid JPEG rejected; duplicate attempts reused those IDs. Notes/capture datetime verified from
  original and chunked asset API responses. Verification assets retained; no existing data deleted.
- Existing Redis unavailability correctly produces queue_failed; live preview processing remains
  pending infrastructure availability. Mocked frontend tests verify processing polling/retry states.
- Desktop 1440×900 screenshots saved; Pilot 1 Dashboard navigation and geometry checked. User
  clarified PC-only acceptance; no additional mobile implementation pursued.
- No backend code, APIs, schema, migrations or business logic changed. Report:
  `docs/PHASE_9_PILOT_2_REPORT.md`. STOP pending explicit approval.

## Phase 9 — Dashboard Redesign Pilot — 2026-12-05

- Applied the approved dark RTL design and animated hero to the existing protected Dashboard.
- Reused the authenticated asset, project, backup and dashboard customization APIs. Five real-media
  cards, neutral fallbacks and existing asset links are available. Other routes retain their styles.
- Live Chromium verification at 1440×900 covered all four clip-path transitions, title and
  progress animation, keyboard tile zoom and navigation. Edge cases and reduced-motion scheduling
  were covered in component tests. Native browser reduced-motion emulation remains unverified.
- Frontend tests passed 303/303 across 24 files. Production build passed with 173 modules transformed.
- See `docs/PHASE_9_DASHBOARD_REDESIGN_REPORT.md` and `docs/screenshots/dashboard-redesign-*.jpg`.

## Task 1 — رفع وسائط المشروع أو المناسبة وربطها — 2026-12-05

- بعد الموافقة على تعديل الخادم، أُضيفت عملية ربط إضافية للمشروع والمناسبة
  تحفظ الروابط الحالية وتتحقق من صلاحية التعديل والوصول للأصل. لا تغيير في المخطط.
- مكوّن الرفع المشترك يربط الأصل الجديد أو المطابق بالوجهة، ويفصل فشل الربط
  عن فشل الرفع أو المعالجة. الرفع العام يظل مستقلًا.
- اختبار متصفح معزول: مناسبتان بكل منهما 6 روابط وأصل فريد مشترك،
  والمناسبة الثالثة فارغة. رُبطت 20 مادة بمشروع مستمر من 3 نقرات داخل تبويب الوسائط.
  مع وسيط Redis غير متاح، حُفظ الأصل بحالة queue_failed ورُبط بنجاح.
- نجحت 314 حالة للواجهة، و359 حالة عادية واختبارا التكامل للباك إند، وبناء الإنتاج.
- تقرير التحقق: `docs/OCCURRENCE_UPLOAD_REPORT.md`.

## Task 2 — استيراد المجلدات بخطة قابلة للمراجعة — 2026-12-05

- `plan_import` ينتج CSV للمراجعة. `apply_import` ينفّذ الصفوف الموافق عليها ويربط الأصول ويضيف الوسوم.
- أضيفت هجرة `assets.0006_asset_source_path` لحفظ مسارات المصدر النسبية وعرضها لمدير النظام.
- التحقق المعزول شمل 11 مجلدًا و14 ملفًا صالحًا نتج عنها 11 أصلًا. إعادة التشغيل أصلحت العملية الجزئية وحافظت على عدد الأصول ومسارات المصدر.
- نجح 392 اختبارًا للخلفية و321 للواجهة، وفحوص الهجرة والتنسيق والبناء الإنتاجي. تم التحقق من البيانات والصلاحيات في المتصفح.
- [تقرير التنفيذ وطريقة التشغيل](docs/TASK_2_IMPORT_TOOL_REPORT.md).
- 2026-12-06 — اكتمل التدقيق المستقل للرفع السياقي واستيراد المجلدات، مع نتائج الاختبارات والبيئة المحلية في [تقرير التدقيق](docs/TASK1_TASK2_AUDIT_REPORT.md).
- 2026-12-06 — اكتمل تدفق المشروع والمجلد والرفع الجماعي، وثُبت رفع 300 ملف من اختيار واحد. [التقرير](docs/SIMPLIFIED_WORKFLOW_REPORT.md).
- 2026-12-06 — اكتمل تدقيق صفحة المجلد وقياس المصغّرات على 300 و2,000 أصل. [تقرير التدقيق](docs/FOLDER_PAGE_AUDIT.md).
- 2026-12-07 — اكتملت صفحة المجلد المستقلة ضمن المرحلة 9، مع قائمة ملفات على الخادم وعدادات مستقلة ونتائج الاختبارات والقياس. [تقرير التنفيذ](docs/FOLDER_PAGE_REPORT.md).
