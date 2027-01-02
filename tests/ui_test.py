"""Clicks through the app in a real browser (the installed Edge or Chrome, without a window). It uses its own small
database, never yours.

pip install -r requirements-dev.txt
python tests/ui_test.py            all checks
python tests/ui_test.py gun hafta  only checks with one of these words in their name
python tests/ui_test.py --goster   with a visible window
"""

import os
import sys
import tempfile
import threading
import time
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
folder = tempfile.mkdtemp(prefix='planner-ui-')
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(folder, 'ui.db').replace('\\', '/')
os.environ['SECRET_KEY'] = 'only-for-the-ui-test'

from playwright.sync_api import sync_playwright
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server
import logging
from app import app
from database import db
from schema import init_planner_schema
from models import (
    AppSettings,
    Booking,
    DailyAllocation,
    Engagement,
    Person,
    PersonDepartment,
    Title,
    Unit,
    User,
    Workspace,
)

logging.getLogger('werkzeug').setLevel(logging.ERROR)
MONDAY = date.today() - timedelta(days=date.today().weekday())
W = [MONDAY + timedelta(weeks=i) for i in range(12)]


def fill():
    """The same small plan before every check."""
    db.session.remove()
    db.drop_all()
    init_planner_schema()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Unit(id=1, workspace_id=1, short_name='FS', long_name='Financial', sort_order=1),
            Title(id=1, workspace_id=1, name='Manager', sort_order=1),
            Title(id=2, workspace_id=1, name='Senior', sort_order=2),
        ]
        + [
            Person(id=i, workspace_id=1, name=n, title=t)
            for i, n, t in ((1, 'Ada Er', 'Manager'), (2, 'Bora Su', 'Senior'), (3, 'Can Ay', 'Senior'))
        ]
        + [
            Engagement(id=i, workspace_id=1, name=n, client=n, category='FS')
            for i, n in ((1, 'Banka Denetimi'), (2, 'Vergi'))
        ]
        + [User(username=r, password=PASSWORD, display_name=r, role=r, workspace_id=1) for r in ('admin', 'user')]
    )
    db.session.flush()
    db.session.add_all([PersonDepartment(person_id=i, department='FS') for i in (1, 2, 3)])
    User.query.filter_by(username='user').one().person_id = 1
    AppSettings.set(1, 'week_start', W[0].isoformat())
    AppSettings.set(1, 'week_end', W[-1].isoformat())
    for pid, eid, i, hours, days in (
        (1, 1, 1, 32, None),
        (1, 1, 2, 40, [8] * 5),
        (2, 1, 1, 20, [4] * 5),
        (2, 2, 1, 30, None),
        (3, 2, 3, 16, None),
    ):
        b = Booking(person_id=pid, engagement_id=eid, week_start=W[i], hours=hours)
        b.daily_allocations = [DailyAllocation(day=W[i] + timedelta(days=k), hours=h) for k, h in enumerate(days or [])]
        db.session.add(b)
    db.session.commit()


def hours(pid, eid, i):
    with app.app_context():
        b = Booking.query.filter_by(person_id=pid, engagement_id=eid, week_start=W[i], space_id=0).first()
        return (b.hours, [d.hours for d in sorted(b.daily_allocations, key=lambda d: d.day)]) if b else None


