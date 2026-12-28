# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Gestor de Firmas IPS — a Flet (Python) desktop app that audits Intrusion Prevention (IPS) rules
in **Trend Micro Cloud One – Workload Security** for the computers of each client, and exports
the results to Excel. It's a rewrite of an older Tkinter app; the original scripts are kept
untouched under `EscanFirmasIPSRecomendations/` purely as reference — they are not imported by
the current app and should not be modified as part of app changes.

## Commands

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

python main.py          # run in development
python build.py         # package to dist/app/GestorFirmasIPS/ (flet pack / PyInstaller, onedir)
python preparar_distribucion.py [--build]   # build + assets + config -> <OneDrive>\Apps\AppGestorFirmasIPS\AppV<version> (other versions untouched)
```

There is no test suite and no lint config in this repo.

`build.py` calls the `flet` console script directly (not `python -m flet`, which doesn't work
because the package has no `__main__.py`). When distributing the `.exe`, the `assets/` folder
must be copied alongside it — the app looks for it next to the executable at runtime, not
bundled inside the `.exe` (see `src/utils/paths.py::app_root`).

**App version**: single source in `src/version.py` (`APP_VERSION`, MAJOR.MINOR.PATCH), used by
"Acerca de", the `.exe` properties (`build.py`) and `LEEME.txt`; `preparar_distribucion.py` refuses
an `.exe` whose version differs. Every version bump needs its `CHANGELOG.md` entry; each delivery is
tagged `vX.Y.Z` in git. **Update notice (`src/services/update_check.py`, user's decision: based on the
folder, not a separate manifest):** after login `AppController.check_for_update` lists the `AppV*`
subfolders of the OneDrive distribution folder via Graph and shows a banner if one is newer (major
bump = red, can't be closed). `version.json` in each folder (written by `preparar_distribucion.py`)
carries the release notes and total size, so a half-uploaded folder isn't announced.

## Architecture

**Entry point**: `main.py` → `src/app.py::main(page)`. Flow: load `AuthConfig` → if present,
show `LoginView` (email + OTP) → on success, tear down and build `AppController`, which owns
the whole main-window UI and all actions.

**Per-client workflow (in `AppController`, `src/app.py`)**: four sequential, independently
cached steps against a selected client:
1. **Reglas IPS** — `TrendMicroClient.fetch_intrusion_prevention_rules` paginates
   `/intrusionpreventionrules/search` by increasing `ID`, caches to
   `cache/rules_<client>.json` as `{rule_id: rule}`.
2. **Grupos/filiales** (optional) — `fetch_computer_groups`, cached as the
   full list in `cache/trend/groups_<client>.json` (same file as `trend_cache`). Steps 3 and 4
   download it themselves when it isn't from today. In the signatures report the "groupID" column
   shows the filial (`report_builder.filial_name`: root group via `parentGroupID`, shortened to
   BANCOLOMBIA/BAM/BAES by `FILIAL_BY_ROOT_GROUP`, otherwise the root's own name).
3. **Reporte de firmas** — `fetch_computers` (single `/computers` GET) crossed against the
   rules cache in `report_builder.build_signatures_report`; one row per computer×assigned-rule,
   and a row is still emitted for computers with no rules assigned (this is a deliberate
   behavior change from the old Tkinter app, called out in the README).
4. **Reporte de recomendaciones** — `recommendations_scanner.scan_recommendations` calls
   `fetch_ips_assignments` once *per computer* (not paginated/batchable like the others), so it
   can take a long time over thousands of computers. It persists progress to
   `cache/recommendations_<client>.json` every 50 computers and again on any exception, so a
   run can resume from `resume_field` (shown in the UI) instead of restarting. On successful
   completion the cache file is deleted.

**Same-day rule for Trend Micro data (whole app, user's decision):** rules, computers and
groups/filiales used by any feature must come from the day of execution, never from earlier days.
A cache not written today is ignored and the API is queried without asking; if today's data
exists, the UI asks first whether to reuse it or query again (`src/ui/fresh_data_dialog.py`).
`src/services/data_freshness.py` holds the date checks. **Daily cache (`src/services/trend_cache.py`):**
computers (`cache/trend/computers_<client>.json`, fetched with `expand=computerStatus` +
`intrusionPrevention`), rules (`cache/rules_<client>.json`, shared with the Gestor's step 1) and full
groups (`cache/trend/groups_<client>.json`), per client, in memory + local disk; the time is the
file's mtime and the newer of memory/disk wins. `trend_cache.get(client, kind, refresh=...)` is
used by Vuln. Management, the monthly report (`trend_data.py`) and "Datos de Trend Micro";
`fresh_data_dialog.choose_trend_refresh(page, client, kinds, ...)` asks once for all kinds that have
today's data. After an assignment, `trend_cache.add_assigned_rules` patches the cached computers
so a later "Verificar" doesn't report fresh assignments as missing. In the Gestor: switching client loads only today's caches (`AppController._try_load_caches`, which logs the
ones ignored, including a recommendations scan left half-done on an earlier day); steps 3 and 4 are
enabled with just a client selected and, before running, download the rules and the groups when they aren't from today, or ask when they are
(`_choose_cache_refresh` / `_refresh_caches`).

**Target client rule (whole app, user's decision):** every module and every function works on a
target client that **the user selects** in that module (Gestor de Firmas, Informe mensual and Vuln.
Management each have their own client dropdown); nothing is hardcoded to a client, since each
user's `config/clients.json` can differ.

**Informe mensual (`src/ui/monthly_report_view.py`, `src/services/monthly/`)**: second module of
the side menu (`AppController._select_module` swaps the central panel; the Activity panel is
shared and each module keeps its own busy state). It ports, one view at a time, the monthly SWP
report from the old Flask portal (`../ProyMejorasReporteBC/ProyNuevoInformeMensualSWP`, reference
only — not imported). Phase plan, progress and pending notes: `docs/INFORME_MENSUAL.md`. Pieces:
- `catalog.py::VIEWS` — the report views in slide order. A view with `builder=None` shows as
  "Pronto"; a builder is `builder(checklist, start, end, client) -> html`, where `client` is the
  `src.config.Client` chosen in the module's dropdown (no view generates without one).
- `checklist_loader.py` — `load_checklist(path)` reads a **local checklist Excel chosen by the
  user, per client** (user's decision, 2026-12-07: several engineers use the app for different
  clients/processes, each with their own checklist, and nobody should have to upload it to
  SharePoint every month; the checklist is the one exception to "shared data in SharePoint").
  openpyxl read-only (no pandas: pip can't reach PyPI through the corporate SSL proxy, and plain
  Python is enough for these aggregations). Data sheets (`DATA_SHEETS`, with a date column used by
  `Table.filter_dates`) and small free-form sheets (`RAW_SHEETS`, kept as raw rows); a file with
  none of the data sheets is rejected. The first read takes ~1 min, so the result is pickled to
  `cache/informe_mensual/checklist_<hash of path>.pkl` keyed by path + mtime + size (one per file,
  the `MAX_CACHED_CHECKLISTS` most recent are kept). `ChecklistData.source_path` is the file path.
- UI flow (`monthly_report_view.py`): the checklist never loads by itself. Choosing a client asks
  for it: the last file used for that client (remembered in `config/monthly_report.json`
  `checklist_files`, keyed by client name casefolded, shown with its modified date) or "Elegir
  otro…" (file picker, .xlsx/.xlsm). A loaded checklist belongs to one client
  (`checklist_client`); switching client drops it, and "Generar" stays disabled until the selected
  client's checklist is loaded.
- `settings.py` — SharePoint paths (relative to the library) for the history: `HISTORY_DIR`,
  `HISTORY_PATH`, `LEGACY_HISTORY_PATH`; `config/monthly_report.json` stores
  `review_before_generate` and `checklist_files`.
- `history.py` — KPI history **per client** (format v3: `clients.<client_key>.months.<YYYY-MM>.<kind>`,
  `client_key` = name casefolded, so "Bancolombia"/"BANCOLOMBIA" match across users' clients.json),
  one entry per month per KPI kind, month = month of the period's end date. Comparisons
  (`previous`, `last_months`) only read the same client. v2 files (no clients) are migrated on read
  into `LEGACY_CLIENT` = Bancolombia, as is the portal's history (`import_legacy`); an older app
  build rejects v3 instead of overwriting it. Deliberately fixes the original's history bugs (unbounded append, reads not filtered by
  kind, inconsistent month key); `import_legacy` converts the old portal's `historial_kpis.json`.
  - **Shared by the whole team:** the file lives in SharePoint, next to the portal's own history:
    `settings.HISTORY_PATH` = `.../PYTHON_AutInformeMensualWSPBancolombia/data/historico/historial_kpis_app.json`.
    The portal's file has another format and is never written.
  - **First use:** `ensure()` creates it by merging the old per-machine `cache/informe_mensual/historial_kpis.json`
    (wins) with the portal's history.
  - **Safety, since it's shared:** an unreadable or corrupt file raises `HistoryUnavailable` (a
    ValueError) instead of being treated as empty, so nobody overwrites the team's data. Writes go
    through `shared_store.update_json` (optimistic concurrency, see "SharePoint" below).
- `views/<vista>.py` — one builder per ported view (so far: `licencias.py`, `equipos.py`, `versiones_agentes.py`,
  `os_obsoletos.py`, `intentos_intrusion.py`, `top5_reglas.py`, `reglas_ips.py`, `top5_eventos.py`,
  `top_equipos.py`, `top_cves.py`;
  event-based views share `intrusion_common.py` (period filter + parsing of dbIntrusion's
  "Reason": a rule "<7-digit identifier> - <name>" or a generic IPS-engine event); views that need Trend
  Micro data instead of the checklist get it from `trend_data.py::get_snapshot(client)` — the client
  selected in the module (its API key/region), rules via `get_rules_catalog(client)` (views 9 and 11
  only need the catalog), both from the daily cache (`trend_cache`). Before generating, the UI asks
  whether to reuse today's data for `trend_data.KINDS[view.trend]` and calls `trend_data.refresh` if
  the user wants fresh data;
  `views/common.py::FILIALES` is the shared filial/card order). dbComputer holds one full
  inventory snapshot per load date (usually one per month), so views over it use
  `Table.latest_snapshot` inside the period instead of summing every row like the original did. Builders fill the
  template by element `id` with `html_fill.set_text` / `set_attr` (regex-based stand-ins for the
  original's BeautifulSoup calls — bs4 can't be installed behind the SSL proxy) and record their
  KPI with `history.record(..., client=review.client)`.
- `review.py` + `src/ui/review_dialog.py` — optional "Revisar datos" step before generating. A view
  opts in by exposing `prepare(checklist, start, end, client) -> ViewReview` (editable tables + their
  calculated copy) and `render(review, start, end) -> html` in its `ReportView`. `render` must
  recompute derived values from `review.current()`, and must record history through
  `review.history_data`. History stores the **edited** values by the user's decision, plus
  `editado`/`calculado`/`cambios` when something changed. Every ported view implements
  `prepare`/`render`; `catalog._ported` wraps `prepare` to set `review.client` and builds
  `builder = render(prepare(...))`.
  `builder` alone is used when the review checkbox is off. Reglas IPS (view 3) also lists the earlier
  months shown in its donuts (from history) in a second table; editing one rewrites that month via
  `history.correct` (keeps its first `calculado`, appends `cambios`), by the user's decision.
- `templates.py` — templates are copied verbatim from the old portal into
  `assets/informe_mensual/plantillas/`; generated views go to `output/informe_mensual/` and open
  in the default browser (some templates pull Chart.js from a CDN).

**Análisis Vuln. Management (`src/ui/vuln_management_view.py`, `src/services/vuln_csv_loader.py`,
`src/services/vuln_assigner.py`)**: third module of the side menu (badge "Nuevo"), with its own
client selection. The user picks a client and a CSV (UTF-8, comma-delimited, exactly the columns
`Vulnerabilidad, Hostname, IP, Filial, Regla IPS` in that order — anything else is rejected whole
with a dialog, nothing gets processed). "Regla IPS" is the rule's public *identifier*, translated
to the internal ID through the rules catalog. Rules and computers come from the daily cache
(`trend_cache`): if today's data exists the user is asked once (check on loading the CSV, Verificar,
Asignar) whether to reuse it; rules are re-downloaded anyway if the CSV has identifiers the catalog
doesn't know (`va.missing_identifiers`). Computers are downloaded with `fetch_computers_ips` — paginated `POST /computers/search?expand=intrusionPrevention`, 1000 per
page, each page retried on its own — and matched by `hostName`, case-insensitive. (The single
`GET /computers` used by the signatures report returns every module and can take several minutes on
large consoles like Bancolombia's; that report still uses it. All Trend Micro requests use
`DEFAULT_TIMEOUT = (15, 300)`: 15s to connect, up to 5 min of server silence while reading — the old
60s read timeout cut those long responses off client-side.) Right after a valid CSV is loaded, that same
preparation runs once as an existence check: computers/rules not found in the console (and
hostnames matching more than one computer) are listed in a dialog and a `Comprobacion_*.xlsx`,
without blocking — those rows are just skipped. Two actions:
- **Verificar** — read-only; checks each row's rule ID against the computer's
  `intrusionPrevention.ruleIDs`.
- **Asignar** — after a confirmation dialog naming the client, `POST
  /computers/{id}/intrusionprevention/assignments` (adds, never removes) per computer, in batches of
  `ASSIGN_BATCH_SIZE` (no documented API limit; a 400/413 halves the batch). Retries: network/5xx
  with backoff, 429 per Retry-After; 401/403 aborts the run, 3 consecutive computers without
  connection abort the run, any other per-computer error is recorded and the run continues.
No progress is persisted on purpose: re-running the same CSV is the resume mechanism (already
assigned rules come back as "Ya asignada"). Results go only to `output/vuln_management/` (Excel
detail + a `Pendientes_*.csv` in the same 5-column format with the rows worth retrying); the screen
shows totals only, since files can be very large.

**Vuln. Management history (`src/services/vuln_history.py`, user's decision):** every "Asignar" and
every "Verificar" is recorded in a shared, per-client history in SharePoint, next to the KPI history:
`<history folder>/vuln_management/historial_vuln_management.json` plus a copy of the CSV used at
`vuln_management/csv/<client>/<YYYY-MM>/<YYYYMMDD_HHMMSS>_<user>_<name>.csv`. `start_run` (on
confirming, before sending anything) archives the CSV and logs the run "En curso" with the
logged-in email (`AppController` passes `current_user_email`); if that fails the assignment does
not start. `finish_run` stores the run's counts, uploads its result Excel (per-row status) to
`vuln_management/resultados/<client>/<YYYY-MM>/` and accumulates the month's totals (rules
assigned = distinct computer×rule pairs accepted, "Ya asignada" excluded; distinct computers, rules,
vulnerabilities; per filial; failures). `record_verification` logs each "Verificar" (type
"Verificación", counts, its Excel uploaded the same way; no CSV copy, no monthly totals). The
existence check on loading the CSV isn't recorded. Retention (user's decision): `purge_old`, on
entering the module, deletes runs older than 180 days together with their CSV and Excel in
SharePoint (monthly totals are kept) and marks runs still "En curso" after 24 h as "Interrumpida".
The Gestor de Firmas has no history, by design.
Both shared histories use `src/services/shared_store.py`; "Ver histórico" in each module opens
`src/ui/history_dialog.py` (the CSV and result links open SharePoint in the browser).

**SharePoint (`src/services/sharepoint.py`, user's decision: shared information must be
centralized):** everything shared by the team (KPI history, Vuln. Management history and its
CSVs; the monthly checklist is **not** shared any more, it's a local file per user and client) is read and written **directly in SharePoint via Microsoft Graph**, never
through a OneDrive-synced local copy. Site `interlan.sharepoint.com/sites/csa/seguridad/trendmicro`,
library "Documentos", team folder `TEAM_FOLDER` = `Key_pass/AlvaroSotelo/PYTHON_AutInformeMensualWSPBancolombia`.
Same App Registration credentials as the OTP mailer (`config/auth_config.json`), app permission
`Sites.ReadWrite.All` (the app also has `Mail.Send`, `Sites.Read.All`, `Files.Read.All`,
`User.Read.All`, `Sites.Selected`, `TeamsActivity.Send`). `shared_store.update_json(path, what,
mutate)` reads the JSON with its eTag, applies `mutate`, and uploads with `If-Match` (or
`conflictBehavior=fail` when creating); on a conflict it re-reads and re-applies, so concurrent
writers never lose each other's changes. Uploading to a path creates missing folders. Local
`cache/` and `output/` stay per machine (API caches and generated reports).

**Datos de Trend Micro (`src/ui/trend_explorer_view.py`, `src/services/trend_explorer.py`)**: fourth
module of the side menu (badge "Nuevo"), visible to every user, read-only, with its own client
selection. Loads computers, rules and groups from the daily cache (asking about today's data) and
shows them in three tabs: a paged table (100 rows) with key columns, filters (computers: filial,
agent status, IPS mode, platform; rules: severity, type, has CVE, assigned; groups: filial, has
computers) and a free-text search over **all** fields. `flatten` turns each API object into
`{"a.b": text}` (ms timestamps shown as dates); calculated fields prefixed with "★ " add the
relations (filial = root of the group chain, group path, rules per computer, computers per rule).
Clicking a row opens every field plus its relations. "Exportar a Excel" asks which fields to
include (all API + calculated fields, visible columns preselected) and writes the filtered rows to
`output/datos_trend/` (local only, like every generated report).

**Auth (`src/auth_config.py`, `src/services/otp_service.py`, `src/services/graph_mailer.py`,
`src/ui/login_view.py`)**: login gates the whole app, independent of client selection. A user
enters a corporate email; if it matches `AuthConfig.allowed_domain` *and* is in
`authorized_users`, a 6-digit OTP is generated in memory (never persisted to disk), emailed via
Microsoft Graph client-credentials flow (`Mail.Send` app permission), expires after 3 minutes,
allows resend after a 30s cooldown, and allows up to 5 verification attempts. Login state is not
remembered between app launches.

**Roles**: `authorized_users` (normal) and `admin_users` (admin) are **mutually exclusive** — an
email lives in exactly one of the two, never both. Being in `admin_users` already implies being
allowed to log in; `authorized_users` no longer needs to repeat admin emails. There's no in-app
editor for hand-editing the raw lists, but there *is* an in-app way to manage them: the
**"Gestionar autenticación"** dialog (`src/ui/auth_config_dialog.py`) lets an admin add a new
user with a chosen role, promote/demote an existing one (moves them between lists, never
duplicates), or delete one outright from both lists — all through `AuthConfig.add_or_update_user`
/ `AuthConfig.remove_user`, which also resync both integrity hashes (see below) as part of the
same change. `LoginView` passes the authenticated email through `on_success(email)` → `main()`'s
`show_app(user_email)` → `AppController(page, auth_config, current_user_email, on_logout)`, which
computes `self.is_admin` once at construction. The "Gestionar autenticación" and "Gestionar
clientes" options (under the "Configuración" submenu in the side menu) are only enabled when
`self.is_admin` — everything else (rules, groups, signatures/recommendations reports) is
available to any authorized user regardless of role.

`FALLBACK_ADMIN_EMAILS` (a frozenset hardcoded in `src/auth_config.py`: `alvarosg@interlan.com.co`,
`diegosa@interlan.com.co`) are always treated as admin and always allowed to log in, regardless of
`admin_users`' content or integrity state — the only way to recover admin access if `admin_hash`
ever gets marked corrupt, since without it a broken `admin_users` would leave no one able to fix
it from inside the app.

**Integrity check on `authorized_users`/`admin_users`**: since `config/auth_config.json` is
plain text next to each user's own `.exe`, anyone with access to their own install could hand-edit
either list (e.g. to self-assign admin). `AuthConfig` guards against this with `users_hash` /
`admin_hash`: each list, concatenated with `INTEGRITY_KEY` (a constant hardcoded in
`src/auth_config.py`, not in the JSON), is hashed with SHA-256 via `_compute_list_hash`, and the
digest is persisted alongside the list. `AuthConfig.load()` recomputes both hashes every time and
sets `users_integrity_ok` / `admin_integrity_ok` accordingly; if either is missing (first run, or
intentionally cleared), the current list is adopted as the trusted baseline and re-saved.
`AuthConfig.check_login(email)` is the single entry point `LoginView._send_code_async` calls: it
resolves *which* list `email` belongs to (or lets it straight through if it's a
`FALLBACK_ADMIN_EMAILS` entry) and only checks *that* list's integrity flag — a corrupt
`admin_hash` blocks admins without affecting normal users, and vice versa. Any change made through
`add_or_update_user`/`remove_user` re-syncs both hashes automatically, so this only ever triggers
from a hand-edit made outside the app. To legitimately hand-edit a list anyway, clear the matching
`*_hash` field to `""` so it gets re-adopted as the new baseline on next launch.

**Secrets and persistence (`src/utils/secure_storage.py`, `src/utils/paths.py`)**: both
`config/clients.json` (per-client API key + region, via `ClientStore` in `src/config.py`) and
`config/auth_config.json` (Azure AD tenant/client id/secret + auth allowlist, via `AuthConfig` in
`src/auth_config.py`) hold real secrets, are git-ignored, and are stored as **plain-text JSON**,
by design — no encryption at rest — so either file can be edited or copied by hand between
machines without depending on any single Windows account. Both loaders (`ClientStore.load` /
`AuthConfig.load`) still detect a *legacy* DPAPI-encrypted file (from before plain text was
adopted) and migrate it to plain text once, transparently, using `secure_storage.try_decrypt`;
that one-shot migration helper is now the only thing `secure_storage.py` contains — there is no
encrypt path left anywhere in the app. Since there's no encryption backing these files, keeping
them out of git and out of insecure channels (chat, email) is the only protection they get; see
README's "Seguridad" and "Distribuir a un compañero" sections.

`src/utils/paths.py::app_root()` is what makes all of this location-agnostic between
`python main.py` (project root) and the packaged `.exe` (folder containing the exe).

**Trend Micro API client (`src/services/trendmicro_api.py`)**: thin wrapper with the base URL
templated by region (`https://workload.{region}.cloudone.trendmicro.com/api`). Rule pagination
is a manual "greater than last seen ID" loop stopping when a page comes back short of
`BATCH_SIZE` (5000). `fetch_ips_assignments` (used only by the recommendations scan) retries up
to 3 times per computer before raising, since with thousands of sequential per-computer calls,
transient per-request failures are expected.

**Report generation (`src/services/report_builder.py`)**: three independent Excel builders
(signatures, groups, recommendations) using `openpyxl`, each with its own fixed header list and
no shared row model between them — when changing a report's columns, headers and row-building
logic live together in the same function. `timestamped_filename()` is the shared naming
convention (`<prefix>_<YYYYMMDD>_<HH-MM-SS>.xlsx`) used for every generated report in `output/`.
