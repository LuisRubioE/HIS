# Tanto Monta: read boards, regions and zones from the unofficial Vassal
# module's buildFile.xml (TM 4.1, by JNS).
# usage: tm_vassal_parse.py buildFile.xml data/tm-vassal.json
import sys, json, re
import xml.etree.ElementTree as ET
src, out = sys.argv[1], sys.argv[2]
root = ET.parse(src).getroot()
B = 'VASSAL.build.module.map.boardPicker.Board'
res = {}
for board in root.iter(B):
    bn = board.get('name'); info = {'image': board.get('image'), 'regions': [], 'zones': []}
    for rg in board.iter('VASSAL.build.module.map.boardPicker.board.RegionGrid'):
        for r in rg.iter('VASSAL.build.module.map.boardPicker.board.Region'):
            info['regions'].append({'name': r.get('name'), 'x': int(r.get('originx')), 'y': int(r.get('originy'))})
    for z in board.iter('VASSAL.build.module.map.boardPicker.board.mapgrid.Zone'):
        pts = [tuple(map(int, p.split(','))) for p in (z.get('path') or '').split(';') if p]
        zi = {'name': z.get('name'), 'path': pts, 'regions': []}
        for r in z.iter('VASSAL.build.module.map.boardPicker.board.Region'):
            zi['regions'].append({'name': r.get('name'), 'x': int(r.get('originx')), 'y': int(r.get('originy'))})
        info['zones'].append(zi)
    res[bn] = info
json.dump(res, open(out, 'w'), indent=1, ensure_ascii=False)
for k, v in res.items():
    nz = sum(len(z['regions']) for z in v['zones'])
    print(f"{k!r:16} img={v['image']!r:40} regions={len(v['regions'])} zones={len(v['zones'])} (regions in zones {nz})")
