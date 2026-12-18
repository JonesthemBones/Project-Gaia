import json
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from unittest.mock import patch

from App.Backend import Gaia
import GaiaUpdater


class GaiaUpdaterTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.root_patch = patch.object(GaiaUpdater, "ROOT_DIR", self.root)
        self.root_patch.start()
        self.local_revision = "a" * 40
        self.remote_revision = "b" * 40
        self.remote_is_fast_forward = True
        self.tracked_changes = ""
        self.has_git_checkout = True
        self.changed_files = ["App/Backend/Gaia.py"]
        self.remote_contents = {}

        for relative_path in GaiaUpdater.UPDATE_FILE_PATHS:
            local_path = self.root.joinpath(*relative_path.split("/"))
            local_path.parent.mkdir(parents=True, exist_ok=True)
            content = ("local " + relative_path + "\n").encode("utf-8")
            local_path.write_bytes(content)
            self.remote_contents[relative_path] = content
        self.remote_contents["App/Backend/Gaia.py"] = b"updated Gaia source\n"

        self.git_patch = patch("GaiaUpdater._run_git", side_effect=self._fake_git)
        self.git_patch.start()

    def tearDown(self):
        self.git_patch.stop()
        self.root_patch.stop()
        self.temporary_directory.cleanup()

    def _fake_git(self, args, failure_message, allow_failure=False):
        command = args[0]
        if command == "rev-parse" and args[1] == "--show-toplevel":
            if not self.has_git_checkout:
                raise GaiaUpdater.UpdateError(failure_message)
            output = str(self.root)
        elif command == "remote":
            output = "https://github.com/JonesthemBones/Project-Gaia.git"
        elif command == "symbolic-ref":
            output = "main"
        elif command == "rev-parse" and args[1] == "--verify":
            output = (
                self.local_revision
                if args[2] == "HEAD"
                else self.remote_revision
            )
        elif command == "merge-base":
            return subprocess.CompletedProcess(
                args,
                0 if self.remote_is_fast_forward else 1,
                "",
                "",
            )
        elif command == "diff":
            output = "\n".join(self.changed_files)
        elif command == "status":
            output = self.tracked_changes
        elif command == "merge":
            for relative_path in self.changed_files:
                if relative_path not in self.remote_contents:
                    continue
                target = self.root.joinpath(*relative_path.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(self.remote_contents[relative_path])
            self.local_revision = self.remote_revision
            output = ""
        elif command == "fetch":
            output = ""
        else:
            raise AssertionError("Unexpected Git command: " + " ".join(args))
        return subprocess.CompletedProcess(args, 0, output, "")

    def test_check_reports_available_fast_forward_updates(self):
        result = GaiaUpdater.check_for_updates()

        self.assertTrue(result["available"])
        self.assertEqual(result["latest_commit"], self.remote_revision[:7])
        self.assertEqual(result["files"], ["App/Backend/Gaia.py"])

    def test_check_explains_zip_downloads_are_not_git_checkouts(self):
        self.has_git_checkout = False

        with self.assertRaisesRegex(GaiaUpdater.UpdateError, "ZIP downloads"):
            GaiaUpdater.check_for_updates()

    def test_check_reports_no_update_when_revisions_match(self):
        self.remote_revision = self.local_revision

        result = GaiaUpdater.check_for_updates()

        self.assertFalse(result["available"])
        self.assertEqual(result["files"], [])

    def test_update_backs_up_app_and_preserves_user_files(self):
        settings_path = self.root / ".env"
        settings_path.write_text("GAIA_MODEL=keep-this-local", encoding="utf-8")
        data_path = self.root / "Data" / "config.json"
        data_path.parent.mkdir(parents=True)
        data_path.write_text('{"keep": true}', encoding="utf-8")
        custom_data_path = self.root / "Data" / "my-notes.txt"
        custom_data_path.write_text("keep this too", encoding="utf-8")
        app_path = self.root / "App" / "Backend" / "Gaia.py"
        original_app = app_path.read_bytes()

        result = GaiaUpdater.apply_update()

        self.assertTrue(result["updated"])
        self.assertEqual(
            app_path.read_bytes(), self.remote_contents["App/Backend/Gaia.py"]
        )
        backup_path = (
            self.root / result["backup_path"] / "App" / "Backend" / "Gaia.py"
        )
        self.assertEqual(backup_path.read_bytes(), original_app)
        self.assertEqual(
            settings_path.read_text(encoding="utf-8"), "GAIA_MODEL=keep-this-local"
        )
        self.assertEqual(data_path.read_text(encoding="utf-8"), '{"keep": true}')
        self.assertEqual(custom_data_path.read_text(encoding="utf-8"), "keep this too")

    def test_update_refuses_tracked_local_changes(self):
        self.tracked_changes = " M App/Backend/Gaia.py\n"
        app_path = self.root / "App" / "Backend" / "Gaia.py"
        original_app = app_path.read_bytes()

        with self.assertRaisesRegex(GaiaUpdater.UpdateError, "local changes"):
            GaiaUpdater.apply_update()

        self.assertEqual(app_path.read_bytes(), original_app)
        self.assertFalse((self.root / "Data" / "updates").exists())

    def test_update_refuses_a_diverged_local_branch(self):
        self.remote_is_fast_forward = False

        with self.assertRaisesRegex(GaiaUpdater.UpdateError, "diverged"):
            GaiaUpdater.check_for_updates()

    def test_http_endpoints_use_the_standalone_updater(self):
        check_result = {"available": False, "latest_commit": "abcdef0", "files": []}
        apply_result = {
            "updated": True,
            "latest_commit": "abcdef0",
            "files": ["App/Backend/Gaia.py"],
            "backup_path": "Data/updates/backups/test",
        }
        server = ThreadingHTTPServer(("127.0.0.1", 0), Gaia.GaiaHandler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        base_url = "http://127.0.0.1:{}".format(server.server_port)
        try:
            with urlopen(base_url + "/") as response:
                page = response.read()
                self.assertIn(b"<title>Gaia</title>", page)
                self.assertLess(page.index(b"/markdown.js"), page.index(b"/app.js"))
            with urlopen(base_url + "/app.js") as response:
                self.assertIn(b"checkForUpdates", response.read())
            with urlopen(base_url + "/markdown.js") as response:
                self.assertIn(b"GaiaMarkdown", response.read())
            with urlopen(base_url + "/style.css") as response:
                self.assertIn(b".update-notice", response.read())
            with patch.object(Gaia, "check_for_updates", return_value=check_result):
                with urlopen(base_url + "/api/updates") as response:
                    self.assertEqual(json.loads(response.read()), check_result)
            with patch.object(Gaia, "apply_update", return_value=apply_result):
                request = Request(
                    base_url + "/api/updates",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request) as response:
                    self.assertEqual(json.loads(response.read()), apply_result)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join()


if __name__ == "__main__":
    unittest.main()
