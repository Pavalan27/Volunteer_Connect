# VolunteerConnect - Live Shift Planner (Django / SRS 10)

A multi-role real-time volunteer roster and live shift coordination portal built with **Django**.  
Prevents overlapping shift assignments, race-condition overbooking on last seats, and outdated headcounts using atomic database locks and live dashboard synchronization.

---

## Features Implemented
- **Role-Based Access Control (4 Roles):** Administrator, Organizer, Zone Lead, Volunteer (plus approval gate).
- **Concurrency & Overlap Protection:** Server-side `transaction.atomic()` + `select_for_update()` + DB partial `UniqueConstraint` to block simultaneous last-seat overbooking and clashing shift times.
- **Live Command Center Dashboard:** 3-second JSON polling (`/api/live-status/`) updating seat occupancy progress bars, KPIs, announcements, and audit feed without page refresh, with automatic `DISCONNECTED / Stale Data` detection.
- **Server-Side Search & Filters:** Search by shift code/title and filter by Zone or Open/Full status with empty and 403 error states.
- **Audit History (`AuditLog`):** Logs actor, action, target, old/new state, result (`ACCEPTED`/`REJECTED`), and timestamp.

---

## Clean Environment Setup Instructions

1. **Create and activate a virtual environment (Windows PowerShell):**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```

2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and set your `SECRET_KEY`:
   ```env
   SECRET_KEY=your-random-secret-key
   DEBUG=True
   ALLOWED_HOSTS=127.0.0.1,localhost
   ```

4. **Apply database migrations:**
   ```powershell
   python manage.py migrate
   ```

5. **Load synthetic seed data:**
   ```powershell
   python manage.py seed_data
   ```

6. **Run automated tests (17 tests):**
   ```powershell
   python manage.py test
   ```

7. **Start the development server:**
   ```powershell
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000` in your browser.

---

## Demo Accounts (Synthetic Data)
Password for all demo accounts: `pass1234`

| Username | Role | Status |
| :--- | :--- | :--- |
| `org1` | Organizer | Approved |
| `lead1` | Zone Lead | Approved |
| `vol1`, `vol2` | Volunteer | Approved |
| `pending_vol` | Volunteer | Pending Approval (Tests `403` block) |
