"""Recommendation and prices for selected transaction-address groups."""
import json
import math
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOMES = {'아파트', '다세대주택', '연립주택', '다가구주택', '단독주택', '오피스텔', '단독·다가구(세부 미확인)', '공동주택(세부 미확인)'}
CATEGORIES = {'MT1': '대형마트', 'HP8': '병원', 'CS2': '편의점', 'PM9': '약국'}


def number(value, low, high):
    if isinstance(value, bool):
        raise ValueError('숫자 입력을 확인해 주세요.')
    value = float(value)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError('입력 범위를 확인해 주세요.')
    return value


def point(value):
    return {'lat': number(value['lat'], 33, 39), 'lng': number(value['lng'], 124, 132)}


def distance(a, b):
    lat = math.radians(b['lat'] - a['lat'])
    lng = math.radians(b['lng'] - a['lng'])
    v = math.sin(lat / 2)**2 + math.cos(math.radians(a['lat'])) * math.cos(math.radians(b['lat'])) * math.sin(lng / 2)**2
    return 12742000 * math.asin(math.sqrt(min(1, v)))


def kind(name):
    if name in ('다세대주택', '연립주택'): return '연립다세대'
    if name in ('다가구주택', '단독주택', '단독·다가구(세부 미확인)'): return '단독다가구'
    return name


@lru_cache(maxsize=1)
def dataset():
    return json.loads((ROOT / 'data/housing-candidates.json').read_text(encoding='utf-8-sig'))


@lru_cache(maxsize=1)
def location_codes(api):
    prepared = ROOT / 'data/location-codes.json'
    if prepared.exists():
        return json.loads(prepared.read_text(encoding='utf-8-sig'))
    data = dataset()
    locations = sorted({b['location'] for b in data['buildings']} | set(data['neighborhoods']))
    result = {}
    for location in locations:
        docs = api('/local/address', {'query': location}).get('documents', [])
        code = (docs[0].get('address') or {}).get('b_code') if docs else None
        if code: result[code.replace('4511', '5211', 1)] = location
    return result


def budget_details(trades, deal, amount, deposit, rent):
    rows=[t for t in trades if t['deal']==deal and t['area']<=60]
    if deal=='월세':
        count=sum(t['price']<=deposit and t['rent']<=rent for t in rows)
        return {'deal':deal,'count':len(rows),'affordable':count,'score':100 if count else 0 if rows else None,'reference':None}
    reference=sum(t['price'] for t in rows)/len(rows) if rows else None
    score=None if reference is None else (100 if reference<=amount else max(0,100*(1-(reference-amount)/(amount*.1))) if amount>0 else 0)
    return {'deal':deal,'count':len(rows),'score':round(score,2) if score is not None else None,'reference':reference}


def summaries(trades, deposit, rent):
    groups = defaultdict(list)
    affordable = 0
    counts = defaultdict(int)
    for t in trades:
        counts[t['deal']] += 1
        if t['deal'] == '월세' and t['area'] <= 60 and t['price'] <= deposit and t['rent'] <= rent: affordable += 1
        band = '40㎡ 이하' if t['area'] <= 40 else '40~60㎡' if t['area'] <= 60 else '60~85㎡' if t['area'] <= 85 else '85㎡ 초과'
        extra = ('보증금 1천만원 이하' if t['price'] <= 1000 else '보증금 1천~5천만원' if t['price'] <= 5000 else '보증금 5천만원 초과') if t['deal'] == '월세' else ''
        groups[f"{t['kind']} · {band} · {t['deal']} {extra}".strip()].append(t['rent'] if t['deal'] == '월세' else t['price'])
    output = []
    for name, rows in sorted(groups.items()):
        rows.sort()
        def q(f):
            i = (len(rows) - 1) * f
            return round(rows[math.floor(i)] + (rows[math.ceil(i)] - rows[math.floor(i)]) * (i % 1), 1)
        output.append({'name': name, 'count': len(rows), 'median': q(.5), 'low': q(.25), 'high': q(.75)})
    text = f"동 전체 참고가격 · 매매 {counts['매매']}건 · 전세 {counts['전세']}건 · 월세 {counts['월세']}건. 입력 예산 내 60㎡ 이하 월세 {affordable}건."
    return text, output, affordable