def until(test, what, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return
        page.wait_for_timeout(60)
    raise AssertionError(what)


def go(path, ready='.gantt-table .gantt-cell'):
    page.goto(BASE + path)
    page.wait_for_selector(ready)
    page.wait_for_function("document.readyState === 'complete'")
    page.wait_for_timeout(250)


team = lambda pid, i: page.locator(f'#av-table [data-team-person-id="{pid}"] .gantt-cell[data-week="{W[i]}"]')
plan = lambda pid, eid, i: (
    page.locator(f'.gantt-cell[data-person-id="{pid}"][data-engagement-id="{eid}"][data-week="{W[i]}"]').first
)
open_week = lambda i, table='#av-table': (
    page.locator(f'{table} .week-cell[data-week="{W[i]}"] .grid-week-toggle').first.click(),
    page.wait_for_timeout(500),
)
corner = lambda cell, x=0.1, y=0.2: (lambda b: page.mouse.click(b['x'] + b['width'] * x, b['y'] + b['height'] * y))(
    cell.bounding_box()
)
dialog = lambda: page.locator('dialog.confirm-dialog')
CHECKS = []
check = lambda f: CHECKS.append(f) or f


# ============ CHECKS ============


@check
def butun_sayfalar_hatasiz_acilir():
    """No script error, nothing missing and nothing refused by the browser, in the light and the dark theme."""
    for theme in ('light', 'dark'):
        for path in (
            '/merge',
            '/availability',
            '/dashboard',
            '/search',
            '/search?tab=find',
            '/unit/FS',
            '/search/person/1',
            '/search/engagement/1',
            '/requests',
            '/demands',
            '/history',
            '/warnings',
            '/supply',
            '/scenarios',
            '/manage/people',
            '/manage/engagements',
            '/admin/settings',
            '/hub/',
            '/merge?scale=day',
            '/merge?scale=month',
            '/merge?scale=year',
            '/merge?scale=free',
            '/availability?scale=day',
            '/availability?scale=month',
            '/availability?scale=free',
        ):
            page.goto(BASE + path)
            page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
            page.wait_for_timeout(120)
            assert page.locator('.app-title, .content-area').first.is_visible(), path
            assert not errors, (path, errors)


@check
def ekip_plani_hucresi_her_yerinden_tiklanir():
    go('/availability?scale=week')
    for x, y in ((0.1, 0.2), (0.9, 0.2), (0.1, 0.8), (0.9, 0.85), (0.5, 0.5)):
        corner(team(1, 1), x, y)
        page.wait_for_selector('#av-popup form')
        assert 'Ada Er' in page.inner_text('#av-popup')
        page.click('#av-popup-close')
        page.wait_for_selector('#av-popup', state='hidden')
    page.select_option('#team-view-mode', 'detail')
    page.wait_for_selector('#team-detail-scroll .team-detail-edit')
    corner(page.locator('#team-detail-scroll .team-detail-edit', has_text='32').first.locator('xpath=..'), 0.92, 0.85)
    page.wait_for_timeout(300)
    assert page.locator('.cell-popup:visible').count(), 'Hourly Detail hücresi açılmadı'


@check
def bos_gunden_dagitim_acilir():
    go('/availability?scale=week')
    open_week(1)
    tiles = team(1, 1).locator('.day-cell')
    assert tiles.count() == 5 and tiles.nth(3).inner_text().strip() == ''
    tiles.nth(3).click()
    page.wait_for_selector('#av-popup form')
    page.click('#av-popup [data-split=even]')
    page.click('#av-popup [type=submit]')
    until(lambda: sum(hours(1, 1, 1)[1]) == 32, 'dağıtım kaydedilmedi')
    until(lambda: tiles.nth(3).inner_text().strip() != '', 'gün kutusu yenilenmedi')
    page.click('#av-popup-close')
    assert team(3, 1).locator('button').count() == 0, "Booking'i olmayan haftanın günleri düğme olmamalı"


@check
def haftayi_asan_dagitim_sorar():
    go('/availability?scale=week')
    corner(team(1, 1))
    page.wait_for_selector('#av-popup form')
    for box in page.locator('#av-popup .av-inputs input').all():
        box.fill('8')
    page.click('#av-popup [type=submit]')
    dialog().wait_for()
    assert '40 saat' in dialog().inner_text() and '32 saat' in dialog().inner_text()
    dialog().get_by_role('button', name='Vazgeç').click()
    dialog().wait_for(state='detached')
    assert (
        hours(1, 1, 1) == (32, [])
        and 'aşamaz' in page.inner_text('#av-popup form')
        and page.locator('#av-popup').is_visible()
    )
    page.click('#av-popup [type=submit]')
    dialog().get_by_role('button', name='40 saate çıkar').click()
    until(lambda: hours(1, 1, 1) == (40, [8] * 5), 'artırılan hafta kaydedilmedi')


@check
def gunluk_saat_kendiliginden_kaydedilir():
    go('/merge?scale=week')
    open_week(4, '.gantt-table')
    open_week(2, '.gantt-table')
    empty, full = plan(1, 1, 4), plan(1, 1, 2)
    page.locator('label:has(#grid-standard)').click()
    page.fill('#standard-hours', '8') if page.locator('#standard-hours').count() else None
    for k in range(3):
        empty.locator('.day-cell').nth(k).click()
        page.wait_for_timeout(400)
    until(lambda: hours(1, 1, 4) and hours(1, 1, 4)[0] == 24, 'boş haftaya yazılan günler kaydedilmedi')
    assert not dialog().count(), 'boş haftada soru çıkmamalı'
    page.evaluate("([c]) => updateDay(c, 0, 10)", [full.element_handle()])
    dialog().wait_for()
    dialog().get_by_role('button', name='Vazgeç').click()
    page.wait_for_timeout(400)
    assert hours(1, 1, 2) == (40, [8] * 5) and full.locator('.day-cell').first.inner_text().strip() == '8'
    page.evaluate("([c]) => updateDay(c, 0, 10)", [full.element_handle()])
    dialog().get_by_role('button', name='42 saate çıkar').click()
    until(lambda: hours(1, 1, 2) == (42, [10, 8, 8, 8, 8]), 'artış kaydedilmedi')


@check
def hafta_acip_kapatinca_basliklar_hizali_kalir():
    shift = '''table => { const heads = [...table.querySelectorAll('.week-header-row .week-cell')], row = [...table.querySelectorAll('tbody tr.gantt-row')].find(r => r.getClientRects().length), cells = [...row.querySelectorAll('.gantt-cell')];
        return Math.max(...heads.map((h, i) => Math.abs(h.getBoundingClientRect().left - cells[i].getBoundingClientRect().left))); }'''
    for path, table in (('/availability?scale=week', '#av-table'), ('/merge?scale=week', '.gantt-table')):
        go(path)
        grid = page.locator(table).first
        for i in (1, 2, 1, 3, 2, 3):
            open_week(i, table)
            assert grid.evaluate(shift) < 1.5, (path, i)
        assert grid.locator('.day-cell').count() == 0, 'kapanan haftada gün kutusu kaldı'


@check
def saat_sutunlari_plani_izler():
    """The added-up hours are right, sort by size, and follow a change at once."""
    people = lambda: page.eval_on_selector_all('#av-table [data-team-name]', 'all => all.map(r => r.dataset.teamName)')
    shown = lambda name, column, box='#av-table': page.locator(f'{box} .gantt-row', has_text=name).first.locator(f'td.col-x-{column}').inner_text()
    go('/availability')
    page.locator('#av-table .col-add').click()
    page.click('[data-column-add="person-total"]')
    page.click('[data-column-add="person-free"]')
    page.keyboard.press('Escape')
    assert [shown(n, 'person-total') for n in ('Ada Er', 'Bora Su', 'Can Ay')] == ['72', '50', '16']
    caps = page.eval_on_selector_all('#av-table [data-team-person-id="2"] .gantt-cell', 'all => all.reduce((n, c) => n + Math.max(0, c.dataset.scaleCap - c.dataset.scaleHours), 0)')
    assert shown('Bora Su', 'person-free').replace('.', '').replace(',', '.') == f'{caps:g}'
    head = page.locator('#av-table thead .col-x-person-free .col-sort')
    head.click()
    assert people()[0] == 'Can Ay', 'en boş kişi başta olmalı'
    head.click()
    assert people()[-1] == 'Can Ay'
    for view, box in (('detail', '#team-detail-scroll'), ('utilization', '#team-utilization')):
        page.select_option('#team-view-mode', view)
        until(lambda: shown('Ada Er', 'person-total', box) == '72', view)
    page.select_option('#team-view-mode', 'hourly')
    with page.expect_download() as got:
        page.click('#plan-export')
    from openpyxl import load_workbook

    with open(got.value.path(), 'rb') as file:
        values = [c.value for line in load_workbook(file).worksheets[0].iter_rows() for c in line]
    assert 'Boş saat' in values and 72 in values, 'saat Excel’de sayı olmalı'

    go('/merge')
    page.locator('.col-add').first.click()
    page.click('[data-column-add="person-total"]')
    page.click('[data-column-add="engagement-total"]')
    page.keyboard.press('Escape')
    job = lambda text: page.locator('tr[data-plan-id="1"] td.col-x-engagement-total').inner_text() == text
    assert job('92') and shown('Ada Er', 'person-total', '.gantt-table') == '72'
    plan(1, 1, 4).click()
    page.wait_for_selector('.cell-popup:visible input')
    page.fill('#cell-hours', '8')
    page.locator('#cell-popup').get_by_role('button', name='Kaydet').click()
    until(lambda: job('100') and shown('Ada Er', 'person-total', '.gantt-table') == '80', 'toplam değişikliği izlemedi')
    assert page.locator('tr[data-plan-id="1"] td.col-x-engagement-total').get_attribute('rowspan') == '2'
    page.locator('thead .col-x-engagement-total .col-sort').first.click()
    assert page.locator('.gantt-table tbody .engagement-info').first.get_attribute('data-name') == 'Banka Denetimi'
    go('/merge?scale=month', '.grid-scale-projection .gantt-cell')
    assert page.locator('.grid-scale-projection td.col-x-engagement-total').first.inner_text() == '100'


@check
def kalabalik_ekip_siralanir():
    """The rows of the Ekip Planı stand in groups of twenty, so sorting has to work across the groups."""
    from testdata import add_test_data

    with app.app_context():
        add_test_data(1, 130, 60)
    read = lambda box, column: page.eval_on_selector_all(
        f'{box} tbody .gantt-row', "(all, c) => all.map(r => r.querySelector(c)?.textContent.trim() || '')", column
    )
    number = lambda text: float(text.replace('.', '').replace(',', '.') or 0)
    go('/availability')
    page.locator('#av-table .col-add').click()
    page.click('[data-column-add="person-free"]')
    page.keyboard.press('Escape')
    usual = read('#av-table', '.person-link')
    assert len(usual) == 133
    head = page.locator('#av-table thead .col-x-person-free .col-sort')
    for turn in (True, False):
        head.click()
        hours = [number(x) for x in read('#av-table', '.col-x-person-free')]
        assert len(hours) == 133 and hours == sorted(hours, reverse=turn), hours[:30]
    page.locator('#av-table thead .col-person-single .col-sort').click()
    names = read('#av-table', '.person-link')
    in_order = page.evaluate("all => [...all].sort(new Intl.Collator('tr', { numeric: true, sensitivity: 'base' }).compare)", names)
    assert names == in_order and sorted(names) == sorted(usual)
    page.select_option('#team-view-mode', 'utilization')
    assert read('#team-utilization', '.person-link') == names
    page.select_option('#team-view-mode', 'hourly')
    for _ in range(2):
        page.locator('#av-table thead .col-person-single .col-sort').click()
    assert read('#av-table', '.person-link') == usual, 'varsayılan sıra geri gelmedi'

    go('/merge')
    page.locator('.col-add').first.click()
    page.click('[data-column-add="engagement-total"]')
    page.keyboard.press('Escape')
    page.locator('thead .col-x-engagement-total .col-sort').first.click()
    hours = [number(x) for x in page.eval_on_selector_all('.gantt-table >> nth=0 >> td.col-x-engagement-total', 'all => all.filter(c => c.offsetParent).map(c => c.textContent)')]
    assert len(hours) > 50 and hours == sorted(hours, reverse=True), hours[:30]


@check
def yenilemede_iskelet_gorunur():
    """The outline stands there from the first moment, from the menu and after a reload, and gives way to the table."""
    page.add_init_script("""new MutationObserver(() => { if (document.querySelector('.page-skeleton')) window.iskelet = true; })
        .observe(document, { childList: true, subtree: true })""")
    for path in ('/merge', '/availability', '/unit/FS'):
        go(path)
        page.reload()
        page.wait_for_selector('.gantt-table .gantt-cell')
        assert page.evaluate('window.iskelet'), path
        until(lambda: page.locator('.page-skeleton, .view-wait').count() == 0, path + ': iskelet kalktı mı')
        assert page.locator('.gantt-table .gantt-cell').first.is_visible(), path


@check
def excel_iner():
    for path in ('/availability?scale=week', '/merge?scale=week'):
        go(path)
        with page.expect_download() as got:
            page.click('#plan-export')
            page.wait_for_selector('.export-card')
            assert page.locator('#plan-export .export-ring').count() and page.locator('#plan-export').is_disabled()
        with open(got.value.path(), 'rb') as file:
            assert got.value.suggested_filename.endswith('.xlsx') and file.read(2) == b'PK'
        page.get_by_text('Excel hazır, indirildi').wait_for()
        page.wait_for_selector('.export-card', state='detached')
        assert page.locator('#plan-export .fa-file-excel').count() and page.locator('#plan-export').is_enabled()
    page.route(
        '**/export/planner.xlsx', lambda r: r.fulfill(status=400, json=dict(success=False, error='Deneme hatası'))
    )
    page.click('#plan-export')
    page.get_by_text('Deneme hatası').wait_for()
    assert page.locator('#plan-export').is_enabled() and page.locator('#plan-export .fa-file-excel').count()
    errors[:] = [e for e in errors if '400' not in e]


@check
def kisi_filtresi_ve_filtreler_calisir():
    go('/availability?scale=week')
    page.click('#team-filter-toggle')
    page.wait_for_selector('#team-filter-popup', state='visible')
    page.click('#team-over')
    page.wait_for_timeout(300)
    names = [n for n in page.locator('#av-table .person-link:visible').all_inner_texts()]
    assert names == ['Bora Su'], names
    page.click('#team-filter-reset')
    page.wait_for_timeout(300)
    assert page.locator('#av-table .person-link:visible').count() == 3


@check
def sutun_eklenir_ve_kaldirilir():
    """The + moves to the added column, every scale and view shows it, and it can be removed again."""
    with app.app_context():
        for pid, city in ((1, 'İzmir'), (2, 'Ankara')):
            db.session.get(Person, pid).city = city
        db.session.get(Engagement, 1).ipower_code = 'IP-1'
        db.session.commit()
    heads = lambda box='': page.eval_on_selector_all(
        f'{box} .gantt-table >> nth=0 >> thead .sticky-col', "all => all.map(th => (th.querySelector('.col-sort') || th).textContent.trim())"
    )
    city = lambda name: page.locator('.gantt-row', has_text=name).first.locator('.col-x-person-city')
    go('/merge')
    page.locator('.col-add').first.click()
    page.click('[data-column-add="person-city"]')
    page.click('[data-column-add="engagement-ipower-code"]')
    assert heads() == ['Engagement', 'Kişi', 'Title', 'City', 'iPower Code'], heads()
    assert page.locator('.gantt-table').first.locator('.col-add').count() == 1
    assert page.locator('thead .col-x-engagement-ipower-code .col-add').count() == 1, '+ son sütuna geçmedi'
    until(lambda: city('Ada Er').inner_text() == 'İzmir', 'değer gelmedi')
    job = page.locator('td.col-x-engagement-ipower-code', has_text='IP-1')
    assert job.count() == 1 and job.get_attribute('rowspan') == '2', 'engagement bilgisi tek hücre olmalı'
    page.keyboard.press('Escape')
    # Everything stays aligned: the first week starts where the last frozen column ends, also after scrolling.
    page.evaluate("document.querySelector('.gantt-table-container').scrollLeft = 300")
    page.wait_for_timeout(150)
    edges = page.evaluate("""() => { const t = document.querySelector('.gantt-table'), box = (x) => x.getBoundingClientRect();
        const row = t.querySelector('tbody tr.plan-block-start'), cells = [...row.querySelectorAll(':scope > .sticky-col')], heads = [...t.querySelectorAll('thead .sticky-col')];
        return cells.map((c, i) => [box(c).left - box(heads[i]).left, i ? box(c).left - box(cells[i - 1]).right : 0]); }""")
    assert all(abs(x) < 1.5 for pair in edges for x in pair), edges
    # A filter that hides the first person moves the cell to the next one and back.
    hide = lambda on: page.evaluate(f"(() => {{ const r = document.querySelector('tr[data-plan-person=\"Ada Er\"]'); r.hidden = {on}; planColumns.syncBlocks(r.closest('table')); }})()")
    hide('true')
    assert job.count() == 1 and job.get_attribute('rowspan') == '1'
    assert job.evaluate('cell => cell.parentElement.dataset.planPerson') == 'Bora Su'
    hide('false')
    assert job.get_attribute('rowspan') == '2' and job.evaluate('cell => cell.parentElement.dataset.planPerson') == 'Ada Er'
    for scale in ('month', 'year', 'day', 'free'):
        go('/merge?scale=' + scale, '.top-bar')
        until(lambda: page.locator('td.col-x-person-city:visible', has_text='İzmir').count() >= 1, scale)
        assert page.locator('td.col-x-engagement-ipower-code:visible', has_text='IP-1').count() == 1, scale
    go('/merge')
    page.locator('.col-add').first.click()
    page.click('[data-column-remove="person-city"]')
    page.click('[data-column-remove="engagement-ipower-code"]')
    assert heads() == ['Engagement', 'Kişi', 'Title'] and page.locator('thead .col-title .col-add').count() == 1
    for i, name in enumerate(('person-city', 'person-email', 'person-units', 'person-guid')):
        page.click(f'[data-column-add="{name}"]')
    assert page.locator('[data-column-add]:not([disabled])').count() == 0, 'sınır yok'
    page.keyboard.press('Escape')
    go('/availability')
    page.locator('.col-add').first.click()
    assert page.locator('[data-column-add^="engagement"]').count() == 0
    page.click('[data-column-add="person-city"]')
    page.keyboard.press('Escape')
    for view, box in (('detail', '#team-detail-scroll'), ('utilization', '#team-utilization'), ('hourly', '#team-hourly-grid')):
        page.select_option('#team-view-mode', view)
        until(lambda: page.locator(f'{box} td.col-x-person-city', has_text='İzmir').count() == 1, view)


@check
def basliga_gore_siralanir():
    """Ascending, descending, usual; the people of an engagement stay with it and remain editable."""
    people = lambda: page.eval_on_selector_all('#av-table [data-team-name]', 'all => all.map(r => r.dataset.teamName)')
    with app.app_context():
        for pid, city in ((1, 'İzmir'), (3, 'Ankara')):
            db.session.get(Person, pid).city = city
        db.session.commit()
    go('/availability')
    name = page.locator('#av-table thead .col-person-single .col-sort')
    name.click()
    assert people() == ['Ada Er', 'Bora Su', 'Can Ay']
    name.click()
    assert people() == ['Can Ay', 'Bora Su', 'Ada Er']
    assert page.get_attribute('#av-table thead .col-person-single', 'aria-sort') == 'descending'
    page.select_option('#team-view-mode', 'detail')
    page.wait_for_selector('#team-detail-scroll .team-person-start')
    order = page.eval_on_selector_all('#team-detail-scroll .team-person-start .person-link', 'all => all.map(a => a.textContent)')
    assert order == ['Can Ay', 'Bora Su', 'Ada Er'], order
    page.select_option('#team-view-mode', 'jobly')
    page.wait_for_selector('#team-jobly-scroll .jobly-person .person-link')
    order = page.eval_on_selector_all('#team-jobly-scroll .jobly-person .person-link', 'all => all.map(a => a.textContent)')
    assert order == ['Can Ay', 'Bora Su', 'Ada Er'], order
    page.select_option('#team-view-mode', 'hourly')
    go('/availability')
    assert people() == ['Can Ay', 'Bora Su', 'Ada Er'], 'sıralama hatırlanmadı'
    name.click()
    assert people() == ['Ada Er', 'Bora Su', 'Can Ay']
    page.locator('#av-table .col-add').click()
    page.click('[data-column-add="person-city"]')
    page.keyboard.press('Escape')
    page.locator('#av-table thead .col-x-person-city .col-sort').click()
    until(lambda: people() == ['Can Ay', 'Ada Er', 'Bora Su'], 'boş değer sonda değil')

    blocks = lambda: page.eval_on_selector_all('.gantt-table tbody tr', "all => all.filter(r => !r.hidden).map(r => [r.querySelector('.engagement-info')?.dataset.name || '', r.dataset.planPerson])")
    go('/merge')
    assert blocks() == [['Banka Denetimi', 'Ada Er'], ['', 'Bora Su'], ['Vergi', 'Bora Su'], ['', 'Can Ay']], blocks()
    page.locator('thead .col-engagement .col-sort').click(click_count=1)
    page.locator('thead .col-engagement .col-sort').click(click_count=1)
    assert blocks() == [['Vergi', 'Bora Su'], ['', 'Can Ay'], ['Banka Denetimi', 'Ada Er'], ['', 'Bora Su']], blocks()
    title = page.locator('thead .col-title .col-sort')
    title.click()
    title.click()
    assert blocks() == [['Vergi', 'Bora Su'], ['', 'Can Ay'], ['Banka Denetimi', 'Bora Su'], ['', 'Ada Er']], blocks()
    # A cell of a moved row still saves to the right booking.
    plan(1, 1, 4).click()
    page.wait_for_selector('.cell-popup:visible input')
    page.fill('#cell-hours', '12')
    page.locator('#cell-popup').get_by_role('button', name='Kaydet').click()
    until(lambda: (hours(1, 1, 4) or (0,))[0] == 12, 'taşınan satır kaydedilmedi')
    go('/merge?scale=month', '.grid-scale-projection .gantt-cell')
    order = page.eval_on_selector_all('.grid-scale-projection tbody .person-link', 'all => all.map(a => a.textContent)')
    assert order == ['Bora Su', 'Can Ay', 'Bora Su', 'Ada Er'], order


@check
def sutun_ve_siralama_diger_islerle_calisir():
    """With a column and a sorting: opened days, another person on a job, and the Excel file."""
    with app.app_context():
        for pid, city in ((1, 'İzmir'), (2, 'Ankara'), (3, 'Bursa')):
            db.session.get(Person, pid).city = city
        db.session.commit()
    rows = lambda: page.eval_on_selector_all(
        '.gantt-table tbody tr[data-plan-id="1"]', "all => all.map(r => [r.dataset.planPerson, r.querySelector('.col-x-person-city').textContent, !!r.querySelector('.engagement-cell')])"
    )
    go('/merge?scale=week')
    page.locator('.col-add').first.click()
    page.click('[data-column-add="person-city"]')
    page.keyboard.press('Escape')
    open_week(1, '.gantt-table')
    page.locator('thead .col-x-person-city .col-sort').first.click()
    until(lambda: rows() == [['Bora Su', 'Ankara', True], ['Ada Er', 'İzmir', False]], 'günler açıkken sıralanmadı')
    assert page.locator('tr[data-plan-person="Ada Er"] .day-cell:visible').count() == 5
    open_week(1, '.gantt-table')
    page.locator('tr[data-plan-id="1"]', has_text='Bora Su').locator('[data-replace-person-link]').click(modifiers=['Control'])
    page.locator('#replace-all').check()
    page.locator('#replace-options').get_by_text('Can Ay').click()
    page.wait_for_selector('#replace-confirm:enabled')
    page.click('#replace-confirm')
    page.get_by_text('Kişi değiştirildi').wait_for()
    until(lambda: rows() == [['Can Ay', 'Bursa', True], ['Ada Er', 'İzmir', False]], 'yeni satırda sütun veya sıra yok')
    with page.expect_download() as got:
        page.click('#plan-export')
    from openpyxl import load_workbook

    with open(got.value.path(), 'rb') as file:
        sheet = load_workbook(file).worksheets[0]
    words = [str(c.value) for line in sheet.iter_rows() for c in line if c.value is not None]
    assert 'City' in words and words.index('Bursa') < words.index('İzmir') and not any('▲' in w for w in words), words[:40]


@check
def kisi_degistirme_ve_geri_alma():
    go('/merge?scale=week')
    whole = []
    page.on(
        'request',
        lambda r: whole.append(r.url) if r.url.split('?')[0].endswith('/merge') and 'people=' not in r.url else None,
    )
    names = lambda: page.locator('tr[data-plan-id="1"]:visible .person-link').all_inner_texts()
    shown = lambda: [
        c.inner_text().strip()
        for c in page.locator('.gantt-table').first.locator('.gantt-cell, .week-total-cell').all()
    ]
    before, cells = names(), shown()
    page.locator('tr[data-plan-id="1"]', has_text='Ada Er').locator('[data-replace-person-link]').click(
        modifiers=['Control']
    )
    page.locator('#replace-all').check()
    page.locator('#replace-options').get_by_text('Can Ay').click()
    page.wait_for_selector('#replace-confirm:enabled')
    page.route('**/replace-person', lambda r: (time.sleep(0.4), r.continue_()))
    page.click('#replace-confirm')
    page.wait_for_selector('#replace-confirm[aria-busy] .export-ring')
    page.get_by_text('Kişi değiştirildi').wait_for()
    assert 'Can Ay' in names() and 'Ada Er' not in names(), names()
    assert hours(3, 1, 2) == (40, [8] * 5) and hours(1, 1, 2) is None
    after = shown()
    assert not whole, 'yalnızca değişen iş yenilenmeli'
    go('/merge?scale=week')
    assert shown() == after, 'yerinde yenilenen tablo, yeniden açılan sayfayla aynı olmalı'
    page.locator('tr[data-plan-id="1"]', has_text='Can Ay').locator('[data-replace-person-link]').click(
        modifiers=['Control']
    )
    page.locator('#replace-all').check()
    page.locator('#replace-options').get_by_text('Ada Er').click()
    page.wait_for_selector('#replace-confirm:enabled')
    page.click('#replace-confirm')
    page.locator('.toast').get_by_role('button', name='Geri al').click()
    page.get_by_text('Geri alındı').wait_for()
    assert 'Can Ay' in names() and shown() == after


@check
def senaryo_gercek_plani_degistirmez():
    go('/scenarios', '#scenario-form')
    page.fill('#scenario-form [name=name]', 'Deneme')
    page.click('#scenario-form [type=submit]')
    page.wait_for_url('**/s/*/availability')
    page.wait_for_selector('.scenario-bar')
    corner(team(1, 1))
    page.wait_for_selector('#av-popup form')
    page.click('#av-popup [data-split=even]')
    page.click('#av-popup [type=submit]')
    page.wait_for_timeout(1200)
    assert hours(1, 1, 1) == (32, []), 'senaryo gerçek plana yazdı'
    page.click('.scenario-bar .btn-primary')
    page.wait_for_selector('#scenario-apply')
    page.click('#scenario-apply [type=submit]')
    dialog().get_by_role('button', name='Plana uygula').click()
    until(lambda: sum(hours(1, 1, 1)[1]) == 32, 'senaryo uygulanmadı')


@check
def ayarlar_sayfasi_yerinde_kalir():
    go('/admin/settings?capacity_year=2027', '#holidays')

    def stays(what, section, act, reloads=True):
        box = page.locator(section).first
        box.evaluate('node => window.scrollTo(0, node.getBoundingClientRect().top + scrollY - 220)')
        page.wait_for_timeout(150)
        top = box.bounding_box()['y']
        page.evaluate('window.eski = true')
        act()
        if reloads:
            until(
                lambda: page.evaluate('document.readyState === "complete" && !window.eski'),
                what + ': sayfa yenilenmedi',
            )
        page.wait_for_timeout(500)
        now = page.locator(section).first.bounding_box()['y']
        assert abs(now - top) < 4, (what, top, now)

    titles = '.settings-section:has(#add-title-form)'
    stays('tatil yılı', '#holidays', lambda: page.locator('#holidays .year-step a').first.click())
    stays(
        'çalışma saati yılı',
        '#monthly-work-hours',
        lambda: page.locator('#monthly-work-hours .year-step a').last.click(),
    )

    def add_title():
        page.click('button:has-text("Yeni Title")')
        page.fill('#new-title-name', 'Deneme')
        page.click('#add-title-form .setting-save-btn')

    stays('unvan ekleme', titles, add_title)
    stays('unvan kapatma', titles, lambda: page.locator('#title-row-1 [role=switch]').click(), reloads=False)

    def add_skill():
        page.fill('#skill-form [name=name]', 'IFRS')
        page.click('#skill-form [type=submit]')

    stays('yetkinlik ekleme', '#skills', add_skill)
    stays('özellik kapatma', '#features', lambda: page.locator('#feature-form label').last.click())
    page.goto(BASE + '/warnings')
    page.click('a:has-text("Eşikleri değiştir")')
    page.wait_for_selector('#warnings')
    page.wait_for_timeout(400)
    assert -5 < page.locator('#warnings').bounding_box()['y'] < 500, 'başka sayfadan gelen bağlantı doğru bölümü açmalı'


@check
def excelden_booking_yuklenir():
    from openpyxl import Workbook

    def file(*rows):
        book = Workbook()
        book.active.append(['Person', 'Engagement', 'Start', 'End', 'Weekly Hours'])
        for r in rows:
            book.active.append(r)
        path = os.path.join(folder, f'yukle{len(rows)}.xlsx')
        book.save(path)
        return path

    last = W[6] + timedelta(days=4)
    go('/admin/settings', '#booking-import-form')
    with page.expect_download() as got:
        page.click('#booking-import a')
    assert got.value.suggested_filename == 'booking-sablonu.xlsx'
    choose = lambda path: page.set_input_files('#booking-import-form [type=file]', path)
    result = page.locator('#booking-import-result')
    choose(file(['Ada Er', 'Vergi', W[5], last, 24], ['Ada Err', 'Vergi', W[5], last, 24]))
    page.click('#booking-import-form [type=submit]')
    result.get_by_text('şunu mu demek istedin: Ada Er?').wait_for()
    errors[:] = [e for e in errors if '400' not in e]
    choose(file(['Ada Er', 'Vergi', W[5], last, 24]))
    assert not result.is_visible(), 'dosya değişince eski sonuç kalkmalı'
    page.click('#booking-import-form [type=submit]')
    result.get_by_role('button', name='Senaryo oluştur').click()
    page.wait_for_url('**/scenarios/*')
    assert page.locator('.scenario-diff tbody tr').count() == 2 and hours(1, 2, 5) is None
    go('/admin/settings', '#booking-import-form')
    choose(os.path.join(folder, 'yukle1.xlsx'))
    page.check('#booking-import-form [value=plan]')
    page.click('#booking-import-form [type=submit]')
    result.get_by_role('button', name='Plana yaz').click()
    dialog().get_by_role('button', name='Plana yaz').click()
    until(lambda: hours(1, 2, 5) == (24, []) and hours(1, 2, 6) == (24, []), 'plana yazılmadı')
    page.locator('.toast').get_by_role('button', name='Geri al').click()
    until(lambda: hours(1, 2, 5) is None, 'geri alınmadı')


@check
def sifre_degistirilir():
    go('/merge')
    page.locator('[aria-controls="personal-settings-popup"]').first.click()
    page.click('.password-box summary')
    form = page.locator('#password-form')
    for name, value in (('old', 'test-only'), ('new', 'yepyeni-sifre'), ('again', 'baska-bir-sey')):
        form.locator(f'[name={name}]').fill(value)
    form.locator('[type=submit]').click()
    assert 'aynı değil' in form.inner_text()
    form.locator('[name=again]').fill('yepyeni-sifre')
    form.locator('[type=submit]').click()
    page.get_by_text('Şifren değişti').wait_for()
    page.reload()
    page.wait_for_selector('.gantt-table')
    page.goto(BASE + '/logout')
    page.fill('[name=username]', 'admin')
    page.fill('[name=password]', 'yepyeni-sifre')
    page.click('.login-btn')
    page.wait_for_url('**/merge')


@check
def user_rolu_yalnizca_gorur():
    page.goto(BASE + '/logout')
    sign_in('user')
    go('/availability?scale=week')
    corner(team(1, 1))
    page.wait_for_selector('#av-popup form')
    assert not page.locator('#av-popup [type=submit]').count()
    go('/merge')
    assert not page.locator('.scenario-bar, #planner-copy').count()
    assert page.locator('.nav-item', has_text='Ayarlar').count() == 0


# ============ RUN ============


def sign_in(name):
    page.goto(BASE + '/login')
    page.fill('[name=username]', name)
    page.fill('[name=password]', 'test-only')
    page.click('.login-btn')
    page.wait_for_url('**/merge')


if __name__ == '__main__':
    PASSWORD = generate_password_hash('test-only')
    words = [a for a in sys.argv[1:] if not a.startswith('--')]
    server = make_server('127.0.0.1', 0, app, threaded=True)
    BASE = f'http://127.0.0.1:{server.server_port}'
    threading.Thread(target=server.serve_forever, daemon=True).start()
    failed = []
    with sync_playwright() as p:
        for channel in ('msedge', 'chrome', None):
            try:
                browser = p.chromium.launch(channel=channel, headless='--goster' not in sys.argv)
                break
            except Exception as exc:
                problem = exc
        else:
            raise SystemExit(f'Edge ya da Chrome açılamadı: {problem}')
        for f in CHECKS:
            if words and not any(w in f.__name__ for w in words):
                continue
            with app.app_context():
                fill()
            context = browser.new_context(viewport=dict(width=1366, height=860), locale='tr-TR')
            page = context.new_page()
            page.set_default_timeout(8000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
            page.on(
                'requestfailed',
                lambda r: errors.append('gelmedi: ' + r.url) if 'ERR_ABORTED' not in (r.failure or '') else None,
            )
            start = time.monotonic()
            try:
                sign_in('admin')
                f()
                assert not errors, errors
                print(f'PASS: {f.__name__} ({time.monotonic() - start:.1f} sn)', flush=True)
            except Exception as exc:
                failed.append(f.__name__)
                shot = os.path.join(tempfile.gettempdir(), f'ui-{f.__name__}.png')
                try:
                    page.screenshot(path=shot)
                except Exception:
                    shot = '-'
                print(f'HATA: {f.__name__}: {type(exc).__name__}: {str(exc)[:500]}\n      ekran: {shot}', flush=True)
            context.close()
        browser.close()
    server.shutdown()
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    import shutil

    shutil.rmtree(folder, ignore_errors=True)
    raise SystemExit(bool(failed))
