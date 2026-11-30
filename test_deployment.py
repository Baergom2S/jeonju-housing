"""Run with python -m unittest test_deployment. No live API calls or secrets printed."""
import json
import unittest
from unittest.mock import patch
import recommendation as engine
import route_server as server


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        self.client=server.app.test_client()
        server.HITS.clear()

    def test_keyword_facilities_affect_ranking_and_validate_input(self):
        center={'lat':35.8,'lng':127.1}
        cells=[{'key':str(i),'center':dict(center,lng=127.1+i*.02),'geometry':{},
                'useCounts':{'단독주택':3},'dongCounts':{},'total':3,'residential':3} for i in range(2)]
        calls=[]
        def api(path,params):
            calls.append((path,params))
            return {'documents':[{'place_name':'공원','x':str(params['x']),'y':str(params['y']),
                                  'distance':'50' if params['x']>127.11 else '1000'}]}
        payload={'region':center,'destinations':[center],'facilityQueries':['공원'],'categories':[]}
        with patch.object(engine,'dataset',return_value={'buildings':[],'neighborhoods':{}}), \
             patch.object(engine,'location_codes',return_value={}), \
             patch.object(engine,'route',return_value={'costSeconds':600}):
            result=engine.recommend(payload,{'cells':cells},api)
        self.assertEqual([c['key'] for c in result['cells']],['1','0'])
        self.assertTrue(all(path=='/local/keyword' and 'radius' not in params for path,params in calls))
        for queries in ('공원',[''] ,['공원']*5,[1]):
            with self.assertRaises(ValueError):engine.options(dict(payload,facilityQueries=queries))
        self.assertEqual(engine.options(dict(payload,facilityQueries=['공원','공원']))['queries'],['공원'])

    def test_purchase_and_lease_budget_tolerance(self):
        for deal in ('매매','전세'):
            for price,expected in ((10000,100),(10500,50),(11000,0),(12000,0)):
                rows=[{'deal':deal,'area':40,'price':price}]
                self.assertEqual(engine.budget_details(rows,deal,10000,0,0)['score'],expected)
            self.assertIsNone(engine.budget_details([],deal,10000,0,0)['score'])
            self.assertEqual(engine.budget_details([{'deal':deal,'area':40,'price':100}],deal,0,0,0)['score'],0)
        rows=[{'deal':'매매','area':40,'price':10000},{'deal':'매매','area':40,'price':11000},{'deal':'전세','area':40,'price':1000},{'deal':'매매','area':85,'price':1000}]
        result=engine.budget_details(rows,'매매',10000,0,0)
        self.assertEqual((result['count'],result['reference'],result['score']),(2,10500,50))
        with self.assertRaises(ValueError):engine.options({'region':{'lat':35.8,'lng':127.1},'evaluate':False,'dealType':'기타'})

    def test_public_files_and_private_paths(self):
        for path in ('/','/map.js','/routes.js','/health'):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code,200,path)
        for path in ('/.env','/route_server.py','/recommendation.py','/data/housing-candidates.json','/data/gis-building-cells.json','/gis/cells','/TEST.html','/../.env'):
            self.assertEqual(self.client.get(path).status_code,404,path)
        self.assertEqual(set(self.client.get('/config').json),{'kakaoJavascriptKey'})

    def test_origins(self):
        with patch.dict('os.environ',{'PUBLIC_ORIGIN':'https://housing.example'}):
            self.assertEqual(self.client.get('/config',headers={'Origin':'https://housing.example'}).status_code,200)
            self.assertEqual(self.client.get('/config',headers={'Origin':'https://other.example'}).status_code,403)

    def test_invalid_requests_do_not_call_upstream(self):
        with patch.object(server,'api',side_effect=AssertionError('unexpected network')):
            for payload in ({},[],{'region':{'lat':float('nan'),'lng':127},'destinations':[{}]}, {'region':{'lat':35.8,'lng':127.1},'destinations':[{}]*6}):
                self.assertEqual(self.client.post('/api/recommend',json=payload).status_code,400)
            self.assertEqual(self.client.post('/api/route',json=[]).status_code,400)
            self.assertEqual(self.client.post('/api/recommend',data='{',content_type='application/json').status_code,400)
            self.assertEqual(self.client.post('/api/recommend',data='x'*17000,content_type='application/json').status_code,413)

    def test_rate_limit(self):
        for _ in range(30): self.client.post('/api/route',json={})
        self.assertEqual(self.client.post('/api/route',json={}).status_code,429)

    def test_price_quantiles(self):
        ts=[{'deal':'월세','area':30,'price':1000,'rent':r,'kind':'아파트'} for r in (20,40,60,80)]
        _,groups,affordable=engine.summaries(ts,1000,40)
        self.assertEqual(affordable,2)
        self.assertEqual((groups[0]['median'],groups[0]['low'],groups[0]['high']),(50,35,65))

    def test_recommendation_filters_and_no_raw_trades(self):
        center={'lat':35.8,'lng':127.1}
        cells=[{'key':str(i),'x':i,'y':0,'center':center,'useCounts':{'아파트':10},'dongCounts':{'5211110100':10},'total':10,'residential':10} for i in (1,2)]
        raw={'buildings':[{'location':'전주시 시험동','kind':'아파트','trades':[{'deal':'월세','area':30,'price':1000,'rent':40,'private_marker':'SECRET_TRADE'}]}],'neighborhoods':{}}
        def api(path,params):
            if path=='/local/category': return {'documents':[{'place_name':'시설','x':'127.1','y':'35.8','distance':'100'}]}
            raise AssertionError(path)
        payload={'region':center,'destinations':[center],'categories':['CS2'],'budget':True}
        with patch.object(engine,'dataset',return_value=raw),patch.object(engine,'location_codes',return_value={'5211110100':'전주시 시험동'}),patch.object(engine,'route',side_effect=[None,{'seconds':600,'costSeconds':600,'walkSeconds':0,'transfers':0,'segments':[]}]):
            result=engine.recommend(payload,{'cells':cells},api)
        self.assertEqual(len(result['cells']),1)
        self.assertEqual(result['cells'][0]['rank'],1)
        self.assertNotIn('SECRET_TRADE',json.dumps(result))
        self.assertNotIn('trades',json.dumps(result))

    def test_price_table_area_boundaries_and_single_trade(self):
        trades = [
            {'deal':'월세','area':area,'price':1000,'rent':40,'kind':'아파트'}
            for area in (40, 60, 85, 86)
        ]
        table = engine.price_table(trades)
        self.assertEqual({row['band'] for row in table}, {'small','medium-small','medium','large'})
        self.assertTrue(all(row['count'] == 1 and row['price'] == 1000 and row['rent'] == 40 for row in table))
        self.assertEqual(engine.price_table([]), [])

    def test_price_table_separates_housing_and_deal_types(self):
        trades = [
            {'deal':'매매','area':30,'price':8000,'rent':0,'kind':'아파트'},
            {'deal':'매매','area':30,'price':10000,'rent':0,'kind':'아파트'},
            {'deal':'전세','area':30,'price':6000,'rent':0,'kind':'아파트'},
            {'deal':'월세','area':30,'price':500,'rent':30,'kind':'오피스텔'},
        ]
        table = engine.price_table(trades)
        sale = next(row for row in table if row['deal'] == '매매')
        self.assertEqual((sale['count'],sale['price'],sale['rent']), (2,9000,None))
        self.assertEqual(len(table), 3)

    def test_spread_candidates_prioritize_separation_then_fill(self):
        candidates = [
            {'key':str(i), 'meanDistance':i, 'center':{'lat':35.8,'lng':127.1+offset}}
            for i, offset in enumerate((0,.001,.002,.02,.04))
        ]
        selected = engine.select_initial_spread_candidates(candidates, 3)
        self.assertEqual([item['key'] for item in selected], ['0','3','4'])
        filled = engine.select_initial_spread_candidates(candidates, 5)
        self.assertEqual(len({item['key'] for item in filled}), 5)
        self.assertEqual(engine.select_initial_spread_candidates([], 12), [])
        self.assertEqual(engine.select_initial_spread_candidates(candidates, 0), [])

    def test_nearby_higher_score_survives_after_dispersed_seed_evaluation(self):
        candidates = [dict(key=str(i), meanDistance=i, score=i,
            center=dict(lat=35.82+i*.001, lng=127.1)) for i in (0,1,20,21)]
        pool = engine.neighborhood_evaluation_pool(candidates, 2)
        self.assertEqual({c['key'] for c in pool}, {'0','1','20','21'})
        selected = engine.select_spread_candidates(pool, 2)
        self.assertEqual([c['key'] for c in selected], ['21','1'])
        self.assertEqual(len(pool), 4)
        self.assertEqual(engine.neighborhood_evaluation_pool(candidates, 0), [])

    def test_bus_mode_compares_walking_per_destination(self):
        start = {'lat':35.8,'lng':127.1}
        limits = {'maxSeconds':3600,'maxTransfers':1,'maxWalkSeconds':900}
        def api(path, params):
            if path == '/routes/bus':
                return {'routes':[{'properties':{'type':'BUS','totalTime':1200,'transfers':0},'steps':[
                    {'properties':{'type':'WALKING','time':120}},
                    {'properties':{'type':'BUS'}}]}]}
            seconds = 600 if params['end_x'] == 127.11 else 1800
            return {'route':{'properties':{'totalTime':seconds},'legs':[]}}
        nearby = engine.route(start, {'lat':35.8,'lng':127.11}, 'bus', limits, api)
        farther = engine.route(start, {'lat':35.8,'lng':127.12}, 'bus', limits, api)
        self.assertEqual((nearby['mode'],nearby['seconds'],nearby['costSeconds']), ('walk',600,900))
        self.assertEqual(farther['mode'], 'bus')
        with patch.object(server,'api',side_effect=api):
            response = self.client.post('/api/route',json={
                'start':start,'end':{'lat':35.8,'lng':127.11},'mode':'bus','limits':limits})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['route']['mode'], 'walk')

    def test_walking_fallback_and_bus_fallback(self):
        start = {'lat':35.8,'lng':127.1}
        limits = {'maxSeconds':600,'maxTransfers':1,'maxWalkSeconds':900}
        walking = {'seconds':600,'costSeconds':600,'walkSeconds':600,'transfers':0,'segments':[]}
        with patch.object(engine,'transport_route',side_effect=[ValueError('bus unavailable'), walking]):
            self.assertEqual(engine.route(start,start,'bus',limits,None)['mode'], 'walk')
        bus = dict(walking, walkSeconds=100)
        with patch.object(engine,'transport_route',side_effect=[bus, ValueError('walk unavailable')]):
            self.assertEqual(engine.route(start,start,'bus',limits,None)['mode'], 'bus')
        with patch.object(engine,'transport_route',return_value=None):
            self.assertIsNone(engine.route(start,start,'bus',limits,None))
        with patch.object(engine,'transport_route',return_value=bus) as lookup:
            engine.route(start,start,'bus',dict(limits,maxWalkSeconds=0),None)
            self.assertEqual(lookup.call_count, 1)

    def test_region_geometry_without_grid_coordinates_or_trades(self):
        center = {'lat':35.8,'lng':127.1}
        geometry = {'type':'Polygon','coordinates':[[[127.1,35.8],[127.101,35.8],[127.1,35.801],[127.1,35.8]]]}
        cell = {'key':'road-1','center':center,'geometry':geometry,'useCounts':{'단독주택':3},
                'dongCounts':{'5211110100':3},'total':3,'residential':3}
        with patch.object(engine,'dataset',return_value={'buildings':[],'neighborhoods':{}}), \
             patch.object(engine,'location_codes',return_value={'5211110100':'전주시 시험동'}):
            result = engine.recommend({'region':center,'evaluate':False}, {'cells':[cell]}, None)
        self.assertEqual(result['cells'][0]['geometry'], geometry)
        self.assertEqual(result['cells'][0]['priceTable'], [])

    def test_only_requested_region_footprints_are_returned(self):
        geometries = [{'type':'Polygon','coordinates':[]}]
        with patch.object(server,'residential_footprints',return_value={'road-1':geometries}):
            response = self.client.get('/api/region/road-1/buildings')
            self.assertEqual(response.json, {'count':1,'geometries':geometries})
            self.assertEqual(self.client.get('/api/region/unknown/buildings').status_code,404)
        for path in ('/data/residential-regions.json','/data/residential-footprints.json','/cache/roads.json'):
            self.assertEqual(self.client.get(path).status_code,404)

    def test_far_destination_skips_walking_lookup(self):
        start = {'lat':35.8,'lng':127.1}
        far = {'lat':35.85,'lng':127.1}
        limits = {'maxSeconds':3600,'maxTransfers':1,'maxWalkSeconds':900}
        bus = {'seconds':600,'costSeconds':600,'walkSeconds':0,'transfers':0,'segments':[]}
        with patch.object(engine,'transport_route',return_value=bus) as lookup:
            result = engine.route(start,far,'bus',limits,None)
        self.assertEqual(result['mode'], 'bus')
        self.assertEqual(lookup.call_count, 1)
        self.assertEqual(lookup.call_args.args[2], 'bus')

    def test_compact_response_and_lazy_prices_preserve_legacy_response(self):
        geometry = {'type':'Polygon','coordinates':[]}
        cell = {'key':'road-test','center':{'lat':35.8,'lng':127.1},'geometry':geometry,
                'priceTable':[{'count':1}], 'priceGroups':[{'count':1}]}
        payload = {'region':cell['center'],'evaluate':False}
        with patch.object(server,'get_cells',return_value={'cells':[]}), \
             patch.object(server,'recommend',return_value={'cells':[cell]}), \
             patch.object(server,'residential_outlines',return_value={'road-test':geometry}):
            compact = self.client.post('/api/recommend',json=dict(payload,compact=True)).json['cells'][0]
            legacy = self.client.post('/api/recommend',json=payload).json['cells'][0]
        self.assertNotIn('priceTable',compact)
        self.assertNotIn('priceGroups',compact)
        self.assertTrue(compact['deferredDetails'])
        self.assertEqual(legacy['priceTable'],[{'count':1}])
        with patch.object(server,'residential_region_index',return_value={'road-test':cell}), \
             patch.object(server,'region_price_details',return_value={'priceTable':[{'count':1}]}):
            result = self.client.get('/api/region/road-test/details?housingType=all&deposit=500&rent=50')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json['priceTable'],[{'count':1}])
            self.assertEqual(self.client.get('/api/region/road-test/details?housingType=wrong').status_code,400)
            self.assertEqual(self.client.get('/api/region/missing/details').status_code,404)

    def test_lazy_price_aggregation_matches_recommendation(self):
        base = {'dongCounts':{'5211110100':3}}
        trades = [{'deal':'월세','area':30,'price':1000,'rent':40}]
        raw = {'period':['2025-10-29','2026-10-28'],'buildings':[
            {'location':'시험동','kind':'아파트','trades':trades}], 'neighborhoods':{}}
        with patch.object(engine,'dataset',return_value=raw), \
             patch.object(engine,'location_codes',return_value={'5211110100':'시험동'}):
            result = engine.region_price_details(base,'all',1000,50,None)
            filtered = engine.region_price_details(base,'오피스텔',1000,50,None)
        self.assertEqual(result['priceTable'],engine.price_table([dict(trades[0],kind='아파트')]))
        self.assertEqual(result['affordable'],1)
        self.assertEqual(filtered['priceTable'],[])

    def test_compact_search_preserves_budget_scores(self):
        center = {'lat':35.8,'lng':127.1}
        cells = [
            {'key':str(i),'center':center,'useCounts':{'아파트':3},
             'dongCounts':{str(5211110100+i):3},'total':3,'residential':3}
            for i in range(2)
        ]
        raw = {'buildings':[
            {'location':name,'kind':'아파트','trades':[{'deal':'월세','area':30,'price':price,'rent':40}]}
            for name,price in [('가동',500),('나동',2000)]
        ],'neighborhoods':{}}
        payload = {'region':center,'destinations':[center],'budget':True,'deposit':1000,'rent':50}
        route = {'seconds':600,'costSeconds':600,'walkSeconds':0,'transfers':0,'segments':[]}
        with patch.object(engine,'dataset',return_value=raw), \
             patch.object(engine,'location_codes',return_value={'5211110100':'가동','5211110101':'나동'}), \
             patch.object(engine,'route',return_value=route):
            full = engine.recommend(payload,{'cells':cells},None)
            compact = engine.recommend(dict(payload,compact=True),{'cells':cells},None)
        self.assertEqual([(c['key'],c['score']) for c in full['cells']],
                         [(c['key'],c['score']) for c in compact['cells']])

    def test_bus_limits_and_cost(self):
        data={'routes':[{'properties':{'type':'BUS','totalTime':1000,'transfers':0},'steps':[{'properties':{'type':'WALKING','time':200}},{'properties':{'type':'BUS'},'path':{'points':[[127.1,35.8],[127.2,35.9]]}}]}]}
        p={'lat':35.8,'lng':127.1}
        limits={'maxSeconds':1200,'maxTransfers':0,'maxWalkSeconds':300}
        api=lambda path,params: data if path == '/routes/bus' else {'status':'NO_RESULTS'}
        r=engine.route(p,p,'bus',limits,api)
        self.assertEqual(r['costSeconds'],1100)
        limits['maxWalkSeconds']=100
        self.assertIsNone(engine.route(p,p,'bus',limits,api))


if __name__=='__main__': unittest.main()