def price_table(trades):
    totals = defaultdict(lambda: [0, 0, 0])
    for trade in trades:
        area = trade['area']
        band = 'small' if area <= 40 else 'medium-small' if area <= 60 else 'medium' if area <= 85 else 'large'
        total = totals[band, trade['kind'], trade['deal']]
        total[0] += 1
        total[1] += trade['price']
        if trade['deal'] == '월세':
            total[2] += trade['rent']
    return [
        {'band': band, 'kind': kind, 'deal': deal, 'count': count,
         'price': round(price / count, 1),
         'rent': round(rent / count, 1) if deal == '월세' else None}
        for (band, kind, deal), (count, price, rent) in totals.items()
    ]


def segment(step, bus):
    p = step.get('properties', {})
    points = [{'lng': float(v[0]), 'lat': float(v[1])} for v in (step.get('path') or {}).get('points', [])]
    stops = p.get('stops') or []
    return {'name': (', '.join(v['name'] for v in p.get('vehicles', [])) or p.get('guidance') or '버스') if bus else '도보 경로', 'from': stops[0].get('name', '승차 정류장') if stops else '승차 정류장', 'to': stops[-1].get('name', '하차 정류장') if stops else '하차 정류장', 'points': points, 'start': points[0] if points else None, 'end': points[-1] if points else None, 'color': '#245aab' if bus else '#258649'}


def transport_route(start, end, mode, limits, api):
    if mode == 'car':
        params = {'origin': f"{start['lng']},{start['lat']}", 'destination': f"{end['lng']},{end['lat']}", 'summary': 'false'}
    else:
        params = {'start_x': start['lng'], 'start_y': start['lat'], 'end_x': end['lng'], 'end_y': end['lat'], 'input_coord': 'WGS84', 'output_coord': 'WGS84'}
    data = api('/routes/' + mode, params)
    status = data.get('status')
    if mode != 'car' and status and status != 'OK':
        if status in ('NO_RESULTS','STARTNODES_NULL','ENDNODES_NULL','EQUAL_POINTS','START_LINK_NOT_FOUND','END_LINK_NOT_FOUND','TOO_FAR_AWAY','ROUTE_RESULT_NOT_FOUND'): return None
        if mode == 'walk' and status == 'SAME_POINT': return {'seconds': 0, 'walkSeconds': 0, 'transfers': 0, 'costSeconds': 0, 'segments': []}
        raise ValueError('카카오 경로 조회 실패: ' + str(status))
    candidates = []
    if mode == 'bus':
        if not isinstance(data.get('routes'), list): raise ValueError('대중교통 경로 응답 형식 오류')
        for r in data['routes']:
            steps = r.get('steps', [])
            buses = [s for s in steps if s.get('properties', {}).get('type') == 'BUS']
            if r.get('properties', {}).get('type') != 'BUS' or not buses or any(s.get('properties', {}).get('type') not in ('BUS','WALKING') for s in steps): continue
            transfers = r['properties'].get('transfers')
            if not isinstance(transfers, int) or transfers < 0: transfers = len(buses)-1
            candidates.append({'seconds': number(r['properties']['totalTime'],0,1e8), 'walkSeconds': sum(number(s['properties']['time'],0,1e8) for s in steps if s['properties']['type']=='WALKING'), 'transfers': transfers, 'segments': [segment(s, True) for s in buses]})
    elif mode == 'walk':
        r = data['route']
        duration = number(r['properties']['totalTime'],0,1e8)
        candidates.append({'seconds': duration, 'walkSeconds': duration, 'transfers': 0, 'segments': [segment(s,False) for leg in r['legs'] for s in leg.get('steps',[])]})
    else:
        if not isinstance(data.get('routes'), list): raise ValueError('자동차 경로 응답 형식 오류')
        best = next((r for r in data['routes'] if r.get('result_code') == 0), None)
        if not best:
            if all(r.get('result_code') in (104,201,202,203,204,205) for r in data['routes']): return None
            raise ValueError('자동차 경로를 계산하지 못했습니다.')
        segments = []
        for section in best.get('sections',[]):
            for road in section.get('roads',[]):
                vs = road.get('vertexes',[])
                segments.append({'name': road.get('name') or '자동차 경로', 'color':'#245aab', 'points':[{'lng':vs[i], 'lat':vs[i+1]} for i in range(0,len(vs)-1,2)]})
        candidates.append({'seconds': number(best['summary']['duration'],0,1e8), 'walkSeconds':0, 'transfers':0, 'segments':segments})
    valid = []
    for r in candidates:
        r['costSeconds'] = r['seconds'] + (r['transfers']*600 + r['walkSeconds']*.5 if mode=='bus' else 0)
        if r['seconds'] > limits['maxSeconds']: continue
        if mode=='bus' and (r['transfers'] > limits['maxTransfers'] or r['walkSeconds'] > limits['maxWalkSeconds']): continue
        valid.append(r)
    return min(valid, key=lambda r:r['costSeconds']) if valid else None


