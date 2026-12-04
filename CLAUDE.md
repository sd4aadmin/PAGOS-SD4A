# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

SD4A Client Portal: a lightweight ERP for SD4A (a structural engineering firm) with three roles —
**Client** (views project progress, downloads files once the project balance is paid, pays via
Wompi with optional e-invoicing), **Admin** (manages projects, clients, engineers, payments, files,
activity log), and **Engineer** (views assigned projects, uploads files). Monorepo: Next.js 15 +
TypeScript frontend (`apps/web`, deployed on Vercel) and FastAPI + Python backend (`apps/api`,
deployed on Railway), PostgreSQL, Google Drive for file storage, Wompi for payments, Brevo/SMTP for
email. Brand colors: `#0A7881` (teal), `#68B2B7` (cyan), `#9BE3BF` (mint), Visby CF font.

A separate, unrelated static marketing site (`sd4a-web`, not in this repo) is the public corporate
site; this portal is what it links to for client/admin login.

## Commands

**Local dev (Docker, both apps + Postgres):**

```bash
docker-compose up
```
Web on `:3000`, API on `:8000`, Postgres on host port `5433`.

**Frontend (`apps/web`):**

```bash
npm run dev     # next dev --turbopack
npm run build
npm run lint     # next lint
npx tsc --noEmit -p tsconfig.json   # typecheck (no dedicated script; run directly)
```

**Backend (`apps/api`), without Docker:**

```bash
python run.py
```
Not `uvicorn main:app --reload` directly on Windows — `run.py` forces
`asyncio.SelectorEventLoop` before uvicorn creates its own loop, required by psycopg3 on Windows
with Python 3.12+ (the same guard is also applied at the top of `main.py` itself). There are no
automated tests and no lint config for the API.

**Database schema changes:** this repo has no Alembic migrations despite `alembic` being listed in
`requirements.txt`. Schema changes are inline, idempotent `ALTER TABLE ... ADD COLUMN IF NOT
EXISTS` / `CREATE TABLE IF NOT EXISTS` statements inside `lifespan()` in `apps/api/main.py`, run on
every API startup. Add new columns/tables there, not in a separate migration file.

## Architecture

### Auth flow — three layers, know all three before touching auth

1. **NextAuth** (`apps/web/src/auth.ts`) authenticates against the FastAPI backend and stores the
   backend's JWT as `session.accessToken`.
2. **`apps/web/src/middleware.ts`** gates page routes by session presence and role
   (`ROLE_ROUTES`), redirecting unauthenticated users to `/login` and role-mismatched users to
   `/dashboard`. Its `matcher` deliberately excludes Next.js metadata routes (`icon`,
   `apple-icon`, `opengraph-image`) — including them broke the favicon because the middleware
   redirected those image requests to `/login`, which the browser can't render as an image.
3. **`apps/web/src/app/api/proxy/[...path]/route.ts`** is the *only* thing that talks to the FastAPI
   backend from the browser. It reads the NextAuth session server-side, attaches
   `Authorization: Bearer <accessToken>`, and forwards to `${API_URL}/api/v1/<path>`. Frontend code
   must call it via `proxyFetch()` (`apps/web/src/lib/proxy-fetch.ts`), never `fetch()` the API
   directly — `proxyFetch` also handles a 401 by signing out and redirecting to `/login`.

On the backend, `deps.py` provides `get_current_user` (decodes the bearer JWT, checks
`user.session_version` against the token's `sv` claim to enforce single-session-per-user — changing
a password or resetting one bumps `session_version` and invalidates old tokens) and
`require_roles(*roles)`, a dependency factory used as `Depends(require_roles(Role.ADMIN))` on
route handlers.

### Backend module layout (`apps/api`)

- `api/v1/endpoints/` — one router module per resource (`auth`, `users`, `projects`, `payments`,
  `files`, `deliverables`, `activity`, `notifications`, `engineer_profiles`, `automation`),
  registered in `api/v1/router.py`.
- `models/` — SQLAlchemy async models (`user`, `project`, `project_file`, `payment`,
  `deliverable`, `engineer_profile`, `activity_log`).
