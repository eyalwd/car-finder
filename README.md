# Car Finder

A personal tool that monitors [Yad2](https://www.yad2.co.il) car listings based on your saved searches, uses Google Gemini to analyze each match, and sends you a rich email digest with recommendations.

## What it does

1. **Monitors Yad2** — Polls the Yad2 vehicles board every ~30 minutes for new car listings matching your filters
2. **Detects changes** — Tracks listings you've already seen and alerts you if a car's price drops
3. **AI analysis** — Sends each match to Google Gemini with your personal use-case description, and gets an assessment of whether the car is a good fit
4. **Email digest** — Sends a single email per cycle with all new matches, including photos, specs, price changes, and Gemini's recommendation
5. **Web UI** — A simple password-protected web page to manage your saved searches (add, edit, pause, delete)

## Prerequisites

- Python 3.11+
- A Google account with a [Gmail App Password](https://support.google.com/accounts/answer/185833)
- A [Google AI Studio](https://aistudio.google.com/app/apikey) API key for Gemini
- A server that stays on (e.g., Oracle Cloud free-tier VM)

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/car-finder.git
cd car-finder
```

### 2. Create a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and fill in your values:

```
GMAIL_ADDRESS=your-email@gmail.com
GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
GEMINI_API_KEY=your-gemini-api-key
UI_PASSWORD=choose-a-strong-password
SECRET_KEY=any-random-string-for-flask
CAR_USE_DESCRIPTION=Describe how you plan to use the car (used in Gemini prompts)
```

### 5. Initialize the database

```bash
python db.py
```

### 6. Start the web UI

```bash
python app.py
```

The UI will be available at `http://localhost:5000`. Log in with the password you set in `.env`.

### 7. Set up the scraper cron job

```bash
crontab -e
```

Add this line to run the scraper every 30 minutes:

```
*/30 * * * * cd /path/to/car-finder && /path/to/car-finder/venv/bin/python scraper.py >> logs/scraper.log 2>&1
```

## Usage

### Managing searches

Open the web UI and log in. From the dashboard you can:

- **Add a search** — Give it a name (e.g., "Toyota Corolla 2020+") and set filters: make, model, year range, price range, mileage, hand, gearbox, engine type, area, and more
- **Edit a search** — Change any filter on an existing search
- **Pause/resume a search** — Toggle the "active" switch. Paused searches are not polled
- **Delete a search** — Remove a search and stop tracking it

### Email alerts

When the scraper finds new listings or price changes, you'll receive a single email containing all matches from that cycle. Each listing includes:

- Car photo
- Key specs (year, mileage, price, owner number, gearbox, area)
- Price change info (if applicable)
- Gemini's analysis of whether the car fits your needs
- A direct link to the listing on Yad2

## Deployment on Oracle Cloud

See [ARCHITECTURE.md](ARCHITECTURE.md) for detailed deployment instructions.

Quick summary:

1. Provision an Oracle Cloud free-tier ARM instance (Ubuntu 22.04)
2. Install Python 3.11+, Nginx, and Certbot
3. Clone the repo and follow the setup steps above
4. Configure Nginx as a reverse proxy to Flask on port 5000
5. Set up Let's Encrypt for HTTPS
6. Create a systemd service for the Flask app
7. Add the scraper cron job

## Project structure

```
car-finder/
├── .env                  # Your secrets (not in git)
├── .env.example          # Template for .env
├── config.py             # App configuration
├── app.py                # Flask web UI
├── scraper.py            # Yad2 scraper (runs via cron)
├── analyzer.py           # Gemini API integration
├── emailer.py            # Gmail SMTP email sender
├── db.py                 # Database setup and helpers
├── models.py             # Data classes
├── templates/            # HTML templates
├── static/               # CSS
└── data/                 # SQLite database (auto-created)
```

## Security notes

- All secrets are stored in `.env` and never committed to git
- The web UI is password-protected with login rate limiting
- Use HTTPS in production (Nginx + Let's Encrypt)
- No secrets are exposed through UI endpoints

## License

MIT
