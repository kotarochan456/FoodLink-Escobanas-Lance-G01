# FoodLink — PD3 Hardening of Food Listing Management

Full-stack Django: Python, Django templates, Bootstrap 5.3.9 via CDN, local HTML/CSS and vanilla JavaScript, and Supabase PostgreSQL. No React and no SQLite. Django handles authentication and sessions; Supabase is the database provider.

## Already running the previous version?

Keep your existing `.env`, database and Git history. Apply pending migrations with `python manage.py migrate`. The `listings.0002_foodlisting_listing_valid_category` migration refuses invalid existing categories instead of silently rewriting records. If it stops, review and correct those categories before retrying.

PD2 setup history remains in **PD2_UPDATE_GUIDE.md**. Current PD3 acceptance checks and evidence gaps are in **docs/PD3-VERIFICATION.md**. Follow work branch → PR into `develop` → release PR into `main`; keep merged branches.

## Interface

Hybrid glass accents and solid form/table surfaces, black-to-blue shading, responsive Bootstrap layout and a persistent dark/light toggle. The initial theme follows the device preference. Internet access is needed for CDN assets. No React or frontend build. Advanced Django administration uses the same color palette and toggle while retaining native controls.

## Implemented behavior

- Registration requires first name, last name, username, email, contact number, location, Donor/Recipient preference and matching passwords.
- Unique usernames and emails are enforced case-insensitively in validation and PostgreSQL constraints.
- Password hashing, password strength checks, username-or-email login, session logout, CSRF and clear messages.
- Separate Donor, Recipient and Admin dashboards, with role checks on the server.
- Existing MEMBER accounts are migrated to an unset role and must choose Donor or Recipient once. Middleware prevents bypassing the choice via dashboards, profile URLs or existing sessions. Logout remains available.
- Existing Admins keep their roles. No automatic Donor/Recipient assignment takes place.
- Public registration/role-choice forms never allow ADMIN. Profile editing never changes roles or another user's information.
- Admins can promote active Donors/Recipients after confirmation. Promoted Admins can promote others. Each actual promotion records its actor in Django admin history.
- Pending and inactive accounts cannot be promoted through the role-management screen.
- Ordinary promotion does not grant Django staff/superuser permissions. The bootstrap superuser retains advanced Django administration access.

## Core feature: Food Listing Management

Donors create, read, edit and delete their own food listings through Django forms and templates, and confirm collection after a Recipient's pickup. Recipients browse currently available, unexpired food and filter by name/description, category or pickup location. Admins review all listings and modify available listings through the custom FoodLink UI, without needing Django staff access.

`FoodListing.donor` is a ForeignKey to the existing User. The server assigns ownership from the session and never accepts a donor ID from a form. Another Donor receives 404 for records they do not own. Recipients cannot create, edit or delete, even by posting directly to a URL. Pending legacy users must first choose their account role.

Required fields: name, description, category, positive whole-number quantity, unit, pickup location, availability time and expiry time. Expiry must follow availability; an available listing needs a future expiry. Scheduled, expired, reserved, completed and inactive-owner listings are hidden from the Recipient browse feed. Owners and Admins retain access to manage available listings. Dates use Asia/Manila. Only POST with CSRF changes or deletes records; deletion has a confirmation page.

Status values are Available, Reserved, and Completed / no longer available. “Scheduled” and “Expired” are derived from time. Recipients can reserve another Donor's eligible listing; each listing has at most one reservation. The Donor confirms collection after pickup, which changes the listing to Completed. Listing status changes are recorded with their actor. Reserved listings cannot be edited or deleted. Reservation cancellation, dashboards, notifications, and history browsing are outside this increment.

| Route | Purpose |
|---|---|
| `/food/` | Donor's own listings / Recipient available feed / Admin all listings |
| `/food/new/` | Donor creates a listing |
| `/food/<id>/` | Authorized detail view |
| `/food/<id>/edit/` | Owner or Admin updates an available listing |
| `/food/<id>/delete/` | Owner or Admin confirms and deletes an available listing |
| `/food/<id>/reserve/` | Recipient reserves an eligible listing (POST) |
| `/food/<id>/confirm-collection/` | Listing owner confirms pickup (POST) |

