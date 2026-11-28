"""Check presentation links, isolated versions, and shared dataset loading."""
import json
import unittest
from html.parser import HTMLParser

import route_server as server
from presentation_shared import DEPLOY_ROOT, load_version_json, manifest


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.styles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            self.links.append(attrs.get('href'))
        if tag == 'style' or 'style' in attrs:
            self.styles.append(tag)


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.client = server.app.test_client()

    def test_home_is_an_unstyled_list_of_working_version_links(self):
        with self.client.get('/') as response:
            html = response.get_data(as_text=True)
        parser = Links()
        parser.feed(html)
        self.assertEqual(len(parser.links), 12)
        self.assertIn('/versions/3.2.5/', parser.links)
        self.assertIn('/gwangju/', parser.links)
        self.assertFalse(parser.styles)
        self.assertIn('<ul>', html)
        self.assertEqual(html.count('<li>'), 12)
        for path in parser.links:
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200, path)
                self.assertIn('id="map"', response.get_data(as_text=True), path)

    def test_each_snapshot_uses_its_own_assets_apis_and_private_data(self):
        for snapshot in manifest()['snapshots']:
            prefix = snapshot['path'].rstrip('/')
            with self.client.get(prefix + '/') as response:
                self.assertIn('const prefix=' + json.dumps(prefix), response.get_data(as_text=True))
            with self.client.get(prefix + '/map.js') as response:
                self.assertEqual(response.status_code, 200)
            self.assertEqual(self.client.get(prefix + '/health').status_code, 200)
            self.assertEqual(self.client.get(prefix + '/.env').status_code, 404)
            self.assertEqual(self.client.get(prefix + '/route_server.py').status_code, 404)
            self.assertEqual(self.client.get(prefix + '/data/housing-candidates.json').status_code, 404)
            response = self.client.post(prefix + '/api/recommend', json={
                'region': {'lat': 35.8242, 'lng': 127.148},
                'evaluate': False, 'compact': True})
            self.assertEqual(response.status_code, 200, (prefix, response.json))
            self.assertTrue(response.json['cells'], prefix)
            self.assertFalse(any(c.get('groupType') for c in response.json['cells']), prefix)

    def test_duplicate_snapshot_data_is_shared_in_memory(self):
        a = DEPLOY_ROOT / 'history/v0_0_0/data/housing-candidates.json'
        b = DEPLOY_ROOT / 'history/v0_0_1/data/housing-candidates.json'
        self.assertIs(load_version_json(a), load_version_json(b))

    def test_current_version_remains_scoped_and_direct_endpoints_work(self):
        with self.client.get('/versions/3.2.5/') as response:
            html = response.get_data(as_text=True)
        self.assertIn('const prefix="/versions/3.2.5"', html)
        self.assertNotIn('<header>', html)
        self.assertEqual(self.client.get('/versions/3.2.5/health').json['version'], '3.2.5')
        self.assertEqual(self.client.get('/health').json['version'], '3.2.5')
        self.assertEqual(self.client.get('/gwangju/health').status_code, 200)
        for path in ('/history/manifest.json', '/history/v0_0_0/route_server.py',
                     '/history/v0_0_0/data/housing-candidates.json'):
            self.assertEqual(self.client.get(path).status_code, 404, path)


if __name__ == '__main__':
    unittest.main()
