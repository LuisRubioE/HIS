# PIP board: print layout

The board CASTLE shows (`frontend/castle/static/data/pip-board.json` and the
baked `img/pip-board.webp`) is laid out to be printed at the size of Here I
Stand (two 22x34 inch sheets, about 112 x 86 cm, 0.26 mm per board unit):

| | on the board | in print |
|---|---|---|
| space (symbolScale 1.75) | r 38.5 units | 20 mm |
| troop counter | 60 units | 15.5 mm (5/8 inch) |
| closest two space centres | 127 units | 33 mm |

It is built from the **geographic board**, `board-geo.json`, in which every
space sits at its real latitude and longitude (`x = (lon-20)*82`,
`y = (44-lat)*110`). Edit that file (spaces, roads, ports, markers), then
rebuild; do not edit the generated board by hand.

## Rebuilding

    bash scripts/pip/print_layout/build.sh ETOPO.nc NATURAL_EARTH_DIR

(the inputs are listed in `scripts/pip_bake_board.py`; it needs numpy, scipy,
Pillow and opencv). It runs, in order:

1. `fit_warp.py` reads `layout.json` and works out the warp:
   * `xmap`: the west is cropped by 130 units (Ireland and most of Iberia
     leave the frame; geography there is not distorted) and the Balkans,
     Anatolia and the Levant are stretched by 12 %,
   * `lenses`: one lens magnifies the Empire and Italy together by up to
     1.35, so Italy sits in its middle, where it grows evenly,
   * `spread.py` then pulls the spaces apart until no two centres are closer
     than `spacing`, without making any two roads cross,
   * the art follows the spaces through a smooth fit (`sigma`, `smooth`):
     it bends on average rather than at every space, so it never kinks;
     ports are held closer (`coastal`) so no port lands in the sea. A space
     then sits at most 32 units (8 mm) from its own place on the art, always
     under its own disc. The result is `warp.json`.
2. `warp_board.py pre` moves the spaces and warps the roads' bends, sea
   names, waters, islands and the CP arrows.
3. `pip_bake_board.py --warp` bakes the art through the same warp (relief,
   coasts, rivers, territories, sea dividers) and rewrites the territories
   and sea dividers.
4. `warp_board.py post` warps the territory names and arms;
   `pip_sea_areas.py` reads the sea zones off the new art.
5. `finish.py` sets the sea names of `layout.json`, the symbol scale, and
   runs `place_labels.py`: each port's anchor goes on the edge of its own
   space, pointing at the nearest water of its sea; each name takes, of eight
   places round its space, the one that hides least of the other spaces,
   ports, roads, sea names and of the room the opening stacks need.
