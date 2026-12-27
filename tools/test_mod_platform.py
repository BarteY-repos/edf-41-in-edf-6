"""python tools/test_mod_platform.py: the installation of the Mod Platform, against a local server and made-up DLLs."""
import contextlib
import hashlib
import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mod_platform as mp  # noqa: E402

NEW = {name: b"MZ mod-platform version 1.2.4 EDF6ML " + name.encode() for name in mp.FILES}


def make_zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in {**files, "README.md": b"x", "../evil.dll": b"MZ"}.items():
            archive.writestr(name, content)
    return data.getvalue()


class Test(unittest.TestCase):
    def setUp(self):
        self.pages = pages = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                data = pages.get(self.path, b"")
                if self.path == pages.get("noise"):
                    self.wfile.write(b"not an answer\r\n\r\n")
                    return
                self.send_response(200 if self.path in pages else 404)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data[:-9] if self.path == pages.get("cut") else data)

            def log_message(self, *_):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.game = Path(temp.name) / "EDF 6"
        self.game.mkdir()

    def publish(self, files=NEW, digest=None):
        data = make_zip(files)
        self.pages["/z"] = data
        self.pages["/api"] = json.dumps({"tag_name": "v1.2.4", "assets": [
            {"name": "EDF6-Mod-Platform-1.2.4-win-x64.zip", "browser_download_url": self.url + "/z",
             "digest": digest or "sha256:" + hashlib.sha256(data).hexdigest()}]}).encode()

    def ensure(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return mp.ensure(self.game, self.url + "/api"), out.getvalue()

    def tree(self):
        return {p.relative_to(self.game).as_posix(): p.read_bytes() for p in self.game.rglob("*") if p.is_file()}

    def put(self, files):
        for name, content in files.items():
            (self.game / name).parent.mkdir(parents=True, exist_ok=True)
            (self.game / name).write_bytes(content)

    def test_clean_game(self):
        self.publish()
        self.assertTrue(self.ensure()[0])
        self.assertEqual(self.tree(), NEW)
        self.assertEqual(mp.installed_version(self.game), "1.2.4")

    def test_old_loader_is_backed_up_and_mods_stay(self):
        old = {"winmm.dll": b"MZ other loader", "Mods/Plugins/Patcher.dll": b"MZ old patcher"}
        mods = {"Mods/Plugins/Some.dll": b"MZ mod", "Mods/OBJECT/A.SGO": b"sgo", "ModLoader.ini": b"ini"}
        self.put({**old, **mods})
        self.publish()
        self.assertIsNone(mp.installed_version(self.game))
        self.assertTrue(self.ensure()[0])
        tree = self.tree()
        saved = {k.split("/", 3)[3]: tree.pop(k) for k in list(tree) if k.startswith("Mods/_EDF41_Backups/mod_loader_")}
        self.assertEqual(saved, old)
        self.assertEqual(tree, {**mods, **NEW})

    def test_present_platform_is_not_touched(self):
        for text in (b"MZ mod-platform version 1.2.3-test.1 EDF6ML", b"MZ EDF6ML"):
            self.put({**NEW, "winmm.dll": text})
            before = self.tree()
            self.assertEqual(self.ensure(), (True, ""))   # nothing is published: a request would fail
            self.assertEqual(self.tree(), before)

    def test_failures_change_nothing(self):
        self.put({"winmm.dll": b"MZ other loader"})
        before = self.tree()
        bad = [lambda: self.pages.clear(),                                       # no network
               lambda: self.publish(digest="sha256:" + "0" * 64),                # damaged download
               lambda: (self.publish(), self.pages.update(cut="/z")),            # broken off download
               lambda: (self.publish(), self.pages.update(noise="/z")),          # not HTTP
               lambda: self.publish({"winmm.dll": b"MZ"}),                       # incomplete ZIP
               lambda: self.publish({**NEW, "winmm.dll": b"<html>"})]            # not a DLL
        for prepare in bad:
            self.pages.pop("cut", None)
            self.pages.pop("noise", None)
            prepare()
            ok, text = self.ensure()
            self.assertFalse(ok)
            self.assertIn(mp.RELEASES, text)
            self.assertEqual(self.tree(), before)

    def test_locked_file_rolls_back(self):
        self.put({"winmm.dll": b"MZ other loader"})
        self.publish()
        real = mp.os.replace

        def replace(a, b):
            if str(b).endswith("Patcher.dll"):
                raise PermissionError(13, "Permission denied", str(b))
            real(a, b)
        with mock.patch.object(mp.os, "replace", replace):
            ok, text = self.ensure()
        self.assertFalse(ok)
        self.assertIn("Is EDF 6 running?", text)
        tree = {k: v for k, v in self.tree().items() if "_EDF41_Backups" not in k}
        self.assertEqual(tree, {"winmm.dll": b"MZ other loader"})

    def test_old_versions(self):
        self.assertEqual([mp.is_old(v) for v in ("unknown", "1.2.3", "1.2.4-test.9", "1.2.4", "1.10.0")],
                         [True, True, False, False, False])


if __name__ == "__main__":
    unittest.main()
