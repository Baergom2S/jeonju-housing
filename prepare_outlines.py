"""정밀 구역 자료에서 최초 표시용 2m 단순화 윤곽을 생성한다."""
import json
import math
from pathlib import Path

import numpy as np
from shapely.geometry import mapping, shape
from shapely.ops import transform

HERE = Path(__file__).resolve().parent
SCALE_X = 6371000 * math.pi / 180 * math.cos(math.radians(35.8))
SCALE_Y = 6371000 * math.pi / 180


def project(x, y, z=None):
    return (np.asarray(x) - 127.1) * SCALE_X, (np.asarray(y) - 35.8) * SCALE_Y


def unproject(x, y, z=None):
    return np.asarray(x) / SCALE_X + 127.1, np.asarray(y) / SCALE_Y + 35.8


def rounded_coordinates(value):
    if isinstance(value, (list, tuple)):
        return [rounded_coordinates(child) for child in value]
    return round(value, 6)


def prepare():
    data = json.loads((HERE / 'data/residential-regions.json').read_text(encoding='utf-8'))
    outlines = {}
    for cell in data['cells']:
        metric = transform(project, shape(cell['geometry']))
        simplified = metric.simplify(2, preserve_topology=True)
        geometry = mapping(transform(unproject, simplified))
        geometry['coordinates'] = rounded_coordinates(geometry['coordinates'])
        # 좌표 반올림으로 작은 구멍이 손상되면 반올림 전의 유효한 윤곽을 쓴다.
        if not shape(geometry).is_valid:
            geometry = mapping(transform(unproject, simplified))
        outlines[cell['key']] = geometry
    output = HERE / 'data/residential-outlines.json'
    temporary = output.with_suffix('.tmp')
    temporary.write_text(json.dumps(outlines, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temporary.replace(output)
    return len(outlines), output.stat().st_size


if __name__ == '__main__':
    count, size = prepare()
    print(f'{count} outlines, {size:,} bytes')
