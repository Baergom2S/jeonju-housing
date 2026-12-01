from presentation_shared import DEPLOY_ROOT, load_version_json
"""VWorld 용도별 건물을 받아 500m 구역별 건물 동 수로 집계합니다."""
import json, math, time, hashlib, threading, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'data' / 'gis-building-cells.json'
LOCK = threading.Lock()
BBOX = (127.00, 35.70, 127.27, 35.96)
R = 6371000

def point(x, y):
    return {'lat':35.8 + math.degrees(y/R), 'lng':127.1 + math.degrees(x/(R*math.cos(math.radians(35.8))))}

def kind_of(p):
    name = str(p.get('detail_prpos_code_nm') or '')
    main = str(p.get('main_prpos_code_nm') or '')
    for text in ('아파트','다세대','연립','다가구','단독','오피스텔'):
        if text in name:
            return {'다세대':'다세대주택','연립':'연립주택','다가구':'다가구주택','단독':'단독주택'}.get(text,text)
    if main == '단독주택': return '단독·다가구(세부 미확인)'
    if main == '공동주택': return '공동주택(세부 미확인)'
    if main == '공장': return '공장'
    if main in ('제1종근린생활시설','제2종근린생활시설','판매시설','업무시설'): return '상업·업무시설'
    return main or '용도 미확인'

def is_home(kind):
    return kind in ('아파트','다세대주택','연립주택','다가구주택','단독주택','오피스텔','단독·다가구(세부 미확인)','공동주택(세부 미확인)')

def fetch_box(box, key, domain, depth=0):
    params={'key':key,'domain':domain,'typename':'dt_d198','bbox':','.join(map(str,box)), 'srsname':'EPSG:4326','maxFeatures':'1000','output':'json'}
    url='https://api.vworld.kr/ned/wfs/getBuildingUseWFS?'+urllib.parse.urlencode(params)
    raw=urllib.request.urlopen(url,timeout=40).read()
    try: data=json.loads(raw)
    except ValueError:
        try: message=' '.join(ET.fromstring(raw).itertext()).strip()
        except ET.ParseError: message='VWorld 응답 형식 오류'
        raise ValueError(message.replace(key,'[hidden]')[:400])
    if not isinstance(data.get('features'),list):raise ValueError('VWorld 건물 목록을 받지 못했습니다.')
    features=data['features']; total=int(data.get('totalFeatures',data.get('numberMatched',len(features))))
    if total > len(features):
        if depth >= 14:raise ValueError('건물이 밀집한 구역의 전체 조회가 완료되지 않았습니다.')
        a,b,c,d=box
        if c-a > (d-b)/math.cos(math.radians(35.8)):
            m=(a+c)/2; boxes=[(a,b,m,d),(m,b,c,d)]
        else:
            m=(b+d)/2; boxes=[(a,b,c,m),(a,m,c,d)]
        return sum((fetch_box(child,key,domain,depth+1) for child in boxes),[])
    return features

def aggregate(features):
    seen=set(); cells={}; count=0
    for f in features:
        p=f.get('properties',{}); pnu=str(p.get('pnu',''))
        if not pnu.startswith(('52111','52113','45111','45113')):continue
        geom=f.get('geometry',{})
        coords=[]
        def flatten(v):
            if isinstance(v,list) and len(v)>=2 and isinstance(v[0],(float,int)):coords.append(v)
            elif isinstance(v,list):
                for child in v:flatten(child)
        flatten(geom.get('coordinates',[]))
        if not coords:continue
        identity=p.get('gis_idntfc_no') or p.get('buld_idntfc_no') or hashlib.sha256(json.dumps(geom,sort_keys=True).encode()).hexdigest()
        identity=str(identity)
        if identity in seen:continue
        seen.add(identity)
        lng=(min(v[0] for v in coords)+max(v[0] for v in coords))/2
        lat=(min(v[1] for v in coords)+max(v[1] for v in coords))/2
        x=math.floor(math.radians(lng-127.1)*R*math.cos(math.radians(35.8))/500)
        y=math.floor(math.radians(lat-35.8)*R/500)
        cell=cells.setdefault((x,y),{'key':f'{x},{y}','x':x,'y':y,'center':point((x+.5)*500,(y+.5)*500),'useCounts':{},'dongCounts':{},'total':0,'residential':0})
        kind=kind_of(p);cell['useCounts'][kind]=cell['useCounts'].get(kind,0)+1
        dong=pnu[:10];cell['dongCounts'][dong]=cell['dongCounts'].get(dong,0)+1
        cell['total']+=1;cell['residential']+=int(is_home(kind));count+=1
    return {'source':'VWorld 용도별건물정보 WFS (dt_d198)','updated':time.strftime('%Y-%m-%d'),'cellSize':500,'buildingCount':count,'coverage':list(BBOX),'cells':list(cells.values())}

@lru_cache(maxsize=1)
def prepared_cells():
    return load_version_json((ROOT / 'data/residential-regions.json'))


def get_cells(key,domain='http://127.0.0.1:5500'):
    transaction_path = ROOT / 'data/transaction-regions.json'
    if transaction_path.exists(): return transaction_cells()
    with LOCK:
        prepared = ROOT / 'data/residential-regions.json'
        if prepared.exists():
            return prepared_cells()
        if CACHE.exists():return load_version_json(CACHE)
        if not key:raise ValueError('.env의 VWORLD_API_KEY를 입력해 주세요.')
        a,b,c,d=BBOX;m=(a+c)/2;n=(b+d)/2
        boxes=[(a,b,m,n),(m,b,c,n),(a,n,m,d),(m,n,c,d)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            chunks=list(pool.map(lambda box:fetch_box(box,key,domain),boxes))
        result=aggregate([f for chunk in chunks for f in chunk])
        if not result['buildingCount']:raise ValueError('전주시 건물 데이터가 비어 있습니다.')
        temp=CACHE.with_suffix('.tmp');temp.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8');temp.replace(CACHE)
        return result

@lru_cache(maxsize=1)
def transaction_cells():
    return load_version_json((ROOT/'data/transaction-regions.json'))