All roles reach the feature from their dashboard and the Food listings navigation link. `listings/models.py`, `forms.py`, `views.py`, `urls.py` and `templates/listings/` implement the full vertical slice. No SQLite or React is used.

## 1. Install Python on Windows

Install Python **3.14** (64-bit) from https://www.python.org/downloads/windows/ . This project uses Django 5.2 LTS, compatible with Python 3.12–3.14. Avoid preview Python releases. Enable the installer's PATH option if offered, then close and reopen VS Code and Command Prompt.

Run `py --version`. If `python` opens the Microsoft Store, use `py` or disable the Python Store shortcuts in Windows App execution aliases. Tested here on Python 3.12.

## 2. Open the project and install dependencies

Extract the ZIP first. In VS Code open the `foodlink` folder containing `manage.py`. Use a **Command Prompt** terminal (Terminal > New Terminal > select Command Prompt).

```bat
py -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

For a NEW installation, create a file named `.env` beside `manage.py` and use the structure below. Copy the generated secret into `DJANGO_SECRET_KEY`, enclosed in double quotes. For an update, preserve your existing `.env`. For PowerShell, activate using `.venv\Scripts\Activate.ps1`; if execution policy blocks it, use Command Prompt instead. Select `.venv` as the Python interpreter in VS Code.

## 3. Set up Supabase

1. Create a dedicated FoodLink project at https://supabase.com/ and retain its **database password**.
2. Open the project's SQL Editor. Paste and run the complete `supabase_setup.sql` file once. It creates a private `foodlink` schema. Do not add that schema to Data API exposed schemas.
3. Open **Connect**, choose **Session pooler**, and copy its host, port, database and username into `.env`. Use the session pooler, normally port 5432, not transaction mode on 6543. Use the actual values shown in your project, not the example placeholders.
4. Set `DB_PASSWORD` to the database password (not an anon key, service key or your Supabase account password). Keep it quoted; values are supplied separately so URL encoding is unnecessary. For a password containing a double quote, use single quotes around the value instead.
5. Keep `DB_SSLMODE=require`. Keep `DJANGO_DEBUG=True` only for local development.

Example structure (replace every placeholder):

```dotenv
DJANGO_SECRET_KEY="your-generated-secret"
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DB_NAME=postgres
DB_USER=postgres.YOUR_PROJECT_REF
DB_PASSWORD="your-database-password"
DB_HOST=your-session-pooler-host
DB_PORT=5432
DB_SSLMODE=require
```

The pooler username often includes the project reference. Copy it exactly. Your application uses a private schema so Django account/session tables are not in the default public API schema. Do not expose database credentials in templates or commit `.env`.

## 4. Create tables and the administrator

From the folder containing `manage.py`, with the virtual environment active:

```bat
python manage.py check_database
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

`check_database` must succeed before migration. Migrations are already included; you do not need `makemigrations` for initial setup.

`createsuperuser` asks for username, email, first name, last name, contact number, location and password. Password typing is hidden. It automatically creates the ADMIN role with Django administration access. Public sign-up allows only Donor or Recipient. After choosing their role, users can be promoted to Admin by an existing Admin.

Open http://127.0.0.1:8000/ . Register as a Donor or Recipient, then log in. Log out before testing the Admin account. Stop the server with Ctrl+C.

## Routes

| Page | URL | Access |
|---|---|---|
| Role dispatcher | `/` | Signed-in users |
| Register | `/accounts/register/` | Public; choose Donor or Recipient |
| Login | `/accounts/login/` | Username or email |
| Logout | `/accounts/logout/` | POST with CSRF |
| Mandatory choice | `/accounts/choose-role/` | Signed-in accounts awaiting their first choice |
| Donor dashboard | `/dashboard/donor/` | Donor only |
| Recipient dashboard | `/dashboard/recipient/` | Recipient only |
| Admin dashboard | `/dashboard/admin/` | Admin only |
| Manage roles | `/dashboard/admin/users/` | Admin only |
| Promote user | `/dashboard/admin/users/<id>/promote/` | Admin; GET confirms, POST changes |
| Own profile | `/accounts/profile/` | Selected role required |
| Edit own profile | `/accounts/profile/edit/` | Selected role required |
| Advanced administration | `/admin/` | Staff with permissions |

