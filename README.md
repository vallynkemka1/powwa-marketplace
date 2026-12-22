# POWWA Marketplace

[![Tests](https://github.com/vallynkemka1/powwa-marketplace/actions/workflows/tests.yml/badge.svg)](https://github.com/vallynkemka1/powwa-marketplace/actions/workflows/tests.yml)

*Proud of Who We Are · Buy, sell and support our community*

A marketplace for the **Proud of Who We Are** (POWWA) WhatsApp group, so members stop reposting items in the chat.

- **Members** sign up with their WhatsApp number and post items or services: cooked food, catering, cars, repairs, real estate and more.
- **Buyers** browse and search, then tap **Message seller on WhatsApp** to start a chat.
- **Reposts are blocked.** If a member posts something they already have listed, the app tells them to **bump** the existing listing back to the top.
- **Premium members** pay a monthly fee. Their items always appear first with a ⭐ Featured badge, they get unlimited listings, and they can bump daily.
- **Verified members.** Admins paste the WhatsApp group's member list, and members whose number is in the group get a ✓ Verified badge.
- **Seller reviews.** Members rate sellers 1–5 stars, one review per seller. Ratings show on every listing.
- **Admins** add or remove Premium, verify members, remove abusive reviews, and get a **daily digest** to paste into the WhatsApp group.

| Rule | Free | Premium |
|---|---|---|
| Position in the list | After Premium items | **Always first** |
| Active listings | 5 | Unlimited |
| Bump to top | Every 7 days | Every day |
| Listing expiry | 30 days, bump to renew | Same |

You can change these numbers in `app/config.py`.

## How it's built

```
frontend/app.py      Streamlit website that members use
      │  HTTP (JSON)
app/main.py          FastAPI backend: accounts, listings, rules, admin
app/services.py      Ranking, repost detection, bump cooldowns, premium
app/models.py        Database tables (SQLite by default)
tests/               API tests (pytest)
```

The interactive API docs are at http://localhost:8000/docs while the API is running.

## Run it locally (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\run.ps1
```

Then open http://localhost:8501. **The first person to sign up becomes the admin**, so sign up yourself first.

To run the two parts separately:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000
.\.venv\Scripts\python -m streamlit run frontend/app.py
```

Run the tests:

```powershell
.\.venv\Scripts\python -m pytest
```

## Settings (environment variables)

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-me` | **Must be changed in production.** Signs login tokens. |
| `SITE_NAME` | POWWA Marketplace | Name shown on the site, in the digest and the browser tab |
| `SITE_TAGLINE` | Proud of Who We Are · Buy, sell and support our community | Line under the name |
| `CURRENCY` | `$` | Currency symbol |
| `PREMIUM_PRICE` | `5 / month` | Shown on the Go Premium page |
| `PAYMENT_INSTRUCTIONS` | (pay the admin) | How members pay for Premium |
| `FRONTEND_URL` | http://localhost:8501 | Public site address used in WhatsApp links |
| `DATABASE_URL` | SQLite file `marketplace.db` | e.g. a `postgresql+psycopg://…` URL in production |
| `UPLOAD_DIR` | `uploads/` | Where listing photos are stored |
| `API_URL` (frontend) | http://localhost:8000 | Where Streamlit finds the API |
| `PUBLIC_API_URL` (frontend) | same as `API_URL` | Address browsers use to load photos |

## Paying for Premium

Payments are handled by hand for now. A member pays the admin, and the admin opens **Admin → Members & Premium** and clicks **Add Premium**, which adds 30 days by default and stacks on any time the member has left. Online payments can be added later: a Stripe or Paystack webhook would call the same `services.grant_premium()` function.

## Known limits / next steps

- Refreshing the browser logs the member out, because Streamlit keeps logins only for the browser session.
- The app has no password reset yet, so an admin would need to help a member who forgets their password.
- Before going live, set `SECRET_KEY`, use HTTPS, and back up the database and `uploads/` folder.
