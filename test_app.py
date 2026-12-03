import os
import tempfile
import unittest

from app import create_app
from db import get_db_connection
from services import record_sensor_reading


class ColdChainAppTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_coldchain.db")
        self.app = create_app(db_path=self.db_path)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_first_run_creates_db_and_seeds_data(self):
        self.assertTrue(os.path.exists(self.db_path))
        conn = get_db_connection(self.db_path)
        try:
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM warehouses").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM shipments").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM sensor_readings").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM movement_history").fetchone()[0], 0)
            self.assertGreater(conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 0)
        finally:
            conn.close()

    def test_dashboard_and_chart_api(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Operations Dashboard", resp.data)
        self.assertIn(b"Temperature Monitoring", resp.data)

        api_resp = self.client.get("/api/dashboard/temperature-chart?shipment_id=1")
        self.assertEqual(api_resp.status_code, 200)
        payload = api_resp.get_json()
        self.assertEqual(payload["mode"], "single")
        self.assertGreater(len(payload["temperatures"]), 0)

    def test_suppliers_crud_and_validation(self):
        # Invalid email
        bad = self.client.post(
            "/suppliers/add",
            data={
                "name": "Test Supplier",
                "contact_person": "Alice",
                "phone": "12345",
                "email": "invalid-email",
                "city": "Pune",
            },
            follow_redirects=True,
        )
        self.assertIn(b"valid email", bad.data)

        # Valid create
        ok = self.client.post(
            "/suppliers/add",
            data={
                "name": "MedLine Logistics",
                "contact_person": "Rajesh Kumar",
                "phone": "+91-90000-11111",
                "email": "ops@medline.in",
                "city": "Nagpur",
                "address": "MIHAN SEZ",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok.status_code, 200)
        self.assertIn(b"MedLine Logistics", ok.data)

        conn = get_db_connection(self.db_path)
        sup_id = conn.execute(
            "SELECT id FROM suppliers WHERE name = 'MedLine Logistics'"
        ).fetchone()["id"]
        conn.close()

        # Edit
        edit_resp = self.client.post(
            f"/suppliers/{sup_id}/edit",
            data={
                "name": "MedLine Cold Logistics",
                "contact_person": "Rajesh Kumar",
                "phone": "+91-90000-11111",
                "email": "ops@medline.in",
                "city": "Nagpur",
                "address": "MIHAN SEZ Phase 2",
            },
            follow_redirects=True,
        )
        self.assertIn(b"MedLine Cold Logistics", edit_resp.data)

        # Delete unlinked supplier succeeds
        del_resp = self.client.post(f"/suppliers/{sup_id}/delete", follow_redirects=True)
        self.assertIn(b"deleted successfully", del_resp.data)

        # Delete linked supplier is blocked gracefully
        fk_resp = self.client.post("/suppliers/1/delete", follow_redirects=True)
        self.assertIn(b"linked to existing shipments", fk_resp.data)

    def test_warehouses_crud_and_validation(self):
        bad = self.client.post(
            "/warehouses/add",
            data={
                "name": "Bad Hub",
                "location": "Goa",
                "capacity_units": "500",
                "min_temp": "10",
                "max_temp": "2",
                "manager_name": "Sam",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Minimum temperature must be lower", bad.data)

        ok = self.client.post(
            "/warehouses/add",
            data={
                "name": "Hyderabad Cold Annex",
                "location": "Hyderabad",
                "capacity_units": "6000",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "manager_name": "Kavita Rao",
                "phone": "040-22223333",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Hyderabad Cold Annex", ok.data)

        conn = get_db_connection(self.db_path)
        wh_id = conn.execute(
            "SELECT id FROM warehouses WHERE name = 'Hyderabad Cold Annex'"
        ).fetchone()["id"]
        conn.close()

        edit_resp = self.client.post(
            f"/warehouses/{wh_id}/edit",
            data={
                "name": "Hyderabad Pharma Annex",
                "location": "Hyderabad",
                "capacity_units": "7500",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "manager_name": "Kavita Rao",
                "phone": "040-22223333",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Hyderabad Pharma Annex", edit_resp.data)

        del_resp = self.client.post(f"/warehouses/{wh_id}/delete", follow_redirects=True)
        self.assertIn(b"Warehouse deleted successfully", del_resp.data)

    def test_vehicles_crud_and_validation(self):
        ok = self.client.post(
            "/vehicles/add",
            data={
                "vehicle_number": "TS-09-CC-7700",
                "driver_name": "Mahesh Babu",
                "driver_phone": "+91-98480-99887",
                "vehicle_type": "Reefer Van",
                "cooling_capacity": "0°C to +8°C",
                "status": "Available",
            },
            follow_redirects=True,
        )
        self.assertIn(b"TS-09-CC-7700", ok.data)

        # Duplicate vehicle number
        dup = self.client.post(
            "/vehicles/add",
            data={
                "vehicle_number": "ts-09-cc-7700",
                "driver_name": "Another Driver",
                "driver_phone": "+91-98480-00000",
                "vehicle_type": "Reefer Van",
                "cooling_capacity": "0°C to +8°C",
                "status": "Available",
            },
            follow_redirects=True,
        )
        self.assertIn(b"already exists", dup.data)

        conn = get_db_connection(self.db_path)
        veh_id = conn.execute(
            "SELECT id FROM vehicles WHERE vehicle_number = 'TS-09-CC-7700'"
        ).fetchone()["id"]
        conn.close()

        del_resp = self.client.post(f"/vehicles/{veh_id}/delete", follow_redirects=True)
        self.assertIn(b"Vehicle deleted successfully", del_resp.data)

    def test_shipment_creation_tracking_and_simulation(self):
        create_resp = self.client.post(
            "/shipments/add",
            data={
                "supplier_id": "1",
                "warehouse_id": "1",
                "vehicle_id": "3",
                "product_name": "Hep-B Vaccine Batch",
                "quantity": "500",
                "unit": "Vials",
                "dispatch_date": "2026-12-03",
                "expected_delivery_date": "2026-12-05",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "min_humidity": "30",
                "max_humidity": "60",
                "notes": "Test batch",
            },
            follow_redirects=True,
        )
        self.assertEqual(create_resp.status_code, 200)
        self.assertIn(b"Hep-B Vaccine Batch", create_resp.data)

        conn = get_db_connection(self.db_path)
        ship = conn.execute(
            "SELECT * FROM shipments WHERE product_name = 'Hep-B Vaccine Batch'"
        ).fetchone()
        self.assertIsNotNone(ship)
        self.assertTrue(ship["tracking_id"].startswith("CC-"))
        ship_id = ship["id"]
        conn.close()

        # Update status across lifecycle
        for st, loc in [
            ("Dispatched", "Hyderabad Gate"),
            ("In Transit", "Vijayawada Hub"),
            ("Out for Delivery", "Chennai North"),
            ("Delivered", "Chennai Central Pharma Hub"),
        ]:
            st_resp = self.client.post(
                f"/shipments/{ship_id}/status",
                data={"status": st, "location": loc, "remarks": f"Moved to {st}"},
                follow_redirects=True,
            )
            self.assertEqual(st_resp.status_code, 200)
            self.assertIn(loc.encode(), st_resp.data)

        # Simulate new sensor reading via button endpoint
        sim_resp = self.client.post(
            f"/shipments/{ship_id}/simulate",
            data={"mode": "critical"},
            follow_redirects=True,
        )
        self.assertEqual(sim_resp.status_code, 200)
        self.assertIn(b"New simulated reading recorded", sim_resp.data)

        # Edit shipment view + update details
        edit_page = self.client.get(f"/shipments?edit={ship_id}")
        self.assertEqual(edit_page.status_code, 200)
        self.assertIn(b"Edit Shipment:", edit_page.data)

        edit_resp = self.client.post(
            f"/shipments/{ship_id}/edit",
            data={
                "supplier_id": "1",
                "warehouse_id": "1",
                "vehicle_id": "3",
                "product_name": "Hep-B Vaccine Batch Updated",
                "quantity": "650",
                "unit": "Vials",
                "dispatch_date": "2026-12-03",
                "expected_delivery_date": "2026-12-06",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "min_humidity": "30",
                "max_humidity": "60",
                "notes": "Updated batch notes",
            },
            follow_redirects=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertIn(b"Hep-B Vaccine Batch Updated", edit_resp.data)

        # Delete shipment and verify cascade cleanup of movement_history and sensor_readings
        del_resp = self.client.post(
            f"/shipments/{ship_id}/delete", follow_redirects=True
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertIn(b"deleted successfully", del_resp.data)

        conn = get_db_connection(self.db_path)
        try:
            self.assertIsNone(
                conn.execute("SELECT id FROM shipments WHERE id = ?", (ship_id,)).fetchone()
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM movement_history WHERE shipment_id = ?",
                    (ship_id,),
                ).fetchone()[0],
                0,
            )
            self.assertEqual(
                conn.execute(
                    "SELECT COUNT(*) FROM sensor_readings WHERE shipment_id = ?",
                    (ship_id,),
                ).fetchone()[0],
                0,
            )
        finally:
            conn.close()

    def test_persistence_across_app_restart(self):
        # Record initial seeded supplier count
        conn = get_db_connection(self.db_path)
        initial_suppliers = conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
        conn.close()

        # Perform writes via HTTP routes
        self.client.post(
            "/suppliers/add",
            data={
                "name": "Restart Persistence Supplier",
                "contact_person": "Vikram",
                "phone": "9999988888",
                "email": "vikram@persist.in",
                "city": "Pune",
            },
            follow_redirects=True,
        )
        self.client.post(
            "/shipments/add",
            data={
                "supplier_id": "1",
                "warehouse_id": "1",
                "vehicle_id": "3",
                "product_name": "Restart Persistence Cargo",
                "quantity": "250",
                "unit": "Boxes",
                "dispatch_date": "2026-12-03",
                "expected_delivery_date": "2026-12-05",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "min_humidity": "30",
                "max_humidity": "65",
            },
            follow_redirects=True,
        )

        # Simulate full application restart with a fresh Flask app instance pointing to same DB
        restarted_app = create_app(db_path=self.db_path)
        restarted_app.config["TESTING"] = True
        restarted_client = restarted_app.test_client()

        sup_resp = restarted_client.get("/suppliers")
        self.assertIn(b"Restart Persistence Supplier", sup_resp.data)

        ship_resp = restarted_client.get("/shipments")
        self.assertIn(b"Restart Persistence Cargo", ship_resp.data)

        # Verify sample data was not duplicated on restart
        conn = get_db_connection(self.db_path)
        try:
            after_suppliers = conn.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0]
            self.assertEqual(after_suppliers, initial_suppliers + 1)
        finally:
            conn.close()

    def test_alert_deduplication_and_auto_resolution(self):
        conn = get_db_connection(self.db_path)
        try:
            # Shipment 2 has limits 1.0 to 5.0 C and 40 to 70% humidity, currently no active alerts
            before_active = conn.execute(
                "SELECT COUNT(*) FROM alerts WHERE shipment_id = 2 AND status = 'Active'"
            ).fetchone()[0]
            self.assertEqual(before_active, 0)

            # First temperature breach -> creates 1 Warning alert
            record_sensor_reading(conn, 2, 6.2, 55.0)
            # Second ongoing temperature breach -> updates existing alert, does NOT duplicate
            record_sensor_reading(conn, 2, 8.8, 55.0)
            conn.commit()

            active_rows = conn.execute(
                "SELECT * FROM alerts WHERE shipment_id = 2 AND parameter = 'Temperature' AND status = 'Active'"
            ).fetchall()
            self.assertEqual(len(active_rows), 1)
            self.assertEqual(active_rows[0]["severity"], "Critical")
            self.assertAlmostEqual(active_rows[0]["observed_value"], 8.8, places=1)

            # Reading returns inside range -> auto-resolves active alert
            record_sensor_reading(conn, 2, 3.0, 55.0)
            conn.commit()
            still_active = conn.execute(
                "SELECT COUNT(*) FROM alerts WHERE shipment_id = 2 AND parameter = 'Temperature' AND status = 'Active'"
            ).fetchone()[0]
            self.assertEqual(still_active, 0)
        finally:
            conn.close()

    def test_alerts_and_reports_csv_export(self):
        alerts_resp = self.client.get("/alerts")
        self.assertEqual(alerts_resp.status_code, 200)
        self.assertIn(b"Critical Shipments Requiring Immediate Attention", alerts_resp.data)

        rep_resp = self.client.get("/reports")
        self.assertEqual(rep_resp.status_code, 200)
        self.assertIn(b"Cold Chain Reports", rep_resp.data)
        self.assertIn(b"Total Shipments Delivered", rep_resp.data)
        self.assertIn(b"Condition Violations", rep_resp.data)
        self.assertIn(b"Shipment Movement History", rep_resp.data)

        csv_resp = self.client.get("/reports/export?filter=all")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.content_type)
        csv_text = csv_resp.data.decode("utf-8")
        self.assertIn("Tracking ID,Product,Quantity", csv_text)
        self.assertIn("Movement Updates", csv_text)
        self.assertIn("Covaxin Vaccine Vials", csv_text)

        mov_csv_resp = self.client.get("/reports/export-movements?filter=all")
        self.assertEqual(mov_csv_resp.status_code, 200)
        self.assertIn("text/csv", mov_csv_resp.content_type)
        mov_text = mov_csv_resp.data.decode("utf-8")
        self.assertIn("Tracking ID,Product,Status,Location,Remarks,Timestamp", mov_text)
        self.assertIn("NH-44 Toll Plaza, Kurnool", mov_text)

    def test_dynamic_dashboard_metrics_and_unique_tracking_ids(self):
        conn = get_db_connection(self.db_path)
        initial_total = conn.execute("SELECT COUNT(*) FROM shipments").fetchone()[0]
        initial_delivered = conn.execute(
            "SELECT COUNT(*) FROM shipments WHERE status = 'Delivered'"
        ).fetchone()[0]
        conn.close()

        # Create two new shipments and verify unique tracking IDs
        for name in ["Dynamic Cargo A", "Dynamic Cargo B"]:
            self.client.post(
                "/shipments/add",
                data={
                    "supplier_id": "1",
                    "warehouse_id": "1",
                    "vehicle_id": "3",
                    "product_name": name,
                    "quantity": "100",
                    "unit": "Boxes",
                    "dispatch_date": "2026-12-03",
                    "expected_delivery_date": "2026-12-05",
                    "min_temp": "2.0",
                    "max_temp": "8.0",
                    "min_humidity": "30",
                    "max_humidity": "65",
                },
                follow_redirects=True,
            )

        conn = get_db_connection(self.db_path)
        rows = conn.execute(
            "SELECT id, tracking_id FROM shipments WHERE product_name IN ('Dynamic Cargo A', 'Dynamic Cargo B')"
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]["tracking_id"], rows[1]["tracking_id"])
        cargo_a_id = rows[0]["id"]
        conn.close()

        # Move Cargo A to Delivered
        self.client.post(
            f"/shipments/{cargo_a_id}/status",
            data={"status": "Delivered", "location": "Chennai Hub", "remarks": "Delivered"},
            follow_redirects=True,
        )

        dash_resp = self.client.get("/")
        self.assertEqual(dash_resp.status_code, 200)
        # Total increased by 2, delivered increased by 1
        self.assertIn(f">{initial_total + 2}<".encode(), dash_resp.data)
        self.assertIn(f">{initial_delivered + 1}<".encode(), dash_resp.data)

    def test_simulation_modes_warning_critical_and_normal(self):
        # Shipment 2 starts compliant (1.0 to 5.0 C, 40 to 70% RH)
        norm = self.client.post(
            "/shipments/2/simulate",
            data={"mode": "normal", "next": "/shipments"},
            follow_redirects=True,
        )
        self.assertEqual(norm.status_code, 200)
        self.assertIn(b"New simulated reading recorded", norm.data)

        # Warning simulation -> generates Warning alert
        warn_resp = self.client.post(
            "/shipments/2/simulate",
            data={"mode": "warning"},
            follow_redirects=True,
        )
        self.assertEqual(warn_resp.status_code, 200)
        self.assertIn(b"Alert condition detected", warn_resp.data)

        conn = get_db_connection(self.db_path)
        warn_alert = conn.execute(
            "SELECT * FROM alerts WHERE shipment_id = 2 AND status = 'Active'"
        ).fetchone()
        self.assertIsNotNone(warn_alert)
        self.assertEqual(warn_alert["severity"], "Warning")
        conn.close()

        # Critical simulation -> escalates to Critical & shows Immediate Attention indicator
        crit_resp = self.client.post(
            "/shipments/2/simulate",
            data={"mode": "critical"},
            follow_redirects=True,
        )
        self.assertEqual(crit_resp.status_code, 200)
        self.assertIn(b"Immediate Attention Required", crit_resp.data)

        alerts_page = self.client.get("/alerts")
        self.assertEqual(alerts_page.status_code, 200)
        self.assertIn(b"Reason", alerts_page.data)
        self.assertIn(b"CC-", alerts_page.data)

    def test_humidity_threshold_detection_and_resolution(self):
        conn = get_db_connection(self.db_path)
        try:
            # Shipment 2 humidity limits are 40.0% to 70.0%
            # Mild breach (Warning: +4.5% above 70.0)
            record_sensor_reading(conn, 2, 3.0, 74.5)
            conn.commit()
            warn = conn.execute(
                "SELECT * FROM alerts WHERE shipment_id = 2 AND parameter = 'Humidity' AND status = 'Active'"
            ).fetchone()
            self.assertIsNotNone(warn)
            self.assertEqual(warn["severity"], "Warning")

            # Severe breach (Critical: +10.0% above 70.0 >= 8.0 threshold)
            record_sensor_reading(conn, 2, 3.0, 80.0)
            conn.commit()
            crit = conn.execute(
                "SELECT * FROM alerts WHERE shipment_id = 2 AND parameter = 'Humidity' AND status = 'Active'"
            ).fetchall()
            self.assertEqual(len(crit), 1)
            self.assertEqual(crit[0]["severity"], "Critical")

            # Return inside range -> auto-resolved
            record_sensor_reading(conn, 2, 3.0, 55.0)
            conn.commit()
            resolved = conn.execute(
                "SELECT COUNT(*) FROM alerts WHERE shipment_id = 2 AND parameter = 'Humidity' AND status = 'Active'"
            ).fetchone()[0]
            self.assertEqual(resolved, 0)
        finally:
            conn.close()

    def test_security_and_edge_case_validations(self):
        # 1. NaN float rejection on warehouse and shipment forms
        nan_wh = self.client.post(
            "/warehouses/add",
            data={
                "name": "NaN Hub",
                "location": "Pune",
                "capacity_units": "500",
                "min_temp": "nan",
                "max_temp": "8.0",
                "manager_name": "Sam",
            },
            follow_redirects=True,
        )
        self.assertIn(b"valid numbers", nan_wh.data)

        # 2. Invalid date string rejection on shipment form
        bad_date = self.client.post(
            "/shipments/add",
            data={
                "supplier_id": "1",
                "warehouse_id": "1",
                "vehicle_id": "3",
                "product_name": "Bad Date Cargo",
                "quantity": "10",
                "unit": "Boxes",
                "dispatch_date": "not-a-date",
                "expected_delivery_date": "2026-12-05",
                "min_temp": "2.0",
                "max_temp": "8.0",
                "min_humidity": "30",
                "max_humidity": "65",
            },
            follow_redirects=True,
        )
        self.assertIn(b"YYYY-MM-DD", bad_date.data)

        # 3. Open redirect protection on alert resolve and simulate
        redir = self.client.post(
            "/alerts/1/resolve",
            data={"next": "https://evil.example.com"},
            follow_redirects=False,
        )
        self.assertEqual(redir.status_code, 302)
        self.assertFalse(redir.headers["Location"].startswith("https://evil.example.com"))

        redir_proto = self.client.post(
            "/shipments/2/simulate",
            data={"mode": "normal", "next": "//evil.example.com"},
            follow_redirects=False,
        )
        self.assertEqual(redir_proto.status_code, 302)
        self.assertNotIn("//evil.example.com", redir_proto.headers["Location"])

        # 4. Chart API returns latest 20 readings (not oldest 20)
        conn = get_db_connection(self.db_path)
        for i in range(25):
            record_sensor_reading(
                conn,
                2,
                2.0 + (i * 0.1),
                50.0,
                recorded_at=f"2026-12-04 10:{i:02d}:00",
            )
        conn.commit()
        conn.close()

        chart_json = self.client.get(
            "/api/dashboard/temperature-chart?shipment_id=2"
        ).get_json()
        self.assertEqual(len(chart_json["temperatures"]), 20)
        self.assertAlmostEqual(chart_json["temperatures"][-1], 4.4, places=1)

        # 5. CSV formula injection neutralization while preserving negative numbers
        self.client.post(
            "/suppliers/add",
            data={
                "name": "=CMD|'/C calc'!A0",
                "contact_person": "Test",
                "phone": "12345",
                "email": "csv@test.in",
                "city": "Pune",
            },
            follow_redirects=True,
        )
        conn = get_db_connection(self.db_path)
        bad_sup_id = conn.execute(
            "SELECT id FROM suppliers WHERE email = 'csv@test.in'"
        ).fetchone()["id"]
        conn.close()

        self.client.post(
            "/shipments/add",
            data={
                "supplier_id": str(bad_sup_id),
                "warehouse_id": "2",
                "vehicle_id": "3",
                "product_name": "+FormulaCargo",
                "quantity": "10",
                "unit": "Boxes",
                "dispatch_date": "2026-12-03",
                "expected_delivery_date": "2026-12-05",
                "min_temp": "-20.0",
                "max_temp": "-15.0",
                "min_humidity": "20",
                "max_humidity": "45",
            },
            follow_redirects=True,
        )
        csv_text = self.client.get("/reports/export?filter=all").data.decode("utf-8")
        self.assertIn("'=CMD|'/C calc'!A0", csv_text)
        self.assertIn("'+FormulaCargo", csv_text)
        self.assertIn("-20.0 to -15.0", csv_text)

        # 6. Deleting non-existent supplier gives not-found feedback
        missing_del = self.client.post("/suppliers/9999/delete", follow_redirects=True)
        self.assertIn(b"not found", missing_del.data)

    def test_404_error_handler(self):
        resp = self.client.get("/nonexistent-route")
        self.assertEqual(resp.status_code, 404)
        self.assertIn(b"Error 404", resp.data)


if __name__ == "__main__":
    unittest.main()

