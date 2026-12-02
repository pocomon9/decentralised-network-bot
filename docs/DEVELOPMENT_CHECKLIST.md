# Decentralised Network — Development Checklist

- [x] **Phase 1 — Bot Foundation**
  - [x] Inspect Python (3.12.10), Git, and environment
  - [x] Initialize `decentralised-network-bot` repository & modular folder structure
  - [x] Configure `aiogram 3.x`, `pydantic-settings`, and Supabase PostgreSQL / SQLAlchemy connection layer
  - [x] Implement `/start`, `/help`, welcome message, and 10-button Main Menu inline keyboard
  - [x] Add GitHub Actions CI workflow (`.github/workflows/ci.yml`)
  - [x] Write and pass Phase 1 automated tests (`tests/test_phase1_foundation.py`)
- [ ] **Phase 2 — Student Registration & Profiles** (Supabase schema, consent, `DN-IND-000001` IDs, duplicate prevention)
- [ ] **Phase 3 — Global College Directory & Campus Leadership Nominees** (Country -> State -> College search, worldwide college dataset, private GitHub sync, unlisted college -> `t.me/dhruv2424`)
- [ ] **Phase 4 — Referral Engine & Anti-Abuse** (3 distinct colleges, no self/reciprocal/cycle abuse, manual review)
- [ ] **Phase 5 — Community Creation & Campus Team Management** (WhatsApp/Telegram/Discord communities, 3 departments, skills)
- [ ] **Phase 6 — Guidelines, Policies & Member Safety Reporting** (Policies, consent versions, safety concern reporting)
- [ ] **Phase 7 — Central Telegram Admin Panel & Local Admin App** (`/admin`, RBAC, `@Logtst_bot` integration, local editor app)
- [ ] **Phase 8 — Opportunities, Announcements & Future Service Applications** (Hackathons, targeted broadcasts, Community Dashboard / Student Portal applications via `t.me/dhruv2424`)
- [ ] **Phase 9 — Full Integration Testing & Production Deployment**
