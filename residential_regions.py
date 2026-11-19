"""효자동·전주대 주변의 건물 도형으로 주거 구역 시안을 생성한다."""
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from shapely import STRtree
from scipy.cluster.hierarchy import fclusterdata
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiPolygon, Polygon, box, mapping, shape
from shapely.ops import polygonize, transform, unary_union

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from gis_buildings import BBOX, aggregate, fetch_box, is_home, kind_of
from route_server import settings

OUTPUT = Path(__file__).resolve().parent
BOUNDS = BBOX
SCALE_X = 6371000 * math.cos(math.radians(35.8)) * math.pi / 180
SCALE_Y = 6371000 * math.pi / 180


def project(x, y, z=None):
    return (np.asarray(x) - 127.1) * SCALE_X, (np.asarray(y) - 35.8) * SCALE_Y


def unproject(x, y, z=None):
    return np.asarray(x) / SCALE_X + 127.1, np.asarray(y) / SCALE_Y + 35.8


def smooth_outline(geometry):
    """각 조각을 개별 처리하고 구멍과 분리 상태를 유지한다."""
    pieces = [geometry] if geometry.geom_type == 'Polygon' else list(geometry.geoms)
    smoothed = []
    for index, piece in enumerate(pieces):
        exterior = Polygon(piece.exterior).simplify(4, preserve_topology=True)
        exterior = exterior.buffer(8, quad_segs=8).buffer(-8, quad_segs=8)
        exterior = exterior.buffer(-4, quad_segs=8).buffer(4, quad_segs=8)
        if exterior.geom_type != 'Polygon' or exterior.is_empty:
            smoothed.append(piece)
            continue
        candidate = Polygon(exterior.exterior, [ring.coords for ring in piece.interiors])
        others = smoothed + pieces[index + 1:]
        if not candidate.is_valid or any(not candidate.disjoint(other) for other in others):
            candidate = piece
        smoothed.append(candidate)
    return smoothed[0] if len(smoothed) == 1 else MultiPolygon(smoothed)


def road_blocks(road_data):
    extent = transform(project, box(*BOUNDS))
    lines = []
    visible = []
    for way in road_data['elements']:
        coordinates = [(point['lon'], point['lat']) for point in way.get('geometry', [])]
        if len(coordinates) < 2:
            continue
        line = transform(project, LineString(coordinates)).intersection(extent)
        if line.is_empty:
            continue
        lines.append(line)
        visible.append({'name': way.get('tags', {}).get('name', ''),
                        'geometry': mapping(transform(unproject, line))})
    network = unary_union(lines + [extent.boundary])
    blocks = [part for part in polygonize(network) if part.area > 1 and extent.covers(part.representative_point())]
    return blocks, visible


def build(features, blocks=None):
    homes = []
    seen = set()
    for feature in features:
        properties = feature.get('properties', {})
        kind = kind_of(properties)
        if not is_home(kind):
            continue
        geometry = shape(feature['geometry'])
        if not geometry.is_valid:
            geometry = geometry.buffer(0)
        if geometry.is_empty or not box(*BOUNDS).covers(geometry.centroid):
            continue
        identity = properties.get('gis_idntfc_no') or properties.get('buld_idntfc_no') or geometry.wkb_hex
        if identity in seen:
            continue
        seen.add(identity)
        metric = transform(project, geometry)
        homes.append({'kind': kind, 'geometry': metric})
    if not homes:
        raise ValueError('조회 범위에서 주거 건물 도형을 찾지 못했습니다.')

    coordinates = np.array([(home['geometry'].centroid.x, home['geometry'].centroid.y) for home in homes])
    block_indices = []
    if blocks:
        block_tree = STRtree(blocks)
        for home in homes:
            center = home['geometry'].centroid
            matches = block_tree.query(center, predicate='intersects')
            block_indices.append(int(matches[0]) if len(matches) else int(block_tree.nearest(center)))
    neighbors = cKDTree(coordinates).query_pairs(80)
    parents = list(range(len(homes)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for first, second in sorted(neighbors):
        if blocks and block_indices[first] != block_indices[second]:
            continue
        parents[find(second)] = find(first)
    components = defaultdict(list)
    for index in range(len(homes)):
        components[find(index)].append(index)
    groups = []
    for indices in components.values():
        if len(indices) == 1:
            groups.append(indices)
            continue
        labels = fclusterdata(coordinates[indices], 450, criterion='distance', method='complete')
        partitions = defaultdict(list)
        for index, label in zip(indices, labels):
            partitions[int(label)].append(index)
        groups.extend(partitions.values())

    regions = []
    covered = []
    for index, indices in enumerate(groups):
        # 개별 건물 주변 20m만 합치므로 큰 빈 땅을 외곽선으로 감싸지 않는다.
        geometry = unary_union([homes[i]['geometry'].buffer(20, quad_segs=4) for i in indices])
        smoothed = smooth_outline(geometry)
        if all(smoothed.covers(homes[i]['geometry']) for i in indices):
            geometry = smoothed
        if blocks:
            geometry = geometry.intersection(blocks[block_indices[indices[0]]])
            if geometry.geom_type == 'GeometryCollection':
                geometry = unary_union([part for part in geometry.geoms if part.geom_type in ('Polygon','MultiPolygon')])
        covered.append(geometry)
        regions.append({'id': index + 1, 'count': len(indices),
                        'members': indices,
                        'kinds': dict(Counter(homes[i]['kind'] for i in indices)),
                        'area': round(geometry.area),
                        'geometry': mapping(transform(unproject, geometry))})
    old = aggregate(features)
    grids = []
    grid_shapes = []
    for cell in old['cells']:
        if cell['residential'] <= 0:
            continue
        geometry = box(cell['x'] * 500, cell['y'] * 500, (cell['x'] + 1) * 500, (cell['y'] + 1) * 500)
        grid_shapes.append(geometry)
        grids.append({'count':cell['residential'], 'geometry': mapping(transform(unproject, geometry))})
    return {'bounds': BOUNDS, 'homeCount': len(homes), 'regions': regions, 'grids': grids,
            'oldArea': round(unary_union(grid_shapes).area), 'newArea': round(unary_union(covered).area),
            'buildings': [mapping(transform(unproject, home['geometry'])) for home in homes],
            'parameters': {'bufferMeters':20, 'neighborMeters':80, 'maxCenterDiameterMeters':450}}


