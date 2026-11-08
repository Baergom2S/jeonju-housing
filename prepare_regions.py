"""공공 건물 좌표 JSON으로 주거구역을 사전 생성합니다.

실행: python prepare_regions.py --coordinates data/building-coordinates.json
입력: [{"address": "전북특별자치도 전주시 ...", "lat": 35.8, "lng": 127.1}, ...]
주소는 housing-candidates.json의 address와 일치해야 합니다.
좌표는 저장·재사용이 허용되는 공공 데이터에서 확보해야 합니다.
"""
import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).parent
RADIUS = 6371000
CELL_SIZE = 500
ORIGIN_LAT = 35.8
ORIGIN_LNG = 127.1


def build_regions(housing, coordinates):
    lookup = {row['address']: row for row in coordinates}
    cells = {}
    missing = []
    for building in housing['buildings']:
        point = lookup.get(building['address'])
        if point is None:
            missing.append(building['address'])
            continue
        lat, lng = float(point['lat']), float(point['lng'])
        if not (35.5 <= lat <= 36.1 and 126.8 <= lng <= 127.5):
            raise ValueError(f"전주 주변 범위를 벗어난 좌표입니다: {building['address']}")
        x = math.floor(math.radians(lng - ORIGIN_LNG) * RADIUS * math.cos(math.radians(ORIGIN_LAT)) / CELL_SIZE)
        y = math.floor(math.radians(lat - ORIGIN_LAT) * RADIUS / CELL_SIZE)
        cell = cells.setdefault((x, y), dict(
            key=f'{x},{y}', x=x, y=y,
            center=dict(lat=ORIGIN_LAT + math.degrees((y + .5) * CELL_SIZE / RADIUS), lng=ORIGIN_LNG + math.degrees((x + .5) * CELL_SIZE / (RADIUS * math.cos(math.radians(ORIGIN_LAT))))),
            buildingKeys=[]
        ))
        cell['buildingKeys'].append(f"{building['kind']}:{building['address']}")
    if missing:
        raise ValueError(f'좌표가 없는 건물이 {len(missing)}개 있습니다. 전체 좌표를 확보한 뒤 다시 실행하세요.')
    return dict(sourceVersion=housing['version'], cellSize=CELL_SIZE, cells=list(cells.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coordinates', type=Path, required=True)
    args = parser.parse_args()
    housing = json.loads((ROOT/'data'/'housing-candidates.json').read_text(encoding='utf-8'))
    coordinates = json.loads(args.coordinates.read_text(encoding='utf-8-sig'))
    result = build_regions(housing, coordinates)
    output = ROOT/'data'/'housing-regions.json'
    output.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
    print(f"{len(result['cells'])}개 구역 생성 완료. {output}")
