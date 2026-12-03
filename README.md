# ColdChain Monitor – Intelligent Supply Chain and Cold Chain Monitoring System

**ColdChain Monitor** is a college mini-project web application for tracking temperature- and humidity-sensitive supply chain consignments. It manages suppliers, temperature-controlled warehouses, refrigerated vehicles, shipment lifecycles, simulated sensor telemetry, automated threshold violation alerts, and compliance reporting.

## Technologies Used

- **Backend:** Python 3, Flask (`>=3.0.0`)
- **Database:** SQLite (`sqlite3` with `PRAGMA foreign_keys = ON`)
- **Frontend:** HTML5, Jinja2 Templates, CSS3, Vanilla JavaScript
- **Charts:** Chart.js (`4.4.3`, bundled locally in `static/vendor/chart.umd.min.js`)
- **Testing:** Python `unittest` (`test_app.py`), Node.js syntax check (`node --check`)

## Features

- **Operations Dashboard (`/`)**: Live KPIs (Total Shipments, In-Transit, Delivered, Active Alerts, Requiring Attention) calculated from SQLite, recent shipments table, attention list, and an interactive Chart.js temperature monitoring chart.
- **Suppliers, Warehouses & Vehicles (`/suppliers`, `/warehouses`, `/vehicles`)**: Add, view, edit, and delete records with server-side validation and foreign-key delete protection.
- **Shipments & Auto Tracking IDs (`/shipments`)**: Create, edit, filter, and delete shipments with auto-generated unique tracking IDs (`CC-YYYY-NNNN`), configurable temperature/humidity limits, and immediate-attention status badges.
- **Shipment Tracking & Details (`/shipments/<id>`)**: Supports `Created`, `Dispatched`, `In Transit`, `Out for Delivery`, and `Delivered` status updates, logs every status/location change in `movement_history`, synchronizes vehicle availability, and displays dual-axis Chart.js condition history.
- **Simulated Sensor Telemetry**: Generates simulated temperature and humidity readings (`Auto`, `Normal`, `Warning`, `Critical`) stored with timestamps in SQLite (no physical IoT hardware connection).
- **Automated Alerts (`/alerts`)**: Automatically detects out-of-range temperature and humidity readings, assigns `Warning` or `Critical` severity with descriptive reasons, avoids duplicate active alerts for ongoing violations, auto-resolves alerts when readings return within limits, and supports manual resolution.
- **Reports & CSV Export (`/reports`)**: Displays delivered shipments, delayed shipments, condition violations, condition compliance percentage, and movement history, with CSV downloads (`/reports/export` and `/reports/export-movements`).

## Project Structure

```text
coldchain-monitor/
├── app.py                  # Flask application factory, routes, validation, CSV export
├── db.py                   # SQLite connection and automatic schema initialization
├── services.py             # Tracking IDs, sensor simulation, alert deduplication, status sync
├── seed.py                 # Realistic first-run sample data
├── test_app.py             # Automated backend & integration test suite
├── requirements.txt        # Python dependencies
├── README.md               # Project documentation and setup guide
├── TEST_REPORT.md          # Detailed audit and verification report
├── data/
│   └── coldchain.db        # Auto-created SQLite database on first run
├── static/
│   ├── css/style.css       # Navy, white, and light-grey UI stylesheet
│   ├── js/app.js           # Chart.js rendering and UI interactions
│   └── vendor/
│       └── chart.umd.min.js
└── templates/
    ├── base.html
    ├── dashboard.html
    ├── shipments.html
    ├── shipment_detail.html
    ├── alerts.html
    ├── suppliers.html
    ├── warehouses.html
    ├── vehicles.html
    ├── reports.html
    └── error.html
```

## Installation & Setup

1. **Navigate to the project directory:**
   ```bash
   cd coldchain-monitor
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the application:**
   ```bash
   python app.py
   ```
   *(Optional: set `COLDCHAIN_DB_PATH=/path/to/custom.db` to use a separate SQLite file instead of the default `data/coldchain.db`.)*

5. **Open in browser:**
   Visit `http://127.0.0.1:5000`

On the first run, `data/coldchain.db` is created automatically and seeded with sample suppliers, warehouses, vehicles, shipments, movement logs, sensor readings, and alerts.

## Testing Results

- **Automated Backend & Integration Suite (`.venv/bin/python -m unittest test_app.py -v`):** **14/14 tests passed** (`0.357s`) using isolated temporary SQLite databases, covering CRUD operations, form validation, tracking ID uniqueness, status/movement history, sensor simulation, temperature/humidity threshold alerts, deduplication, persistence across restarts, security checks, and CSV exports.
- **JavaScript Syntax Check (`node --check static/js/app.js`):** **Passed**.
- **Live HTTP Server Check:** All **15** routes, JSON chart endpoints, CSV exports, and static assets returned **HTTP 200** on an isolated database (`127.0.0.1:5056`).
- **Browser Automation Limitation:** Interactive Chrome DOM/canvas testing was not executed because Chrome DevTools remote debugging was unavailable in the test environment.

See [TEST_REPORT.md](TEST_REPORT.md) for the full audit, bug fixes, and verification details.
