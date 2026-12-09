"""Real Home dashboard browser controls, shared data and deep links in GitHub CI only."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import os,threading
from uuid import uuid4
import pytest
from test_dashboard import fixed_dashboard,add_task
from test_rentals import rental_browser,HEADERS
from test_expenses import value as expense_value
pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='GitHub CI only')
@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_home_overview_shared_tasks_and_application_links(fixed_dashboard,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=fixed_dashboard
    owner=sign_in(['work-admin'],email='owner@example.test',verified=True)
    add_task(client,'Today personal','2024-01-10');add_task(client,'Overdue personal','2024-01-09');add_task(client,'Friday personal','2024-01-12');add_task(client,'Undated personal')
    client.post('/api/expenses/records',headers=HEADERS,json=dict(expense_value(),day='2024-01-09',amount_cents=2500))
    client.post('/api/groceries/items',headers=HEADERS,json=dict(name='Paper',request_id=str(uuid4())))
    from eaaf_work.sessions import PostgresSessions
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
    partner=sign_in(['work-admin'],email='partner@example.test',verified=True)
    add_task(client,'Today shared','2024-01-10')
    client.put('/api/tasks/sharing',headers=HEADERS,json={'name':'Household tasks'})
    task_invite=client.post('/api/tasks/sharing/invitations',headers=HEADERS,json={'email':'owner@example.test'}).json()['id']
    client.post('/api/expenses/records',headers=HEADERS,json=dict(expense_value(),day='2024-01-09',amount_cents=3000))
    client.put('/api/expenses/sharing',headers=HEADERS,json={'name':'Household spending'})
    expense_invite=client.post('/api/expenses/sharing/invitations',headers=HEADERS,json={'email':'owner@example.test'}).json()['id']
    sign_in(['work-admin'],email='owner@example.test',verified=True,existing_subject=subject)
    client.post('/api/tasks/invitations/'+task_invite+'/accept',headers=HEADERS)
    client.post('/api/expenses/invitations/'+expense_invite+'/accept',headers=HEADERS)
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
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            expect(page.locator('#dashboard-task-list')).to_contain_text('Today personal')
            expect(page.locator('#dashboard-task-list')).to_contain_text('Today shared')
            expect(page.locator('#dashboard-task-list')).to_contain_text('Household tasks')
            expect(page.locator('#dashboard-task-list')).to_contain_text('Overdue personal')
            expect(page.locator('#dashboard-task-list')).not_to_contain_text('Friday personal')
            expect(page.locator('#dashboard-app-cards [data-app=expenses]')).to_contain_text('55')
            expect(page.locator('#dashboard-app-cards [data-app=groceries]')).to_contain_text('1')
            page.locator('#dashboard-period').select_option('week')
            expect(page.locator('#dashboard-task-list')).to_contain_text('Friday personal')
            page.locator('#dashboard-undated-title').click()
            expect(page.locator('#dashboard-undated-list')).to_contain_text('Undated personal')
            page.screenshot(path=str(artifacts/f'home-dashboard-{width}.png'),full_page=True)
            page.locator('#dashboard-task-space').select_option(partner)
            expect(page.locator('#dashboard-task-list')).not_to_contain_text('Today personal')
            page.get_by_role('button',name='Complete task: Today shared',exact=True).click()
            expect(page.locator('#dashboard-task-list')).not_to_contain_text('Today shared')
            assert client.get('/api/tasks',headers={'X-Task-Workspace':partner}).json()['tasks'][0]['done']
            page.locator('#dashboard-app-cards [data-app=expenses]').get_by_role('link',name='Household spending',exact=True).click()
            expect(page.locator('#expense-workspace')).to_have_value(partner)
            expect(page.locator('#expense-month')).to_have_value('2024-01')
            expect(page.locator('#expense-count')).to_have_text('1 expense')
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