def route(start, end, mode, limits, api):
    """버스 선택 시 허용 도보시간 안의 도보 경로도 비교한다."""
    if mode != 'bus':
        result = transport_route(start, end, mode, limits, api)
        if result is not None:
            result['mode'] = mode
        return result

    candidates = []
    errors = []
    modes = [('bus', limits)]
    # 빠른 보행 기준 2m/s에서도 허용시간을 넘는 직선거리는 도보 조회를 생략한다.
    walk_limit = min(limits['maxSeconds'], limits['maxWalkSeconds'])
    if walk_limit > 0 and distance(start, end) <= walk_limit * 2:
        walking_limits = dict(limits, maxSeconds=min(limits['maxSeconds'], limits['maxWalkSeconds']))
        modes.append(('walk', walking_limits))
    for travel_mode, travel_limits in modes:
        try:
            result = transport_route(start, end, travel_mode, travel_limits, api)
            if result is not None:
                result['mode'] = travel_mode
                if travel_mode == 'walk':
                    # 버스의 도보 구간과 같은 50% 보행 부담을 적용한다.
                    result['costSeconds'] = result['seconds'] * 1.5
                candidates.append(result)
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append(error)
    if candidates:
        return min(candidates, key=lambda result: (result['costSeconds'], result['seconds']))
    if errors:
        raise errors[0]
    return None


def options(payload):
    if not isinstance(payload, dict): raise ValueError('요청 형식 오류')
    mode = payload.get('mode','bus')
    selected = payload.get('housingType','all')
    if mode not in ('bus','walk','car') or selected not in ('all','아파트','연립다세대','오피스텔','단독다가구'): raise ValueError('선택 조건 오류')
    dong=payload.get('neighborhood','')
    if not isinstance(dong,str) or (dong and (len(dong)!=10 or not dong.isdigit() or not dong.startswith('5211'))): raise ValueError('법정동 선택을 확인해 주세요.')
    ds = payload.get('destinations',[])
    deal=payload.get('dealType','월세')
    if deal not in ('매매','전세','월세'): raise ValueError('거래 유형 오류')
    amount=number(payload.get('priceBudget',30000),0,1e10)
    cats = payload.get('categories',[])
    queries = payload.get('facilityQueries',[])
    if not isinstance(queries,list) or len(queries)>4 or any(not isinstance(q,str) or not q.strip() or len(q)>60 for q in queries): raise ValueError('시설 검색은 최대 4개, 각 60자까지 입력해 주세요.')
    if not isinstance(ds,list) or len(ds)>5 or not isinstance(cats,list) or len(cats)>4 or any(c not in CATEGORIES for c in cats): raise ValueError('목적지는 최대 5곳까지 선택할 수 있습니다.')
    evaluate = payload.get('evaluate',True)
    if not isinstance(evaluate,bool) or (evaluate and not ds): raise ValueError('주요 목적지를 추가해 주세요.')
    return dict(budgetFilter=payload.get('budgetFilter',False) is True,neighborhood=dong,deal=deal, amount=amount, region=point(payload['region']), destinations=[point(d) for d in ds], mode=mode, selected=selected, categories=list(dict.fromkeys(cats)), queries=list(dict.fromkeys(q.strip() for q in queries if q.strip() not in [CATEGORIES[c] for c in cats])), evaluate=evaluate,
        radius=number(payload.get('radius',20),.1,20)*1000, minimum=number(payload.get('minimum',3),1,100), limit=int(number(payload.get('limit',12),1,50)), deposit=number(payload.get('deposit',5000),0,1e10), rent=number(payload.get('rent',60),0,1e8), budget=bool(payload.get('budget',False)),
        limits={'maxSeconds':number(payload.get('maxMinutes',60),1,240)*60,'maxTransfers':number(payload.get('maxTransfers',1),0,2),'maxWalkSeconds':number(payload.get('maxWalkMinutes',15),0,120)*60})


def select_initial_spread_candidates(candidates, limit):
    """가까운 후보부터 고르며 후보 간 목표 간격을 1km, 500m, 0m로 완화한다."""
    ordered = sorted(candidates, key=lambda item: (item['meanDistance'], str(item['key'])))
    selected = []
    selected_keys = set()
    for spacing in (1000, 500, 0):
        for candidate in ordered:
            if len(selected) >= limit:
                return selected
            if candidate['key'] in selected_keys:
                continue
            if any(distance(candidate['center'], chosen['center']) < spacing for chosen in selected):
                continue
            selected.append(candidate)
            selected_keys.add(candidate['key'])
    return selected



