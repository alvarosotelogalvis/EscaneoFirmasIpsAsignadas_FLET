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
python build.py         # package to dist/GestorFirmasIPS.exe (flet pack / PyInstaller)
```

There is no test suite and no lint config in this repo.

`build.py` calls the `flet` console script directly (not `python -m flet`, which doesn't work
because the package has no `__main__.py`). When distributing the `.exe`, the `assets/` folder
must be copied alongside it — the app looks for it next to the executable at runtime, not
bundled inside the `.exe` (see `src/utils/paths.py::app_root`).

## Architecture

**Entry point**: `main.py` → `src/app.py::main(page)`. Flow: load `AuthConfig` → if present,
show `LoginView` (email + OTP) → on success, tear down and build `AppController`, which owns
the whole main-window UI and all actions.

**Per-client workflow (in `AppController`, `src/app.py`)**: four sequential, independently
cached steps against a selected client:
1. **Reglas IPS** — `TrendMicroClient.fetch_intrusion_prevention_rules` paginates
   `/intrusionpreventionrules/search` by increasing `ID`, caches to
   `cache/rules_<client>.json` as `{rule_id: rule}`.
2. **Grupos/filiales** (optional) — `fetch_computer_groups`, caches to
   `cache/groups_<client>.json` as `{group_id: group_name}`; only used to resolve a friendly
   filial name in reports, everything else works without it.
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

Steps 3 and 4 both require the rules cache (step 1) to already exist; the UI disables their
buttons until it does. Switching the selected client reloads whatever caches already exist for
it from disk (`AppController._try_load_caches`) rather than requiring a re-download.

**Auth (`src/auth_config.py`, `src/services/otp_service.py`, `src/services/graph_mailer.py`,
`src/ui/login_view.py`)**: login gates the whole app, independent of client selection. A user
enters a corporate email; if it matches `AuthConfig.allowed_domain` *and* is in
`authorized_users`, a 6-digit OTP is generated in memory (never persisted to disk), emailed via
Microsoft Graph client-credentials flow (`Mail.Send` app permission), expires after 3 minutes,
allows resend after a 30s cooldown, and allows up to 5 verification attempts. Login state is not
remembered between app launches.

**Roles**: `AuthConfig.admin_users` is a subset of `authorized_users` with admin rights (see
`AuthConfig.is_admin`). `LoginView` passes the authenticated email through `on_success(email)` →
`main()`'s `show_app(user_email)` → `AppController(page, auth_config, current_user_email)`,
which computes `self.is_admin` once at construction. The "Gestionar autenticación" and
"Gestionar clientes" buttons are `disabled=not self.is_admin` — everything else (rules, groups,
signatures/recommendations reports) is available to any authorized user regardless of role.
There is no in-app editor for `authorized_users`/`admin_users`; both are hand-edited directly in
`config/auth_config.json` (plain text, see below).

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
