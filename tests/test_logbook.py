import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request, urlopen

from codesettle.httpd import CounterHTTP
from codesettle.station import Station

from tests import Training


class TestLogbook(Training):
    def test_failed_write_rolls_back_storage_and_events(self):
        self.call("declare", **self.plan())
        with self.assertRaises(RuntimeError):
            with self.station.shelf.session(True) as tx:
                tx.put("sample", "practice", "first", {"x": 1})
                tx.record("practice", "sample", {})
                raise RuntimeError("rollback")
        self.assertEqual(
            self.call("event-counts", run="practice")["counts"], {"declared": 1}
        )
        self.assertEqual(self.call("inventory", run="practice")["records"], {"plan": 1})

    def test_event_cursor_is_scoped_and_monotone(self):
        self.call("declare", **self.plan("other"))
        self.prepare()
        first = self.call("timeline", run="practice", after=0, limit=1)
        second = self.call("timeline", run="practice", after=first["after"], limit=100)
        self.assertEqual(len(first["events"]), 1)
        self.assertTrue(all(row["seq"] > first["after"] for row in second["events"]))
        self.assertEqual(len(second["events"]), 5)

    def test_fresh_process_reads_original_disk_state(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "station.sqlite"
            disk = Station(file)
            disk.dispatch("declare", self.plan())
            disk.close()
            result = subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "codesettle",
                    "--db",
                    str(file),
                    "describe",
                    '{"run":"practice"}',
                ],
                text=True,
            )
            self.assertEqual(
                json.loads(result)["manifest"]["base"], {"embed": 10, "head": 10}
            )

    def test_real_http_uses_same_persistent_store_as_cli(self):
        with TemporaryDirectory() as temp:
            disk = Station(Path(temp) / "station.sqlite")
            with CounterHTTP("127.0.0.1", 0, disk) as server:
                runner = Thread(
                    target=server.serve_forever, kwargs={"poll_interval": 0.02}
                )
                runner.start()
                root = f"http://127.0.0.1:{server.server_port}"
                try:
                    with urlopen(root + "/healthz", timeout=2) as response:
                        self.assertTrue(json.load(response)["ready"])
                    with urlopen(root + "/routes", timeout=2) as response:
                        routes = json.load(response)
                    self.assertIn("/actions/close", routes["POST"])
                    body = json.dumps(self.plan()).encode()
                    with urlopen(
                        Request(root + "/actions/declare", data=body), timeout=2
                    ) as response:
                        self.assertEqual(json.load(response)["run"], "practice")
                finally:
                    server.shutdown()
                    runner.join()
            self.assertEqual(
                disk.dispatch("inventory", {"run": "practice"})["records"], {"plan": 1}
            )
            disk.close()

    def test_existing_database_opens_during_other_write(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "station.sqlite"
            disk = Station(file)
            disk.dispatch("declare", self.plan())
            with disk.shelf.session(True):
                another = Station(file)
                self.assertEqual(
                    another.dispatch("describe", {"run": "practice"})["manifest"]["run"],
                    "practice",
                )
                another.close()
            disk.close()

    def test_page_for_unknown_step_is_not_empty_success(self):
        self.fault("no-step", "timeline", run="practice", after=0, limit=5)
