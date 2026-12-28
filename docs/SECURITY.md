# Security review (Phase 10)

A review by the author of the code, with automated tests. It is not an independent audit or a
penetration test.

## What is in place

| Area | Protection |
|---|---|
| Passwords | Django's salted hashing and password validators |
| Login | 5 failed tries for one account from one address, or 30 from one address, then a 15-minute wait. Covers Django admin too |
| Forms | CSRF tokens; server-side validation; changes only by POST |
| Roles | Checked on the server for every private page |
| Ownership | Another person's event, booking, ticket or notice is "not found" |
| Booking and entry | One write transaction, so no overbooking and no double check-in |
| Uploads | JPG, PNG or WEBP by name and content, up to 2 MB, saved under random names |
| Pages | Content Security Policy (only our own scripts), no framing, no content sniffing |
| Public forms | Contact and password reset: 5 per address per hour |
| Reports | CSV cells cannot run as spreadsheet formulas |
| Secrets | Read from the environment or `.env`; nothing secret is in the code |
| Production | With `DJANGO_DEBUG=False`: HTTPS redirect, secure cookies, HSTS, errors logged, plain error pages |

## Found and fixed in this review

- No limit on repeated failed logins, on the site or in Django admin.
- An event dated in the year 1 or 9999 caused a server error.
- A picture of another type (for example TIFF) was accepted if renamed to `.jpg`.
- No Content Security Policy.
- Contact and password reset forms could be submitted without limit.
- Server errors were not logged in production, and had no friendly page.

## Dependencies

Checked with `pip-audit` in December 2026. One advisory: **Pillow 13.0.0, CVE-2026-137940**, a crash in
Pillow's `ImageMath` module. EventEase does not use `ImageMath`, and no fixed release could be installed
at the time. Run the check again and upgrade when you can:

```bash
pip install pip-audit
pip-audit -r requirements-prod.txt
```

Django 5.2 is a long-term support release. Install its security updates as they appear.

## What remains

- **Slow guessing from many addresses** is not stopped. A per-account lock would let anyone lock
  you out, so it was not added. Use long passwords, especially for administrators.
- **No two-step login.**
- **Email addresses are not verified.** Someone can sign up with another person's address.
- **Sign-up has no limit and no CAPTCHA.**
- **Uploaded pictures are public** to anyone who has their address.
- **The database is not encrypted.** Protect the server and its backups.
- **No privacy policy or account deletion page.** Check what your local law requires before collecting
  real people's details.
