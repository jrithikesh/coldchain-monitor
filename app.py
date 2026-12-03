import csv
import io
import math
import os
import re
import sqlite3
from datetime import date, datetime
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from db import current_timestamp, get_db_connection, init_db
from seed import seed_sample_data
from services import (
    SHIPMENT_STATUSES,
    VEHICLE_STATUSES,
    generate_tracking_id,
    simulate_reading_for_shipment,
    update_shipment_status,
)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _parse_finite_float(raw_value: str) -> float:
    """Parse float and reject NaN/Infinity values."""
    val = float(raw_value)
    if not math.isfinite(val):
        raise ValueError("Value must be a finite number.")
    return val


def _safe_next_url(next_url: str | None, fallback: str) -> str:
    """Allow only local relative paths to prevent open redirects."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return fallback


def _csv_cell(value):
    """Neutralize spreadsheet formula prefixes on text cells without altering numbers."""
    if isinstance(value, str) and value:
        if value[0] in ("=", "+", "@", "\t", "\r"):
            return "'" + value
        if value[0] == "-":
            try:
                float(value)
            except ValueError:
                return "'" + value
    return value


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get(
        "FLASK_SECRET_KEY", "coldchain-monitor-college-project-key"
    )
    app.config["DB_PATH"] = db_path

    # Automatically initialize tables and seed demo data on first run
    init_db(db_path)
    seed_sample_data(db_path)

    def db_conn() -> sqlite3.Connection:
        return get_db_connection(app.config.get("DB_PATH"))

    def get_active_alert_count() -> int:
        conn = db_conn()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'Active'"
            ).fetchone()
            return row["cnt"]
        finally:
            conn.close()

    @app.context_processor
    def inject_globals():
        return {
            "active_alert_badge": get_active_alert_count(),
            "today_iso": date.today().strftime("%Y-%m-%d"),
            "shipment_statuses": SHIPMENT_STATUSES,
            "vehicle_statuses": VEHICLE_STATUSES,
        }

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @app.route("/")
    def dashboard():
        conn = db_conn()
        today = date.today().strftime("%Y-%m-%d")
        try:
            stats = {
                "total_shipments": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM shipments"
                ).fetchone()["cnt"],
                "in_transit_shipments": conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM shipments
                    WHERE status IN ('Dispatched', 'In Transit', 'Out for Delivery')
                    """
                ).fetchone()["cnt"],
                "strict_in_transit": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM shipments WHERE status = 'In Transit'"
                ).fetchone()["cnt"],
                "delivered_shipments": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM shipments WHERE status = 'Delivered'"
                ).fetchone()["cnt"],
                "active_alerts": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'Active'"
                ).fetchone()["cnt"],
                "attention_shipments": conn.execute(
                    """
                    SELECT COUNT(DISTINCT s.id) AS cnt
                    FROM shipments s
                    LEFT JOIN alerts a ON a.shipment_id = s.id AND a.status = 'Active'
                    WHERE a.id IS NOT NULL
                       OR (s.status != 'Delivered' AND s.expected_delivery_date < ?)
                    """,
                    (today,),
                ).fetchone()["cnt"],
            }

            recent_shipments = conn.execute(
                """
                SELECT s.*,
                       sup.name AS supplier_name,
                       w.name AS warehouse_name,
                       v.vehicle_number,
                       (
                           SELECT sr.temperature FROM sensor_readings sr
                           WHERE sr.shipment_id = s.id
                           ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                       ) AS latest_temp,
                       (
                           SELECT sr.humidity FROM sensor_readings sr
                           WHERE sr.shipment_id = s.id
                           ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                       ) AS latest_humidity,
                       (
                           SELECT COUNT(*) FROM alerts a
                           WHERE a.shipment_id = s.id AND a.status = 'Active'
                       ) AS active_alert_count,
                       (
                           SELECT COUNT(*) FROM alerts a
                           WHERE a.shipment_id = s.id AND a.status = 'Active' AND a.severity = 'Critical'
                       ) AS critical_alert_count
                FROM shipments s
                JOIN suppliers sup ON sup.id = s.supplier_id
                JOIN warehouses w ON w.id = s.warehouse_id
                JOIN vehicles v ON v.id = s.vehicle_id
                ORDER BY s.created_at DESC, s.id DESC
                LIMIT 6
                """
            ).fetchall()

            attention_list = conn.execute(
                """
                SELECT s.id, s.tracking_id, s.product_name, s.status,
                       s.expected_delivery_date, s.min_temp, s.max_temp,
                       s.current_location,
                       (
                           SELECT sr.temperature FROM sensor_readings sr
                           WHERE sr.shipment_id = s.id
                           ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                       ) AS latest_temp,
                       MAX(CASE WHEN a.status = 'Active' AND a.severity = 'Critical' THEN 1 ELSE 0 END) AS has_critical,
                       COUNT(CASE WHEN a.status = 'Active' THEN 1 END) AS active_alerts
                FROM shipments s
                LEFT JOIN alerts a ON a.shipment_id = s.id AND a.status = 'Active'
                GROUP BY s.id
                HAVING active_alerts > 0
                    OR (s.status != 'Delivered' AND s.expected_delivery_date < ?)
                ORDER BY has_critical DESC, active_alerts DESC, s.expected_delivery_date ASC
                """,
                (today,),
            ).fetchall()

            chart_shipments = conn.execute(
                """
                SELECT id, tracking_id, product_name, min_temp, max_temp, status
                FROM shipments
                ORDER BY id ASC
                """
            ).fetchall()

            selected_shipment_id = request.args.get("chart_shipment_id", type=int)
            if not selected_shipment_id and chart_shipments:
                # Default to first shipment with active/in-transit data
                selected_shipment_id = chart_shipments[0]["id"]

            return render_template(
                "dashboard.html",
                stats=stats,
                recent_shipments=recent_shipments,
                attention_list=attention_list,
                chart_shipments=chart_shipments,
                selected_shipment_id=selected_shipment_id,
                today=today,
            )
        finally:
            conn.close()

    @app.route("/api/dashboard/temperature-chart")
    def api_dashboard_temperature_chart():
        shipment_id = request.args.get("shipment_id", type=int)
        conn = db_conn()
        try:
            if not shipment_id:
                first_row = conn.execute(
                    "SELECT id FROM shipments ORDER BY id ASC LIMIT 1"
                ).fetchone()
                shipment_id = first_row["id"] if first_row else None

            if not shipment_id:
                return jsonify({"error": "No shipments available"}), 404

            shipment = conn.execute(
                "SELECT id, tracking_id, product_name, min_temp, max_temp FROM shipments WHERE id = ?",
                (shipment_id,),
            ).fetchone()
            if not shipment:
                return jsonify({"error": "Shipment not found"}), 404

            rows = conn.execute(
                """
                SELECT temperature, humidity, recorded_at
                FROM sensor_readings
                WHERE shipment_id = ?
                ORDER BY recorded_at DESC, id DESC
                LIMIT 20
                """,
                (shipment_id,),
            ).fetchall()
            rows = list(reversed(rows))

            return jsonify(
                {
                    "mode": "single",
                    "label": f"{shipment['tracking_id']} - {shipment['product_name']}",
                    "min_temp": shipment["min_temp"],
                    "max_temp": shipment["max_temp"],
                    "labels": [r["recorded_at"][5:16] for r in rows],
                    "temperatures": [r["temperature"] for r in rows],
                    "humidities": [r["humidity"] for r in rows],
                }
            )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Suppliers CRUD
    # ------------------------------------------------------------------
    @app.route("/suppliers")
    def suppliers_list():
        conn = db_conn()
        try:
            suppliers = conn.execute(
                """
                SELECT sup.*,
                       (SELECT COUNT(*) FROM shipments s WHERE s.supplier_id = sup.id) AS shipment_count
                FROM suppliers sup
                ORDER BY sup.id DESC
                """
            ).fetchall()
            edit_id = request.args.get("edit", type=int)
            edit_supplier = None
            if edit_id:
                edit_supplier = conn.execute(
                    "SELECT * FROM suppliers WHERE id = ?", (edit_id,)
                ).fetchone()
            return render_template(
                "suppliers.html", suppliers=suppliers, edit_supplier=edit_supplier
            )
        finally:
            conn.close()

    def _validate_supplier_form(form) -> tuple[dict | None, str | None]:
        name = form.get("name", "").strip()
        contact_person = form.get("contact_person", "").strip()
        phone = form.get("phone", "").strip()
        email = form.get("email", "").strip()
        city = form.get("city", "").strip()
        address = form.get("address", "").strip()

        if not all([name, contact_person, phone, email, city]):
            return None, "Please fill in all required supplier fields."
        if not EMAIL_REGEX.match(email):
            return None, "Please enter a valid email address."
        return {
            "name": name,
            "contact_person": contact_person,
            "phone": phone,
            "email": email,
            "city": city,
            "address": address,
        }, None

    @app.route("/suppliers/add", methods=["POST"])
    def supplier_add():
        data, error = _validate_supplier_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("suppliers_list"))

        conn = db_conn()
        try:
            conn.execute(
                """
                INSERT INTO suppliers (name, contact_person, phone, email, city, address, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data["contact_person"],
                    data["phone"],
                    data["email"],
                    data["city"],
                    data["address"],
                    current_timestamp(),
                ),
            )
            conn.commit()
            flash(f"Supplier '{data['name']}' added successfully.", "success")
        finally:
            conn.close()
        return redirect(url_for("suppliers_list"))

    @app.route("/suppliers/<int:supplier_id>/edit", methods=["POST"])
    def supplier_edit(supplier_id: int):
        data, error = _validate_supplier_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("suppliers_list", edit=supplier_id))

        conn = db_conn()
        try:
            cur = conn.execute(
                """
                UPDATE suppliers
                SET name = ?, contact_person = ?, phone = ?, email = ?, city = ?, address = ?
                WHERE id = ?
                """,
                (
                    data["name"],
                    data["contact_person"],
                    data["phone"],
                    data["email"],
                    data["city"],
                    data["address"],
                    supplier_id,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                flash("Supplier record not found.", "danger")
            else:
                flash(f"Supplier '{data['name']}' updated successfully.", "success")
        finally:
            conn.close()
        return redirect(url_for("suppliers_list"))

    @app.route("/suppliers/<int:supplier_id>/delete", methods=["POST"])
    def supplier_delete(supplier_id: int):
        conn = db_conn()
        try:
            cur = conn.execute("DELETE FROM suppliers WHERE id = ?", (supplier_id,))
            conn.commit()
            if cur.rowcount == 0:
                flash("Supplier record not found.", "danger")
            else:
                flash("Supplier deleted successfully.", "success")
        except sqlite3.IntegrityError:
            flash(
                "Cannot delete this supplier because it is linked to existing shipments.",
                "danger",
            )
        finally:
            conn.close()
        return redirect(url_for("suppliers_list"))

    # ------------------------------------------------------------------
    # Warehouses CRUD
    # ------------------------------------------------------------------
    @app.route("/warehouses")
    def warehouses_list():
        conn = db_conn()
        try:
            warehouses = conn.execute(
                """
                SELECT w.*,
                       (SELECT COUNT(*) FROM shipments s WHERE s.warehouse_id = w.id) AS shipment_count
                FROM warehouses w
                ORDER BY w.id DESC
                """
            ).fetchall()
            edit_id = request.args.get("edit", type=int)
            edit_warehouse = None
            if edit_id:
                edit_warehouse = conn.execute(
                    "SELECT * FROM warehouses WHERE id = ?", (edit_id,)
                ).fetchone()
            return render_template(
                "warehouses.html", warehouses=warehouses, edit_warehouse=edit_warehouse
            )
        finally:
            conn.close()

    def _validate_warehouse_form(form) -> tuple[dict | None, str | None]:
        name = form.get("name", "").strip()
        location = form.get("location", "").strip()
        manager_name = form.get("manager_name", "").strip()
        phone = form.get("phone", "").strip()

        if not all([name, location, manager_name]):
            return None, "Please fill in all required warehouse fields."
        try:
            capacity_units = int(form.get("capacity_units", ""))
            min_temp = _parse_finite_float(form.get("min_temp", ""))
            max_temp = _parse_finite_float(form.get("max_temp", ""))
        except ValueError:
            return None, "Capacity and temperature limits must be valid numbers."

        if capacity_units <= 0:
            return None, "Warehouse capacity must be greater than zero."
        if min_temp >= max_temp:
            return None, "Minimum temperature must be lower than maximum temperature."

        return {
            "name": name,
            "location": location,
            "capacity_units": capacity_units,
            "min_temp": min_temp,
            "max_temp": max_temp,
            "manager_name": manager_name,
            "phone": phone,
        }, None

    @app.route("/warehouses/add", methods=["POST"])
    def warehouse_add():
        data, error = _validate_warehouse_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("warehouses_list"))

        conn = db_conn()
        try:
            conn.execute(
                """
                INSERT INTO warehouses (
                    name, location, capacity_units, min_temp, max_temp, manager_name, phone, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data["location"],
                    data["capacity_units"],
                    data["min_temp"],
                    data["max_temp"],
                    data["manager_name"],
                    data["phone"],
                    current_timestamp(),
                ),
            )
            conn.commit()
            flash(f"Warehouse '{data['name']}' added successfully.", "success")
        finally:
            conn.close()
        return redirect(url_for("warehouses_list"))

    @app.route("/warehouses/<int:warehouse_id>/edit", methods=["POST"])
    def warehouse_edit(warehouse_id: int):
        data, error = _validate_warehouse_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("warehouses_list", edit=warehouse_id))

        conn = db_conn()
        try:
            cur = conn.execute(
                """
                UPDATE warehouses
                SET name = ?, location = ?, capacity_units = ?, min_temp = ?, max_temp = ?,
                    manager_name = ?, phone = ?
                WHERE id = ?
                """,
                (
                    data["name"],
                    data["location"],
                    data["capacity_units"],
                    data["min_temp"],
                    data["max_temp"],
                    data["manager_name"],
                    data["phone"],
                    warehouse_id,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                flash("Warehouse record not found.", "danger")
            else:
                flash(f"Warehouse '{data['name']}' updated successfully.", "success")
        finally:
            conn.close()
        return redirect(url_for("warehouses_list"))

    @app.route("/warehouses/<int:warehouse_id>/delete", methods=["POST"])
    def warehouse_delete(warehouse_id: int):
        conn = db_conn()
        try:
            cur = conn.execute("DELETE FROM warehouses WHERE id = ?", (warehouse_id,))
            conn.commit()
            if cur.rowcount == 0:
                flash("Warehouse record not found.", "danger")
            else:
                flash("Warehouse deleted successfully.", "success")
        except sqlite3.IntegrityError:
            flash(
                "Cannot delete this warehouse because it is assigned to existing shipments.",
                "danger",
            )
        finally:
            conn.close()
        return redirect(url_for("warehouses_list"))

    # ------------------------------------------------------------------
    # Vehicles CRUD
    # ------------------------------------------------------------------
    @app.route("/vehicles")
    def vehicles_list():
        conn = db_conn()
        try:
            vehicles = conn.execute(
                """
                SELECT v.*,
                       (SELECT COUNT(*) FROM shipments s WHERE s.vehicle_id = v.id) AS shipment_count
                FROM vehicles v
                ORDER BY v.id DESC
                """
            ).fetchall()
            edit_id = request.args.get("edit", type=int)
            edit_vehicle = None
            if edit_id:
                edit_vehicle = conn.execute(
                    "SELECT * FROM vehicles WHERE id = ?", (edit_id,)
                ).fetchone()
            return render_template(
                "vehicles.html", vehicles=vehicles, edit_vehicle=edit_vehicle
            )
        finally:
            conn.close()

    def _validate_vehicle_form(form) -> tuple[dict | None, str | None]:
        vehicle_number = form.get("vehicle_number", "").strip().upper()
        driver_name = form.get("driver_name", "").strip()
        driver_phone = form.get("driver_phone", "").strip()
        vehicle_type = form.get("vehicle_type", "").strip()
        cooling_capacity = form.get("cooling_capacity", "").strip()
        status = form.get("status", "Available").strip()

        if not all(
            [vehicle_number, driver_name, driver_phone, vehicle_type, cooling_capacity]
        ):
            return None, "Please fill in all required vehicle fields."
        if status not in VEHICLE_STATUSES:
            return None, "Invalid vehicle status selected."

        return {
            "vehicle_number": vehicle_number,
            "driver_name": driver_name,
            "driver_phone": driver_phone,
            "vehicle_type": vehicle_type,
            "cooling_capacity": cooling_capacity,
            "status": status,
        }, None

    @app.route("/vehicles/add", methods=["POST"])
    def vehicle_add():
        data, error = _validate_vehicle_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("vehicles_list"))

        conn = db_conn()
        try:
            conn.execute(
                """
                INSERT INTO vehicles (
                    vehicle_number, driver_name, driver_phone, vehicle_type,
                    cooling_capacity, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["vehicle_number"],
                    data["driver_name"],
                    data["driver_phone"],
                    data["vehicle_type"],
                    data["cooling_capacity"],
                    data["status"],
                    current_timestamp(),
                ),
            )
            conn.commit()
            flash(f"Vehicle '{data['vehicle_number']}' added successfully.", "success")
        except sqlite3.IntegrityError:
            flash(
                f"Vehicle number '{data['vehicle_number']}' already exists.",
                "danger",
            )
        finally:
            conn.close()
        return redirect(url_for("vehicles_list"))

    @app.route("/vehicles/<int:vehicle_id>/edit", methods=["POST"])
    def vehicle_edit(vehicle_id: int):
        data, error = _validate_vehicle_form(request.form)
        if error:
            flash(error, "danger")
            return redirect(url_for("vehicles_list", edit=vehicle_id))

        conn = db_conn()
        try:
            cur = conn.execute(
                """
                UPDATE vehicles
                SET vehicle_number = ?, driver_name = ?, driver_phone = ?,
                    vehicle_type = ?, cooling_capacity = ?, status = ?
                WHERE id = ?
                """,
                (
                    data["vehicle_number"],
                    data["driver_name"],
                    data["driver_phone"],
                    data["vehicle_type"],
                    data["cooling_capacity"],
                    data["status"],
                    vehicle_id,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                flash("Vehicle record not found.", "danger")
            else:
                flash(
                    f"Vehicle '{data['vehicle_number']}' updated successfully.",
                    "success",
                )
        except sqlite3.IntegrityError:
            flash(
                f"Vehicle number '{data['vehicle_number']}' is already in use.",
                "danger",
            )
        finally:
            conn.close()
        return redirect(url_for("vehicles_list"))

    @app.route("/vehicles/<int:vehicle_id>/delete", methods=["POST"])
    def vehicle_delete(vehicle_id: int):
        conn = db_conn()
        try:
            cur = conn.execute("DELETE FROM vehicles WHERE id = ?", (vehicle_id,))
            conn.commit()
            if cur.rowcount == 0:
                flash("Vehicle record not found.", "danger")
            else:
                flash("Vehicle deleted successfully.", "success")
        except sqlite3.IntegrityError:
            flash(
                "Cannot delete this vehicle because it is assigned to existing shipments.",
                "danger",
            )
        finally:
            conn.close()
        return redirect(url_for("vehicles_list"))

    # ------------------------------------------------------------------
    # Shipments & Tracking
    # ------------------------------------------------------------------
    @app.route("/shipments")
    def shipments_list():
        status_filter = request.args.get("status", "All").strip()
        today = date.today().strftime("%Y-%m-%d")
        conn = db_conn()
        try:
            base_query = """
                SELECT s.*,
                       sup.name AS supplier_name,
                       w.name AS warehouse_name,
                       v.vehicle_number,
                       (
                           SELECT sr.temperature FROM sensor_readings sr
                           WHERE sr.shipment_id = s.id
                           ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                       ) AS latest_temp,
                       (
                           SELECT sr.humidity FROM sensor_readings sr
                           WHERE sr.shipment_id = s.id
                           ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                       ) AS latest_humidity,
                       (
                           SELECT COUNT(*) FROM alerts a
                           WHERE a.shipment_id = s.id AND a.status = 'Active'
                       ) AS active_alert_count,
                       (
                           SELECT COUNT(*) FROM alerts a
                           WHERE a.shipment_id = s.id AND a.status = 'Active' AND a.severity = 'Critical'
                       ) AS critical_alert_count
                FROM shipments s
                JOIN suppliers sup ON sup.id = s.supplier_id
                JOIN warehouses w ON w.id = s.warehouse_id
                JOIN vehicles v ON v.id = s.vehicle_id
            """
            params: tuple = ()
            if status_filter in SHIPMENT_STATUSES:
                base_query += " WHERE s.status = ?"
                params = (status_filter,)
            elif status_filter == "Attention":
                base_query += """
                    WHERE EXISTS (
                        SELECT 1 FROM alerts a WHERE a.shipment_id = s.id AND a.status = 'Active'
                    ) OR (s.status != 'Delivered' AND s.expected_delivery_date < ?)
                """
                params = (today,)

            base_query += " ORDER BY s.id DESC"
            shipments = conn.execute(base_query, params).fetchall()

            suppliers = conn.execute(
                "SELECT id, name, city FROM suppliers ORDER BY name ASC"
            ).fetchall()
            warehouses = conn.execute(
                "SELECT id, name, location, min_temp, max_temp FROM warehouses ORDER BY name ASC"
            ).fetchall()
            vehicles = conn.execute(
                "SELECT id, vehicle_number, vehicle_type, status FROM vehicles ORDER BY vehicle_number ASC"
            ).fetchall()

            edit_id = request.args.get("edit", type=int)
            edit_shipment = None
            if edit_id:
                edit_shipment = conn.execute(
                    "SELECT * FROM shipments WHERE id = ?", (edit_id,)
                ).fetchone()

            return render_template(
                "shipments.html",
                shipments=shipments,
                suppliers=suppliers,
                warehouses=warehouses,
                vehicles=vehicles,
                edit_shipment=edit_shipment,
                status_filter=status_filter,
                today=today,
            )
        finally:
            conn.close()

    def _validate_shipment_form(form, conn, editing_vehicle_id: int | None = None) -> tuple[dict | None, str | None]:
        product_name = form.get("product_name", "").strip()
        unit = form.get("unit", "Units").strip() or "Units"
        dispatch_date = form.get("dispatch_date", "").strip()
        expected_delivery_date = form.get("expected_delivery_date", "").strip()
        current_location = form.get("current_location", "").strip()
        notes = form.get("notes", "").strip()

        try:
            supplier_id = int(form.get("supplier_id", ""))
            warehouse_id = int(form.get("warehouse_id", ""))
            vehicle_id = int(form.get("vehicle_id", ""))
            quantity = int(form.get("quantity", ""))
            min_temp = _parse_finite_float(form.get("min_temp", ""))
            max_temp = _parse_finite_float(form.get("max_temp", ""))
            min_humidity = _parse_finite_float(form.get("min_humidity", ""))
            max_humidity = _parse_finite_float(form.get("max_humidity", ""))
        except ValueError:
            return None, "Please provide valid numeric values for quantity and limits."

        if not all([product_name, dispatch_date, expected_delivery_date]):
            return None, "Product name and dispatch/expected delivery dates are required."
        try:
            datetime.strptime(dispatch_date, "%Y-%m-%d")
            datetime.strptime(expected_delivery_date, "%Y-%m-%d")
        except ValueError:
            return None, "Dates must be valid in YYYY-MM-DD format."
        if quantity <= 0:
            return None, "Quantity must be greater than zero."
        if expected_delivery_date < dispatch_date:
            return None, "Expected delivery date cannot be earlier than dispatch date."
        if min_temp >= max_temp:
            return None, "Minimum temperature must be less than maximum temperature."
        if min_humidity < 0 or max_humidity > 100 or min_humidity >= max_humidity:
            return None, "Humidity limits must be between 0% and 100% with minimum < maximum."

        supplier = conn.execute(
            "SELECT id, name, city FROM suppliers WHERE id = ?", (supplier_id,)
        ).fetchone()
        warehouse = conn.execute(
            "SELECT id FROM warehouses WHERE id = ?", (warehouse_id,)
        ).fetchone()
        vehicle = conn.execute(
            "SELECT id, status FROM vehicles WHERE id = ?", (vehicle_id,)
        ).fetchone()
        if not (supplier and warehouse and vehicle):
            return None, "Selected supplier, warehouse, or vehicle does not exist."
        if vehicle["status"] == "Maintenance" and vehicle_id != editing_vehicle_id:
            return None, "Selected vehicle is currently under maintenance. Choose another vehicle."

        return {
            "supplier": supplier,
            "supplier_id": supplier_id,
            "warehouse_id": warehouse_id,
            "vehicle_id": vehicle_id,
            "product_name": product_name,
            "quantity": quantity,
            "unit": unit,
            "dispatch_date": dispatch_date,
            "expected_delivery_date": expected_delivery_date,
            "current_location": current_location,
            "notes": notes,
            "min_temp": min_temp,
            "max_temp": max_temp,
            "min_humidity": min_humidity,
            "max_humidity": max_humidity,
        }, None

    @app.route("/shipments/add", methods=["POST"])
    def shipment_add():
        conn = db_conn()
        try:
            data, error = _validate_shipment_form(request.form, conn)
            if error:
                flash(error, "danger")
                return redirect(url_for("shipments_list"))

            supplier = data["supplier"]
            tracking_id = generate_tracking_id(conn)
            start_location = data["current_location"] or f"{supplier['name']}, {supplier['city']}"
            now_ts = current_timestamp()

            cursor = conn.execute(
                """
                INSERT INTO shipments (
                    tracking_id, supplier_id, warehouse_id, vehicle_id,
                    product_name, quantity, unit, dispatch_date,
                    expected_delivery_date, actual_delivery_date,
                    min_temp, max_temp, min_humidity, max_humidity,
                    status, current_location, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'Created', ?, ?, ?)
                """,
                (
                    tracking_id,
                    data["supplier_id"],
                    data["warehouse_id"],
                    data["vehicle_id"],
                    data["product_name"],
                    data["quantity"],
                    data["unit"],
                    data["dispatch_date"],
                    data["expected_delivery_date"],
                    data["min_temp"],
                    data["max_temp"],
                    data["min_humidity"],
                    data["max_humidity"],
                    start_location,
                    data["notes"],
                    now_ts,
                ),
            )
            shipment_id = cursor.lastrowid

            conn.execute(
                """
                INSERT INTO movement_history (shipment_id, status, location, remarks, recorded_at)
                VALUES (?, 'Created', ?, ?, ?)
                """,
                (shipment_id, start_location, "Shipment registered in system", now_ts),
            )

            # Record an initial baseline pre-dispatch reading within normal limits
            simulate_reading_for_shipment(conn, shipment_id, mode="normal")

            conn.commit()
            flash(
                f"Shipment '{tracking_id}' created successfully.",
                "success",
            )
            return redirect(url_for("shipment_detail", shipment_id=shipment_id))
        finally:
            conn.close()

    @app.route("/shipments/<int:shipment_id>/edit", methods=["POST"])
    def shipment_edit(shipment_id: int):
        conn = db_conn()
        try:
            existing = conn.execute(
                "SELECT * FROM shipments WHERE id = ?", (shipment_id,)
            ).fetchone()
            if not existing:
                flash("Shipment not found.", "danger")
                return redirect(url_for("shipments_list"))

            data, error = _validate_shipment_form(
                request.form, conn, editing_vehicle_id=existing["vehicle_id"]
            )
            if error:
                flash(error, "danger")
                return redirect(url_for("shipments_list", edit=shipment_id))

            conn.execute(
                """
                UPDATE shipments
                SET supplier_id = ?, warehouse_id = ?, vehicle_id = ?,
                    product_name = ?, quantity = ?, unit = ?,
                    dispatch_date = ?, expected_delivery_date = ?,
                    min_temp = ?, max_temp = ?, min_humidity = ?, max_humidity = ?,
                    notes = ?
                WHERE id = ?
                """,
                (
                    data["supplier_id"],
                    data["warehouse_id"],
                    data["vehicle_id"],
                    data["product_name"],
                    data["quantity"],
                    data["unit"],
                    data["dispatch_date"],
                    data["expected_delivery_date"],
                    data["min_temp"],
                    data["max_temp"],
                    data["min_humidity"],
                    data["max_humidity"],
                    data["notes"],
                    shipment_id,
                ),
            )

            # Sync vehicle availability if vehicle was reassigned on an active shipment
            old_vehicle_id = existing["vehicle_id"]
            new_vehicle_id = data["vehicle_id"]
            if old_vehicle_id != new_vehicle_id and existing["status"] in (
                "Dispatched",
                "In Transit",
                "Out for Delivery",
            ):
                old_veh = conn.execute(
                    "SELECT status FROM vehicles WHERE id = ?", (old_vehicle_id,)
                ).fetchone()
                if old_veh and old_veh["status"] == "On Trip":
                    other_active = conn.execute(
                        """
                        SELECT 1 FROM shipments
                        WHERE vehicle_id = ? AND id != ?
                          AND status IN ('Dispatched', 'In Transit', 'Out for Delivery')
                        LIMIT 1
                        """,
                        (old_vehicle_id, shipment_id),
                    ).fetchone()
                    if not other_active:
                        conn.execute(
                            "UPDATE vehicles SET status = 'Available' WHERE id = ?",
                            (old_vehicle_id,),
                        )
                new_veh = conn.execute(
                    "SELECT status FROM vehicles WHERE id = ?", (new_vehicle_id,)
                ).fetchone()
                if new_veh and new_veh["status"] != "Maintenance":
                    conn.execute(
                        "UPDATE vehicles SET status = 'On Trip' WHERE id = ?",
                        (new_vehicle_id,),
                    )

            conn.commit()
            flash(f"Shipment '{existing['tracking_id']}' updated successfully.", "success")
            return redirect(url_for("shipments_list"))
        finally:
            conn.close()

    @app.route("/shipments/<int:shipment_id>/delete", methods=["POST"])
    def shipment_delete(shipment_id: int):
        conn = db_conn()
        try:
            existing = conn.execute(
                "SELECT id, tracking_id, vehicle_id FROM shipments WHERE id = ?",
                (shipment_id,),
            ).fetchone()
            if not existing:
                flash("Shipment not found.", "danger")
                return redirect(url_for("shipments_list"))

            vehicle_id = existing["vehicle_id"]
            conn.execute("DELETE FROM shipments WHERE id = ?", (shipment_id,))

            # Release vehicle back to Available if no other active trips remain
            vehicle = conn.execute(
                "SELECT status FROM vehicles WHERE id = ?", (vehicle_id,)
            ).fetchone()
            if vehicle and vehicle["status"] == "On Trip":
                other_active = conn.execute(
                    """
                    SELECT 1 FROM shipments
                    WHERE vehicle_id = ?
                      AND status IN ('Dispatched', 'In Transit', 'Out for Delivery')
                    LIMIT 1
                    """,
                    (vehicle_id,),
                ).fetchone()
                if not other_active:
                    conn.execute(
                        "UPDATE vehicles SET status = 'Available' WHERE id = ?",
                        (vehicle_id,),
                    )

            conn.commit()
            flash(f"Shipment '{existing['tracking_id']}' deleted successfully.", "success")
        finally:
            conn.close()
        return redirect(url_for("shipments_list"))

    @app.route("/shipments/<int:shipment_id>")
    def shipment_detail(shipment_id: int):
        conn = db_conn()
        today = date.today().strftime("%Y-%m-%d")
        try:
            shipment = conn.execute(
                """
                SELECT s.*,
                       sup.name AS supplier_name, sup.city AS supplier_city,
                       sup.contact_person AS supplier_contact, sup.phone AS supplier_phone,
                       w.name AS warehouse_name, w.location AS warehouse_location,
                       w.manager_name AS warehouse_manager,
                       v.vehicle_number, v.driver_name, v.driver_phone, v.vehicle_type
                FROM shipments s
                JOIN suppliers sup ON sup.id = s.supplier_id
                JOIN warehouses w ON w.id = s.warehouse_id
                JOIN vehicles v ON v.id = s.vehicle_id
                WHERE s.id = ?
                """,
                (shipment_id,),
            ).fetchone()
            if not shipment:
                flash("Shipment not found.", "danger")
                return redirect(url_for("shipments_list"))

            readings = conn.execute(
                """
                SELECT * FROM sensor_readings
                WHERE shipment_id = ?
                ORDER BY recorded_at DESC, id DESC
                """,
                (shipment_id,),
            ).fetchall()

            latest_reading = readings[0] if readings else None

            movements = conn.execute(
                """
                SELECT * FROM movement_history
                WHERE shipment_id = ?
                ORDER BY recorded_at DESC, id DESC
                """,
                (shipment_id,),
            ).fetchall()

            alerts = conn.execute(
                """
                SELECT * FROM alerts
                WHERE shipment_id = ?
                ORDER BY CASE WHEN status = 'Active' THEN 0 ELSE 1 END, created_at DESC, id DESC
                """,
                (shipment_id,),
            ).fetchall()

            is_delayed = (
                shipment["status"] != "Delivered"
                and shipment["expected_delivery_date"] < today
            ) or (
                shipment["status"] == "Delivered"
                and shipment["actual_delivery_date"]
                and shipment["actual_delivery_date"] > shipment["expected_delivery_date"]
            )

            return render_template(
                "shipment_detail.html",
                shipment=shipment,
                readings=readings,
                latest_reading=latest_reading,
                movements=movements,
                alerts=alerts,
                is_delayed=is_delayed,
            )
        finally:
            conn.close()

    @app.route("/shipments/<int:shipment_id>/status", methods=["POST"])
    def shipment_update_status(shipment_id: int):
        new_status = request.form.get("status", "").strip()
        new_location = request.form.get("location", "").strip()
        remarks = request.form.get("remarks", "").strip()

        conn = db_conn()
        try:
            update_shipment_status(conn, shipment_id, new_status, new_location, remarks)
            conn.commit()
            flash(
                f"Status updated to '{new_status}' at '{new_location}'.",
                "success",
            )
        except ValueError as exc:
            flash(str(exc), "danger")
        finally:
            conn.close()
        return redirect(url_for("shipment_detail", shipment_id=shipment_id))

    @app.route("/shipments/<int:shipment_id>/simulate", methods=["POST"])
    def shipment_simulate_reading(shipment_id: int):
        mode = request.form.get("mode", "auto")
        if request.is_json:
            payload = request.get_json(silent=True) or {}
            mode = payload.get("mode", mode)

        if mode not in ("auto", "normal", "warning", "critical"):
            mode = "auto"

        conn = db_conn()
        try:
            result = simulate_reading_for_shipment(conn, shipment_id, mode=mode)
            conn.commit()

            if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
                return jsonify({"ok": True, "reading": result})

            msg = (
                f"New simulated reading recorded: {result['temperature']:.1f}°C, "
                f"{result['humidity']:.1f}%."
            )
            created_alerts = [
                e for e in result["alert_events"] if e["action"] in ("created", "updated")
            ]
            if created_alerts:
                flash(
                    msg + " Alert condition detected outside permitted range!",
                    "warning",
                )
            else:
                flash(msg, "success")
            next_url = _safe_next_url(
                request.form.get("next"),
                url_for("shipment_detail", shipment_id=shipment_id),
            )
            return redirect(next_url)
        except ValueError as exc:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
                return jsonify({"ok": False, "error": str(exc)}), 404
            flash(str(exc), "danger")
            return redirect(url_for("shipments_list"))
        finally:
            conn.close()

    @app.route("/api/shipments/<int:shipment_id>/readings")
    def api_shipment_readings(shipment_id: int):
        conn = db_conn()
        try:
            shipment = conn.execute(
                "SELECT id, tracking_id, min_temp, max_temp, min_humidity, max_humidity FROM shipments WHERE id = ?",
                (shipment_id,),
            ).fetchone()
            if not shipment:
                return jsonify({"error": "Shipment not found"}), 404

            rows = conn.execute(
                """
                SELECT temperature, humidity, recorded_at
                FROM sensor_readings
                WHERE shipment_id = ?
                ORDER BY recorded_at DESC, id DESC
                LIMIT 30
                """,
                (shipment_id,),
            ).fetchall()
            rows = list(reversed(rows))
            return jsonify(
                {
                    "tracking_id": shipment["tracking_id"],
                    "min_temp": shipment["min_temp"],
                    "max_temp": shipment["max_temp"],
                    "min_humidity": shipment["min_humidity"],
                    "max_humidity": shipment["max_humidity"],
                    "labels": [r["recorded_at"][5:16] for r in rows],
                    "temperatures": [r["temperature"] for r in rows],
                    "humidities": [r["humidity"] for r in rows],
                }
            )
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Alerts
    # ------------------------------------------------------------------
    @app.route("/alerts")
    def alerts_list():
        filter_type = request.args.get("filter", "Active").strip()
        conn = db_conn()
        try:
            query = """
                SELECT a.*, s.tracking_id, s.product_name, s.status AS shipment_status,
                       s.current_location
                FROM alerts a
                JOIN shipments s ON s.id = a.shipment_id
            """
            if filter_type == "Active":
                query += " WHERE a.status = 'Active'"
            elif filter_type == "Resolved":
                query += " WHERE a.status = 'Resolved'"
            elif filter_type == "Critical":
                query += " WHERE a.status = 'Active' AND a.severity = 'Critical'"

            query += " ORDER BY CASE WHEN a.status = 'Active' THEN 0 ELSE 1 END, CASE WHEN a.severity = 'Critical' THEN 0 ELSE 1 END, a.created_at DESC, a.id DESC"
            alerts = conn.execute(query).fetchall()

            critical_shipments = conn.execute(
                """
                SELECT s.id, s.tracking_id, s.product_name, s.status, s.current_location,
                       COUNT(a.id) AS critical_count,
                       GROUP_CONCAT(a.parameter || ': ' || a.observed_value, '; ') AS summary
                FROM shipments s
                JOIN alerts a ON a.shipment_id = s.id
                WHERE a.status = 'Active' AND a.severity = 'Critical'
                GROUP BY s.id
                ORDER BY MAX(a.created_at) DESC
                """
            ).fetchall()

            counts = {
                "active": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'Active'"
                ).fetchone()["cnt"],
                "critical": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'Active' AND severity = 'Critical'"
                ).fetchone()["cnt"],
                "resolved": conn.execute(
                    "SELECT COUNT(*) AS cnt FROM alerts WHERE status = 'Resolved'"
                ).fetchone()["cnt"],
            }

            return render_template(
                "alerts.html",
                alerts=alerts,
                critical_shipments=critical_shipments,
                counts=counts,
                filter_type=filter_type,
            )
        finally:
            conn.close()

    @app.route("/alerts/<int:alert_id>/resolve", methods=["POST"])
    def alert_resolve(alert_id: int):
        conn = db_conn()
        try:
            cur = conn.execute(
                """
                UPDATE alerts
                SET status = 'Resolved', resolved_at = ?
                WHERE id = ? AND status = 'Active'
                """,
                (current_timestamp(), alert_id),
            )
            conn.commit()
            if cur.rowcount > 0:
                flash("Alert marked as resolved.", "success")
            else:
                flash("Alert was already resolved or not found.", "warning")
        finally:
            conn.close()
        next_url = _safe_next_url(request.form.get("next"), url_for("alerts_list"))
        return redirect(next_url)

    # ------------------------------------------------------------------
    # Reports & CSV Export
    # ------------------------------------------------------------------
    def _build_report_rows(conn, report_filter: str = "all") -> tuple[list[dict], dict]:
        today = date.today().strftime("%Y-%m-%d")
        rows = conn.execute(
            """
            SELECT s.*,
                   sup.name AS supplier_name,
                   w.name AS warehouse_name,
                   v.vehicle_number,
                   (
                       SELECT sr.temperature FROM sensor_readings sr
                       WHERE sr.shipment_id = s.id
                       ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                   ) AS latest_temp,
                   (
                       SELECT sr.humidity FROM sensor_readings sr
                       WHERE sr.shipment_id = s.id
                       ORDER BY sr.recorded_at DESC, sr.id DESC LIMIT 1
                   ) AS latest_humidity,
                   (
                       SELECT COUNT(*) FROM sensor_readings sr
                       WHERE sr.shipment_id = s.id
                   ) AS total_readings,
                   (
                       SELECT COUNT(*) FROM sensor_readings sr
                       WHERE sr.shipment_id = s.id
                         AND sr.temperature BETWEEN s.min_temp AND s.max_temp
                         AND sr.humidity BETWEEN s.min_humidity AND s.max_humidity
                   ) AS compliant_readings,
                   (
                       SELECT COUNT(*) FROM alerts a WHERE a.shipment_id = s.id
                   ) AS total_alerts,
                   (
                       SELECT COUNT(*) FROM alerts a
                       WHERE a.shipment_id = s.id AND a.status = 'Active'
                   ) AS active_alerts,
                   (
                       SELECT COUNT(*) FROM movement_history mh
                       WHERE mh.shipment_id = s.id
                   ) AS movement_count
            FROM shipments s
            JOIN suppliers sup ON sup.id = s.supplier_id
            JOIN warehouses w ON w.id = s.warehouse_id
            JOIN vehicles v ON v.id = s.vehicle_id
            ORDER BY s.id DESC
            """
        ).fetchall()

        enriched = []
        summary = {
            "total": len(rows),
            "delivered": 0,
            "delayed": 0,
            "compliant": 0,
            "non_compliant": 0,
            "reading_compliance_pct": 100.0,
        }
        all_readings_total = 0
        all_readings_compliant = 0

        for r in rows:
            item = dict(r)
            if r["status"] == "Delivered":
                summary["delivered"] += 1
                is_delayed = bool(
                    r["actual_delivery_date"]
                    and r["actual_delivery_date"] > r["expected_delivery_date"]
                )
            else:
                is_delayed = r["expected_delivery_date"] < today

            if is_delayed:
                summary["delayed"] += 1

            is_compliant = r["total_alerts"] == 0
            if is_compliant:
                summary["compliant"] += 1
            else:
                summary["non_compliant"] += 1

            all_readings_total += r["total_readings"]
            all_readings_compliant += r["compliant_readings"]

            reading_pct = (
                round((r["compliant_readings"] / r["total_readings"]) * 100, 1)
                if r["total_readings"] > 0
                else 100.0
            )
            item["is_delayed"] = is_delayed
            item["delay_label"] = "Delayed" if is_delayed else "On Schedule"
            item["is_compliant"] = is_compliant
            item["compliance_label"] = (
                "Compliant"
                if is_compliant
                else ("Active Breach" if r["active_alerts"] > 0 else "Past Excursion")
            )
            item["reading_compliance_pct"] = reading_pct
            enriched.append(item)

        if all_readings_total > 0:
            summary["reading_compliance_pct"] = round(
                (all_readings_compliant / all_readings_total) * 100, 1
            )

        if report_filter == "delivered":
            filtered = [x for x in enriched if x["status"] == "Delivered"]
        elif report_filter == "delayed":
            filtered = [x for x in enriched if x["is_delayed"]]
        elif report_filter == "non_compliant":
            filtered = [x for x in enriched if not x["is_compliant"]]
        else:
            filtered = enriched

        return filtered, summary

    def _fetch_report_movements(conn, shipment_ids: list[int]) -> list:
        if not shipment_ids:
            return []
        placeholders = ",".join("?" for _ in shipment_ids)
        return conn.execute(
            f"""
            SELECT mh.*, s.tracking_id, s.product_name
            FROM movement_history mh
            JOIN shipments s ON s.id = mh.shipment_id
            WHERE mh.shipment_id IN ({placeholders})
            ORDER BY mh.recorded_at DESC, mh.id DESC
            """,
            shipment_ids,
        ).fetchall()

    @app.route("/reports")
    def reports_view():
        report_filter = request.args.get("filter", "all").strip()
        conn = db_conn()
        try:
            report_rows, summary = _build_report_rows(conn, report_filter)
            shipment_ids = [row["id"] for row in report_rows]
            movement_logs = _fetch_report_movements(conn, shipment_ids)
            return render_template(
                "reports.html",
                report_rows=report_rows,
                movement_logs=movement_logs,
                summary=summary,
                report_filter=report_filter,
            )
        finally:
            conn.close()

    @app.route("/reports/export")
    def reports_export_csv():
        report_filter = request.args.get("filter", "all").strip()
        conn = db_conn()
        try:
            report_rows, _ = _build_report_rows(conn, report_filter)
        finally:
            conn.close()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "Tracking ID",
                "Product",
                "Quantity",
                "Supplier",
                "Destination Warehouse",
                "Vehicle",
                "Status",
                "Current Location",
                "Movement Updates",
                "Dispatch Date",
                "Expected Delivery Date",
                "Actual Delivery Date",
                "Schedule Status",
                "Temp Limit (C)",
                "Latest Temp (C)",
                "Humidity Limit (%)",
                "Latest Humidity (%)",
                "Total Readings",
                "Reading Compliance (%)",
                "Total Alerts",
                "Active Alerts",
                "Condition Compliance",
            ]
        )
        for row in report_rows:
            writer.writerow(
                [
                    _csv_cell(row["tracking_id"]),
                    _csv_cell(row["product_name"]),
                    _csv_cell(f"{row['quantity']} {row['unit']}"),
                    _csv_cell(row["supplier_name"]),
                    _csv_cell(row["warehouse_name"]),
                    _csv_cell(row["vehicle_number"]),
                    _csv_cell(row["status"]),
                    _csv_cell(row["current_location"]),
                    row["movement_count"],
                    _csv_cell(row["dispatch_date"]),
                    _csv_cell(row["expected_delivery_date"]),
                    _csv_cell(row["actual_delivery_date"] or "-"),
                    _csv_cell(row["delay_label"]),
                    _csv_cell(f"{row['min_temp']} to {row['max_temp']}"),
                    row["latest_temp"] if row["latest_temp"] is not None else "-",
                    _csv_cell(f"{row['min_humidity']} to {row['max_humidity']}"),
                    row["latest_humidity"] if row["latest_humidity"] is not None else "-",
                    row["total_readings"],
                    row["reading_compliance_pct"],
                    row["total_alerts"],
                    row["active_alerts"],
                    _csv_cell(row["compliance_label"]),
                ]
            )

        filename = f"coldchain_report_{report_filter}_{date.today().strftime('%Y%m%d')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    @app.route("/reports/export-movements")
    def reports_export_movements_csv():
        report_filter = request.args.get("filter", "all").strip()
        conn = db_conn()
        try:
            report_rows, _ = _build_report_rows(conn, report_filter)
            movement_logs = _fetch_report_movements(
                conn, [row["id"] for row in report_rows]
            )
        finally:
            conn.close()

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            ["Tracking ID", "Product", "Status", "Location", "Remarks", "Timestamp"]
        )
        for m in movement_logs:
            writer.writerow(
                [
                    _csv_cell(m["tracking_id"]),
                    _csv_cell(m["product_name"]),
                    _csv_cell(m["status"]),
                    _csv_cell(m["location"]),
                    _csv_cell(m["remarks"] or "-"),
                    _csv_cell(m["recorded_at"]),
                ]
            )

        filename = f"coldchain_movement_history_{report_filter}_{date.today().strftime('%Y%m%d')}.csv"
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    # ------------------------------------------------------------------
    # Error Handlers
    # ------------------------------------------------------------------
    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(500)
    def server_error(_err):
        return (
            render_template(
                "error.html",
                code=500,
                message="An unexpected internal error occurred.",
            ),
            500,
        )

    return app


app = create_app(db_path=os.environ.get("COLDCHAIN_DB_PATH"))

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

