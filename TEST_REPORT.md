# ColdChain Monitor – End-to-End QA & Audit Test Report

**Date:** 2026-12-03  
**Project Directory:** `coldchain-monitor/`  
**Existing Demo Database (`data/coldchain.db`):** Preserved unmodified (all automated and live HTTP tests ran against isolated temporary SQLite databases).

---

## 1. Features Tested

| # | Area | Scope Verified |
|---|------|----------------|
| 1 | Supplier Registration & Management | Create, view, edit, delete, email/required validation, FK `RESTRICT` protection, missing-ID delete handling |
| 2 | Warehouse Registration & Management | Create, view, edit, delete, capacity > 0, `min_temp < max_temp`, finite float validation, FK protection |
| 3 | Vehicle Registration & Management | Create, view, edit, delete, unique `vehicle_number` enforcement, status enum check |
| 4 | Shipment Creation & Management | Create, view, edit (including vehicle status sync on reassignment), delete (`CASCADE` cleanup), date & limit validation |
| 5 | Unique Tracking ID Generation | Sequential unique `CC-YYYY-NNNN` IDs enforced by `UNIQUE` DB constraint |
| 6 | Shipment Status Updates | Lifecycle transitions (`Created` → `Dispatched` → `In Transit` → `Out for Delivery` → `Delivered`), vehicle sync |
| 7 | Movement History Recording | Automatic initial log on creation + timestamped checkpoint entries on every status/location update |
| 8 | Sensor Reading Generation | Simulated telemetry (`auto`, `normal`, `warning`, `critical`) persisted with timestamps in `sensor_readings` |
| 9 | Temperature Threshold Detection | Below-min / above-max detection, `Warning` vs `Critical` (`>= 2.5°C` deviation) severity |
| 10 | Humidity Threshold Detection | Below-min / above-max detection, `Warning` vs `Critical` (`>= 8.0%` deviation) severity |
| 11 | Alert Generation & Deduplication | Single active alert per ongoing `(shipment_id, parameter)` violation, escalation to `Critical`, auto-resolution on recovery, manual resolve |
| 12 | Reports & CSV Export | Delivered, delayed, condition violations, compliance %, movement history table, `/reports/export` and `/reports/export-movements` CSV downloads |
| 13 | Dashboard & Chart APIs | Dynamic KPI calculation from SQLite, persistence across app restarts, JSON chart endpoints (`/api/dashboard/temperature-chart`, `/api/shipments/<id>/readings`) |
| 14 | Security & Input Edge Cases | Open-redirect prevention, `NaN`/`Inf` rejection, `YYYY-MM-DD` date validation, CSV formula injection neutralization, 404 handler |

---

## 2. Test Execution Summary

### Automated Backend & Integration Suite (`test_app.py`)
Command executed: `.venv/bin/python -m unittest test_app.py -v`

- **Total Tests Executed:** 14
- **Tests Passed:** 14
- **Tests Failed:** 0
- **Execution Time:** 0.357s

Executed test cases:
1. `test_404_error_handler` — **PASS**
2. `test_alert_deduplication_and_auto_resolution` — **PASS**
3. `test_alerts_and_reports_csv_export` — **PASS**
4. `test_dashboard_and_chart_api` — **PASS**
5. `test_dynamic_dashboard_metrics_and_unique_tracking_ids` — **PASS**
6. `test_first_run_creates_db_and_seeds_data` — **PASS**
7. `test_humidity_threshold_detection_and_resolution` — **PASS**
8. `test_persistence_across_app_restart` — **PASS**
9. `test_security_and_edge_case_validations` — **PASS**
10. `test_shipment_creation_tracking_and_simulation` — **PASS**
11. `test_simulation_modes_warning_critical_and_normal` — **PASS**
12. `test_suppliers_crud_and_validation` — **PASS**
13. `test_vehicles_crud_and_validation` — **PASS**
14. `test_warehouses_crud_and_validation` — **PASS**

