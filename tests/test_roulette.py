"""Challenge Roulette: reading a challenges folder, and who may start a game."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gamemaster import roulette
from gamemaster.app import create_app


def make_folder(root: Path) -> Path:
    """A Batocera-style challenges system: two category folders and a gamelist."""
    roms = root / "roms"
    (roms / "n64").mkdir(parents=True)
    real = roms / "n64" / "Kart.z64"
    real.write_bytes(b"rom")
    folder = root / "challenges"
    (folder / "Racing").mkdir(parents=True)
    (folder / "Fighting").mkdir()
    (folder / "Racing" / "Kart.z64").symlink_to(real)
    (folder / "Fighting" / "Brawl.iso").write_bytes(b"rom")
    (folder / "Fighting" / "Gone.iso").symlink_to(roms / "missing.iso")   # a broken link is skipped
    art = folder / "art.png"
    art.write_bytes(b"\x89PNG")
    (folder / "gamelist.xml").write_text(f"""<?xml version="1.0"?>
<gameList>
  <folder><path>./Racing</path><name>Racing</name><image>{art}</image></folder>
  <folder><path>./Fighting</path><name>Fighting</name></folder>
  <game><path>./Racing/Kart.z64</path><name>Super Kart</name><image>./art.png</image></game>
</gameList>""")
    (folder / "howto.yaml").write_text("""
Kart.z64:
  tagline: Kart racing
  mode: VS
  steps: [Choose 2 players, Pick VS]
Brawl.iso: not a mapping, ignored
""")
    return folder


def test_categories_follow_the_gamelist_order(tmp_path):
    cats = roulette.load(make_folder(tmp_path))
    assert [c.name for c in cats] == ["Racing", "Fighting"]
    assert [g.name for g in cats[0].games] == ["Super Kart"]
    assert [g.name for g in cats[1].games] == ["Brawl"]   # no gamelist entry: the file name
    assert cats[0].image is not None and cats[0].games[0].image is not None
    kart, brawl = cats[0].games[0], cats[1].games[0]
    assert (kart.tagline, kart.mode, kart.steps) == ("Kart racing", "VS", ["Choose 2 players", "Pick VS"])
    assert (brawl.tagline, brawl.mode, brawl.steps) == ("", "", [])


def test_a_broken_howto_file_is_ignored(tmp_path):
    folder = make_folder(tmp_path)
    (folder / "howto.yaml").write_text("Kart.z64: [unclosed")
    assert roulette.load(folder)[0].games[0].steps == []


def test_no_folder_means_no_games(tmp_path):
    assert roulette.load(None) == []
    assert roulette.load(tmp_path / "nowhere") == []


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_CHALLENGES", str(make_folder(tmp_path)))
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765)) as c:
        yield c


def test_page_gets_names_and_image_urls_not_paths(client):
    data = client.get("/api/roulette").json()
    assert data["categories"][0]["games"][0] == {"name": "Super Kart", "image": "/api/roulette/image/0/0",
                                                     "tagline": "Kart racing", "mode": "VS", "steps": ["Choose 2 players", "Pick VS"]}
    assert "challenges" not in str(data)
    assert client.get("/api/roulette/image/0/0").status_code == 200
    assert client.get("/api/roulette/image/1/0").status_code == 404   # Brawl has no art
    assert client.get("/api/roulette/image/9").status_code == 404


def test_playing_needs_the_console(client, tmp_path, monkeypatch):
    # No GM_CHAIN: not on a console, so nothing can start.
    assert client.post("/api/roulette/play", json={"category": 0, "game": 0}).status_code == 403
    assert client.get("/api/roulette").json()["can_play"] is False


def test_play_hands_off_and_closes_the_screen(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    quit_file = tmp_path / "quit"
    started = []
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    monkeypatch.setenv("GM_CHAIN", "/bin/true")
    monkeypatch.setenv("GM_QUIT_FILE", str(quit_file))
    monkeypatch.setenv("GM_RETURN_ROM", "/roms/roulette.sh")
    monkeypatch.setattr(roulette, "start_game", lambda chain, game, back: started.append((chain, game.path, back)))
    # The test client's address isn't the console's own: pretend it is, like the TV.
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765), client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/roulette").json()["can_play"] is True
        res = c.post("/api/roulette/play", json={"category": 0, "game": 0})
        assert res.status_code == 200, res.text
        assert res.json()["name"] == "Super Kart"
        assert started == [("/bin/true", folder / "Racing" / "Kart.z64", "/roms/roulette.sh")]
        assert quit_file.exists()
        assert c.post("/api/roulette/play", json={"category": 0, "game": 5}).status_code == 404
