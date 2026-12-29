"""The problem log (gamemaster/problems.py): what's in it after a party goes wrong."""

import pytest
from fastapi.testclient import TestClient

from gamemaster import problems
from gamemaster.app import create_app
from gamemaster.paths import STATIC

PHONE = {"user-agent": "Pixel Chrome", "host": "10.0.0.5:8000"}


@pytest.fixture
def app(tmp_path):
    return create_app(data_dir=tmp_path, port=8765)


def lines(tmp_path) -> list[str]:
    return (tmp_path / problems.FILE).read_text(encoding="utf-8").splitlines()


def test_a_phones_visit_can_be_followed(app, tmp_path):
    with TestClient(app) as client:
        client.get("/buzz", headers=PHONE)
        with client.websocket_connect("/ws?page=/buzz", headers=PHONE) as ws:
            ws.receive_json()
    started, opened, connected, left = lines(tmp_path)
    assert "Game Master started" in started
    assert "/buzz opened" in opened and "to 10.0.0.5:8000, Pixel Chrome" in opened   # which address it used, too
    assert "/buzz connected" in connected
    assert "/buzz left (code 1000)" in left


def test_an_error_on_a_page_is_one_line_however_it_is_written(app, tmp_path):
    with TestClient(app) as client:
        answer = client.post("/api/problem", json={"page": "/judge", "problem": "x is null\n2026-12-31 forged line" + "!" * 5000})
    assert answer.status_code == 200
    *_, last = lines(tmp_path)
    assert len(lines(tmp_path)) == 2                 # the start, and this
    assert "error on /judge: x is null 2026-12-31 forged line" in last
    assert len(last) < 1000


def test_a_crash_in_the_server_leaves_its_traceback(app, tmp_path):
    @app.get("/broken")
    async def broken():
        raise ValueError("a bug")

    with TestClient(app, raise_server_exceptions=False) as client:
        assert client.get("/broken").status_code == 500
    log = "\n".join(lines(tmp_path))
    assert "the server failed on GET /broken" in log and "ValueError: a bug" in log


def test_the_log_stays_small(app, tmp_path, monkeypatch):
    monkeypatch.setattr(app.state.server.problems.log.handlers[0], "maxBytes", 2000)
    with TestClient(app) as client:
        for _ in range(50):
            client.post("/api/problem", json={"problem": "again"})
    assert sum(f.stat().st_size for f in tmp_path.glob("problems.log*")) <= 4000


def test_every_page_loads_the_reporter_before_its_own_script():
    for page in STATIC.rglob("*.html"):
        html = page.read_text(encoding="utf-8")
        assert 0 < html.find("/static/shared/problems.js") < html.find('type="module"'), page