The old `/dashboard/member/` URL redirects through the role dispatcher for bookmark compatibility; there is no Member dashboard in the new system.

## Tests

Activate the project virtual environment. `DJANGO_SECRET_KEY` must be set in your private `.env` even for database-independent tests.

```bat
python manage.py check
python manage.py test accounts.test_without_database accounts.test_ui
```

These 30 tests do not access the database. The full suite contains **111 tests**, including the reservation workflow and concurrent duplicate-reservation checks. It covers valid/invalid input, login requirements, ownership, roles, CSRF, constraints, transactions, query efficiency and error pages. Three tests use independent PostgreSQL connections to verify row locking; SQLite skips them and is not the final verification backend.

### Full suite on isolated local PostgreSQL

Use a dedicated local test role and database, not the live Supabase connection. PostgreSQL 16.15 was used for the earlier 90-test checkpoint. The earlier PD3 baseline of 105 tests passed on local PostgreSQL 16.15 on November 29, 2026, in 19.521 seconds, with zero failures or skips.

One-time setup: open SQL Shell (psql) as your local PostgreSQL administrator and run these commands separately. `\password` prompts privately; do not put passwords in SQL files or Git.

```sql
CREATE ROLE foodlink_test LOGIN CREATEDB;
```

```text
\password foodlink_test
```

```sql
CREATE DATABASE foodlink_test_source OWNER foodlink_test;
```

If these already exist from PD3 testing, reuse them. Do not recreate or drop them. Exit psql with `\q`.

Open a new **Command Prompt** in the folder containing `manage.py`, activate `.venv`, and set temporary test settings. Replace only the password placeholder with your local test password:

```bat
.venv\Scripts\activate.bat
set "DB_HOST=127.0.0.1"
set "DB_PORT=5432"
set "DB_NAME=foodlink_test_source"
set "DB_USER=foodlink_test"
set "DB_PASSWORD=YOUR_LOCAL_TEST_PASSWORD"
set "DB_SSLMODE=disable"
python manage.py shell -c "from django.conf import settings; d=settings.DATABASES['default']; print({k:d.get(k) for k in ['HOST','PORT','NAME','USER']})"
```

Confirm the printed target is `127.0.0.1`, `foodlink_test_source`, and `foodlink_test`. Then run:

