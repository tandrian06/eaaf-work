"""Real browser expense creation, document upload, editing and monthly dashboard, GitHub CI only."""
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import os,threading
import pytest
from test_rentals import rental_browser
pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='GitHub CI only')
@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_expense_form_and_dashboard(rental_browser,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=rental_browser;sign_in([],email='owner@example.test',verified=True)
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
    server=ThreadingHTTPServer(('127.0.0.1',0),Bridge);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    artifacts=Path('build/browser-artifacts');artifacts.mkdir(parents=True,exist_ok=True)
    try:
        with sync_playwright() as runtime:
            browser=runtime.chromium.launch();page=browser.new_page(viewport=dict(width=width,height=height));errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/expenses')
            expect(page.locator('#expense-workspace option')).to_have_count(1)
            page.get_by_role('button',name='+ Add an expense',exact=True).click()
            form=page.locator('#expense-form');form.locator('[name=day]').fill('2024-01-03');form.locator('[name=amount]').fill('24,90')
            form.locator('[name=category]').fill('Groceries');form.locator('[name=merchant]').fill('Fiction market')
            form.locator('[name=paid_by]').fill('Synthetic payer')
            from test_expenses import photo
            import base64
            document=photo();form.locator('[name=document]').set_input_files(dict(name='ticket.png',mimeType='image/png',buffer=base64.b64decode(document['content_base64'])))
            page.get_by_role('button',name='Save expense',exact=True).click()
            expect(page.locator('#expense-count')).to_have_text('1 expense')
            expect(page.locator('#expense-total')).to_contain_text('24')
            expect(page.locator('#expense-category-totals')).to_contain_text('Groceries')
            expect(page.get_by_role('button',name='Download document',exact=True)).to_be_visible()
            page.get_by_role('button',name='Edit',exact=True).click();form.locator('[name=amount]').fill('30.25')
            page.get_by_role('button',name='Save expense',exact=True).click();expect(page.locator('#expense-total')).to_contain_text('30.25')
            assert client.get('/api/expenses?month=2024-01').json()['total_cents']==3025
            with page.expect_download() as downloaded:page.get_by_role('button',name='Export CSV',exact=True).click()
            assert downloaded.value.suggested_filename=='expenses-2024-01.csv'
            page.screenshot(path=str(artifacts/f'expenses-{width}.png'),full_page=True)
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