- `core/` — cross-cutting helpers: `wompi.py` (checkout URL building, HMAC webhook signature
  verification, amount-in-cents conversion), `drive.py` (Google Drive API — used for both file
  storage *and* as the backup destination via `find_or_create_folder`), `backup.py` (dumps every
  table to gzipped JSON, uploads to Drive, rotates to the last 14), `admin_notify.py` (emails admins
  on payment confirmation, new client, overdue projects), `email.py` (all outgoing email templates),
  `audit.py` (`log_action` — writes to the activity log), `security.py` (password hashing, JWT),
  `rate_limit.py`, `config.py` (Pydantic Settings).

### Payments (`payments.py`, `models/payment.py`, `core/wompi.py`)

A `Payment` has a `type` (`ADVANCE`/`PARTIAL`/`FINAL`) and `status`
(`PENDING`/`CONFIRMED`/`FAILED`). Two ways a `Payment` gets created:

- **Admin-initiated** (`POST /payments`, admin-only): admin picks project/type/amount, generates a
  Wompi checkout link, emails it to the client.
- **Client-initiated** (`POST /payments/self`, client-only): the client picks type/amount for their
  own project; server validates the amount against the project's actual remaining balance
  (`total_value − Σ CONFIRMED payments`) and rejects duplicate `PENDING` payments of the same type.

Both converge on the same Wompi checkout + webhook confirmation path. The webhook
(`POST /payments/webhook`) is unauthenticated by design (Wompi calls it) but requires
`WOMPI_EVENTS_SECRET` to be set — without it, all webhooks are rejected with 503 rather than
silently trusted — and independently re-validates that the transaction amount matches
`payment.amount` before marking it `CONFIRMED`. On `CONFIRMED`, project status auto-advances
(`PENDING_ADVANCE → IN_PROGRESS` on an `ADVANCE`, `PENDING_FINAL → PAID` on a `FINAL`) and admins
are notified via `admin_notify`. `DELETE /payments/{id}` (admin-only) has no status restriction —
it can remove a `CONFIRMED` payment too, which is the escape hatch for fixing a duplicate/erroneous
entry; `PATCH /payments/{id}` (edit) explicitly blocks editing a `CONFIRMED` payment instead.

### Automation (`api/v1/endpoints/automation.py`, `.github/workflows/automation.yml`)

`POST /automation/backup` and `POST /automation/check-overdue` are cron-triggered endpoints
protected by a shared secret (`X-Cron-Secret` header, compared with `hmac.compare_digest` against
`settings.CRON_SECRET`) rather than a user JWT — there is no logged-in user for a scheduled job.
The actual scheduling lives outside this repo's runtime, in a GitHub Actions daily cron
(`.github/workflows/automation.yml`) that calls both endpoints with the secret from repo secrets.

### Weighted progress checklist (`core/progress_calc.py`, `core/progress_service.py`, `core/workload.py`, `endpoints/progress.py`)

Spec: `docs/superpowers/specs/2026-12-02-avance-ponderado-design.md`. A base **template**
(`progress_template_items`: Modelo de análisis 25 / Planos 50 [Geometría 30, Despieces 40,
Conectores 30] / Memorias 20 / Cantidades 5) is copied into each project's own checklist
(`project_progress_items`) on `POST /projects/{id}/progress/activate` and automatically on project
creation. Only **leaf** items (no active children) store a `percent`; a phase's % is derived.
`projects.progress_checklist` caches the weighted total (NULL = no checklist → the old fixed
progress by state, `progress_for`). What clients see is always `display_progress(...)`: Terminado /
Entregado force 100.

- **One engineer per project answers for everything**: there is no per-item responsible (the
  `responsible_id` column is unused). Engineers only see their assigned/member projects
  (`core/project_access.py`).
- **Client emails**: the client is NOT emailed for edits, manual status changes, change requests or
  deliverables. The only progress email is `send_project_completed`, once when the checklist reaches
  100 % (`projects.completion_notified_at`; a new change request re-arms it). Account, project creation
  and payment emails remain.
- The engineer **assigned to a project** may read its checklist (`GET /projects/{id}/progress`) and
  register change requests on it (`core/permissions.ensure_admin_or_project_engineer`); they cannot
  change weights/responsibles/hours/dates, delete changes, or touch other projects.
- All admin endpoints are ADMIN-only; engineers use `GET /progress/mine` and
  `PATCH /progress/items/{id}/percent` (own items only). Clients get **only** the integer
  `progress` in `ProjectOut` — never items, weights, hours or responsibles.
