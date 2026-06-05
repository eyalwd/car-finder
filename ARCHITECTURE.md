# Car Finder — Architecture

## Overview

A self-hosted Python application that monitors Yad2 car listings, analyzes matches using Gemini AI, and sends rich email alerts. Runs on an Oracle Cloud free-tier VM.

## System Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    Oracle Cloud VM                           │
│                                                             │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐              │
│  │  Flask    │    │ Scraper  │    │  Gemini  │              │
│  │  Web UI   │    │ (cron)   │    │ Analyzer │              │
│  │ :5000     │    │ ~30 min  │    │          │              │
│  └────┬─────┘    └────┬─────┘    └────┬─────┘              │
│       │               │               │                     │
│       ▼               ▼               ▼                     │
│  ┌─────────────────────────────────────────────┐           │
│  │              SQLite Database                 │           │
│  │  - searches (saved filter sets)              │           │
│  │  - listings (seen cars + prices)             │           │
│  │  - alerts (notification history)             │           │
│  └─────────────────────────────────────────────┘           │
│                                                             │
│                               ┌──────────┐                 │
│                               │  Email    │                 │
│                               │  Sender   │── Gmail SMTP ─▶ User
│                               │          │                  │
│                               └──────────┘                 │
│                                                             │
│  ┌──────────┐                                               │
│  │  Nginx   │◀── HTTPS (Let's Encrypt)                     │
│  │  Reverse │                                               │
│  │  Proxy   │                                               │
│  └──────────┘                                               │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. Scraper (`scraper.py`)

- Triggered by cron every ~30 minutes with ±5 minute random jitter
- Loads all **active** saved searches from the database
- For each search, builds a Yad2 URL from the stored filters
- Fetches results using `requests` with rotating user-agent headers
- Fallback: Playwright headless browser if Yad2 blocks plain HTTP
- Deduplication logic:
  - **New listing** (yad2_id not in DB) → save, flag for analysis
  - **Price changed** (yad2_id exists, price differs) → update, flag for analysis
  - **No change** → update `last_checked_at`, skip
- After processing all searches, batches all flagged listings into a single pipeline: analyze with Gemini, then send one consolidated email

### 2. Gemini Analyzer (`analyzer.py`)

- Accepts a listing's structured data (make, model, year, price, mileage, description, etc.)
- Constructs a prompt containing:
  - Car details as structured data
  - User's personal use-case description (configured in `.env` or a config file)
  - Instructions to assess whether the car is a good fit and a good deal
- Calls Google Gemini API, returns the assessment text
- Handles rate limiting and retries with exponential backoff

### 3. Email Sender (`emailer.py`)

- Collects all flagged listings from a single scraper cycle
- Builds one consolidated rich HTML email containing all matches
- Each listing section includes:
  - Car photo (if available from Yad2)
  - Key specs: year, mileage, price, hand (owner number), gearbox, engine type, area
  - Price change indicator when applicable (e.g., "Price dropped 8,000 NIS — was 95,000 NIS")
  - Gemini's analysis and recommendation
  - Direct link to the Yad2 listing
- Sends via Gmail SMTP using an app password

### 4. Web UI (`app.py` + `templates/`)

- Flask application serving a simple HTML interface
- Password-protected with rate-limited login (5 failed attempts → 15 min lockout)
- Features:
  - List all saved searches with their active/paused status
  - Add a new search with filter configuration
  - Edit existing search filters
  - Delete a search
  - Toggle search active/paused
  - View recent alert history
- Served behind Nginx reverse proxy with HTTPS (Let's Encrypt)

### 5. Database — SQLite

File-based, zero-config. Three tables:

#### `searches`

| Column       | Type     | Description                                         |
|-------------|----------|-----------------------------------------------------|
| id          | INTEGER  | Primary key                                         |
| name        | TEXT     | Display name (e.g., "Toyota Corolla 2020+")         |
| filters     | JSON     | Filter set (make, model, year_from, year_to, etc.)  |
| active      | BOOLEAN  | Whether this search is currently being polled        |
| created_at  | DATETIME | When the search was created                         |
| updated_at  | DATETIME | Last modification time                              |

#### `listings`

| Column          | Type     | Description                                    |
|----------------|----------|------------------------------------------------|
| id             | INTEGER  | Primary key                                    |
| yad2_id        | TEXT     | Unique listing identifier from Yad2            |
| search_id      | INTEGER  | FK to searches table                           |
| data           | JSON     | Full listing details as scraped                |
| price          | INTEGER  | Current price in NIS (for change detection)    |
| first_seen_at  | DATETIME | When the listing was first scraped             |
| last_checked_at| DATETIME | Last time this listing appeared in results     |

#### `alerts`

| Column          | Type     | Description                                    |
|----------------|----------|------------------------------------------------|
| id             | INTEGER  | Primary key                                    |
| listing_id     | INTEGER  | FK to listings table                           |
| alert_type     | TEXT     | "new" or "price_change"                        |
| price_before   | INTEGER  | Previous price (null if alert_type is "new")   |
| price_after    | INTEGER  | Current price                                  |
| gemini_analysis| TEXT     | Gemini's response text                         |
| sent_at        | DATETIME | When the alert email was sent                  |
| email_sent     | BOOLEAN  | Whether the email was successfully delivered   |

## Supported Yad2 Filters

All filters available on the Yad2 vehicles board:

- Make (manufacturer)
- Model
- Sub-model / trim
- Year range (from–to)
- Price range (from–to)
- Mileage range (from–to)
- Hand (owner number: 1st, 2nd, 3rd+)
- Gearbox (automatic / manual)
- Engine type (petrol, diesel, hybrid, electric, plug-in hybrid)
- Area / city
- Color
- Number of doors
- Engine volume (cc)
- Test (yearly inspection) validity

## Data Flow — Single Scraper Cycle

```
Cron triggers scraper.py (with random jitter)
        │
        ▼
Load all active searches from DB
        │
        ▼
For each active search:
    Build Yad2 search URL from filters
    Fetch results (HTTP → fallback to Playwright)
        │
        ▼
    For each listing in results:
    ┌─ Known listing, same price?       → update last_checked_at, skip
    ├─ Known listing, different price?   → update price, flag as "price_change"
    └─ New listing?                      → insert into DB, flag as "new"
        │
        ▼
Collect all flagged listings from this cycle
        │
        ▼
For each flagged listing:
    Send to Gemini API → receive analysis
        │
        ▼
Build one consolidated HTML email with all results
Send via Gmail SMTP
        │
        ▼
Record alerts in DB
```

## Deployment

- **VM:** Oracle Cloud free-tier ARM (Ampere A1)
- **OS:** Ubuntu 22.04 LTS
- **Python:** 3.11+
- **Scraper scheduling:** System cron job
- **Web UI process:** Managed by systemd
- **Reverse proxy:** Nginx with Let's Encrypt TLS certificate
- **Firewall:** Oracle Cloud security list — ports 80, 443, 22 only

## File Structure

```
car-finder/
├── .env                  # Secrets — not committed to git
├── .env.example          # Template showing required variables
├── .gitignore
├── requirements.txt
├── ARCHITECTURE.md       # This file
├── README.md             # User-facing setup and usage guide
├── config.py             # Loads .env, exposes app settings
├── app.py                # Flask web UI entry point
├── scraper.py            # Yad2 scraper, triggered by cron
├── analyzer.py           # Gemini API integration
├── emailer.py            # Gmail SMTP sender
├── db.py                 # SQLite schema, connection, helpers
├── models.py             # Data classes / type definitions
├── templates/
│   ├── login.html
│   ├── dashboard.html    # List / add / edit / delete searches
│   └── email.html        # HTML email template (Jinja2)
├── static/
│   └── style.css
└── data/
    └── car_finder.db     # SQLite database file (auto-created)
```

## Security

- All secrets stored in `.env`, loaded via environment variables
- UI password hashed, never stored in plain text
- Login rate limiting: 5 failed attempts → 15 minute lockout
- All user input validated and sanitized before database insertion
- HTTPS enforced via Nginx + Let's Encrypt
- No secrets or API responses exposed through UI endpoints
