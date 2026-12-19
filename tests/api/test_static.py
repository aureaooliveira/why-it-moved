from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient

Builder = Callable[[Path], TestClient]


def test_serves_index_and_spa_fallback(client_with_static_dir: Builder, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html>dashboard</html>")
    (tmp_path / "app.js").write_text("console.log(1)")
    client = client_with_static_dir(tmp_path)
    assert "dashboard" in client.get("/").text
    assert "dashboard" in client.get("/some/unknown/path").text
    assert client.get("/app.js").text == "console.log(1)"
    assert client.get("/api/health").json() == {"status": "ok"}


def test_unknown_api_path_is_404_not_index(client_with_static_dir: Builder, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html>dashboard</html>")
    assert client_with_static_dir(tmp_path).get("/api/nope").status_code == 404


def test_path_traversal_falls_back_to_index(
    client_with_static_dir: Builder, tmp_path: Path
) -> None:
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<html>dashboard</html>")
    (tmp_path / "secret.txt").write_text("secret")
    client = client_with_static_dir(site)
    assert "secret" not in client.get("/%2e%2e/secret.txt").text


def test_without_static_dir_root_is_404(client_with_static_dir: Builder, tmp_path: Path) -> None:
    client = client_with_static_dir(tmp_path / "missing")
    assert client.get("/").status_code == 404
    assert client.get("/api/health").status_code == 200
