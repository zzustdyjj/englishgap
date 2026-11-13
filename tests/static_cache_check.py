"""Account-mode static assets must revalidate after a server deployment."""
import os
import tempfile

os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix="saturn_static_cache_"),
                  ACCOUNTS_ENABLED="1", ACCESS_PASSWORD="", LLM_MODEL="mock",
                  NIGHTLY_ORGANIZE="off")
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
for path in ("/static/saturn.html", "/static/saturn.js", "/static/saturn-art.js", "/static/core/transport.js",
             "/static/saturn-near-planet.jpg?v=cache-check"):
    response = client.get(path)
    assert response.status_code == 200, path
    assert response.headers.get("cache-control") == "no-cache", (path, response.headers)
    unchanged = client.get(path, headers={"If-None-Match": response.headers["etag"]})
    assert unchanged.status_code == 304, path
    assert unchanged.headers.get("cache-control") == "no-cache", path
assert client.get("/login").headers["cache-control"] == "no-store"
assert client.get("/api/version").status_code == 401
print("PASS: account-mode static GET/304 revalidate; login and authentication preserved")
