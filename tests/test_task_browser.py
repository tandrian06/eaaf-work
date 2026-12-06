"""Actual browser quick capture, sharing controls, workspace selection and due-date editing in CI."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import os,threading
import pytest
from test_rentals import rental_browser,HEADERS
from test_tasks import value
pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='GitHub CI only')
@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_task_capture_edit_sharing_and_workspace_switch(rental_browser,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=rental_browser
    owner=sign_in([],email='owner@example.test',verified=True)
    from eaaf_work.sessions import PostgresSessions
    with PostgresSessions(os.environ['TEST_WORK_DATABASE_URL']).connect() as db:
        subject=db.execute('SELECT subject FROM work_users WHERE id=%s',(owner,)).fetchone()['subject']
    partner=sign_in([],email='partner@example.test',verified=True)
    client.post('/api/tasks/items',headers=HEADERS,json=dict(value(),title='Shared household task'))
    invite=client.post('/api/tasks/sharing/invitations',headers=HEADERS,json={'email':'owner@example.test'}).json()['id']
    sign_in([],email='owner@example.test',verified=True,existing_subject=subject)
    assert client.post('/api/tasks/invitations/'+invite+'/accept',headers=HEADERS).status_code==200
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
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/tasks')
            expect(page.locator('#task-workspace option')).to_have_count(2)
            expect(page.locator('#task-workspace')).to_have_value(owner)
            title=page.get_by_role('textbox',name='Task to add',exact=True)
            title.fill('Book dentist appointment');title.press('Enter')
            expect(page.locator('#task-todo')).to_contain_text('Book dentist appointment')
            expect(title).to_have_value('')
            page.get_by_role('button',name='Complete task: Book dentist appointment',exact=True).click()
            expect(page.locator('#task-todo-title')).to_have_text('To do · 0')
            page.locator('#task-done-title').click()
            page.get_by_role('button',name='Reopen task: Book dentist appointment',exact=True).click()
            expect(page.locator('#task-todo-title')).to_have_text('To do · 1')
            page.get_by_role('button',name='Edit task: Book dentist appointment',exact=True).click()
            edit=page.locator('#task-edit-form');edit.locator('[name=due_on]').fill('2027-01-05');edit.locator('[name=application]').select_option('expenses')
            page.get_by_role('button',name='Save task',exact=True).click()
            expect(page.locator('#task-todo')).to_contain_text('2027-01-05')
            expect(page.locator('#task-todo a')).to_have_attribute('href','/applications/expenses')
            page.locator('#task-sharing > summary').click()
            expect(page.locator('#task-invite-form')).to_be_visible()
            page.locator('#task-workspace-form [name=name]').fill('My household tasks')
            page.get_by_role('button',name='Save name',exact=True).click()
            expect(page.locator('#task-workspace option:checked')).to_contain_text('My household tasks')
            page.locator('#task-invite-form [name=email]').fill('tester@example.test')
            page.get_by_role('button',name='Invite to workspace',exact=True).click()
            expect(page.locator('#task-pending')).to_contain_text('tester@example.test')
            page.get_by_role('button',name='Cancel invitation for tester@example.test',exact=True).click()
            expect(page.locator('#task-pending')).not_to_contain_text('tester@example.test')
            page.locator('#task-workspace').select_option(partner)
            expect(page.locator('#task-todo')).to_contain_text('Shared household task')
            expect(page.locator('#task-todo')).not_to_contain_text('Book dentist appointment')
            expect(page.locator('#task-owner')).to_be_hidden()
            page.locator('#task-workspace').select_option(owner)
            expect(page.locator('#task-todo')).to_contain_text('Book dentist appointment')
            page.reload()
            expect(page.locator('#task-todo')).to_contain_text('Book dentist appointment')
            expect(page.locator('#task-todo')).to_contain_text('2027-01-05')
            page.screenshot(path=str(artifacts/f'tasks-{width}.png'),full_page=True)
            expect(page.locator('nav[data-app-group=management]')).to_be_hidden()
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            expect(page.locator('[data-home-group=everyday]')).to_be_visible()
            expect(page.locator('[data-home-group=management]')).to_be_hidden()
            sign_in(['work-admin'],email='admin@example.test',verified=True)
            page.reload()
            expect(page.locator('[data-home-group=management]')).to_be_visible()
            expect(page.locator('[data-home-group=everyday] .application-card:not([hidden])')).to_have_count(3)
            expect(page.locator('[data-home-group=management] .application-card:not([hidden])')).to_have_count(2)
            for card in page.locator('.home-apps .application-card').all():
                assert card.bounding_box()['height']<150
            page.screenshot(path=str(artifacts/f'home-groups-{width}.png'),full_page=True)

            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
