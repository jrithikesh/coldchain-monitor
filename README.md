# ColdChain Monitor – Intelligent Supply Chain and Cold Chain Monitoring System

A clean, minimal college mini-project web application built with **Python Flask**, **SQLite**, **HTML/CSS/Vanilla JavaScript**, and **Chart.js** for monitoring temperature-sensitive supply chain shipments.

## Features

- **Operations Dashboard**: Live KPIs (Total, In-Transit, Delivered, Active Alerts, Requiring Attention) calculated directly from SQLite, recent shipments table, attention list, and interactive Chart.js temperature monitoring.
- **Suppliers, Warehouses & Vehicles Management**: Full Create, View, Edit, and Delete operations with form validation and foreign-key protection.
- **Shipments & Auto Tracking IDs**: Create shipments linked to suppliers, destination warehouses, and vehicles with configurable temperature and humidity limits and auto-generated tracking IDs (`CC-YYYY-NNNN`).
- **Shipment Tracking & Movement History**: Supports `Created`, `Dispatched`, `In Transit`, `Out for Delivery`, and `Delivered` statuses while logging every status/location change.
- **Simulated Sensor Telemetry**: Generates simulated temperature and humidity readings stored with timestamps in SQLite (clearly modeled as simulated telemetry, with no real IoT hardware claim).
- **Automated Alerts & Deduplication**: Detects out-of-range temperature/humidity readings, classifies `Warning` vs `Critical` severity, identifies critical shipments requiring immediate attention, and avoids duplicate active alerts for ongoing violations.
- **Reports & CSV Export**: Summarizes delivered shipments, delayed deliveries, and condition compliance with filterable tables and CSV download.

## Project Structure

```text
coldchain-monitor/
├── app.py                  # Flask application factory and routes
├── db.py                   # SQLite connection and schema initialization
├── services.py             # Tracking IDs, sensor simulation, alert deduplication, status sync
├── seed.py                 # First-run realistic demonstration data
├── test_app.py             # Automated integration tests
├── requirements.txt        # Python dependencies (Flask)
├── static/
│   ├── css/style.css       # Clean navy, white, and light grey stylesheet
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

## Setup and Running

1. **Navigate to the project directory:**
   ```bash
   cd coldchain-monitor
   ```

2. **Create and activate a virtual environment (if not already created):**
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

5. **Open in browser:**
   Visit `http://127.0.0.1:5000`

On the first run, `data/coldchain.db` is created automatically and populated with sample suppliers, warehouses, vehicles, shipments, sensor readings, movement history, and alerts.

## Running Tests

```bash
.venv/bin/python -m unittest test_app.py -v
```