def neighborhood_evaluation_pool(cells, limit):
    seeds = select_initial_spread_candidates(cells, limit)
    pool = list(seeds)
    used = {cell['key'] for cell in seeds}
    # Add one nearest unselected neighbor per dispersed seed.
    for seed in seeds:
        nearby = [cell for cell in cells if cell['key'] not in used
                  and distance(seed['center'], cell['center']) <= 1000]
        if nearby:
            neighbor = min(nearby, key=lambda cell: (distance(seed['center'], cell['center']), str(cell['key'])))
            pool.append(neighbor)
            used.add(neighbor['key'])
    return pool

def select_spread_candidates(candidates, limit):
    """평가 완료 후보를 종합점수순으로 선택하며 간격을 1km, 500m, 0m로 완화한다."""
    ordered = sorted(candidates, key=lambda item: (-item['score'], item['meanDistance'], str(item['key'])))
    selected = []
    selected_keys = set()
    for spacing in (1000, 500, 0):
        for candidate in ordered:
            if len(selected) >= limit:
                return selected
            if candidate['key'] in selected_keys:
                continue
            if any(distance(candidate['center'], chosen['center']) < spacing for chosen in selected):
                continue
            selected.append(candidate)
            selected_keys.add(candidate['key'])
    return selected



def region_price_details(base, selected, deposit, rent, api, deal='월세', amount=30000):
    """선택한 구역의 연결 법정동 가격만 계산한다."""
    data = dataset()
    codes = location_codes(api)
    locations = {
        codes[code.replace('4511', '5211', 1)]
        for code in base['dongCounts'] if code.replace('4511', '5211', 1) in codes
    }
    if base.get('transactionAddresses'):
        from transaction_regions import details
        return details(base, selected)
    trades = []
    for building in data['buildings']:
        if building['location'] in locations and selected in ('all', building['kind']):
            trades.extend(dict(trade, kind=building['kind']) for trade in building['trades'])
    if selected in ('all', '단독다가구'):
        for location, rows in data['neighborhoods'].items():
            if location in locations:
                trades.extend(dict(trade, kind='단독다가구') for trade in rows)
    _, _, affordable = summaries(trades, deposit, rent)
    return {'priceTable':price_table(trades), 'tradePeriod':data.get('period'), 'affordable':affordable, 'budgetInfo':budget_details(trades,deal,amount,deposit,rent)}


