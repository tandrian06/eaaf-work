import hashlib,re
from pathlib import Path
from fastapi.testclient import TestClient
from eaaf_work.app import create_app
from eaaf_work.web_assets import page


def test_employee_page_uses_exact_content_hashes_and_assets_do_not_stay_stale():
    assets=Path(__file__).resolve().parents[1]/'chat'
    with TestClient(create_app()) as client:
        response=client.get('/applications/employees')
        assert response.headers['cache-control']=='no-store'
        for name in ['employees.js','employee-calendar.js','employees.css']:
            digest=hashlib.sha256((assets/name).read_bytes()).hexdigest()[:16]
            url='/assets/'+name+'?v='+digest
            assert url in response.text
            asset=client.get(url)
            assert asset.status_code==200 and asset.headers['cache-control']=='no-store'


def test_asset_url_changes_when_the_script_changes(tmp_path):
    (tmp_path/'index.html').write_text('<script src="/assets/app.js"></script>')
    (tmp_path/'app.js').write_text('old version')
    before=page(tmp_path,'index.html',{}).body
    (tmp_path/'app.js').write_text('new version')
    after=page(tmp_path,'index.html',{}).body
    assert before!=after and b'?v=' in after
