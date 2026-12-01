"""Release checks for address membership, optional budgets, and labeled examples."""
import unittest
from unittest.mock import patch

import route_server as server
import recommendation as engine
from gis_buildings import get_cells
from transaction_regions import index


class TransactionRegionTests(unittest.TestCase):
    def setUp(self):
        server.HITS.clear()
        self.client = server.app.test_client()
        self.payload = {'region': {'lat': 35.8242, 'lng': 127.148},
                        'evaluate': False, 'compact': True, 'dealType': '월세',
                        'deposit': 1000, 'rent': 35}

    def search(self, **changes):
        response = self.client.post('/api/recommend', json=dict(self.payload, **changes))
        self.assertEqual(response.status_code, 200)
        return response.json['cells']

    def test_members_are_unique_and_examples_remain_distinguishable(self):
        cells = get_cells('')['cells']
        addresses = [address for cell in cells for address in cell['transactionAddresses']]
        self.assertEqual(len(addresses), len(set(addresses)))
        self.assertEqual(set(addresses), set(index()))
        examples = [b for b in index().values() if b.get('isSynthetic')]
        self.assertEqual(len(examples), 124)
        self.assertTrue(all(t['isSynthetic'] for b in examples for t in b['trades']))
        self.assertTrue(all(c['radius'] <= 250.001 for c in cells if c['groupType'] == 'circle'))

    def test_filter_off_retains_candidates_and_on_checks_both_monthly_amounts(self):
        all_cells = self.search(budgetFilter=False)
        filtered = self.search(budgetFilter=True)
        self.assertGreater(len(filtered), 0)
        self.assertLess(len(filtered), len(all_cells))
        for cell in filtered:
            for building in cell['transactionBuildings']:
                rows = [t for t in index()[building['address']]['trades'] if t['deal'] == '월세']
                self.assertTrue(rows)
                self.assertLessEqual(sum(t['price'] for t in rows) / len(rows), 1000)
                self.assertLessEqual(sum(t['rent'] for t in rows) / len(rows), 35)
        for cell in filtered[:3]:
            response = self.client.get('/api/region/' + cell['key'] +
                '/details?budgetFilter=true&dealType=월세&deposit=1000&rent=35')
            self.assertEqual(response.status_code, 200)
            self.assertEqual({b['address'] for b in cell['transactionBuildings']},
                             {b['address'] for b in response.json['transactionBuildings']})
            self.assertTrue(all(t['deal'] == '월세' for b in response.json['transactionBuildings']
                                for t in b['trades']))

    def test_purchase_and_lease_filter_average_prices(self):
        for deal in ('매매', '전세'):
            cells = self.search(budgetFilter=True, dealType=deal, priceBudget=10000)
            self.assertTrue(cells)
            for cell in cells:
                for building in cell['transactionBuildings']:
                    rows = [t for t in index()[building['address']]['trades'] if t['deal'] == deal]
                    self.assertTrue(rows)
                    self.assertLessEqual(sum(t['price'] for t in rows) / len(rows), 10000)

    def test_route_evaluation_preserves_filtered_membership(self):
        with patch.object(engine, 'route', return_value={'costSeconds': 600, 'seconds': 600}), \
             patch.object(server, 'api', side_effect=AssertionError('unexpected external API')):
            cells = self.search(budgetFilter=True, evaluate=True,
                                destinations=[self.payload['region']], limit=3)
        self.assertTrue(cells)
        self.assertTrue(all(c['rank'] and len(c['routes']) == 1 for c in cells))

    def test_public_page_has_no_header_and_private_files_remain_private(self):
        with self.client.get('/versions/3.2.5/') as response:
            html = response.get_data(as_text=True)
        self.assertNotIn('<header>', html)
        self.assertNotIn('거래 건물 기준 로컬', html)
        self.assertIn('예산에 맞는 건물만 보기', html)
        self.assertIn('데이터 출처', html)
        self.assertEqual(self.client.get('/health').json['version'], '3.3.5')
        for path in ('/data/transaction-buildings.json', '/data/transaction-regions.json',
                     '/transaction_regions.py', '/multifamily/', '/multifamily/data.json'):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get('/gwangju/health').status_code, 200)
        with self.client.get('/gwangju/') as response:
            self.assertEqual(response.status_code, 200)


if __name__ == '__main__':
    unittest.main()
