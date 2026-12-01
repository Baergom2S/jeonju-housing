"""Mount authentic historical applications and a minimal link-only home."""
from importlib import import_module

from flask import Flask, send_file
from werkzeug.middleware.dispatcher import DispatcherMiddleware

from presentation_shared import DEPLOY_ROOT, manifest, scope_page_requests


class LandingPage:
    def __init__(self, versions, landing):
        self.versions = versions
        self.landing = landing

    def __call__(self, environ, start_response):
        if environ.get('PATH_INFO', '/') == '/':
            return self.landing(environ, start_response)
        return self.versions(environ, start_response)


def mount_presentations(current_app, gwangju_app):
    current_app.after_request(scope_page_requests)
    current_wsgi = current_app.wsgi_app
    mounts = {'/versions/3.2.5': import_module('history.v3_2_5.route_server').app.wsgi_app, '/versions/3.3.5': current_wsgi, '/current': current_wsgi,
              '/gwangju': gwangju_app.wsgi_app}
    import_module('history.v3_2_5.route_server').app.after_request(scope_page_requests)
    for snapshot in manifest()['snapshots']:
        historical = import_module(snapshot['package'] + '.route_server').app
        historical.after_request(scope_page_requests)
        mounts[snapshot['path'].rstrip('/')] = historical.wsgi_app

    landing = Flask('presentation_home', static_folder=None)

    @landing.get('/')
    def home():
        return send_file(DEPLOY_ROOT / 'presentation_index.html')

    current_app.wsgi_app = LandingPage(DispatcherMiddleware(current_wsgi, mounts), landing.wsgi_app)
