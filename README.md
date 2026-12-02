# Decentralised Network — Telegram Bot

> **Independent Communities. Shared Opportunities.**  
> **Your Campus. Your Community. One Connected Network.**

Decentralised Network is an inter-college student network connecting independent student communities across colleges, universities, cities, and countries — operated through Telegram and backed by Supabase PostgreSQL + private GitHub repository sync.

---

## Current Status: Phase 1 — Bot Foundation (Complete)

Implemented in Phase 1:
- Modular Python 3.12+ / `aiogram 3.x` project structure
- Safe environment configuration (`config/settings.py` + `.env.example`)
- Supabase PostgreSQL & SQLAlchemy async connection health check (`database/connection.py`)
- `/start` welcome screen, `/help` command, and 10-button Main Menu inline keyboard (`bot/handlers/start.py`, `bot/keyboards/main_menu.py`)
- Automated tests (`tests/test_phase1_foundation.py`) and GitHub Actions CI (`.github/workflows/ci.yml`)

---

## Setup & Running Locally (Phase 1)

### 1. Create Private GitHub Repository
1. Go to GitHub and create a **private** repository named `decentralised-network-bot`.
2. Link and push your local repo:
   ```bash
   git remote add origin https://github.com/<your-username>/decentralised-network-bot.git
   git push -u origin main
   ```

### 2. Configure Environment Variables
1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Obtain credentials from:
   - **Telegram Bot Token**: `@BotFather` on Telegram (`/newbot` or existing bot token)
   - **Supabase**: Project Settings -> API (`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`) and Database -> Connection string (`DATABASE_URL`)
   - **GitHub Token**: GitHub Settings -> Developer settings -> Personal access tokens (for private data repo sync)
3. Fill `.env` locally (never commit `.env`).

### 3. Install & Run Tests
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pytest -v
```

### 4. Run Bot in Long-Polling Mode
```bash
python -m bot.main
```
