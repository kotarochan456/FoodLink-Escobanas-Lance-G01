# PD3 verification guide

This is a verification checklist, not the final hardening report. Use the supplied report template after the checks finish. Scope: existing Food Listing Management and the four standard account features; no new feature added.

## Evidence checkpoints

| Check | Evidence and current limit |
|---|---|
| Branch 1 | User confirmed 77 tests passed on PostgreSQL 16.15 and PR merged into develop. |
| Branch 2 | User confirmed 90 tests passed with no skips, category migration applied to the app database, role browser checks completed, and PR merged. |
| Branch 3 | All 105 tests passed on local PostgreSQL 16.15 on November 29, 2026, in 19.521 seconds, with zero failures or skips. |
| GitHub | First two merges confirmed by user; PR URLs not yet recorded here. Third work PR and final release PR pending. |
| PD2 ISS-01 | Role workflows checked by user. Mobile layout verification and screenshot evidence still need recording. |
| PD2 ISS-02 | Supabase application connection and migration confirmed by user. Final PR/evidence records still need completing. |
| Network incident | Supabase hostname resolution failed intermittently on Wi-Fi; hotspot worked. DNS settings were changed and a subsequent Python lookup succeeded. Do not claim a permanent DNS repair without further observations. |

## Requirement-to-evidence map

| Requirement | Implementation / verification |
|---|---|
| Server-side validation | `listings/forms.py`, model validators, `accounts/forms.py`; empty, whitespace, oversized and invalid numeric input tests |
| Login and role checks | Login decorators, role guards and role-scoped querysets in views; direct POST tests |
| Ownership | Session-assigned donor and scoped lookup; owner-ID tampering rejected/ignored; explicit Admin moderation retained |
| CSRF and POST mutations | Middleware and template tokens; valid-token ownership tests, missing-token rejection and GET safety tests |
| ORM and escaped output | ORM filters; hostile search treated as text; every listing text field HTML-escaped |
| Error pages | Actual 404/500 responses with `DEBUG=False`, including simulated login/registration/listing database failures |
| Constraints and ForeignKey | Quantity, date order, status, category and account constraints; donor PROTECT behavior tested |
| Transactions | Atomic edit/delete and row locks; update rollback and two independent-connection lock tests |
| Repeat submissions | Redirect after successful POST; refreshing redirect does not create another listing; repeated deletion returns 404. Deliberate duplicate create POSTs are not deduplicated. |
| Query efficiency | `select_related('donor')`; owner access for list rows verified in one query |
| Standard features | Registration, username/email login, POST logout, role dashboards and own-profile editing in the complete test suite |

## Final local PostgreSQL run

Use the isolated test settings in README.md. Run `python manage.py test` and retain the result (expected 105 tests, zero skips). Also run system checks and `makemigrations --check --dry-run`. Keep actual date, Python/Django/PostgreSQL versions, failures and skips in the final report. The prior 90-test run is not a substitute for the new suite.

## Browser evidence still to capture

Use disposable demo data, not real donor information. Check desktop and a narrow mobile viewport (for example 390 px wide). Confirm readable forms/tables, usable navigation, visible messages and no inaccessible controls.

- Donor dashboard, invalid listing form, successful saved detail, edited value after refresh.
- Recipient filtered results and available detail; no edit/delete action.
- Admin moderation and Completed status.
- Delete confirmation with cancel preserving the record; confirmed removal of a disposable listing.
- Registration, login/logout and profile update.
- Custom 404 with debug off. Automated tests verify the 500 page; do not add a public crash endpoint merely to take a screenshot.

For a local public 404 preview only, in a separate terminal set `DJANGO_DEBUG=False`, then use `python manage.py runserver 127.0.0.1:8001 --insecure`. Open `/pd3-missing-page/` in a private browser window. `--insecure` serves development static assets only; never deploy it. This is not a complete authenticated HTTP deployment: production secure cookies require HTTPS. Close the preview terminal afterward. The suite checks authenticated error behavior with debug off independently.

## Before release

Record the real three work PR URLs and the final develop-to-main PR. Preserve branches. Finalize all sections of the PD3 template, including any remaining issue rather than claiming it is fixed without evidence. Save the required PDF under `docs/` and merge it into develop before the final release merge. Use only intentionally disposable test-account credentials in any public report; never personal passwords.
