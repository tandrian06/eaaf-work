"""Task-to-shopping action saves in the chosen workspace in real CI Chromium."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4
import os,threading
import pytest
from test_rentals import rental_browser,HEADERS
pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='GitHub CI only')
@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_task_adds_product_to_selected_shared_shopping_list(rental_browser,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=rental_browser
    owner=sign_in(['work-marketing'],email='owner@example.test',verified=True)
    from eaaf_work.sessions import PostgresSessions
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
    partner=sign_in(['work-marketing'],email='partner@example.test',verified=True)
    client.get('/api/groceries/workspaces')
    invite=client.post('/api/groceries/sharing/invitations',headers=HEADERS,json={'email':'owner@example.test'}).json()['id']
    sign_in(['work-marketing'],email='owner@example.test',verified=True,existing_subject=subject)
    assert client.post('/api/groceries/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
    class Bridge(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def serve(self):
            body=self.rfile.read(int(self.headers.get('Content-Length',0)))
            headers={key:value for key,value in self.headers.items() if key.lower() not in ('host','cookie','origin','content-length','accept-encoding')}
            if self.command!='GET':headers['Origin']='https://work.test'
            response=client.request(self.command,self.path,headers=headers,content=body,follow_redirects=False)
            self.send_response(response.status_code)
            for key,value in response.headers.items():
                if key.lower() not in ('content-length','content-encoding','transfer-encoding','set-cookie'):self.send_header(key,value)
            self.send_header('Content-Length',str(len(response.content)));self.end_headers();self.wfile.write(response.content)
        do_GET=serve
        do_POST=serve
        do_PUT=serve
        do_DELETE=serve
    server=ThreadingHTTPServer(('127.0.0.1',0),Bridge);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    artifacts=Path('build/browser-artifacts');artifacts.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as runtime:
            browser=runtime.chromium.launch();page=browser.new_page(viewport=dict(width=width,height=height));errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/applications/groceries/options',lambda route:route.fulfill(json=dict(models=[dict(id='eaaf-mock-marketing',external=False)],knowledge=False,semantic=False)))
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/tasks')
            expect(page.locator('#task-workspace option')).to_have_count(1)
            page.locator('#task-title').fill('Acheter du papier toilette')
            expect(page.locator('#task-add-form [name=application]')).to_be_visible()
            page.locator('#task-add-form [name=application]').select_option('groceries')
            form=page.locator('#task-add-form')
            expect(form.locator('[name=shopping_workspace] option')).to_have_count(2)
            expect(form.locator('[name=shopping_name]')).to_have_value('papier toilette')
            expect(form.locator('[name=shopping_workspace]')).to_have_value(owner)
            form.locator('[name=shopping_workspace]').select_option(partner)
            page.screenshot(path=str(artifacts/f'task-auto-shopping-{width}.png'),full_page=True)
            page.get_by_role('button',name='Add',exact=True).click()
            expect(page.locator('#task-todo')).to_contain_text('Acheter du papier toilette')
            expect(page.locator('#task-status')).to_contain_text('product added')
            shared={**HEADERS,'X-Grocery-Workspace':partner}
            assert client.get('/api/groceries',headers=shared).json()['items'][0]['name']=='papier toilette'
            assert client.get('/api/groceries').json()['items']==[]
            task=client.get('/api/tasks').json()['tasks'][0]
            assert task['done'] is False and task['shopping']['workspace_id']==partner
            page.locator('#task-todo').get_by_role('link',name='My Groceries',exact=True).click()
            expect(page.locator('#grocery-workspace')).to_have_value(partner)
            expect(page.locator('#grocery-todo')).to_contain_text('papier toilette')
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/tasks')
            page.get_by_role('button',name='Edit task: Acheter du papier toilette',exact=True).click()
            edit=page.locator('#task-edit-form')
            expect(edit.locator('[name=shopping_workspace]')).to_have_value(partner)
            edit.locator('[name=due_on]').fill('2027-01-05')
            page.get_by_role('button',name='Save task',exact=True).click()
            expect(page.locator('#task-todo')).to_contain_text('2027-01-05')
            assert len(client.get('/api/groceries',headers=shared).json()['items'])==1
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
