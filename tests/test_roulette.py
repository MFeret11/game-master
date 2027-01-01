"""Cabinet of Challenge: reading a challenges folder, and who may start a game."""

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from gamemaster.app import create_app
from gamemaster.roulette import games, played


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
  <game><path>./Racing/Kart.z64</path><name>Super Kart</name><image>./art.png</image>
        <releasedate>19960814T000000</releasedate></game>
</gameList>""")
    (folder / "howto.yaml").write_text("""
Kart.z64:
  tagline: Kart racing
  mode: VS
  steps: [Choose 2 players, Pick VS]
  rule: One race, not a cup
  minutes: 4
  easy: true
  controls: Hold A to go
Brawl.iso: not a mapping, ignored
""")
    return folder


def test_categories_follow_the_gamelist_order(tmp_path):
    cats = games.load(make_folder(tmp_path))
    assert [c.name for c in cats] == ["Racing", "Fighting"]
    assert [g.name for g in cats[0].games] == ["Super Kart"]
    assert [g.name for g in cats[1].games] == ["Brawl"]   # no gamelist entry: the file name
    assert cats[0].image is not None and cats[0].games[0].image is not None
    kart, brawl = cats[0].games[0], cats[1].games[0]
    assert (kart.tagline, kart.mode, kart.steps) == ("Kart racing", "VS", ["Choose 2 players", "Pick VS"])
    assert (brawl.tagline, brawl.mode, brawl.steps) == ("", "", [])
    assert (kart.rule, brawl.rule) == ("One race, not a cup", "")   # only where it isn't obvious
    assert (kart.minutes, kart.easy, kart.controls) == (4, True, "Hold A to go")
    assert (brawl.minutes, brawl.easy, brawl.controls) == (0, False, "")   # not written down: nothing shown


def test_odd_minutes_and_easy_values_mean_none(tmp_path):
    folder = make_folder(tmp_path)
    (folder / "howto.yaml").write_text("Kart.z64:\n  minutes: about five\n  easy: yes please\n"
                                       "Brawl.iso:\n  minutes: true\n")
    kart, brawl = (c.games[0] for c in games.load(folder))
    assert (kart.minutes, kart.easy, brawl.minutes) == (0, False, 0)


def test_a_series_is_familiar_when_one_of_its_games_is(tmp_path):
    folder = make_folder(tmp_path)
    series = folder / "Racing" / "Rally"
    series.mkdir()
    for name in ("Rally 1.iso", "Rally 2.iso"):
        (series / name).write_bytes(b"rom")
    (folder / "howto.yaml").write_text("Rally 2.iso: {familiar: true}\nKart.z64: {familiar: sure}\n")
    racing = next(c for c in games.as_json(games.load(folder)) if c["name"] == "Racing")
    sent = {g["name"]: g for g in racing["games"]}
    assert sent["Rally"]["familiar"] and not sent["Super Kart"]["familiar"]   # only a plain true counts
    assert [v["familiar"] for v in sent["Rally"]["versions"]] == [False, True]


def test_the_card_gets_the_year_from_the_release_date(tmp_path):
    cats = games.load(make_folder(tmp_path))
    sent = {g["name"]: g for c in games.as_json(cats) for g in c["games"]}
    assert sent["Super Kart"]["year"] == "1996"
    assert sent["Brawl"]["year"] == ""   # no gamelist entry: no year


def test_a_game_with_a_screenshot_and_a_box_sends_both(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    (folder / "box.png").write_bytes(b"\x89PNG box")
    gamelist = folder / "gamelist.xml"
    gamelist.write_text(gamelist.read_text().replace("<image>./art.png</image>\n",
                                                     "<image>./art.png</image><thumbnail>./box.png</thumbnail>\n"))
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765)) as c:
        kart = c.get("/api/roulette").json()["categories"][0]["games"][0]
        assert kart["image"] == "/api/roulette/image/0/0" and kart["box"] == "/api/roulette/box/0/0"
        assert c.get(kart["box"]).content == b"\x89PNG box"
        assert c.get("/api/roulette/box/1/0").status_code == 404   # Brawl: no box


def test_a_broken_howto_file_is_ignored(tmp_path):
    folder = make_folder(tmp_path)
    (folder / "howto.yaml").write_text("Kart.z64: [unclosed")
    assert games.load(folder)[0].games[0].steps == []


def test_no_folder_means_no_games(tmp_path):
    assert games.load(None) == []
    assert games.load(tmp_path / "nowhere") == []


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_CHALLENGES", str(make_folder(tmp_path)))
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765)) as c:
        yield c


def test_page_gets_names_and_image_urls_not_paths(client):
    data = client.get("/api/roulette").json()
    assert data["categories"][0]["games"][0] == {"name": "Super Kart", "image": "/api/roulette/image/0/0", "box": None,
                                                     "tagline": "Kart racing", "mode": "VS", "steps": ["Choose 2 players", "Pick VS"], "rule": "One race, not a cup",
                                                     "minutes": 4, "controls": "Hold A to go", "easy": True, "familiar": False,
                                                     "formats": ["1v1", "2v2", "ffa"], "system": "n64", "console": "Nintendo 64",
                                                     "logo": None, "year": "1996", "played": False, "versions": []}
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
    monkeypatch.setattr(played, "start_game",
                        lambda chain, game, back, flag: started.append((chain, game.path, back, flag)))
    # The test client's address isn't the console's own: pretend it is, like the TV.
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765), client=("127.0.0.1", 5000)) as c:
        assert c.get("/api/roulette").json()["can_play"] is True
        res = c.post("/api/roulette/play", json={"category": 0, "game": 0})
        assert res.status_code == 200, res.text
        assert res.json()["name"] == "Super Kart"
        assert started == [("/bin/true", folder / "Racing" / "Kart.z64", "/roms/roulette.sh",
                            tmp_path / "data" / "started")]
        assert quit_file.exists()
        assert c.post("/api/roulette/play", json={"category": 0, "game": 5}).status_code == 404


def add_series(folder: Path) -> None:
    """Fighting/Street Kombat holds two games; Fighting/Lonely holds one."""
    series = folder / "Fighting" / "Street Kombat"
    series.mkdir()
    (series / "SK2.iso").write_bytes(b"rom")
    (series / "SK3.iso").write_bytes(b"rom")
    (folder / "Fighting" / "Lonely").mkdir()
    (folder / "Fighting" / "Lonely" / "Solo.iso").write_bytes(b"rom")
    with (folder / "howto.yaml").open("a") as f:
        f.write("Street Kombat:\n  tagline: Punching\n  rule: Two rounds\n  minutes: 3\nSK3.iso:\n  mode: Versus\n  formats: [2v2, 1v1]\n"
                "SK2.iso:\n  formats: [1v1, team-of-9]\n")


def test_a_series_is_one_game_with_versions(tmp_path):
    folder = make_folder(tmp_path)
    add_series(folder)
    fighting = games.load(folder)[1]
    assert [g.name for g in fighting.games] == ["Brawl", "Lonely", "Street Kombat"]   # a series of one keeps its name
    assert [v.name for v in fighting.games[1].versions] == ["Solo"]
    series = fighting.games[2]
    assert series.tagline == "Punching"
    assert series.rule == "Two rounds" and series.versions[0].rule == ""   # the page falls back to the series'
    assert series.minutes == 3 and series.versions[0].minutes == 0
    assert [v.name for v in series.versions] == ["SK2", "SK3"]
    assert series.versions[1].mode == "Versus"


def test_formats_say_which_challenges_a_game_suits(tmp_path):
    folder = make_folder(tmp_path)
    add_series(folder)
    brawl, lonely, series = games.load(folder)[1].games
    assert brawl.formats == ["1v1", "2v2", "ffa"]                 # none given: suits every challenge
    assert [v.formats for v in series.versions] == [["1v1"], ["1v1", "2v2"]]   # unknown ones dropped
    assert series.formats == ["1v1", "2v2"]                         # what any of its games suits
    sent = games.as_json(games.load(folder))[1]["games"]
    assert sent[2]["formats"] == ["1v1", "2v2"] and sent[2]["versions"][0]["formats"] == ["1v1"]


def test_played_games_sit_out_until_start_fresh(tmp_path):
    folder = make_folder(tmp_path)
    add_series(folder)
    data = tmp_path / "data"
    fighting = games.load(folder)[1]
    brawl, lonely, sk = fighting.games
    played.mark_played(data, fighting, sk)
    played.mark_played(data, fighting, brawl)
    assert played.load_played(data) == {"Fighting": ["Street Kombat", "Brawl"]}
    assert played.last_category(data) == "Fighting"
    flags = [g["played"] for g in games.as_json(games.load(folder), played.load_played(data))[1]["games"]]
    assert flags == [True, False, True]
    # Nothing comes back by itself, even once the whole category has been played.
    played.mark_played(data, fighting, lonely)
    assert played.load_played(data) == {"Fighting": ["Street Kombat", "Brawl", "Lonely"]}
    played.mark_played(data, fighting, brawl)   # picked by hand again: noted once
    assert played.load_played(data) == {"Fighting": ["Street Kombat", "Lonely", "Brawl"]}
    (data / "played.json").write_text("not json")
    assert played.load_played(data) == {}
    assert played.last_category(data) is None


def test_playing_a_series_needs_a_version(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    add_series(folder)
    started = []
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    monkeypatch.setenv("GM_CHAIN", "/bin/true")
    monkeypatch.setenv("GM_QUIT_FILE", str(tmp_path / "quit"))
    monkeypatch.setattr(played, "start_game", lambda chain, game, back, flag: started.append(game.path))
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765), client=("127.0.0.1", 5000)) as c:
        series = c.get("/api/roulette").json()["categories"][1]["games"][2]
        assert [v["name"] for v in series["versions"]] == ["SK2", "SK3"]
        assert c.post("/api/roulette/play", json={"category": 1, "game": 2}).status_code == 404
        assert c.post("/api/roulette/play", json={"category": 1, "game": 2, "version": 7}).status_code == 404
        res = c.post("/api/roulette/play", json={"category": 1, "game": 2, "version": 1, "format": "ffa"})
        assert res.json()["name"] == "SK3"
        # challenge-launch reads the picked file and format to choose a ready-to-play save.
        playing = json.loads((tmp_path / "data" / "playing.json").read_text())
        assert (playing["file"], playing["format"]) == ("SK3.iso", "ffa")
        assert started == [folder / "Fighting" / "Street Kombat" / "SK3.iso"]
        (tmp_path / "data" / "started").touch()   # gm-chain saw it start
        assert c.get("/api/roulette").json()["categories"][1]["games"][2]["played"] is True


def test_a_game_that_never_started_is_not_crossed_off(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    data = tmp_path / "data"
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    monkeypatch.setenv("GM_CHAIN", "/bin/true")
    monkeypatch.setenv("GM_QUIT_FILE", str(tmp_path / "quit"))
    monkeypatch.setattr(played, "start_game", lambda chain, game, back, flag: None)
    with TestClient(create_app(data_dir=data, port=8765), client=("127.0.0.1", 5000)) as c:
        (data / "started").touch()   # left over from an earlier game: must not count
        assert c.post("/api/roulette/play", json={"category": 0, "game": 0, "format": "bogus"}).status_code == 200
        assert json.loads((data / "playing.json").read_text())["format"] is None   # unknown format: none
        # The cabinet comes back without gm-chain having seen the game start.
        assert c.get("/api/roulette").json()["categories"][0]["games"][0]["played"] is False
        assert played.last_category(data) is None
        # Next time it starts, it counts.
        c.post("/api/roulette/back?here=true")
        assert c.post("/api/roulette/play", json={"category": 0, "game": 0}).status_code == 200
        (data / "started").touch()
        assert c.get("/api/roulette").json()["categories"][0]["games"][0]["played"] is True
        assert played.last_category(data) == "Racing"


def test_opening_the_cabinet_during_a_hand_off_does_not_lose_the_game(tmp_path, monkeypatch):
    """A stray button press can open the cabinet again before the picked game starts
    (gm-chain closes it). Loading its page must not forget which game was picked."""
    folder = make_folder(tmp_path)
    data = tmp_path / "data"
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    monkeypatch.setenv("GM_CHAIN", "/bin/true")
    monkeypatch.setenv("GM_QUIT_FILE", str(tmp_path / "quit"))
    monkeypatch.setattr(played, "start_game", lambda chain, game, back, flag: None)
    with TestClient(create_app(data_dir=data, port=8765), client=("127.0.0.1", 5000)) as c:
        c.post("/api/roulette/play", json={"category": 0, "game": 0, "format": "1v1"})
        assert c.get("/api/roulette").json()["categories"][0]["games"][0]["played"] is False
        assert json.loads((data / "playing.json").read_text())["format"] == "1v1"   # challenge-launch still needs it
        (data / "started").touch()   # the game starts after all
        assert c.get("/api/roulette").json()["categories"][0]["games"][0]["played"] is True
        assert not (data / "playing.json").exists() and not (data / "started").exists()


def test_gm_chain_forgets_a_game_that_could_not_start(tmp_path):
    """gm-chain clears the note itself when the launch fails, and only then."""
    script = (Path(__file__).resolve().parent.parent / "batocera" / "gm-chain").read_text()
    forget = next(line for line in script.splitlines() if line.startswith("forget()"))
    (tmp_path / "playing.json").write_text("{}")
    (tmp_path / "played.json").write_text("{}")
    subprocess.run(["bash", "-c", f'STARTED="$1"; {forget}\nforget', "_", str(tmp_path / "started")], check=True)
    assert [f.name for f in tmp_path.iterdir()] == ["played.json"]
    subprocess.run(["bash", "-c", f'STARTED=""; {forget}\nforget'], check=True, cwd=tmp_path)   # no file given: nothing to do
    assert script.count("\n    forget\n") == 1


def test_a_hand_off_keeps_the_page_and_leaves_the_buttons_to_the_game(tmp_path, monkeypatch):
    """The launcher steps aside instead of closing, and until the game is over the page
    behind it hears nothing from the controllers."""
    monkeypatch.setenv("GM_CHALLENGES", str(make_folder(tmp_path)))
    monkeypatch.setenv("GM_CHAIN", "/bin/true")
    monkeypatch.setenv("GM_QUIT_FILE", str(tmp_path / "quit"))
    monkeypatch.setenv("GM_GAMEPADS", "1")
    monkeypatch.setattr(played, "start_game", lambda chain, game, back, flag: None)

    def greeting(c):
        with c.websocket_connect("/ws") as tv:
            kinds = []
            while (kind := tv.receive_json()["type"]) != "phones":
                kinds.append(kind)
            return kinds

    with TestClient(create_app(data_dir=tmp_path / "data", port=8765), client=("192.168.1.9", 5000)) as phone:
        assert phone.post("/api/roulette/back").status_code == 403
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765), client=("127.0.0.1", 5000)) as c:
        assert "pads" in greeting(c)
        c.post("/api/roulette/play", json={"category": 0, "game": 0})
        launcher = (Path(__file__).resolve().parent.parent / "batocera" / "launch.sh").read_text()
        assert f'"{(tmp_path / "quit").read_text()}" ]' in launcher      # the word the launcher looks for
        assert "pads" not in greeting(c)
        with c.websocket_connect("/ws") as tv:
            c.post("/api/roulette/back")
            assert any(tv.receive_json()["type"] == "get_ready" for _ in range(8))
        assert "pads" not in greeting(c)                                 # the game is still on
        assert c.post("/api/roulette/play", json={"category": 0, "game": 0}).status_code == 409
        c.post("/api/roulette/back?here=true")
        assert "pads" in greeting(c)
        # The page is back, but the last game is still shutting down: the next one waits for it.
        monkeypatch.setenv("GM_WAITING_FILE", str(tmp_path / "waiting"))
        (tmp_path / "waiting").write_text("launcher")
        assert c.post("/api/roulette/play", json={"category": 0, "game": 0}).json()["error"] == "one_moment"
        (tmp_path / "waiting").unlink()
        assert c.post("/api/roulette/play", json={"category": 0, "game": 0}).status_code == 200


def test_start_fresh_is_console_only_and_forgets_everything(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    data = tmp_path / "data"
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    racing = games.load(folder)[0]
    with TestClient(create_app(data_dir=data, port=8765)) as phone:
        played.mark_played(data, racing, racing.games[0])
        assert phone.post("/api/roulette/reset").status_code == 403
        assert played.last_category(data) == "Racing"
    with TestClient(create_app(data_dir=data, port=8765), client=("127.0.0.1", 5000)) as tv:
        assert tv.post("/api/roulette/reset").status_code == 200
        assert played.load_played(data) == {} and played.last_category(data) is None
        assert tv.post("/api/roulette/reset").status_code == 200   # nothing to forget is fine


def test_the_card_names_the_console_and_shows_its_logo(tmp_path, monkeypatch):
    folder = make_folder(tmp_path)
    logos = tmp_path / "logos"
    logos.mkdir()
    (logos / "n64.svg").write_text("<svg/>")
    (logos / "secret.svg").write_text("<svg/>")
    monkeypatch.setenv("GM_CHALLENGES", str(folder))
    monkeypatch.setenv("GM_CONSOLE_LOGOS", str(logos))
    with TestClient(create_app(data_dir=tmp_path / "data", port=8765)) as c:
        games = [g for cat in c.get("/api/roulette").json()["categories"] for g in cat["games"]]
        kart, brawl = games
        assert (kart["console"], kart["logo"]) == ("Nintendo 64", "/api/roulette/logo/n64")
        assert (brawl["console"], brawl["logo"]) == ("", None)   # not a link: the console is unknown
        assert c.get("/api/roulette/logo/n64").text == "<svg/>"
        assert c.get("/api/roulette/logo/secret").status_code == 404   # only known consoles
        assert c.get("/api/roulette/logo/..%2Fsecret").status_code == 404


def test_art_the_menu_rewrote_from_its_home_folder_still_shows(tmp_path, monkeypatch):
    """Once a game is played the Batocera menu rewrites its art as ~/../roms/...;
    ~ is the menu's home folder."""
    folder = make_folder(tmp_path)
    home = tmp_path / "system"
    home.mkdir()
    (tmp_path / "roms" / "n64" / "box.png").write_bytes(b"\x89PNG")
    gamelist = folder / "gamelist.xml"
    gamelist.write_text(gamelist.read_text().replace("<image>./art.png</image>", "<image>~/../roms/n64/box.png</image>"))
    monkeypatch.setenv("GM_ES_HOME", str(home))
    kart = games.load(folder)[0].games[0]
    assert kart.image is not None and kart.image.name == "box.png"