- Every item change writes `project_progress_history` (insert-only) and calls `recalc_project`
  (locks the project row). It must **not** write `activity_logs` (clients can read project
  activity; `GET /activity/project/{id}` also filters `PROGRESS_%` for clients as a second guard).
- `PUT .../weights` must cover exactly the active siblings and sum to 100 (400 otherwise). Adding or
  deactivating an item is allowed with weights not summing to 100 (new item weight 0); the level is
  then flagged in `weights_ok` and normalized until fixed.
- Checklist items have **no dates of their own** (the legacy `target_date` column is unused): the schedule
  is the project's `start_date` → `estimated_date`. Leaves are ticked done/not done in the UI (percent 100/0).
- Workload (`GET /progress/workload`, admin, pure logic in `core/workload.py`): **automatic** — each business day
  the engineer's daily capacity (weekly / 5) is split equally among their live projects that are active that day
  (start → delivery; overdue ones fill the rest of the current week) and still have something pending (ticking
  everything frees the hours; projects without checklist count for the project's engineer). **Manual** — per
  (user, project, day) rows in `workload_overrides` (`PUT /progress/workload/override`, `hours: null` removes)
  win, and the rest of that day is split among the other projects. Item `estimated_hours` is no longer used. Semaphore per week: green < 80 %
  of capacity, amber 80–100 %, red > 100 % (capacity default 40 h, `engineer_capacity`,
  `PUT /users/{id}/capacity`). A deactivated responsible counts as "sin responsable". Alerts only
  look at En curso projects.
- Colombian holidays (`core/holidays.py`, computed, no table) get no automatic hours and reduce that week's
  capacity; manual hours on a holiday are still allowed. `GET /progress/workload/month?month=YYYY-MM` (admin)
  returns the per-person calendar (business days only) used by the «Mes» view (`MonthCalendar.tsx`). Both views
  show the plan of **pending** work, so finished items free their hours — it is not a history.
- Export: `GET /progress/workload/download` (admin) builds the `.xlsx` in `core/workload_export.py` (openpyxl; four
  sheets, no money; strings are never stored as formulas). Keep `/download` in the route so the web proxy passes the
  binary through. Workload alerts carry project names, and overdue ones are listed per project.
- Weekly summary (`core/weekly_summary.py`, `GET /progress/summary`): the engineer's home (`/dashboard`) and the
  admin's «Resumen» tab in Carga del equipo (`?user_id=` required for admin, read-only there). Engineers only
  get their own; no money fields. Current week plus what they ticked / change requests filed last week.
- Admin dashboard revenue chart: bucketing and the monotone curve live in `apps/web/src/lib/revenue.ts`
  (Bogotá calendar day; the API sends UTC without zone), drawing in `components/dashboard/RevenueChart.tsx`.
- **The project's engineer is an account**, not a profile: `projects.assigned_engineer_id` (an active
  ENGINEER `User`, admin-only to change; validated in create/update). Legacy `engineer_profiles`
  (name + optional email, no login) are linked to accounts by email (`core/engineer_link.py`) at startup,
  when an ENGINEER user is created, and via `POST /engineer-profiles/link`. New checklists give the
  project's engineer as default responsible of every leaf item; `POST /projects/{id}/progress/assign-engineer`
  fills the empty ones on existing checklists. The Ingenieros page creates accounts (email + password).
- The web proxy (`api/proxy/[...path]/route.ts`) must export every HTTP verb the API uses
  (`PUT` is needed by the weights/capacity endpoints).
- Tests: pure units run with plain `unittest`; the integration tests (`tests/test_progress_integration.py`)
  need `PORTAL_TEST_DATABASE_URL` pointing at a Postgres DB whose name ends in `_test` (they drop and
  recreate the schema — never point it at a real database) and run in their own process.

### Frontend structure (`apps/web/src/app`)

Route groups: `(auth)` (login, public), `(dashboard)` (everything behind auth — admin, engineer,
and client views share layout via role checks rather than separate route trees, except
`admin/*` which is gated by `middleware.ts`'s `ROLE_ROUTES`). `icon.tsx` / `apple-icon.tsx` /
`opengraph-image.tsx` at the app root are Next.js metadata routes generating the favicon/OG image
dynamically — see the auth-flow note above about why the middleware must not intercept them.