def recommend(payload, gis, api):
    o = options(payload)
    compact = payload.get('compact',False)
    data = dataset()
    codes = location_codes(api)
    trades_by_location = defaultdict(list)
    for b in data['buildings']:
        if (not compact or o['budget']) and o['selected'] in ('all',b['kind']): trades_by_location[b['location']].extend(dict(t,kind=b['kind']) for t in b['trades'])
    if (not compact or o['budget']) and o['selected'] in ('all','단독다가구'):
        for location, ts in data['neighborhoods'].items(): trades_by_location[location].extend(dict(t,kind='단독다가구') for t in ts)
    cells=[]; excluded=0; price_cache={}; budget_cache={}
    for base in gis['cells']:
        if not base['residential']: continue
        if o['neighborhood']:
            counts=base.get('dongCounts',{})
            main_dong=max(counts,key=lambda code:(counts[code],code)) if counts else ''
            if main_dong.replace('4511','5211',1)!=o['neighborhood']: continue
        elif distance(base['center'],o['region'])>o['radius']: continue
        if o['budgetFilter'] and base.get('transactionAddresses'):
            from transaction_regions import filter_base
            base=filter_base(base,o['selected'],o['deal'],o['amount'],o['deposit'],o['rent'])
            if base is None: excluded+=1;continue
        buildings=[{'kind':kind(n),'stockCount':v} for n,v in base['useCounts'].items() if n in HOMES and o['selected'] in ('all',kind(n))]
        if not buildings: continue
        apt=base['useCounts'].get('아파트',0)
        if (not apt and (base['useCounts'].get('공장',0)>=base['residential'] or base['residential']/base['total']<.2)) or (not any(b['kind']=='아파트' for b in buildings) and not base.get('transactionAddresses') and sum(b['stockCount'] for b in buildings)<o['minimum']): excluded+=1;continue
        locations=sorted({codes[c.replace('4511','5211',1)] for c in base['dongCounts'] if c.replace('4511','5211',1) in codes})
        location_key=tuple(base.get('transactionAddresses') or locations)
        if location_key not in price_cache:
            if base.get('transactionAddresses'):
                from transaction_regions import trades_for
                trades = trades_for(base, o['selected'])
            else:
                trades = [t for loc in locations for t in trades_by_location[loc]]
            budget_cache[location_key]=budget_details(trades,o['deal'],o['amount'],o['deposit'],o['rent'])
            if compact:
                affordable = sum(trade['deal']=='월세' and trade['area']<=60 and
                                 trade['price']<=o['deposit'] and trade['rent']<=o['rent'] for trade in trades)
                price_cache[location_key] = ('',[],affordable,[])
            else:
                price_cache[location_key] = (*summaries(trades, o['deposit'], o['rent']), price_table(trades))
        price, groups, affordable, table = price_cache[location_key]
        ds=[distance(base['center'],d) for d in o['destinations']]
        cells.append({'key':base['key'],'x':base.get('x'),'y':base.get('y'),'geometry':base.get('geometry'),'center':base['center'],'useCounts':base['useCounts'],'buildings':buildings,'groupType':base.get('groupType'),'apartmentOutline':base.get('apartmentOutline',False),'radius':base.get('radius'),'transactionBuildings':[b for b in base.get('transactionBuildings',[]) if o['selected']=='all' or o['selected'] in b['kinds']],'anchor':{'dong':'·'.join(loc.split()[-1] for loc in locations) or '주거','name':base.get('complexName',base['transactionBuildings'][0]['names'][0]) if base.get('groupType')=='apartment' else '원형 거래 구역' if base.get('transactionAddresses') else 'GIS 주거구역'},'kind':'아파트 거래 구역' if all(b['kind']=='아파트' for b in buildings) else '일반·혼합 주택 거래 구역','gis':True,'budgetInfo':budget_cache[location_key],'price':price,'priceGroups':groups,'priceTable':table,'tradePeriod':data.get('period'),'affordable':affordable,'mode':o['mode'],'facilities':[],'routes':[],'meanDistance':sum(ds)/len(ds) if ds else 0})
    cells.sort(key=lambda c:c['meanDistance'])
    if not o['evaluate']: return {'cells':cells,'excluded':excluded,'message':f'후보 {len(cells)}곳'}
    reachable=[]; error=''
    for cell in neighborhood_evaluation_pool(cells, o['limit']):
        try:
            for d in o['destinations']:
                r=route(cell['center'],d,o['mode'],o['limits'],api)
                if r is None: break
                cell['routes'].append(r)
            if len(cell['routes'])!=len(o['destinations']): continue
            searches=[(code,CATEGORIES[code],'/local/category',{'category_group_code':code,'radius':1500}) for code in o['categories']]
            searches += [('query:'+q,q,'/local/keyword',{'query':q}) for q in o['queries']]
            for code,name,path,params in searches:
                docs=api(path,dict(params,x=cell['center']['lng'],y=cell['center']['lat'],sort='distance',size=1)).get('documents',[])
                p=docs[0] if docs else None
                cell['facilities'].append({'code':code,'name':name,'place':{'name':p['place_name'],'lat':float(p['y']),'lng':float(p['x']),'meters':float(p['distance'])} if p else None})
            mean=sum(r['costSeconds'] for r in cell['routes'])/len(cell['routes'])
            fw=.2 if cell['facilities'] else 0; bw=.1 if o['budget'] and cell['budgetInfo']['score'] is not None else 0
            fs=sum((100/(1+f['place']['meters']/500) if f['code'].startswith('query:') else 100*max(0,1-f['place']['meters']/1500)) if f['place'] else 0 for f in cell['facilities'])/len(cell['facilities']) if fw else 0
            cell['score']=(100/(1+mean/1800)*.7+fs*fw+(cell['budgetInfo']['score'] or 0)*bw)/(.7+fw+bw)
            reachable.append(cell)
        except Exception:
            error='경로 또는 시설 API 조회에 실패해 확인된 결과만 표시합니다. 잠시 후 다시 시도해 주세요.';break
    reachable = select_spread_candidates(reachable, o['limit'])
    reachable.sort(key=lambda c:-c['score'])
    for i,c in enumerate(reachable): c['rank']=i+1
    return {'cells':reachable,'excluded':excluded,'message':error or f'이동조건을 통과한 {len(reachable)}곳 표시 · 조건에 맞지 않는 구역 {excluded}곳 제외'}
