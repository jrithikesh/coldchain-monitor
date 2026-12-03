import random
from datetime import date, datetime
from db import current_timestamp

SHIPMENT_STATUSES = [
    "Created",
    "Dispatched",
    "In Transit",
    "Out for Delivery",
    "Delivered",
]

VEHICLE_STATUSES = ["Available", "On Trip", "Maintenance"]


def generate_tracking_id(conn) -> str:
    """Generate a unique tracking ID in the format CC-YYYY-NNNN."""
    year = datetime.now().year
    prefix = f"CC-{year}-"
    row = conn.execute(
        "SELECT tracking_id FROM shipments WHERE tracking_id LIKE ? ORDER BY id DESC LIMIT 1",
        (f"{prefix}%",),
    ).fetchone()

    next_num = 1
    if row:
        parts = row["tracking_id"].split("-")
        if len(parts) == 3 and parts[2].isdigit():
            next_num = int(parts[2]) + 1

    while True:
        candidate = f"{prefix}{next_num:04d}"
        exists = conn.execute(
            "SELECT 1 FROM shipments WHERE tracking_id = ?", (candidate,)
        ).fetchone()
        if not exists:
            return candidate
        next_num += 1


def _sync_parameter_alert(
    conn,
    shipment: dict,
    parameter: str,
    observed_value: float,
    low: float,
    high: float,
    unit: str,
    critical_delta: float,
    timestamp: str,
) -> dict | None:
    """Create, escalate, or resolve an alert for one monitored parameter without duplicates."""
    shipment_id = shipment["id"]
    tracking_id = shipment["tracking_id"]
    permitted_range = f"{low:.1f}{unit} to {high:.1f}{unit}"

    is_violation = observed_value < low or observed_value > high
    active_alert = conn.execute(
        """
        SELECT id, severity
        FROM alerts
        WHERE shipment_id = ? AND parameter = ? AND status = 'Active'
        ORDER BY id DESC
        LIMIT 1
        """,
        (shipment_id, parameter),
    ).fetchone()

    if is_violation:
        deviation = (low - observed_value) if observed_value < low else (observed_value - high)
        direction = "below minimum" if observed_value < low else "above maximum"
        new_severity = "Critical" if deviation >= critical_delta else "Warning"
        message = (
            f"{tracking_id}: {parameter} {observed_value:.1f}{unit} is {direction} "
            f"(allowed {permitted_range})."
        )

        if active_alert:
            final_severity = (
                "Critical"
                if active_alert["severity"] == "Critical" or new_severity == "Critical"
                else "Warning"
            )
            conn.execute(
                """
                UPDATE alerts
                SET observed_value = ?, severity = ?, message = ?
                WHERE id = ?
                """,
                (round(observed_value, 2), final_severity, message, active_alert["id"]),
            )
            return {
                "action": "updated",
                "alert_id": active_alert["id"],
                "parameter": parameter,
                "severity": final_severity,
            }

        cursor = conn.execute(
            """
            INSERT INTO alerts (
                shipment_id, parameter, observed_value, permitted_range,
                severity, status, message, created_at
            ) VALUES (?, ?, ?, ?, ?, 'Active', ?, ?)
            """,
            (
                shipment_id,
                parameter,
                round(observed_value, 2),
                permitted_range,
                new_severity,
                message,
                timestamp,
            ),
        )
        return {
            "action": "created",
            "alert_id": cursor.lastrowid,
            "parameter": parameter,
            "severity": new_severity,
        }

    # Reading returned inside permitted range: resolve any active alert for this parameter.
    if active_alert:
        conn.execute(
            """
            UPDATE alerts
            SET status = 'Resolved', resolved_at = ?
            WHERE shipment_id = ? AND parameter = ? AND status = 'Active'
            """,
            (timestamp, shipment_id, parameter),
        )
        return {
            "action": "resolved",
            "alert_id": active_alert["id"],
            "parameter": parameter,
            "severity": active_alert["severity"],
        }

    return None


def record_sensor_reading(
    conn,
    shipment_id: int,
    temperature: float,
    humidity: float,
    recorded_at: str | None = None,
) -> dict:
    """Persist a sensor reading and run automated threshold alert evaluation."""
    shipment = conn.execute(
        "SELECT * FROM shipments WHERE id = ?", (shipment_id,)
    ).fetchone()
    if not shipment:
        raise ValueError("Shipment not found.")

    timestamp = recorded_at or current_timestamp()
    temp_val = round(float(temperature), 2)
    hum_val = round(float(humidity), 2)

    cursor = conn.execute(
        """
        INSERT INTO sensor_readings (shipment_id, temperature, humidity, recorded_at)
        VALUES (?, ?, ?, ?)
        """,
        (shipment_id, temp_val, hum_val, timestamp),
    )

    alert_events = []
    temp_event = _sync_parameter_alert(
        conn,
        dict(shipment),
        "Temperature",
        temp_val,
        shipment["min_temp"],
        shipment["max_temp"],
        "°C",
        critical_delta=2.5,
        timestamp=timestamp,
    )
    if temp_event:
        alert_events.append(temp_event)

    hum_event = _sync_parameter_alert(
        conn,
        dict(shipment),
        "Humidity",
        hum_val,
        shipment["min_humidity"],
        shipment["max_humidity"],
        "%",
        critical_delta=8.0,
        timestamp=timestamp,
    )
    if hum_event:
        alert_events.append(hum_event)

    return {
        "reading_id": cursor.lastrowid,
        "shipment_id": shipment_id,
        "temperature": temp_val,
        "humidity": hum_val,
        "recorded_at": timestamp,
        "alert_events": alert_events,
    }


