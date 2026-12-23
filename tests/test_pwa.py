import json
from pathlib import Path

from fastapi.testclient import TestClient

from eaaf_work.app import create_app


def test_installable_shell_and_public_worker():
    assets = Path(__file__).resolve().parents[1] / "chat"
    manifest = json.loads((assets / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    for icon in manifest["icons"]:
        assert (assets / Path(icon["src"]).name).read_bytes().startswith(b"\x89PNG")
    with TestClient(create_app()) as client:
        for path in ("/", "/settings", "/applications/tasks", "/applications/expenses"):
            response = client.get(path)
            # Tasks and expenses require sign-in in the default key-only demo.
            if response.status_code == 200:
                assert "manifest.webmanifest" in response.text
                assert "worker-src 'self'" in response.headers["content-security-policy"]
        worker = client.get("/sw.js")
        assert worker.status_code == 200
        assert worker.headers["service-worker-allowed"] == "/"
        assert "ACTIVATE_UPDATE" in worker.text
        assert client.get("/api/app-version").json()["version"] == "1.0.0"
        assert "Check for updates" in client.get("/settings").text
        assert client.get("/assets/offline.html").status_code == 200
