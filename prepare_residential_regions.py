"""기존 전주시 GIS 수집 범위를 타일별로 저장하고 도로 기반 주거 구역을 만든다."""
import importlib.util
import json
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, shape
from shapely.ops import transform

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from gis_buildings import BBOX, fetch_box, is_home, kind_of
from route_server import settings

import residential_regions as builder
builder.BOUNDS = BBOX


def load_tile(item):
    index, bounds = item
    output = HERE / '.residential-cache' / f'buildings-{index:03}.json'
    if output.exists():
        return json.loads(output.read_text(encoding='utf-8'))
    values = settings()
    for attempt in range(3):
        try:
            rows = fetch_box(bounds, values.get('VWORLD_API_KEY', ''), values.get('VWORLD_DOMAIN', 'http://127.0.0.1:5500'))
            temporary = output.with_suffix('.tmp')
            temporary.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
            temporary.replace(output)
            return rows
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def load_roads():
    output = HERE / '.residential-cache' / 'roads.json'
    if output.exists():
        return json.loads(output.read_text(encoding='utf-8'))
    west, south, east, north = BBOX
    bounds = f'{south-.01},{west-.01},{north+.01},{east+.01}'
    query = f'''[out:json][timeout:50];(
    way[highway~"^(motorway|trunk|primary|secondary|tertiary)(_link)?$"]({bounds});
    way[waterway~"^(river|canal|stream)$"]({bounds});
    way[railway="rail"]({bounds}););out geom;'''
    request = urllib.request.Request('https://overpass-api.de/api/interpreter?' + urllib.parse.urlencode({'data': query}),
                                     headers={'User-Agent':'JeonjuHousingLocalPreview/1.0'})
    with urllib.request.urlopen(request, timeout=60) as response:
        result = json.load(response)
    if result.get('remark') or not result.get('elements'):
        raise ValueError('전주시 도로 조회가 완료되지 않았습니다.')
    output.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    return result


if __name__ == '__main__':
    (HERE / '.residential-cache').mkdir(exist_ok=True)
    west, south, east, north = BBOX
    tiles = []
    for x in range(6):
        for y in range(6):
            tiles.append((len(tiles), (west+(east-west)*x/6, south+(north-south)*y/6,
                                      west+(east-west)*(x+1)/6, south+(north-south)*(y+1)/6)))
    features = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(load_tile, tile) for tile in tiles]
        for count, job in enumerate(as_completed(jobs), 1):
            features.extend(job.result())
            print(f'Buildings: {count}/{len(tiles)} tiles', flush=True)
    features = [row for row in features if str(row.get('properties', {}).get('pnu', '')).startswith(('52111','52113','45111','45113'))]
    roads = load_roads()
    blocks, road_lines = builder.road_blocks(roads)
    print(f'Road blocks: {len(blocks)}', flush=True)
    result = builder.build(features, blocks)
    print(f'Groups built: {len(result["regions"])}', flush=True)

    # build()와 같은 순서로 건물을 재구성해 건물별 법정동과 유형을 보존한다.
    buildings = []
    seen = set()
    for feature in features:
        properties = feature.get('properties', {})
        kind = kind_of(properties)
        if not is_home(kind):
            continue
        geometry = shape(feature['geometry'])
        if not geometry.is_valid:
            geometry = geometry.buffer(0)
        if geometry.is_empty or not builder.box(*BBOX).covers(geometry.centroid):
            continue
        identity = properties.get('gis_idntfc_no') or properties.get('buld_idntfc_no') or geometry.wkb_hex
        if identity in seen:
            continue
        seen.add(identity)
        buildings.append({'kind':kind,'dong':str(properties.get('pnu',''))[:10],
                          'geometry':geometry,'metric':transform(builder.project,geometry)})

    # 그룹 생성 시 저장한 구성원 인덱스로 한 번씩만 배정한다.
    cells = []
    footprints = {}
    for region in result['regions']:
        members = [buildings[index] for index in region['members']]
        outline = shape(region['geometry'])
        target = transform(builder.project, outline).centroid
        chosen = min(members, key=lambda home: home['metric'].centroid.distance(target))
        center = chosen['geometry'].representative_point()
        key = f'road-{region["id"]}'
        cells.append({'key':key,'center':{'lat':center.y,'lng':center.x},
                      'useCounts':dict(Counter(home['kind'] for home in members)),
                      'dongCounts':dict(Counter(home['dong'] for home in members)),
                      'total':len(members),'residential':len(members),'geometry':region['geometry']})
        footprints[key] = [builder.mapping(home['geometry']) for home in members]
    assert sum(cell['residential'] for cell in cells) == len(buildings) == result['homeCount']
    for name, data in [('residential-regions.json',{'source':'VWorld buildings + OpenStreetMap road blocks',
                       'coverage':BBOX,'buildingCount':len(buildings),'blockCount':len(blocks),'cells':cells}),
                       ('residential-footprints.json', footprints)]:
        path = HERE / 'data' / name
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)
    from prepare_outlines import prepare
    prepare()
    print(f'DONE: {len(buildings)} homes, {len(cells)} regions, {len(blocks)} blocks', flush=True)
