#!/usr/bin/env python3
"""CASTLE's sound files: made ready here, listed in frontend/castle/static/audio/manifest.json.

    python3 scripts/audio/prep.py music FOLDER     the site owner's pieces (WAV, MP3, FLAC, OGG or M4A)
    python3 scripts/audio/prep.py effects FOLDER   the recorded effects, cut again from their sources
    python3 scripts/audio/prep.py credits          CREDITS.md, written from the manifest
    python3 scripts/audio/prep.py check            every file listed is there, and nothing else is

Needs ffmpeg and nothing else. `music` takes the files whose name is one of MUSIC (lobby-1.wav,
tm-3.mp3...); any other name is reported and left alone, and a piece not in the folder keeps what the
manifest already has. For each: the silence at both ends off, a half-second fade at the end, a constant
gain to -18 LUFS (the true peak never over -1.5 dBTP; nothing is compressed), MP3 VBR.
`effects` looks in FOLDER for <effect>.<extension>, the recording named in EFFECTS below (its page
says which file to download). Every file's URL ends in ?v=<hash of its bytes>, so a new version is
fetched again and an old one stays in the browser's cache.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

AUDIO = Path(__file__).resolve().parents[2] / "frontend" / "castle" / "static" / "audio"
EXT = (".wav", ".mp3", ".flac", ".ogg", ".m4a")
MUSIC_AUTHOR = "The site owner, made with Suno"
MUSIC_LUFS, FX_LUFS, PEAK = -18.0, -18.0, -1.5
SILENCE = "-60dB"

TM_WIN = {"spain": "Spain", "portugal": "Portugal", "france": "France", "muslim": "the Muslim player"}
IE_WIN = {"britain": "the UK", "france": "France", "germany": "Germany", "austria": "Austria-Hungary",
          "russia": "Russia", "ottoman": "the Ottoman Empire"}
# name -> the title the page shows
MUSIC = {
    **{f"lobby-{i}": f"Between games, {i}" for i in range(1, 5)},
    **{f"tm-{i}": f"Tanto Monta, Turn {i}" for i in range(1, 8)},
    "tm-battle": "Tanto Monta, battle",
    **{f"ie-{i}": f"Imperial Elegy, Turn {i}" for i in range(1, 8)},
    "ie-war": "Imperial Elegy, war",
    "winter": "Winter",
    "tm-diplomacy": "Tanto Monta, diplomacy",
    "ie-diplomacy": "Imperial Elegy, diplomacy",
    **{f"win-tm-{k}": f"Tanto Monta, victory of {v}" for k, v in TM_WIN.items()},
    **{f"win-ie-{k}": f"Imperial Elegy, victory of {v}" for k, v in IE_WIN.items()},
}

IA = "https://archive.org/details/"
CC0 = "CC0 1.0 (public domain dedication), as marked on the Internet Archive item"
JUDY = "Nicholas A. Judy, The Designer's Choice"
USC = "USC Optical Sound Effects Library, digitized by Craig Smith"
TS = "cut before for the owner's Twilight Struggle site"
# effect -> title, item, recording, author, and the cut: (start, end, fade in, fade out), or what was done
# elsewhere ("ready": the file comes cut and levelled)
EFFECTS = {
    "card": ("A playing card swiped from the other hand", "Designers-Choice-Collection-Games",
             "Card, Swipe from Other Hand 02", JUDY, f"0-0.33 s, {TS}"),
    "dice": ("Dice rolling on a wooden surface", "Designers-Choice-Collection-Games",
             "Dice Rolls On Wooden Surface", JUDY, f"0-1.45 s, {TS}"),
    "deal": ("A pen writing on paper", "Designers-Choice-Collection-Objects",
             "Rolling Ball Pen, Writing", JUDY, f"10-12.5 s, {TS}"),
    "telegraph": ("Morse code over the radio", "GOLD_TAPE_32_Electricity",
                  "G32-21-Morse Code Over Radio", USC, f"7.6-11.4 s, {TS}"),
    "turn": ("A ship's bell, one stroke", "Designers-Choice-Collection-Bells",
             "BELLMisc, CU_Ship, Ringing", JUDY, (0, 2.6, 0, 1.2)),
    "battle": ("A crowd fighting with swords", "SSE_Library_CROWDS",
               "CRWDBatl-SWORDS_Large crowd fighting outdoors with swords", USC, (0.25, 4.0, .1, 1.0)),
    "assault": ("A large gun, one shot", "Red_Library_Guns_Artillery",
                "R12-38-Large Artillery Gun", USC, (1.05, 4.2, .02, 1.0)),
    "naval": ("A large wooden ship creaking", "Red_Library_Creaks",
              "R28-03-Large Wood Ship Creaking", USC, (24.0, 27.6, .3, 1.0)),
    "resource": ("A coin dropped, spinning", "Designers-Choice-Collection-Objects",
                 "OBJCoin, CU_Quarter, Drop, Spin 07", JUDY, (0, 2.95, 0, .3)),
    "war": ("A snare drum roll", "Red_Library_Music",
            "R16-11-Snare Drum Roll", USC, (5.6, 9.2, .8, .9)),
    "captive": ("A jail door, squeaking and shut", "SSE_Library_DOORS",
                "DOORPrisn_Jail door squeak", USC, (9.2, 12.0, .2, .4)),
    "railway": ("A steam train's whistle", "SSE_Library_TRAINS",
                "TRNSteam_Steam train whistles then pulls out", USC, (36.6, 39.4, .4, .7)),
    "ie-battle": ("Artillery, two shots", "Red_Library_Guns_Artillery",
                  "R12-07-Artillery Single Shots", USC, (.4, 4.3, .02, 1.0)),
    "ie-naval": ("A boat's steam whistle", "Red_Library_Bells_Horns_Whistles",
                 "R20-36-Boat Steam Whistle", USC, (.4, 3.5, .1, .5)),
    "winter": ("Cold Arctic wind", "SSE_Library_WIND",
               "WIND_Cold Arctic wind", USC, (10.6, 15.0, 1.0, 1.4)),
    "near": ("A clock tower's bell, one stroke", "Red_Library_Bells_Horns_Whistles",
             "R04-41-Clock Tower Bells", USC, (.1, 3.5, 0, 1.4)),
}
GAMES = {"battle": "tm", "assault": "tm", "naval": "tm", "resource": "tm", "war": "tm", "captive": "tm",
         "winter": "tm", "near": "tm", "telegraph": "ie", "railway": "ie", "ie-battle": "ie", "ie-naval": "ie"}


def run(*args) -> str:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", *map(str, args)], capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"ffmpeg: {p.stderr.strip().splitlines()[-1]}")
    return p.stderr


def seconds(path: Path) -> float:
    """Its length, decoded (a header may lie)."""
    times = re.findall(r"time=(\d+):(\d+):([\d.]+)", run("-i", path, "-map", "0:a:0", "-f", "null", "-"))
    h, m, s = times[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def loudness(path: Path, chain: str = "anull"):
    """(integrated LUFS, true peak in dBTP) after a filter chain."""
    out = run("-i", path, "-map", "0:a:0", "-af", f"{chain},ebur128=peak=true", "-f", "null", "-")
    out = out[out.rindex("Summary:"):]
    return float(re.search(r"I:\s+(-?[\d.]+) LUFS", out)[1]), float(re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", out)[1])


def trimmed(path: Path):
    """Where the sound begins and ends: the silence at both ends left out."""
    total = seconds(path)
    out = run("-i", path, "-map", "0:a:0", "-af", f"silencedetect=noise={SILENCE}:d=0.1", "-f", "null", "-")
    begins = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", out)]
    start = ends[0] if begins and begins[0] <= .02 and ends else 0.0
    end = begins[-1] if begins and (len(ends) < len(begins) or ends[-1] >= total - .05) else total
    if end - start < 1:
        raise SystemExit(f"{path.name}: nothing but silence")
    return max(0.0, start - .01), min(total, end + .05)


def encode(src: Path, dst: Path, chain: str, *codec) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run("-y", "-i", src, "-map", "0:a:0", "-map_metadata", "-1", "-af", chain, "-ar", "44100",
        "-c:a", "libmp3lame", *codec, "-id3v2_version", "0", "-write_id3v1", "0", dst)


def entry(root: Path, rel: str, **more) -> dict:
    data = (root / rel).read_bytes()
    return {"file": f"{rel}?v={hashlib.sha256(data).hexdigest()[:8]}", "seconds": round(seconds(root / rel), 2), **more}


def load(root: Path) -> dict:
    f = root / "manifest.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"music": {}, "effects": {}}


def save(root: Path, man: dict) -> None:
    man["music"] = {k: man["music"][k] for k in MUSIC if k in man["music"]}
    man["effects"] = {k: man["effects"][k] for k in EFFECTS if k in man["effects"]}
    (root / "manifest.json").write_text(json.dumps(man, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_credits(root, man)


def music(folder: Path, root: Path) -> None:
    man, done = load(root), []
    for src in sorted(folder.iterdir()):
        if src.suffix.lower() not in EXT:
            continue
        name = src.stem.lower()
        if name not in MUSIC:
            print(f"  ?  {src.name}: not one of the names, left alone")
            continue
        if name in done:
            print(f"  ?  {src.name}: {name} was already made from another file, left alone")
            continue
        a, b = trimmed(src)
        # aresample first: the cut is made in samples of the file that is written
        cut = f"aresample=44100,atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=out:st={b - a - .5:.3f}:d=0.5"
        lufs, peak = loudness(src, cut)
        gain = min(MUSIC_LUFS - lufs, PEAK - .3 - peak)          # 0.3 dB for what the encoder adds
        encode(src, root / "music" / f"{name}.mp3", f"{cut},volume={gain:.2f}dB", "-ac", "2", "-q:a", "4")
        got, top = loudness(root / "music" / f"{name}.mp3")
        man["music"][name] = entry(root, f"music/{name}.mp3", credit={
            "title": MUSIC[name], "author": MUSIC_AUTHOR, "licence": "The site owner's own track",
            "cut": f"whole, {b - a:.1f} s; {got:.1f} LUFS, true peak {top:.1f} dBTP, MP3 VBR"})
        done.append(name)
        print(f"  ok {name}: {b - a:.1f} s, {got:.1f} LUFS, {(root / 'music' / f'{name}.mp3').stat().st_size // 1000} kB")
    save(root, man)
    missing = [n for n in MUSIC if n not in man["music"]]
    print(f"{len(done)} made; {len(missing)} still to come{': ' + ', '.join(missing) if missing else ''}")


def effects(folder: Path, root: Path) -> None:
    man = load(root)
    for name, (title, item, rec, author, cut) in EFFECTS.items():
        src = next((folder / f"{name}{e}" for e in EXT if (folder / f"{name}{e}").exists()), None)
        rel = f"sfx/{name}.mp3"
        if not src:
            print(f"  -  {name}: no file ({IA}{item}, \"{rec}\")")
            continue
        if isinstance(cut, str):                                  # ready: copied as it is
            (root / "sfx").mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(src.read_bytes())
            how = cut
        else:
            a, b, fin, fout = cut
            chain = (f"atrim={a}:{b},asetpts=PTS-STARTPTS,aresample=44100,aformat=channel_layouts=mono"
                     + (f",afade=t=in:d={fin}" if fin else "") + f",afade=t=out:st={b - a - fout:.3f}:d={fout}")
            lufs, peak = loudness(src, chain)
            gain = min(FX_LUFS - lufs, PEAK - peak + 8)           # the limiter takes 8 dB off the peaks at most
            encode(src, root / rel, f"{chain},volume={gain:.2f}dB,alimiter=limit={10 ** ((PEAK - .5) / 20):.4f}"
                   ":attack=2:release=60:level=disabled", "-ac", "1", "-b:a", "96k")
            how = f"{a:g}-{b:g} s, mono, faded, levelled"
        got, top = loudness(root / rel)
        man["effects"][name] = entry(root, rel, **({"game": GAMES[name]} if name in GAMES else {}), credit={
            "title": title, "author": author, "licence": CC0, "source": IA + item, "recording": rec, "cut": how})
        print(f"  ok {name}: {got:.1f} LUFS, true peak {top:.1f} dBTP, {(root / rel).stat().st_size / 1000:.1f} kB")
    save(root, man)


def write_credits(root: Path, man: dict) -> None:
    out = ["# Sound credits", "",
           "Every sound file of CASTLE: where it comes from, its licence and what was cut from it. Written from",
           "`manifest.json` by `python3 scripts/audio/prep.py credits`; the page shows the same list under",
           "\"Sound credits\" (the foot of every page, and the sound settings).", "", "## Music", ""]
    if man["music"]:
        out += [f"{MUSIC_AUTHOR}.", ""]
        out += [f"- {e['credit']['title']} (`{k}`): {e['credit']['cut']}" for k, e in man["music"].items()]
    else:
        out.append(f"None yet. The pieces to come are credited \"{MUSIC_AUTHOR}\".")
    out += ["", "## Recorded effects", ""]
    for k, e in man["effects"].items():
        c = e["credit"]
        out += [f"### {c['title']} (`{k}`)", "", f"- Source: {c['source']} ({c['recording']})", f"- Author: {c['author']}",
                f"- Licence: {c['licence']}", f"- Cut: {c['cut']}", ""]
    (root / "CREDITS.md").write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def check(root: Path) -> int:
    man, bad = load(root), []
    listed = {}
    for kind, names in (("music", MUSIC), ("effects", EFFECTS)):
        for k, e in man[kind].items():
            rel, _, v = e["file"].partition("?v=")
            listed[rel] = k
            if k not in names:
                bad.append(f"{k}: not a known name")
            if not (root / rel).exists():
                bad.append(f"{k}: {rel} is not there")
            elif hashlib.sha256((root / rel).read_bytes()).hexdigest()[:8] != v:
                bad.append(f"{k}: {rel} is not the file listed")
            if not all(e.get("credit", {}).get(x) for x in ("title", "author", "licence", "cut")):
                bad.append(f"{k}: its credit is not whole")
    bad += [f"{f.relative_to(root)}: not in the manifest" for f in sorted(root.rglob("*.mp3"))
            if f.relative_to(root).as_posix() not in listed]
    print("\n".join(bad) or f"{len(man['music'])} pieces and {len(man['effects'])} effects, all there")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("music", "effects", "credits", "check"))
    ap.add_argument("folder", nargs="?", type=Path)
    ap.add_argument("--out", type=Path, default=AUDIO, help="the folder of the manifest (the site's by default)")
    a = ap.parse_args()
    if a.what in ("music", "effects"):
        if not a.folder or not a.folder.is_dir():
            ap.error(f"{a.what} needs the folder of the recordings")
        (music if a.what == "music" else effects)(a.folder, a.out)
    elif a.what == "credits":
        write_credits(a.out, load(a.out))
    return check(a.out)


if __name__ == "__main__":
    sys.exit(main())
