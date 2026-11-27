"""Local: python route_server.py. Production: gunicorn route_server:app."""
import json
import os
import threading
import time
import urllib.request
import urllib.error
from collections import OrderedDict, defaultdict, deque
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode
from flask import Flask, request, jsonify, send_file
from gis_buildings import get_cells
from recommendation import recommend, route, options, point, region_price_details

ROOT = Path(__file__).resolve().parent
TARGETS = {
    '/local/address': 'https://dapi.kakao.com/v2/local/search/address.json',
    '/local/keyword': 'https://dapi.kakao.com/v2/local/search/keyword.json',
    '/local/category': 'https://dapi.kakao.com/v2/local/search/category.json',
    '/routes/bus': 'https://dapi.kakao.com/v2/routing/publictraffic',
    '/routes/walk': 'https://dapi.kakao.com/v2/routing/walk',
    '/routes/car': 'https://apis-navi.kakaomobility.com/v1/directions',
}


def settings():
    values = {}
    path = ROOT / '.env'
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                name, value = line.split('=', 1)
                values[name.strip()] = value.strip().strip(chr(34) + chr(39))
    values.update({k: os.environ[k] for k in ('KAKAO_JAVASCRIPT_KEY','KAKAO_REST_API_KEY','VWORLD_API_KEY','VWORLD_DOMAIN','PUBLIC_ORIGIN') if k in os.environ})
    return values


CACHE = OrderedDict()
LOCK = threading.Lock()
JOBS = threading.BoundedSemaphore(2)
HITS = defaultdict(deque)


