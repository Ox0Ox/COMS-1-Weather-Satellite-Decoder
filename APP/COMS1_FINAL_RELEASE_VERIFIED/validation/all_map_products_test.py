"""Exercise DN and provisional-BT map products for every archived observation."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from backend.main import app, MANIFEST

client = TestClient(app)
checks = 0
for item in MANIFEST:
    for product in ("dn", "bt"):
        metadata = client.get(f"/api/map/{item['id']}", params={"product": product})
        assert metadata.status_code == 200, (item["id"], product, metadata.text)
        payload = metadata.json()
        assert payload.get("image_url"), (item["id"], product, "missing image_url")
        image = client.get(payload["image_url"])
        assert image.status_code == 200, (item["id"], product, image.text[:200])
        assert image.headers.get("content-type", "").startswith("image/png")
        assert image.content.startswith(b"\x89PNG\r\n\x1a\n")
        checks += 1
print(f"PASS: {checks} DN/BT map metadata and PNG combinations across all {len(MANIFEST)} observations.")
