"""Real Chromium regression, executed only in GitHub CI with synthetic PostgreSQL data."""
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os,threading
from pathlib import Path
import pytest
from test_rentals import rental_browser,HEADERS
from test_employees import EMPLOYEE,RATE

pytestmark=pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS')!='1',reason='Browser runs are enabled in GitHub CI only')


@pytest.mark.parametrize('width,height',[(1440,1000),(390,844)])
def test_views_switch_and_day_panel_saves_without_losing_hidden_days(rental_browser,width,height):
    from playwright.sync_api import sync_playwright,expect
    client,sign_in,_=rental_browser;sign_in(['work-hr'])
    employee=client.post('/api/employees/records',headers=HEADERS,json=EMPLOYEE).json()['id'];base='/api/employees/records/'+employee
    assert client.post(base+'/rates',headers=HEADERS,json=RATE).status_code==204
    assert client.put(base+'/schedule',headers=HEADERS,json=dict(default_daily_minutes=60,kilometre_unit_cents=40,default_daily_kilometres="3.5",revision=0)).status_code==204
    for day,hours in [('2026-12-01',60),('2026-11-30',120)]:
        assert client.post(base+'/time',headers=HEADERS,json=dict(day=day,kind='work',duration_minutes=hours)).status_code==200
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
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.clock.install(time=datetime(2026,12,5,12,tzinfo=timezone.utc))
            # Only model discovery is stubbed: employee APIs, pages and PostgreSQL are real.
            page.route('**/applications/employees/options',lambda route:route.fulfill(json=dict(models=[dict(id='eaaf-mock-hr',external=False)],knowledge=False,semantic=False)))
            page.goto(f'http://127.0.0.1:{server.server_port}/applications/employees')
            page.get_by_role('button',name='Open attendance calendar').click()
            expect(page.locator('#employee-calendar-grid button.employee-calendar-day')).to_have_count(31)
            page.locator('#employee-default-hours-form input[name=default_kilometres]').fill('invalid')
            page.get_by_role('button',name='2026-12-02 · No attendance entry',exact=True).click()
            expect(page.locator('#employee-calendar-save')).to_be_disabled()
            page.locator('#employee-default-hours-form input[name=default_kilometres]').fill('3.5')
            page.get_by_role('button',name='2026-12-02 · No attendance entry',exact=True).click()
            expect(page.locator('#employee-calendar-note')).to_contain_text('2 presence days')
            expect(page.locator('#employee-calendar-note')).to_contain_text('Saved attendance')
            page.get_by_role('button',name='2026-12-02 · Present, 1h 00',exact=True).click()
            expect(page.locator('#employee-calendar-note')).to_contain_text('1 presence day')
            expect(page.locator('#employee-calendar-save')).to_be_disabled()
            page.get_by_role('button',name='2026-12-02 · No attendance entry',exact=True).click()
            page.locator('#employee-calendar-view').select_option('day')
            expect(page.locator('#employee-period-layout')).to_have_attribute('data-view','day')
            expect(page.locator('#employee-day-panel')).to_be_visible()
            expect(page.locator('#employee-calendar-grid button.employee-calendar-day')).to_have_count(1)
            page.locator('#employee-calendar-anchor').fill('2026-12-01');page.locator('#employee-calendar-anchor').press('Tab')
            expect(page.locator('#employee-day-details input[name=hours]')).to_have_value('1')
            page.screenshot(path=str(artifacts/f'day-{width}.png'),full_page=True)
            page.locator('#employee-calendar-view').select_option('week')
            expect(page.locator('#employee-period-layout')).to_have_attribute('data-view','week')
            expect(page.locator('#employee-calendar-grid button.employee-calendar-day')).to_have_count(7)
            expect(page.locator('#employee-calendar-grid')).to_contain_text('2h 00')
            expect(page.locator('#employee-calendar-today')).to_have_text('This week')
            page.screenshot(path=str(artifacts/f'week-{width}.png'),full_page=True)
            page.locator('#employee-day-details input[name=kilometres]').fill('12.5')
            page.get_by_role('button',name='Save this day',exact=True).click()
            page.locator('#employee-calendar-view').select_option('month')
            expect(page.locator('#employee-calendar-grid button.employee-calendar-day')).to_have_count(31)
            expect(page.locator('#employee-calendar-note')).to_contain_text('2 presence days')
            expect(page.locator('#employee-calendar-note')).to_contain_text('Saved attendance')
            result=client.get(base+'/summary?month=2026-12').json()
            assert result['minutes']==120 and result['allowances_cents']==640
            assert next(x for x in result['allowances'] if x.get('day')=='2026-12-02')['quantity']=='3.5'
            page.on('dialog',lambda dialog:dialog.accept())
            page.get_by_role('button',name='Apply km to selected days',exact=True).click()
            page.get_by_role('button',name='Save attendance',exact=True).click()
            expect(page.locator('#employee-calendar-note')).to_contain_text('Saved attendance')
            assert client.get(base+'/summary?month=2026-12').json()['allowances_cents']==280
            page.locator('.employee-weekday-settings > summary').click()
            page.locator('#employee-weekday-form input[name=hours_3]').fill('3')
            page.locator('#employee-weekday-form input[name=km_3]').fill('9')
            page.get_by_role('button',name='Save week template',exact=True).click()
            expect(page.locator('#employee-weekday-form input[name=hours_3]')).to_have_value('3')
            expect(page.locator('#employee-calendar-view')).to_be_enabled()
            page.locator('#employee-calendar-view').select_option('day')
            page.locator('#employee-calendar-anchor').fill('2026-12-03')
            page.locator('#employee-calendar-anchor').press('Tab')
            expect(page.locator('#employee-day-details input[name=hours]')).to_have_value('3')
            expect(page.locator('#employee-day-details input[name=kilometres]')).to_have_value('9')
            page.locator('#employee-day-details input[name=present]').check()
            page.get_by_role('button',name='Save this day',exact=True).click()
            expect(page.locator('#employee-calendar-note')).to_contain_text('3 presence days')
            assert client.get(base+'/summary?month=2026-12').json()['minutes']==300
            page.locator('#employee-day-details input[name=hours]').fill('2.5')
            page.locator('#employee-day-details input[name=kilometres]').fill('7')
            page.get_by_role('button',name='Save this day',exact=True).click()
            expect(page.locator('#employee-calendar-note')).to_contain_text('4h 30')
            corrected=client.get(base+'/summary?month=2026-12').json()
            assert corrected['minutes']==270 and corrected['allowances_cents']==560
            assert corrected['employee']['weekday_defaults'][3]['minutes']==180
            page.locator('#employee-calendar-view').select_option('month')
            page.get_by_role('button',name='Edit hours and kilometres for 2026-12-03',exact=True).click()
            editor=page.get_by_role('form',name='Edit 2026-12-03',exact=True)
            expect(editor).to_be_visible()
            expect(editor.locator('input[name=hours]')).to_have_value('2.5')
            expect(editor.locator('input[name=kilometres]')).to_have_value('7')
            box=editor.bounding_box();assert box['x']>=0 and box['x']+box['width']<=width
            editor.locator('input[name=hours]').fill('invalid')
            editor.get_by_role('button',name='Save',exact=True).click()
            expect(editor.get_by_role('alert')).not_to_be_empty()
            assert client.get(base+'/summary?month=2026-12').json()['minutes']==270
            editor.locator('input[name=hours]').fill('2')
            editor.locator('input[name=kilometres]').fill('8')
            editor.get_by_role('button',name='Save',exact=True).click()
            expect(editor).to_have_count(0)
            corrected=client.get(base+'/summary?month=2026-12').json()
            assert corrected['minutes']==240 and corrected['allowances_cents']==600
            expect(page.locator('#employee-allowance-list')).not_to_contain_text('Daily mileage')
            page.get_by_role('button',name='Edit hours and kilometres for 2026-12-03',exact=True).click()
            editor.locator('input[name=hours]').fill('4')
            editor.get_by_role('button',name='Cancel',exact=True).click()
            assert client.get(base+'/summary?month=2026-12').json()['minutes']==240
            page.screenshot(path=str(artifacts/f'month-inline-{width}.png'),full_page=True)
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
