"""CASTLE's sound files (frontend/castle/static/audio): what the page may ask for is there, credited,
with a licence and small; made by scripts/audio/prep.py. The player's own tests: e2e/castle/sound.test.js."""
import importlib.util
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
AUDIO = ROOT / "frontend" / "castle" / "static" / "audio"
_spec = importlib.util.spec_from_file_location("castle_audio_prep", ROOT / "scripts" / "audio" / "prep.py")
prep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prep)
MAN = json.loads((AUDIO / "manifest.json").read_text(encoding="utf-8"))


def test_every_file_listed_is_there_and_nothing_else():
    assert prep.check(AUDIO) == 0


def test_every_recording_is_credited_with_its_licence_and_its_page():
    text = (AUDIO / "CREDITS.md").read_text(encoding="utf-8")
    for name, e in MAN["effects"].items():
        c = e["credit"]
        assert c["licence"].startswith("CC0 1.0"), name
        assert c["source"].startswith("https://archive.org/details/") and c["recording"], name
        assert c["source"] in text and f"`{name}`" in text, name
        size = (AUDIO / e["file"].split("?")[0]).stat().st_size
        assert size <= 60_000 and e["seconds"] <= 5, (name, size)
    for name, e in MAN["music"].items():
        assert e["credit"]["author"] == prep.MUSIC_AUTHOR, name


def test_the_page_and_the_script_agree_on_the_names():
    js = (ROOT / "frontend/castle/static/js/sound-cues.js").read_text(encoding="utf-8")
    for name in ("lobby-4", "tm-battle", "ie-war", "winter", "tm-diplomacy", "ie-diplomacy"):
        assert name in prep.MUSIC and f"'{name}'" in js
    assert len(prep.MUSIC) == 33
    from app.castle.deck_engine import _TM_PLAYERS           # the powers of the fanfares are the games' own
    from app.castle.games.ie.prep import PLAYERS
    ours = {n[len("win-"):] for n in prep.MUSIC if n.startswith("win-")}
    assert ours == {f"tm-{p}" for p in _TM_PLAYERS} | {f"ie-{'britain' if p == 'uk' else p}" for p in PLAYERS}