def simulate_reading_for_shipment(
    conn, shipment_id: int, mode: str = "auto"
) -> dict:
    """Generate a realistic simulated temperature and humidity reading for a shipment."""
    shipment = conn.execute(
        "SELECT * FROM shipments WHERE id = ?", (shipment_id,)
    ).fetchone()
    if not shipment:
        raise ValueError("Shipment not found.")

    last = conn.execute(
        """
        SELECT temperature, humidity
        FROM sensor_readings
        WHERE shipment_id = ?
        ORDER BY recorded_at DESC, id DESC
        LIMIT 1
        """,
        (shipment_id,),
    ).fetchone()

    temp_mid = (shipment["min_temp"] + shipment["max_temp"]) / 2.0
    hum_mid = (shipment["min_humidity"] + shipment["max_humidity"]) / 2.0
    temp_span = max(0.5, (shipment["max_temp"] - shipment["min_temp"]) / 2.0)
    hum_span = max(2.0, (shipment["max_humidity"] - shipment["min_humidity"]) / 2.0)

    breach_deltas = {
        "warning": ((1.0, 2.0), (3.5, 6.5)),
        "critical": ((3.0, 4.8), (9.0, 14.0)),
    }

    if mode in breach_deltas:
        temp_range, hum_range = breach_deltas[mode]
        breach_type = random.choice(["temp_high", "temp_low", "hum_high"])
        if breach_type == "temp_high":
            temperature = shipment["max_temp"] + random.uniform(*temp_range)
            humidity = hum_mid + random.uniform(-hum_span * 0.4, hum_span * 0.4)
        elif breach_type == "temp_low":
            temperature = shipment["min_temp"] - random.uniform(*temp_range)
            humidity = hum_mid + random.uniform(-hum_span * 0.4, hum_span * 0.4)
        else:
            temperature = temp_mid + random.uniform(-temp_span * 0.4, temp_span * 0.4)
            humidity = shipment["max_humidity"] + random.uniform(*hum_range)
    elif mode == "normal":
        temperature = temp_mid + random.uniform(-temp_span * 0.65, temp_span * 0.65)
        humidity = hum_mid + random.uniform(-hum_span * 0.65, hum_span * 0.65)
    else:
        # Auto mode: smooth drift from last reading, with occasional simulated excursion
        base_temp = last["temperature"] if last else temp_mid
        base_hum = last["humidity"] if last else hum_mid

        if random.random() < 0.22:
            # Occasional realistic refrigeration excursion
            if random.random() < 0.7:
                temperature = shipment["max_temp"] + random.uniform(0.8, 3.5)
                humidity = base_hum + random.uniform(-2.5, 4.0)
            else:
                temperature = base_temp + random.uniform(-0.8, 0.8)
                humidity = shipment["max_humidity"] + random.uniform(3.0, 9.5)
        else:
            # Pull gently back toward target midpoint with small sensor noise
            temperature = base_temp + (temp_mid - base_temp) * 0.45 + random.uniform(-0.9, 0.9)
            humidity = base_hum + (hum_mid - base_hum) * 0.45 + random.uniform(-2.5, 2.5)

    humidity = max(5.0, min(98.0, humidity))
    return record_sensor_reading(conn, shipment_id, temperature, humidity)


def update_shipment_status(
    conn,
    shipment_id: int,
    new_status: str,
    new_location: str,
    remarks: str = "",
    recorded_at: str | None = None,
) -> None:
    """Update shipment status/location, sync vehicle availability, and log movement history."""
    if new_status not in SHIPMENT_STATUSES:
        raise ValueError("Invalid shipment status.")

    shipment = conn.execute(
        "SELECT * FROM shipments WHERE id = ?", (shipment_id,)
    ).fetchone()
    if not shipment:
        raise ValueError("Shipment not found.")

    clean_location = new_location.strip()
    if not clean_location:
        raise ValueError("Location is required.")

    timestamp = recorded_at or current_timestamp()
    actual_delivery = (
        date.today().strftime("%Y-%m-%d")
        if new_status == "Delivered"
        else None
    )

    conn.execute(
        """
        UPDATE shipments
        SET status = ?, current_location = ?, actual_delivery_date = ?
        WHERE id = ?
        """,
        (new_status, clean_location, actual_delivery, shipment_id),
    )

    conn.execute(
        """
        INSERT INTO movement_history (shipment_id, status, location, remarks, recorded_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (shipment_id, new_status, clean_location, remarks.strip(), timestamp),
    )

    # Keep vehicle status synchronized when not in Maintenance
    vehicle_id = shipment["vehicle_id"]
    vehicle = conn.execute(
        "SELECT status FROM vehicles WHERE id = ?", (vehicle_id,)
    ).fetchone()
    if vehicle and vehicle["status"] != "Maintenance":
        if new_status in ("Dispatched", "In Transit", "Out for Delivery"):
            conn.execute(
                "UPDATE vehicles SET status = 'On Trip' WHERE id = ?", (vehicle_id,)
            )
        elif new_status in ("Created", "Delivered"):
            other_active = conn.execute(
                """
                SELECT 1 FROM shipments
                WHERE vehicle_id = ? AND id != ?
                  AND status IN ('Dispatched', 'In Transit', 'Out for Delivery')
                LIMIT 1
                """,
                (vehicle_id, shipment_id),
            ).fetchone()
            if not other_active:
                conn.execute(
                    "UPDATE vehicles SET status = 'Available' WHERE id = ?",
                    (vehicle_id,),
                )

