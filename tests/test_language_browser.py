"""Language selection is exercised in real Chromium in GitHub CI only."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import os
import threading
import pytest
from test_rentals import rental_browser
from test_rentals import HEADERS
from test_tasks import value as task_value

pytestmark = pytest.mark.skipif(os.getenv('EAAF_BROWSER_TESTS') != '1', reason='GitHub CI only')


@pytest.mark.parametrize('width,height', [(1440, 1000), (390, 844)])
def test_language_choice_and_family_suggestions(rental_browser, width, height):
    from playwright.sync_api import sync_playwright, expect
    client, sign_in, _ = rental_browser
    sign_in(['work-admin'], email='language@example.test', verified=True)

    class Bridge(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            response = client.get(self.path, follow_redirects=False)
            self.send_response(response.status_code)
            for key, value in response.headers.items():
                if key.lower() not in ('content-length', 'content-encoding', 'transfer-encoding', 'set-cookie'):
                    self.send_header(key, value)
            self.send_header('Content-Length', str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Bridge)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    artifacts = Path('build/browser-artifacts')
    artifacts.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as runtime:
            browser = runtime.chromium.launch()
            page = browser.new_page(viewport=dict(width=width, height=height))
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.route('**/applications/general/options', lambda route: route.fulfill(json=dict(models=[dict(id='eaaf-mock-global', external=False)], knowledge=False, semantic=False)))
            base = f'http://127.0.0.1:{server.server_port}'
            page.goto(base + '/')
            expect(page.locator('#home-dashboard')).to_be_visible()
            page.get_by_label('Language / Langue', exact=True).select_option('fr')
            expect(page.locator('html')).to_have_attribute('lang', 'fr')
            expect(page.locator('.home-intro h1')).to_have_text('Votre journée, en un coup d’œil.')
            expect(page.locator('#dashboard-task-title')).to_have_text('Les tâches à faire')
            expect(page.locator('#dashboard-task-counts')).to_contain_text('En retard')
            page.screenshot(path=str(artifacts / f'home-fr-{width}.png'), full_page=True)
            page.locator('.assistant-entry').click()
            expect(page.locator('#page-title')).to_have_text('Mon assistant')
            expect(page.locator('#suggestions button')).to_have_count(3)
            page.locator('#suggestions button').first.click()
            expect(page.locator('#message')).to_have_value('Aide-moi à organiser la semaine en famille')
            expect(page.locator('#messages')).to_be_empty()
            page.locator('#message').fill('Mon brouillon personnel')
            page.get_by_label('Language / Langue', exact=True).select_option('en')
            expect(page.locator('#message')).to_have_value('Mon brouillon personnel')
            expect(page.locator('#suggestions button').first).to_have_text("Help me plan my family's week")
            page.reload()
            expect(page.locator('html')).to_have_attribute('lang', 'en')
            page.get_by_label('Language / Langue', exact=True).select_option('fr')
            expect(page.locator('#welcome-label')).to_have_text('Votre assistant personnel et familial')
            page.screenshot(path=str(artifacts / f'assistant-fr-{width}.png'), full_page=True)
            # Every application keeps FR, including asynchronously loaded panels.
            client.post('/api/tasks/items', headers=HEADERS, json=dict(task_value(), title='Cancel'))
            for slug, title, label in [
                ('tasks', 'Mes tâches', 'Espace de tâches'),
                ('expenses', 'Mes dépenses', 'Espace de dépenses'),
                ('groceries', 'Mes courses', 'Espace de courses'),
                ('rentals', 'Mes locations', 'Espace de locations'),
                ('employees', 'Mes employés', 'Espace des employés'),
            ]:
                if slug in ('groceries', 'rentals', 'employees'):
                    page.route(f'**/applications/{slug}/options', lambda route: route.fulfill(json=dict(models=[dict(id='demo', external=False)], knowledge=False, semantic=False)))
                page.goto(base + '/applications/' + slug)
                expect(page.locator('html')).to_have_attribute('lang', 'fr')
                expect(page.locator('h1')).to_have_text(title)
                try:
                    expect(page.get_by_label(label, exact=True)).to_be_visible(timeout=15000)
                except AssertionError:
                    page.screenshot(path=str(artifacts / f'{slug}-failed-{width}.png'), full_page=True)
                    print('Application load errors:', errors)
                    print('Visible application text:', page.locator('main').inner_text())
                    raise
                workspace_id = {'tasks':'task-workspace', 'expenses':'expense-workspace', 'groceries':'grocery-workspace', 'rentals':'rental-workspace', 'employees':'employee-workspace'}[slug]
                expect(page.locator('#'+workspace_id+' option')).not_to_have_count(0, timeout=15000)
                if slug == 'tasks':
                    # A user title equal to a translated UI word must remain unchanged.
                    expect(page.locator('#task-todo strong')).to_have_text('Cancel')
                    expect(page.locator('#task-todo')).not_to_contain_text('Annuler')
                    page.locator('#task-title').fill('Mon brouillon de tâche')
                    page.get_by_label('Language / Langue', exact=True).select_option('en')
                    expect(page.locator('#task-title')).to_have_value('Mon brouillon de tâche')
                    page.get_by_label('Language / Langue', exact=True).select_option('fr')
                page.screenshot(path=str(artifacts / f'{slug}-fr-{width}.png'), full_page=True)
            assert not errors, errors
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