### Frontend & Live Server Verification
- **JavaScript Syntax Check:** `node --check static/js/app.js` — **PASS**
- **Live HTTP Endpoint Check (Isolated Temp DB on `127.0.0.1:5056`):** Verified HTTP `200 OK` across all 15 routes/assets (`/`, `/shipments`, `/shipments/1`, `/alerts`, `/suppliers`, `/warehouses`, `/vehicles`, `/reports`, `/reports/export`, `/reports/export-movements`, `/api/dashboard/temperature-chart?shipment_id=1`, `/api/shipments/1/readings`, `/static/css/style.css`, `/static/js/app.js`, `/static/vendor/chart.umd.min.js`) — **PASS**
- **Interactive Chrome Browser Subagent Test:** **NOT EXECUTED (Blocked by Environment)** — Chrome DevTools remote debugging was not active (`DevToolsActivePort` missing at `/Users/rithikeshj/Library/Application Support/Google/Chrome/DevToolsActivePort`).

---

## 3. Bugs Discovered & Fixed

| # | Severity | Issue Discovered | Fix Applied |
|---|----------|------------------|-------------|
| 1 | High | `float("nan")` / `float("inf")` bypassed `min_temp < max_temp` validation and caused `sqlite3.IntegrityError: NOT NULL constraint failed: warehouses.min_temp` (HTTP 500). | Added `_parse_finite_float()` using `math.isfinite()` in `app.py` for warehouse and shipment forms. |
| 2 | Medium | Open redirect vulnerability in `/alerts/<id>/resolve` (`next` form parameter used without validation) and incomplete `//` guard in `/shipments/<id>/simulate`. | Added `_safe_next_url()` requiring `next.startswith("/") and not next.startswith("//")`. |
| 3 | Medium | Chart JSON endpoints (`/api/dashboard/temperature-chart` and `/api/shipments/<id>/readings`) queried `ORDER BY recorded_at ASC LIMIT 20/30`, returning the oldest readings instead of the most recent readings once >20/30 readings existed. | Changed queries to `ORDER BY recorded_at DESC, id DESC LIMIT 20/30` and reversed rows chronologically in Python. |
| 4 | Medium | Shipment form accepted invalid date strings (e.g. `"not-a-date"`) because dates were only compared lexicographically. | Added strict `datetime.strptime(..., "%Y-%m-%d")` validation in `_validate_shipment_form()`. |
| 5 | Medium | Reassigning `vehicle_id` via `POST /shipments/<id>/edit` on an active shipment left the previous vehicle stuck as `On Trip` and the new vehicle as `Available`. | Synced old and new vehicle statuses in `shipment_edit()`. |
| 6 | Low | CSV exports (`/reports/export`, `/reports/export-movements`) did not sanitize leading formula characters (`=`, `+`, `@`, non-numeric `-`). | Added `_csv_cell()` sanitization while preserving numeric values such as `-20.0`. |
| 7 | Low | Deleting a non-existent supplier/warehouse/vehicle ID flashed `"deleted successfully"` instead of `"record not found"`. | Checked `cur.rowcount == 0` in delete handlers. |
| 8 | Low | Live HTTP check observed `404 /favicon.ico`, and `static/js/app.js` lacked `.catch()` handlers on Chart.js `fetch()` calls. | Added inline SVG favicon in `templates/base.html` and `!res.ok` + `.catch()` handling in `static/js/app.js`. |

---

## 4. Remaining Limitations

1. **Browser Visual / Canvas Rendering Not Executed in Chrome:** Live DOM rendering, Chart.js canvas painting, and interactive browser clicks were not verified inside Chrome because Chrome remote debugging (`DevToolsActivePort`) was unavailable in this session.
2. **No Authentication / CSRF Protection:** Suitable for a local single-user college mini-project demonstration; if deployed publicly on a network, user authentication and CSRF tokens (e.g., Flask-WTF) should be added.
3. **Simulated Telemetry Only:** Sensor readings are generated programmatically for demonstration and do not connect to physical IoT hardware.
4. **Flask Development Server:** `app.py` runs Flask's built-in development server (`debug=True` when run directly) for ease of college evaluation.

---

## 5. College Submission Readiness

- **Status:** Ready for college mini-project submission and live demonstration.
- **Verified:** All 14 automated backend/database tests pass, JS syntax is valid, all 15 live HTTP endpoints return `200 OK`, and the existing `data/coldchain.db` demonstration dataset remains intact.
- **Recommended Final Check:** Open `http://127.0.0.1:5000` manually in a desktop browser after running `.venv/bin/python app.py` to visually confirm Chart.js canvas rendering on screen prior to presentation.