```bat
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Expected on PostgreSQL: **111 tests, OK, zero skips**. Django creates `test_foodlink_test_source`, applies migrations, runs tests and drops that temporary database. No manual migrations are needed in the source test database. If prompted to delete an existing test database, first confirm no other test run is using it.

**Close the testing terminal when finished.** Its `set` values override `.env`; a fresh terminal restores the normal Supabase configuration. Do not run the application using the testing overrides. No dependency changes were needed for PD3; install the existing `requirements.txt`.

### Focused verification

```bat
python manage.py test listings
python manage.py test accounts.test_pd3_validation
python manage.py test listings.test_pd3_release
```

These commands require the same isolated PostgreSQL settings. `listings` runs the 44 core-feature tests. The full suite also exercises registration, login/logout, profile editing, role dashboards and legacy-role migration. Mocked database-outage tests verify safe HTTP error responses; they do not claim to reproduce or fix an ISP DNS outage.

Optional theme checks: `node scripts/test_theme.cjs` (Node is not required to run FoodLink).

## Code guide

- `accounts/models.py`: user fields and role/uniqueness constraints. NULL role means mandatory setup is pending, not an extra account type.
- `accounts/forms.py`: validated registration, role choice, login and profile forms.
- `accounts/backends.py`: username-or-email authentication.
- `accounts/middleware.py`: enforces role choice for legacy accounts, including active sessions.
- `accounts/views.py`: registration, dashboards, mandatory choice, private profiles and audited promotion.
- `accounts/admin.py`: advanced Django user administration.
- `accounts/migrations/0001_initial.py`: original schema, retained for existing installations.
- `accounts/migrations/0002_donor_recipient_roles.py`: preserves accounts, resets only legacy MEMBER role to NULL, updates role choices/constraint.
- `config/settings.py`: environment settings, PostgreSQL and middleware.
- `config/urls.py`: named routes.
- `accounts/templatetags/ui.py`: Bootstrap field rendering with accessible error descriptions.
- `templates/` and `static/`: Django frontend, Bootstrap CDN includes, CSS and vanilla theme/navigation scripts.
- `templates/admin/`: themed native Django administration.
- `accounts/test_ui.py`: database-independent UI rendering tests.

## Troubleshooting

- Python not found: restart VS Code after installation and try `py --version`.
- Missing secret: create `.env` and set the generated secret.
- Tenant/user not found: copy username and host from the same Supabase Session pooler panel.
- Password authentication failed: use the database password, not an API key.
- Schema check fails: run `supabase_setup.sql` once for a NEW project only; preserve the existing schema when updating.
- Role constraint error: confirm migration 0002 is applied with `python manage.py showmigrations accounts`.
- DNS/getaddrinfo failure: run `nslookup` and Python `socket.getaddrinfo` against the exact host loaded by Django. Check another network before changing database credentials. A successful lookup proves only that attempt; do not hardcode pooler IP addresses. The observed Wi-Fi incident was investigated separately from application logic.
- Virtual environment points to an old Downloads folder: check `python -c "import sys; print(sys.executable)"`. Virtual environments should be recreated in the current project rather than copied between folders; preserve `.env` and source files.
- Forgotten account password: run `python manage.py changepassword USERNAME` against the intended app database. Enter the password only at the hidden prompt. Never proceed after password validation errors.
- Logout returns 405 in the address bar: use the Log out button; POST is required.

## Deployment scope

This is a local course-development project. Configure your own database before use. No live database credentials or automatically created accounts are included. The report lists disposable test credentials used only in an isolated verification database; the optional `create_demo_accounts` command prompts for your own test password. Internet deployment requires HTTPS, a production server, `DEBUG=False`, explicit hosts, protected secrets and login rate limiting. Do not expose the `foodlink` schema through Supabase's Data API.

Official references used for the original setup:
- https://docs.djangoproject.com/en/5.2/releases/5.2/
- https://docs.djangoproject.com/en/5.2/topics/auth/customizing/
- https://docs.djangoproject.com/en/5.2/topics/auth/default/
- https://supabase.com/docs/guides/database/connecting-to-postgres

Bootstrap reference: https://getbootstrap.com/docs/5.3/getting-started/introduction/

## PD2 report and GitHub workflow

`docs/FoodLink-Escobanas-Lance-G01-PD2.pdf` and its editable Word copy preserve every section of the supplied completion template. They are preparation drafts until real PR links, browser screenshots, your test-account verification and submission date are filled in. Read `PD2_UPDATE_GUIDE.md` before publishing the increment. Two local feature branches are included in the delivery Git bundle; no remote PRs or merges are claimed.

Main is unchanged in the delivered Git history. Push through feature PRs to develop, then a release PR into main. Keep merged feature branches. Do not submit until the final PDF and all changes are in main before your actual deadline.

## PD3 release requirements

- Merge at least three work PRs into `develop`; merge the final release PR from `develop` into `main`. Do not delete merged branches.
- Finalize the supplied hardening report only after verification. Keep all template sections and save `docs/FoodLink-Escobanas-Lance-G01-PD3.pdf` before the release merge.
- Record real PR links, the final PostgreSQL results, browser evidence and remaining issues. Do not infer screenshots or remote checks from automated tests.
- Use `DJANGO_DEBUG=False` for submission error-page verification and deployment. Production uses HTTPS; secure session/CSRF cookies are enabled when debug is off. Local development with `DJANGO_DEBUG=True` deliberately shows tracebacks and is not evidence that custom production error pages work.
- Keep `.env` ignored. Use placeholders in `.env.example`; never commit personal account or database passwords.