def api(path, params):
    cache_key = (path, urlencode(sorted(params.items())))
    now = time.monotonic()
    with LOCK:
        entry = CACHE.get(cache_key)
        if entry and now - entry[0] < 600:
            CACHE.move_to_end(cache_key)
            return entry[1]
    key = settings().get('KAKAO_REST_API_KEY','')
    if not key: raise ValueError('서버의 카카오 REST API 키를 설정해 주세요.')
    req = urllib.request.Request(TARGETS[path] + '?' + urlencode(params), headers={'Authorization':'KakaoAK ' + key})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        raise ValueError(f'카카오 API 조회 실패 (HTTP {error.code}). 권한과 사용량을 확인해 주세요.') from None
    except (OSError, ValueError):
        raise ValueError('카카오 API에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
    if result.get('errorType') or (isinstance(result.get('code'),(int,float)) and result['code'] < 0):
        raise ValueError('카카오 API 응답 오류입니다. 서버 설정을 확인해 주세요.')
    with LOCK:
        CACHE[cache_key] = (now,result)
        while len(CACHE)>2048: CACHE.popitem(last=False)
    return result


app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 16384


@app.before_request
def guard():
    origin = request.headers.get('Origin')
    allowed = settings().get('PUBLIC_ORIGIN','').rstrip('/') or request.host_url.rstrip('/')
    if origin and origin != allowed:
        return jsonify(message='허용되지 않은 접속 주소입니다.'),403
    if request.path.startswith(('/api/','/local/')):
        now = time.monotonic()
        identity = request.remote_addr or 'unknown'
        with LOCK:
            for old in list(HITS):
                if not HITS[old] or now-HITS[old][-1]>60: del HITS[old]
            hits = HITS[identity]
            while hits and now-hits[0]>60: hits.popleft()
            if len(hits)>=30: return jsonify(message='요청이 많습니다. 잠시 후 다시 시도해 주세요.'),429
            hits.append(now)


@app.after_request
def headers(response):
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='strict-origin-when-cross-origin'
    if request.path.startswith(('/api/','/config','/local/')): response.headers['Cache-Control']='no-store'
    return response


@app.errorhandler(404)
def missing(error): return jsonify(message='페이지를 찾을 수 없습니다.'),404


@app.errorhandler(413)
def oversized(error): return jsonify(message='요청 크기가 너무 큽니다.'),413


@app.errorhandler(400)
def malformed(error): return jsonify(message='요청 형식이 올바르지 않습니다.'),400


@app.get('/')
@app.get('/index.html')
def index(): return send_file(ROOT / 'index.html')


@app.get('/map.js')
@app.get('/routes.js')
@app.get('/facilities.js')
def script(): return send_file(ROOT / request.path.lstrip('/'), mimetype='text/javascript')


@app.get('/health')
def health(): return jsonify(status='ok',version='3.2.5')


@app.get('/api/neighborhoods')
def neighborhoods():
    rows=json.loads((ROOT / 'data/location-codes.json').read_text(encoding='utf-8-sig'))
    return jsonify(neighborhoods=[{'code':code,'name':name} for code,name in sorted(rows.items(),key=lambda item:item[1]) if code.startswith('5211')])


@app.get('/config')
def config(): return jsonify(kakaoJavascriptKey=settings().get('KAKAO_JAVASCRIPT_KEY',''))


@app.get('/local/<search_type>')
def local(search_type):
    path = '/local/' + search_type
    if path not in TARGETS: return missing(None)
    allowed={'query','x','y','size','page','radius','sort','category_group_code'}
    params={k:v for k,v in request.args.items() if k in allowed}
    try: return jsonify(api(path,params))
    except ValueError as e: return jsonify(message=str(e)),502


@lru_cache(maxsize=1)
def residential_footprints():
    return json.loads((ROOT / 'data/residential-footprints.json').read_text(encoding='utf-8'))


@app.get('/api/region/<region_key>/buildings')
def region_buildings(region_key):
    geometries = residential_footprints().get(region_key)
    if geometries is None:
        return missing(None)
    return jsonify(geometries=geometries, count=len(geometries))


@app.post('/api/recommend')
def recommendation():
    payload = request.get_json()
    try:
        options(payload)
        if not isinstance(payload.get('compact',False), bool): raise ValueError()
    except (ValueError,TypeError,KeyError,OverflowError): return jsonify(message='입력 조건을 확인해 주세요.'),400
    if not JOBS.acquire(blocking=False): return jsonify(message='서버가 계산 중입니다. 잠시 후 다시 시도해 주세요.'),429
    try:
        values=settings()
        gis=get_cells(values.get('VWORLD_API_KEY',''),values.get('VWORLD_DOMAIN','http://127.0.0.1:5501'))
        result = recommend(payload,gis,api)
        if payload.get('compact',False):
            outlines = residential_outlines()
            fields = ('key','center','anchor','mode','facilities','routes','score','rank','x','y','budgetInfo','groupType','radius','transactionBuildings','apartmentOutline')
            result = dict(result,cells=[dict(
                {name:cell[name] for name in fields if name in cell},
                geometry=cell.get('geometry') if cell.get('groupType') else outlines.get(cell['key'],cell.get('geometry')),
                deferredDetails=True
            ) for cell in result['cells']])
        return jsonify(result)
    except Exception:
        app.logger.error('Recommendation failed; private error details withheld')
        return jsonify(message='추천 데이터를 조회하지 못했습니다. API 설정과 서버 데이터를 확인해 주세요.'),502
    finally: JOBS.release()


@lru_cache(maxsize=1)
def residential_outlines():
    return json.loads((ROOT / 'data/residential-outlines.json').read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def residential_region_index():
    return {cell['key']:cell for cell in get_cells('')['cells']}


@app.get('/api/region/<region_key>/details')
def region_details(region_key):
    base = residential_region_index().get(region_key)
    if base is None:
        return missing(None)
    try:
        selected = options({'region':base['center'], 'evaluate':False,
                            'housingType':request.args.get('housingType','all'),
                            'deposit':request.args.get('deposit',5000),
                            'rent':request.args.get('rent',60),
                            'dealType':request.args.get('dealType','월세'),
                            'priceBudget':request.args.get('priceBudget',30000)})
        if base.get('transactionAddresses') and request.args.get('budgetFilter') in ('true','1'):
            from transaction_regions import budget_members, data as transaction_data
            result=dict(transactionBuildings=budget_members(base,selected['selected'],selected['deal'],selected['amount'],selected['deposit'],selected['rent']),tradePeriod=transaction_data()['period'],priceTable=[])
        else:
            result = region_price_details(base,selected['selected'],selected['deposit'],selected['rent'],api,selected['deal'],selected['amount'])
        return jsonify(dict(result,geometry=base['geometry']))
    except (ValueError,TypeError,KeyError,OverflowError):
        return jsonify(message='시세 조회 조건을 확인해 주세요.'),400


@app.post('/api/route')
def single_route():
    p=request.get_json()
    try:
        if not isinstance(p,dict): raise ValueError()
        start=point(p['start']);end=point(p['end'])
        limits=p.get('limits',{})
        o=options({'region':start,'destinations':[end],'mode':p['mode'],'maxMinutes':limits.get('maxSeconds',3600)/60,'maxTransfers':limits.get('maxTransfers',1),'maxWalkMinutes':limits.get('maxWalkSeconds',900)/60})
    except (ValueError,TypeError,KeyError,OverflowError,AttributeError): return jsonify(message='경로 조건을 확인해 주세요.'),400
    try: return jsonify(route=route(start,end,o['mode'],o['limits'],api))
    except Exception: return jsonify(message='경로를 조회하지 못했습니다. API 권한과 사용량을 확인해 주세요.'),502


# 광주 앱은 기존 데이터와 코드를 유지한다.
from werkzeug.middleware.dispatcher import DispatcherMiddleware
from gwangju.route_server import app as gwangju_app
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {'/gwangju': gwangju_app})


if __name__ == '__main__':
    port=int(os.environ.get('PORT','5501'))
    print(f'Open http://127.0.0.1:{port}',flush=True)
    app.run(host=os.environ.get('HOST','127.0.0.1'),port=port,debug=False)
