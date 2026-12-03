from datetime import datetime, timedelta
from db import get_db_connection
from services import record_sensor_reading


def seed_sample_data(db_path: str | None = None) -> None:
    """Populate realistic cold-chain sample data if the database is currently empty."""
    conn = get_db_connection(db_path)
    try:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM suppliers").fetchone()["cnt"]
        if existing > 0:
            return

        now = datetime.now()

        def ts(days_offset: int = 0, hours_offset: int = 0) -> str:
            return (now + timedelta(days=days_offset, hours=hours_offset)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )

        def dt(days_offset: int = 0) -> str:
            return (now + timedelta(days=days_offset)).strftime("%Y-%m-%d")

        # 1. Suppliers
        suppliers = [
            (
                "BioMed LifeSciences Pvt Ltd",
                "Dr. Ananya Rao",
                "+91-98450-11223",
                "logistics@biomedlife.in",
                "Hyderabad",
                "Plot 42, Genome Valley, Shameerpet, Hyderabad",
                ts(-30),
            ),
            (
                "FreshHarvest Dairy & Agro",
                "Karthik Menon",
                "+91-98201-44556",
                "dispatch@freshharvest.co.in",
                "Pune",
                "18 Agro Industrial Estate, Baramati, Pune",
                ts(-25),
            ),
            (
                "Oceanic Seafoods Export",
                "Meera Nair",
                "+91-94470-77889",
                "coldchain@oceanicseafoods.in",
                "Kochi",
                "Harbour Road, Willingdon Island, Kochi",
                ts(-20),
            ),
            (
                "Apex Clinical Labs",
                "Rohan Kulkarni",
                "+91-97654-33210",
                "supply@apexclinical.org",
                "Bengaluru",
                "Phase II, Electronic City, Bengaluru",
                ts(-18),
            ),
        ]
        conn.executemany(
            """
            INSERT INTO suppliers (name, contact_person, phone, email, city, address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            suppliers,
        )

        # 2. Warehouses
        warehouses = [
            (
                "Chennai Central Pharma Hub",
                "Chennai, Tamil Nadu",
                12000,
                2.0,
                8.0,
                "Suresh Iyer",
                "+91-44-2654-1100",
                ts(-30),
            ),
            (
                "Bengaluru Cryo Depot",
                "Bengaluru, Karnataka",
                8500,
                -22.0,
                -15.0,
                "Priya Deshmukh",
                "+91-80-2852-3344",
                ts(-28),
            ),
            (
                "Mumbai Port Cold Storage",
                "Navi Mumbai, Maharashtra",
                20000,
                -2.0,
                4.0,
                "Vikram Patil",
                "+91-22-2789-5500",
                ts(-24),
            ),
            (
                "Delhi NCR Distribution Center",
                "Gurugram, Haryana",
                15000,
                1.0,
                6.0,
                "Neha Sharma",
                "+91-124-401-7788",
                ts(-22),
            ),
        ]
        conn.executemany(
            """
            INSERT INTO warehouses (
                name, location, capacity_units, min_temp, max_temp, manager_name, phone, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            warehouses,
        )

        # 3. Vehicles
        vehicles = [
            (
                "KA-01-RC-4421",
                "Ramesh Gowda",
                "+91-99001-55112",
                "Reefer Truck (10T)",
                "-20°C to +8°C",
                "On Trip",
                ts(-28),
            ),
            (
                "MH-12-CC-8834",
                "Sanjay Shinde",
                "+91-98220-66441",
                "Refrigerated Van (3T)",
                "0°C to +10°C",
                "On Trip",
                ts(-25),
            ),
            (
                "TN-09-CR-1092",
                "Murugan Vel",
                "+91-94440-90812",
                "Cryo Carrier (5T)",
                "-25°C to -10°C",
                "Available",
                ts(-22),
            ),
            (
                "KL-07-RF-5510",
                "Biju Thomas",
                "+91-98470-22119",
                "Insulated Reefer (12T)",
                "-5°C to +5°C",
                "On Trip",
                ts(-19),
            ),
            (
                "DL-04-CC-3108",
                "Amit Verma",
                "+91-98110-77665",
                "Refrigerated Van (4T)",
                "+2°C to +8°C",
                "Maintenance",
                ts(-15),
            ),
        ]
        conn.executemany(
            """
            INSERT INTO vehicles (
                vehicle_number, driver_name, driver_phone, vehicle_type,
                cooling_capacity, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            vehicles,
        )

        # 4. Shipments (covering all statuses, active alerts, delayed, and delivered)
        year = now.year
        shipments = [
            # 1: In Transit, will have a Critical Temperature Excursion
            (
                f"CC-{year}-0001",
                1,
                1,
                1,
                "Covaxin Vaccine Vials (Batch VX-88)",
                2400,
                "Vials",
                dt(-2),
                dt(1),
                None,
                2.0,
                8.0,
                35.0,
                60.0,
                "In Transit",
                "NH-44 Toll Plaza, Kurnool",
                "Priority immunization batch. Keep sealed.",
                ts(-2),
            ),
            # 2: Out for Delivery, healthy conditions
            (
                f"CC-{year}-0002",
                2,
                3,
                2,
                "Pasteurized Probiotic Cultures",
                1200,
                "Litres",
                dt(-2),
                dt(0),
                None,
                1.0,
                5.0,
                40.0,
                70.0,
                "Out for Delivery",
                "Vashi Cold Corridor, Navi Mumbai",
                "Last-mile delivery to Mumbai Port Cold Storage.",
                ts(-2, -3),
            ),
            # 3: In Transit & DELAYED + Warning Humidity alert
            (
                f"CC-{year}-0003",
                3,
                3,
                4,
                "Frozen Tiger Prawns Grade-A",
                3500,
                "Kg",
                dt(-4),
                dt(-1),
                None,
                -4.0,
                2.0,
                45.0,
                75.0,
                "In Transit",
                "NH-66 Highway Checkpoint, Ratnagiri",
                "Delayed due to coastal highway diversion.",
                ts(-4),
            ),
            # 4: Dispatched, healthy cryo shipment
            (
                f"CC-{year}-0004",
                4,
                2,
                3,
                "mRNA Diagnostic Reagents",
                600,
                "Kits",
                dt(-1),
                dt(2),
                None,
                -22.0,
                -15.0,
                20.0,
                45.0,
                "Dispatched",
                "Electronic City Dispatch Gate, Bengaluru",
                "Dry-ice assisted cryo transport.",
                ts(-1),
            ),
            # 5: Delivered on time, fully compliant
            (
                f"CC-{year}-0005",
                1,
                4,
                1,
                "Insulin Glargine Cartridges",
                1800,
                "Boxes",
                dt(-6),
                dt(-3),
                dt(-3),
                2.0,
                8.0,
                30.0,
                60.0,
                "Delivered",
                "Delhi NCR Distribution Center, Gurugram",
                "Handed over to receiving QA officer.",
                ts(-6),
            ),
            # 6: Delivered (1 day late, had a minor resolved excursion)
            (
                f"CC-{year}-0006",
                2,
                1,
                2,
                "Artisan Cheddar Cheese Blocks",
                950,
                "Kg",
                dt(-8),
                dt(-5),
                dt(-4),
                2.0,
                6.0,
                50.0,
                75.0,
                "Delivered",
                "Chennai Central Pharma Hub, Chennai",
                "Received and stored in Bay 4.",
                ts(-8),
            ),
            # 7: Created, awaiting dispatch
            (
                f"CC-{year}-0007",
                4,
                1,
                3,
                "Blood Plasma Units (Type O-)",
                400,
                "Bags",
                dt(0),
                dt(2),
                None,
                -20.0,
                -14.0,
                25.0,
                50.0,
                "Created",
                "Apex Clinical Labs, Bengaluru",
                "Pre-cooling inspection in progress.",
                ts(0, -2),
            ),
        ]

        conn.executemany(
            """
            INSERT INTO shipments (
                tracking_id, supplier_id, warehouse_id, vehicle_id,
                product_name, quantity, unit, dispatch_date,
                expected_delivery_date, actual_delivery_date,
                min_temp, max_temp, min_humidity, max_humidity,
                status, current_location, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            shipments,
        )

        # 5. Movement History
        movements = [
            # Shipment 1
            (1, "Created", "BioMed LifeSciences, Hyderabad", "Order registered & pre-cooled", ts(-2, -6)),
            (1, "Dispatched", "Hyderabad Outer Ring Road", "Departed facility on KA-01-RC-4421", ts(-2, -3)),
            (1, "In Transit", "NH-44 Toll Plaza, Kurnool", "Crossed Kurnool checkpoint; cooling alarm triggered", ts(-1, -4)),
            # Shipment 2
            (2, "Created", "FreshHarvest Dairy, Pune", "Batch packed in insulated crates", ts(-2, -5)),
            (2, "Dispatched", "Pune-Mumbai Expressway", "Cleared Khalapur toll", ts(-1, -8)),
            (2, "In Transit", "Panvel Junction", "Temperature stable within 2.4°C", ts(-1, -2)),
            (2, "Out for Delivery", "Vashi Cold Corridor, Navi Mumbai", "Approaching Mumbai Port Cold Storage", ts(0, -3)),
            # Shipment 3
            (3, "Created", "Oceanic Seafoods, Kochi", "Cold container loaded", ts(-4, -4)),
            (3, "Dispatched", "NH-66 Edappally", "Departed Kochi port", ts(-4, -1)),
            (3, "In Transit", "NH-66 Highway Checkpoint, Ratnagiri", "Rerouted due to highway repair (delayed)", ts(-1, -6)),
            # Shipment 4
            (4, "Created", "Apex Clinical Labs, Bengaluru", "Cryo canister sealed", ts(-1, -4)),
            (4, "Dispatched", "Electronic City Dispatch Gate, Bengaluru", "Handed over to TN-09-CR-1092", ts(-1, -1)),
            # Shipment 5
            (5, "Created", "BioMed LifeSciences, Hyderabad", "QA cleared", ts(-6, -4)),
            (5, "Dispatched", "Hyderabad Logistics Park", "Departed north-bound", ts(-6, -1)),
            (5, "In Transit", "Nagpur Cold Relay Hub", "Mid-route seal verified", ts(-4, -10)),
            (5, "Out for Delivery", "Gurugram Sector 18", "Out for final dock drop", ts(-3, -5)),
            (5, "Delivered", "Delhi NCR Distribution Center, Gurugram", "Signed by Neha Sharma", ts(-3, -2)),
            # Shipment 6
            (6, "Created", "FreshHarvest Dairy, Pune", "Loaded for dispatch", ts(-8, -3)),
            (6, "Dispatched", "Solapur Highway", "En route to Chennai", ts(-7, -10)),
            (6, "In Transit", "Chittoor Checkpost", "Door seal checked after brief spike", ts(-5, -8)),
            (6, "Out for Delivery", "Ambattur Industrial Estate, Chennai", "Final leg", ts(-4, -5)),
            (6, "Delivered", "Chennai Central Pharma Hub, Chennai", "Accepted into Cold Bay 4", ts(-4, -2)),
            # Shipment 7
            (7, "Created", "Apex Clinical Labs, Bengaluru", "Awaiting vehicle dock loading", ts(0, -2)),
        ]
        conn.executemany(
            """
            INSERT INTO movement_history (shipment_id, status, location, remarks, recorded_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            movements,
        )

        # 6. Sensor Readings (recorded through record_sensor_reading so alerts are generated authentically)
        readings = [
            # Shipment 1: starts normal, then rises to Critical > 8°C (11.4°C)
            (1, 4.2, 46.0, ts(-2, -4)),
            (1, 5.1, 48.0, ts(-1, -12)),
            (1, 7.4, 52.0, ts(-1, -6)),
            (1, 9.6, 56.0, ts(0, -4)),
            (1, 11.4, 58.0, ts(0, -1)),
            # Shipment 2: healthy range (1 to 5°C, 40 to 70%)
            (2, 2.8, 55.0, ts(-1, -10)),
            (2, 3.1, 57.0, ts(-1, -4)),
            (2, 2.6, 54.0, ts(0, -2)),
            # Shipment 3: temp okay, humidity breaches > 75% (Warning 79.5%)
            (3, -1.8, 62.0, ts(-3, -6)),
            (3, -1.2, 68.0, ts(-2, -6)),
            (3, -0.5, 79.5, ts(0, -2)),
            # Shipment 4: cryo (-22 to -15°C, 20 to 45%)
            (4, -18.6, 31.0, ts(-1, -2)),
            (4, -19.1, 30.0, ts(0, -3)),
            # Shipment 5: delivered, compliant throughout
            (5, 4.5, 44.0, ts(-5, -8)),
            (5, 5.0, 46.0, ts(-4, -6)),
            (5, 4.8, 45.0, ts(-3, -3)),
            # Shipment 6: delivered, had a minor spike that resolved before delivery
            (6, 3.8, 60.0, ts(-7, -6)),
            (6, 7.2, 66.0, ts(-5, -9)),  # triggers temp alert
            (6, 4.1, 61.0, ts(-4, -3)),  # resolves temp alert
            # Shipment 7: pre-cooled and stable
            (7, -17.4, 34.0, ts(0, -1)),
        ]
        for shipment_id, temp, hum, recorded_at in readings:
            record_sensor_reading(conn, shipment_id, temp, hum, recorded_at=recorded_at)

        conn.commit()
    finally:
        conn.close()

