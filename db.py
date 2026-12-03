import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "coldchain.db")


def get_db_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Create and return a SQLite connection with foreign keys enabled."""
    target_path = db_path or DB_PATH
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None) -> None:
    """Initialize all database tables if they do not exist."""
    conn = get_db_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                contact_person TEXT NOT NULL,
                phone TEXT NOT NULL,
                email TEXT NOT NULL,
                city TEXT NOT NULL,
                address TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS warehouses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                location TEXT NOT NULL,
                capacity_units INTEGER NOT NULL CHECK (capacity_units > 0),
                min_temp REAL NOT NULL,
                max_temp REAL NOT NULL,
                manager_name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                vehicle_number TEXT NOT NULL UNIQUE,
                driver_name TEXT NOT NULL,
                driver_phone TEXT NOT NULL,
                vehicle_type TEXT NOT NULL,
                cooling_capacity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Available'
                    CHECK (status IN ('Available', 'On Trip', 'Maintenance')),
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shipments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tracking_id TEXT NOT NULL UNIQUE,
                supplier_id INTEGER NOT NULL,
                warehouse_id INTEGER NOT NULL,
                vehicle_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                unit TEXT NOT NULL DEFAULT 'Units',
                dispatch_date TEXT NOT NULL,
                expected_delivery_date TEXT NOT NULL,
                actual_delivery_date TEXT,
                min_temp REAL NOT NULL,
                max_temp REAL NOT NULL,
                min_humidity REAL NOT NULL,
                max_humidity REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'Created'
                    CHECK (status IN ('Created', 'Dispatched', 'In Transit', 'Out for Delivery', 'Delivered')),
                current_location TEXT NOT NULL,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE RESTRICT,
                FOREIGN KEY (warehouse_id) REFERENCES warehouses(id) ON DELETE RESTRICT,
                FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT
            );

            CREATE TABLE IF NOT EXISTS sensor_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shipment_id INTEGER NOT NULL,
                temperature REAL NOT NULL,
                humidity REAL NOT NULL,
                recorded_at TEXT NOT NULL,
                FOREIGN KEY (shipment_id) REFERENCES shipments(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shipment_id INTEGER NOT NULL,
                parameter TEXT NOT NULL CHECK (parameter IN ('Temperature', 'Humidity')),
                observed_value REAL NOT NULL,
                permitted_range TEXT NOT NULL,
                severity TEXT NOT NULL CHECK (severity IN ('Warning', 'Critical')),
                status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Resolved')),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                FOREIGN KEY (shipment_id) REFERENCES shipments(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS movement_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shipment_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                location TEXT NOT NULL,
                remarks TEXT DEFAULT '',
                recorded_at TEXT NOT NULL,
                FOREIGN KEY (shipment_id) REFERENCES shipments(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_shipments_status ON shipments(status);
            CREATE INDEX IF NOT EXISTS idx_readings_shipment_time ON sensor_readings(shipment_id, recorded_at);
            CREATE INDEX IF NOT EXISTS idx_alerts_shipment_status ON alerts(shipment_id, status);
            CREATE INDEX IF NOT EXISTS idx_movement_shipment_time ON movement_history(shipment_id, recorded_at);
            """
        )
        conn.commit()
    finally:
        conn.close()


def current_timestamp() -> str:
    """Return an ISO-like timestamp string for consistent SQLite storage."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

