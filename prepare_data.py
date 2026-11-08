"""확보한 주거용 실거래 전체를 위치별·동별 가격 자료로 변환한다."""
import csv
import io
import json
import hashlib
from pathlib import Path

root = Path(__file__).parent
buildings = {}
neighborhoods = {}
total = 0
cancelled = 0

def number(value):
    return float((value or '0').replace(',', ''))

for path in (root / 'data' / '실거래가_20251029_20261028').glob('*.csv'):
    text = path.read_text(encoding='cp949')
    kind = next(kind for kind in ['단독다가구', '아파트', '연립다세대', '오피스텔'] if kind in path.name)
    sale = '(매매)' in path.name
    for row in csv.DictReader(io.StringIO(text[text.index('"NO",'):])):
        total += 1
        if row.get('해제사유발생일', '').strip() not in ['', '-']:
            cancelled += 1
            continue
        location = row['시군구']
        area = number(row.get('전용면적(㎡)') or row.get('계약면적(㎡)') or row.get('연면적(㎡)'))
        deposit = number(row.get('보증금(만원)'))
        rent = number(row.get('월세금(만원)'))
        deal = '매매' if sale else '월세' if rent > 0 else '전세'
        trade = dict(deal=deal, area=area, price=number(row.get('거래금액(만원)')) if sale else deposit, rent=rent, date=row['계약년월'] + row['계약일'].zfill(2))
        if kind == '단독다가구':
            neighborhoods.setdefault(location, []).append(trade)
            continue
        address = location + ' ' + row['번지']
        if '*' in address or not row['번지'].strip():
            continue
        item = buildings.setdefault((kind, address), dict(address=address, name=row.get('단지명') or row.get('건물명') or address, kind=kind, location=location, dong=location.split()[-1], count=0, rents=[], trades=[]))
        item['count'] += 1
        item['trades'].append(trade)
        if deal == '월세' and area <= 60:
            item['rents'].append([deposit, rent, area])

output = dict(period=['2025-10-29', '2026-10-28'], totalRows=total, cancelled=cancelled, totalBuildings=len(buildings), buildings=sorted(buildings.values(), key=lambda item:item['count'], reverse=True), neighborhoods=neighborhoods)
output['version'] = hashlib.sha256(json.dumps(output, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
(root/'data'/'housing-candidates.json').write_text(json.dumps(output,ensure_ascii=False),encoding='utf-8')
print(json.dumps(dict(rawRows=total,cancelled=cancelled,buildings=len(buildings),mappedTrades=sum(b['count'] for b in buildings.values()),neighborhoodTrades=sum(map(len,neighborhoods.values()))),ensure_ascii=False))
