"""Quick mobile/desktop shopping capture in real Chromium on GitHub CI only."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import os,threading
import pytest
from test_rentals import rental_browser
pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='GitHub CI only')
@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_grocery_quick_capture_and_bought(rental_browser,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=rental_browser;sign_in(['work-marketing'],email='shopper@example.test',verified=True)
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
            page.route('**/applications/groceries/options',lambda route:route.fulfill(json=dict(models=[dict(id='eaaf-mock-marketing',external=False)],knowledge=False,semantic=False)))
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/groceries')
            expect(page.locator('#grocery-workspace option')).to_have_count(1)
            expect(page.locator('.conversation-area')).to_be_hidden()
            product=page.get_by_role('textbox',name='Product to buy',exact=True)
            product.fill('Toilet paper');product.press('Enter')
            expect(page.locator('#grocery-todo')).to_contain_text('Toilet paper')
            expect(product).to_have_value('')
            assert len(client.get('/api/groceries').json()['items'])==1
            page.get_by_role('button',name='Mark as bought: Toilet paper',exact=True).click()
            expect(page.locator('#grocery-todo-title')).to_have_text('To buy · 0')
            page.locator('#grocery-bought-title').click()
            expect(page.locator('#grocery-bought')).to_contain_text('Toilet paper')
            page.get_by_role('button',name='Buy again: Toilet paper',exact=True).click()
            expect(page.locator('#grocery-todo-title')).to_have_text('To buy · 1')
            page.reload()
            expect(page.locator('#grocery-todo')).to_contain_text('Toilet paper')
            product.fill('Toilet paper');product.press('Enter')
            expect(product).to_have_value('')
            assert len(client.get('/api/groceries').json()['items'])==1
            product.fill('Milk');page.get_by_role('button',name='Add',exact=True).click()
            expect(page.locator('#grocery-todo-title')).to_have_text('To buy · 2')
            page.screenshot(path=str(artifacts/f'groceries-{width}.png'),full_page=True)
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
