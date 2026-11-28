"""URL scoping and shared read-only JSON for the presentation snapshots."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from threading import RLock

from flask import request

DEPLOY_ROOT = Path(__file__).resolve().parent
_LOAD_LOCK = RLock()


@lru_cache(maxsize=1)
def manifest():
    return json.loads((DEPLOY_ROOT / 'history/manifest.json').read_text(encoding='utf-8'))


@lru_cache(maxsize=None)
def _load_shared(digest):
    path = next(path for path, value in manifest()['dataHashes'].items() if value == digest)
    return json.loads((DEPLOY_ROOT / path).read_text(encoding='utf-8-sig'))


def load_version_json(path):
    relative = Path(path).relative_to(DEPLOY_ROOT).as_posix()
    digest = manifest()['dataHashes'].get(relative)
    if digest is None:
        raise ValueError('Unknown presentation dataset')
    with _LOAD_LOCK:
        return _load_shared(digest)


def scope_page_requests(response):
    """Keep each version's root-relative API calls inside its own mount."""
    prefix = request.script_root.rstrip('/')
    if not prefix or request.path not in ('/', '/index.html') or response.status_code != 200:
        return response
    if response.mimetype != 'text/html':
        return response
    response.direct_passthrough = False
    text = response.get_data(as_text=True)
    scope = '''<script>(function(){
const prefix=PREFIX;
const originalFetch=window.fetch.bind(window);
window.fetch=function(input,options){
  if(typeof input==='string'||input instanceof URL){
    const url=new URL(input,location.href);
    if(url.origin===location.origin&&url.pathname!==prefix&&!url.pathname.startsWith(prefix+'/'))url.pathname=prefix+url.pathname;
    return originalFetch(url,options);
  }
  return originalFetch(input,options);
};
})();</script>'''.replace('PREFIX', json.dumps(prefix))
    response.set_data(text.replace('<head>', '<head>\n' + scope, 1))
    response.set_etag(hashlib.sha256(response.get_data()).hexdigest())
    return response
