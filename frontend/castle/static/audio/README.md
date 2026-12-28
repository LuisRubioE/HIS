# CASTLE's sound files

`manifest.json` lists every file, and the page asks for nothing else: a piece that is not in it is passed
over without a request. `CREDITS.md` says where each comes from. Both are written by
`scripts/audio/prep.py`; do not edit them by hand. What plays when: `static/js/sound-cues.js`; how:
`static/js/sound.js`; the button, the settings and the credits window: `static/js/sound-ui.js`.

## Adding the music

Put the pieces, WAV or MP3, in any folder outside the repository, named as below or by the title of the
owner's list (`TITLES` in the script: "Old Rivals [0m00s-2m11s].wav", as Suno downloads them), and run

```sh
python3 scripts/audio/prep.py music FOLDER
```

It needs ffmpeg only. Any number of them will do, now or later; the others keep what they had, or stay
"still to come". It trims the silence at both ends, levels them all alike (-18 LUFS), and writes
`music/*.mp3`, the manifest and the credits ("The site owner, made with Suno"). Then commit this folder.

Two files of one piece are two takes (`tm-3`, `tm-3b`, up to four): the page plays them in turn. The same
file again takes the place it had.

| Names | Heard |
| --- | --- |
| `lobby-1` to `lobby-4` | In the lists of games, in the games other than TM and IE, and between two plays of a game's theme |
| `tm-1` to `tm-7`, `ie-1` to `ie-7` | The turn of that number |
| `tm-battle` | TM: a field battle, an assault or a naval combat under way |
| `ie-war` | IE: a battle or a war under way, and the whole of the Great War |
| `winter` | TM: the Winter |
| `tm-diplomacy`, `ie-diplomacy` | The Diplomacy Phase |
| `win-tm-` `spain`, `portugal`, `france`, `muslim` | The winner of a TM game, once, as the game ends |
| `win-ie-` `britain`, `france`, `germany`, `austria`, `russia`, `ottoman` | The same in IE |

A scene without its piece has the turn's theme, and a turn without its theme the `lobby` pieces.
A full piece of two or three minutes is about 3 MB; it is fetched only by who has turned the sound on.

## The effects

`python3 scripts/audio/prep.py effects FOLDER` cuts them again from the recordings (`EFFECTS` in the
script has the item, the recording and the cut of each). A new one needs a clear licence on its own page.
`python3 scripts/audio/prep.py check` says whether the folder and the manifest agree (a test runs it).
