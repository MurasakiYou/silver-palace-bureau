"""Read the pinned Gucia Web distribution as data. Never evaluate JavaScript or extract executable files."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import tempfile
import urllib.request
from zipfile import ZipFile

RELEASE = 'https://github.com/Mercynuonuo/gucia-library-map/releases/download/v1.0.2/Gucia-Library-v1.0.2-Web.zip'
SHA256 = 'b773c73ba34c2049b441c43cbb62b9ecf364d89a7d5423d096a75f9139665c4e'
SIZE = 182496535
PREFIX = 'Gucia-Library-Web/'
KINDS = {
    "safe": "chest_safe",
    "post": "MailBox explore_LostPackage",
    "puzzle": "gather_electrocore explore_wallgame explore_grid explore_doorlock explore_scene explore_restart explore_cell explore_calibrate explore_repair",
    "find": "gather_paper explore_pin gather_painting gather_phonograph gather_notice explore_cat",
    "plant": "gather_mistletoe gather_snail gather_whitesand",
    "chest": "chest_white Chest_Medium chest_gold chest_sky",
}
GROUP = {key: category for category, keys in KINDS.items() for key in keys.split()}


def xy(point):
    return [round(point[1], 1), round(4096 - point[0], 1)]


def point(row, names):
    tag = row['itemId']
    kind = GROUP.get(tag, 'quest')
    district = row.get('region') or row['name'].rsplit('-', 1)[-1]
    x, y = xy(row['pos'])
    info = dict(id=row['id'], layer='city', x=x, y=y, kind=kind, name=names[tag], sub=district, tag=tag)
    if 'indoor' in row:
        room = row['indoor']
        info.update(layer=room['f'], x=room['x'], y=room['y'], street=[x, y])
    if 'note' in row:
        info['note'] = row['note']
    if row.get('title'):
        info['title'] = row['title']
    if row.get('range'):
        info['area'] = True
    if row.get('provisional'):
        info['pending'] = True
    if kind == 'safe':
        code = re.search(r'密码[是为\s:：]*(\d{4})(?!\d)', row.get('note', ''))
        info['name'] = '密码箱' if code else '保险箱'
        if code:
            info['code'] = code[1]
    return info


def convert(z, dest):
    def read(name):
        return z.read(PREFIX + name.removeprefix('./'))

    data = {}
    for line in read('data.js').decode('utf-8-sig').splitlines():
        if line.startswith('const '):
            name, text = line[6:].split(' = ', 1)
            data[name] = json.loads(text.rstrip(';'))
    indoor = json.loads(read('indoor-data.js').decode().split(' = ', 1)[1].strip().rstrip(';'))
    names = {tag['id']: tag['name'] for cat in data['categories'] for tag in cat['items']}
    layers = {'city': dict(name='地面城区', w=6144, h=4096, pic='map.webp')}
    entries = []
    (dest / 'map.webp').write_bytes(read('assets/map.webp'))
    for scene in indoor['scenes']:
        for floor in scene['floors']:
            image = floor['id'] + '.webp'
            (dest / image).write_bytes(read(floor['img']))
            layers[floor['id']] = dict(name=scene['name']+' · '+floor['label'], w=floor['w'],
                                       h=floor['h'], pic=image, bounds=floor['box'])
        entries.extend(dict(id=e['id'], name=scene['name'], xy=xy(e['pos']), floor=scene['floors'][0]['id'])
                       for e in scene['entries'])
    regions = {r['name']: list(map(xy, r['points'])) for r in data['DEFAULT_REGIONS']}
    points = []
    (dest / 'refs').mkdir()
    for row in data['markersData']:
        item = point(row, names)
        if row.get('image'):
            item['pic'] = hashlib.sha256(row['image'].encode()).hexdigest()[:16] + '.webp'
            (dest / 'refs' / item['pic']).write_bytes(read(row['image']))
        points.append(item)
    atlas = dict(points=points, layers=layers, entries=entries, regions=regions,
                 source='Gucia Library · 五号 / Hyperlayer · v1.0.2')
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.md'):
        (dest / name).write_bytes(read(name))
    (dest / 'atlas.json').write_text(json.dumps(atlas, ensure_ascii=False), encoding='utf8')


def install(target, source=None):
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        archive = Path(temp) / 'map.zip'
        digest = hashlib.sha256()
        stream = source.open('rb') if source else urllib.request.urlopen(RELEASE, timeout=60)
        with stream, archive.open('wb') as out:
            while chunk := stream.read(1024 * 1024):
                if out.tell() + len(chunk) > SIZE:
                    raise ValueError('Unexpected archive size')
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != SHA256:
            raise ValueError('Unexpected Gucia archive')
        stage = Path(temp) / 'atlas'
        stage.mkdir()
        with ZipFile(archive) as z:
            convert(z, stage)
        stage.rename(target)
