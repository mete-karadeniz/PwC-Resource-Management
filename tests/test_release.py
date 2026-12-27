from app import app
from database import db
from models import Workspace, User, Person, Title, Unit, Engagement, Booking, AppSettings
from werkzeug.security import generate_password_hash
from bs4 import BeautifulSoup
from datetime import date

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
with app.app_context():
    db.create_all()
    db.session.add_all(
        [
            Workspace(id=1, name='Test', code='TEST'),
            Unit(workspace_id=1, short_name='FS', long_name='FS'),
            Title(workspace_id=1, name='Manager'),
            User(
                username='test',
                password=generate_password_hash('test-only'),
                display_name='Test',
                role='admin',
                workspace_id=1,
            ),
            Person(id=1, name='Ada', title='Manager', workspace_id=1),
            Person(id=2, name='Cem', title='Manager', workspace_id=1),
            Engagement(id=1, name='Work', category='FS', workspace_id=1),
            Engagement(id=2, name='New', category='FS', workspace_id=1),
        ]
    )
    db.session.commit()
    AppSettings.set(1, 'week_start', '2027-01-04')
    AppSettings.set(1, 'week_end', '2027-01-25')
    c = app.test_client()
    assert c.post('/login', data={'username': 'test', 'password': 'test-only'}).status_code == 302

    def post(path, args):
        r = c.post(path, json=args)
        return r

    def ok(path, args):
        r = post(path, args)
        assert r.status_code == 200, (path, r.status_code, r.json)
        return r.json

    source = '2027-01-04'
    target = '2027-01-11'
    booking = dict(person_id=1, engagement_id=1, week_start=source)
    first = ok('/api/booking', dict(booking, hours=16))
    assert first['undo_token']
    second = ok('/api/booking/daily', dict(booking, hours=[8, 8, 0, 0, 0]))
    assert second['undo_token']
    assert post('/api/booking/undo', {'token': first['undo_token']}).status_code == 409
    ok('/api/booking/undo', {'token': second['undo_token']})
    assert not Booking.query.one().daily_allocations and Booking.query.one().hours == 16
    grid = ok(
        '/api/booking/grid-days',
        {'rows': [dict(booking, original={'weekly': 16, 'daily': [0] * 5}, daily=[8, 8, 0, 0, 0])]},
    )
    assert grid['undo_token']
    ok('/api/booking', dict(booking, person_id=2, hours=9))
    ok('/api/booking', dict(booking, person_id=2, week_start=target, hours=5))
    args = dict(source=source, target=target)
    route = '/api/engagement/1/copy-week'
    preview = ok(route, args)
    assert [r['status'] for r in preview['rows']] == ['copy', 'occupied']
    ok('/api/booking', dict(booking, engagement_id=2, week_start=target, hours=40))
    assert post(route, dict(args, preview_token=preview['preview_token'])).status_code == 409
    preview = ok(route, args)
    assert preview['rows'][0]['over']
    result = ok(route, dict(args, preview_token=preview['preview_token']))
    assert result['copied'] == 1
    b = Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(target)).one()
    assert [a.hours for a in b.daily_allocations] == [8, 8]
    ok('/api/booking/undo', {'token': result['undo_token']})
    assert Booking.query.filter_by(person_id=1, engagement_id=1).count() == 1
    ok('/api/profile/person/1', dict(name='Ada Updated', title='Manager', units=['FS']))
    ok('/api/profile/engagement/1', dict(name='Audit Updated', units=["FS"], status="Active", client="Client"))
    assert Booking.query.filter_by(engagement_id=1).count() == 3
    snapshot = {'weekly': 16, 'daily': [8, 8, 0, 0, 0]}
    route = '/api/booking/paste-weeks'
    payload = dict(booking, targets=[source, target, '2027-01-18'], original=snapshot)
    assert post(route, dict(payload, original={'weekly': 1, 'daily': [0] * 5})).status_code == 409
    copied = ok(route, payload)
    assert copied['pasted'] == [target, '2027-01-18'] and copied['skipped'] == [source] and copied['over'] == [target]
    assert [
        a.day.isoformat()
        for a in Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(target))
        .one()
        .daily_allocations
    ] == ['2027-01-11', '2027-01-12']
    repeated = ok(route, payload)
    assert not repeated['pasted'] and len(repeated['skipped']) == 3
    ok('/api/booking/undo', {'token': copied['undo_token']})
    assert Booking.query.filter_by(engagement_id=1).count() == 3
    db.session.add(Engagement(id=3, workspace_id=1, name='Unstaffed', category='FS'))
    db.session.commit()
    for path in [
        '/merge',
        '/unit/FS',
        '/availability',
        '/search/person/1',
        '/search/engagement/1',
        '/manage/engagements',
    ]:
        resp = c.get(path)
        assert resp.status_code == 200, (path, resp.status_code)
        soup = BeautifulSoup(resp.data, 'html.parser')
        if path == '/merge':
            assert soup.select_one('[data-plan-id="2"]') and 'hidden' not in soup.select_one('[data-plan-id="2"]').attrs
            assert soup.select_one('[data-plan-id="3"][hidden]')
            assert (
                next(
                    div for div in soup.select('nav .nav-divider') if div.get_text(strip=True) == 'Araçlar'
                ).find_next_sibling('a')['href']
                == '/merge'
            )
        if path == '/availability':
            assert soup.select_one('#team-from') and not soup.select_one('#team-week')
        if '/person/' in path:
            assert (
                soup.select_one('[data-read-only]')
                and not soup.select_one('#grid-standard')
                and not soup.select_one('.gantt-cell[onclick]')
            )
        if '/engagement/' in path:
            assert (
                not soup.select_one('#copy-week')
                and soup.select_one('#profile-edit')
                and soup.select_one('script[src*="grid_copy.js"]')
            )
    print(
        'PASS: copy preview and stale confirmation, skip occupied, daily/weekly undo, profile edits and updated templates.'
    )
    for url in ['/merge', '/unit/FS', '/availability', '/search/person/1', '/search/engagement/1']:
        for scale in ('year', 'month', 'week', 'day', 'free'):
            reply = c.get(url, query_string={'scale': scale})
            assert reply.status_code == 200, (url, scale)
            doc = BeautifulSoup(reply.data, 'html.parser')
            assert doc.select_one('[data-grid-scale] option[selected]')['value'] == scale
            assert not doc.select_one('input[name=on],select[name=period]')
            from datetime import timedelta

            today = date.today()
            assert (
                doc.select_one('[data-grid-scale]')['data-current-week']
                == (today - timedelta(days=today.weekday())).isoformat()
            )
            assert len(doc.select('.week-cell')) >= 4, (url, scale)
            if scale == 'day':
                import json

                payload = json.loads(doc.select_one('#grid-daily-data').text)
                assert len(payload) == 4 and payload['2027-01-04']['days'] == [
                    '04/01',
                    '05/01',
                    '06/01',
                    '07/01',
                    '08/01',
                ]
                if url == '/availability':
                    assert payload['2027-01-04']['rows'] == {} and doc.select_one(
                        '[data-av-daily="[8.0, 8.0, 0, 0, 0]"]'
                    )
                else:
                    assert payload['2027-01-04']['rows']['1:1'] == {'weekly': 16, 'daily': [8, 8, 0, 0, 0]}
                if url in ('/merge', '/unit/FS', '/search/engagement/1'):
                    assert doc.select_one('#grid-standard') and not doc.select_one('#grid-save-days,#grid-reset-days')
                if '/person/' in url:
                    assert doc.select_one('[data-read-only]')
            else:
                assert not doc.select_one('#grid-daily-data')
    print('PASS: all five plan pages, four scales, no calendar control for scale, and stored daily hours.')

    legacy = Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(source)).one()
    assert legacy.booking_type == 'final'
    response = ok('/api/booking', dict(booking, hours=16, booking_type='ghost', note='Müşteri teyidi'))
    assert legacy.booking_type == 'ghost' and legacy.note == 'Müşteri teyidi'
    doc = BeautifulSoup(c.get('/merge').data, 'html.parser')
    assert doc.select_one('.booking-type-ghost.booking-has-note')['data-booking-note'] == 'Müşteri teyidi'
    pasted = ok(
        '/api/booking/paste-weeks', dict(booking, original={'weekly': 16, 'daily': [8, 8, 0, 0, 0]}, targets=[target])
    )
    copied = Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(target)).one()
    assert copied.booking_type == 'ghost' and copied.note == 'Müşteri teyidi'
    ok('/api/booking/undo', {'token': pasted['undo_token']})
    changed = ok(
        '/api/booking/grid-days',
        {
            'rows': [
                dict(
                    booking,
                    original={'weekly': 16, 'daily': [8, 8, 0, 0, 0]},
                    original_meta={'booking_type': 'ghost', 'note': 'Müşteri teyidi'},
                    daily=[8, 8, 0, 0, 0],
                    booking_type='stock',
                    note='Sayım',
                )
            ]
        },
    )
    assert legacy.booking_type == 'stock' and legacy.note == 'Sayım'
    assert post('/api/booking', dict(booking, hours=16, booking_type='wrong')).status_code == 400
    assert post('/api/booking', dict(booking, hours=16, note='x' * 201)).status_code == 400
    ok('/api/booking/undo', {'token': changed['undo_token']})
    assert legacy.booking_type == 'ghost' and legacy.note == 'Müşteri teyidi'
    print('PASS: default Final, metadata validation, week/day saves, rendering, copy and undo.')

    from models import DailyAllocation
    from datetime import timedelta

    for route in ('/merge', '/unit/FS', '/merge?types=final', '/unit/FS?types=final'):
        doc = BeautifulSoup(c.get(route).data, 'html.parser')
        assert doc.select_one('script[data-view-wait$="açılıyor…"]') and doc.select_one('script[src*="grid_copy.js"]')
        assert doc.select_one('[data-replace-trigger]')
        assert doc.select_one('.gantt-controls-right .grid-scale-wrap + #plan-settings')
    doc = BeautifulSoup(c.get('/admin/settings').data, 'html.parser')
    assert len(doc.select('[data-palette-option]')) == 9 and len(doc.select('#monthly-work-form input')) == 12
    assert len(BeautifulSoup(c.get('/availability').data, 'html.parser').select('#jobly-group-overlaps')) == 1
    db.session.add(Person(id=20, name='New owner', title='Manager', workspace_id=1))
    db.session.commit()
    transfer = '/api/engagement/1/replace-person'
    assert post(transfer, dict(source_id=1, target_id=2)).status_code == 409

    ok('/api/booking', dict(booking, person_id=20, engagement_id=2, hours=37))
    args = dict(source_id=1, target_id=20)
    preview = ok(transfer, args)
    assert preview['hours'] == 16
    week = preview['comparison'][0]
    assert (week['transfer'], week['current'], week['projected'], week['over']) == (16, 37, 53, True)
    assert week['target_other'] == [{'name': 'New', 'hours': 37}]
    assert Booking.query.filter_by(person_id=1, engagement_id=1).count() == 1
    assert Booking.query.filter_by(person_id=20, engagement_id=1).count() == 0
    page = BeautifulSoup(c.get('/merge').data, 'html.parser')
    assert (
        page.select_one('#plan-show-replace:not([checked])')
        and page.select_one('[data-replace-trigger][hidden]')
        and page.select_one('[data-replace-person-link]')
    )
    ids = [b.id for b in Booking.query.filter_by(person_id=1, engagement_id=1)]
    result = ok(transfer, dict(args, preview_token=preview['preview_token']))
    assert not Booking.query.filter_by(person_id=1, engagement_id=1).count()
    moved = Booking.query.filter_by(person_id=20, engagement_id=1).one()
    assert (
        moved.id in ids
        and moved.booking_type == 'ghost'
        and moved.note == 'Müşteri teyidi'
        and len(moved.daily_allocations) == 2
    )
    ok('/api/booking/undo', {'token': result['undo_token']})
    assert Booking.query.filter_by(person_id=1, engagement_id=1).one().hours == 16
    AppSettings.set(1, 'week_start', '2027-04-26')
    AppSettings.set(1, 'week_end', '2027-05-03')
    booking2 = dict(booking, week_start='2027-04-26', hours=30, booking_type='ghost')
    ok('/api/booking', booking2)
    ok('/api/monthly-work-hours', dict(year=2027, hours=[None] * 3 + [150] + [None] * 8))

    def utilization_row():
        return BeautifulSoup(c.get('/availability').data, 'html.parser').select_one('[data-util-person="1"]')

    assert (
        utilization_row().select_one('[data-booked="30.0"]').text == '%20'
        and '30 / 150 sa' in utilization_row().select_one('[data-booked="30.0"]')['title']
    )
    ok('/api/booking/daily', dict(booking, week_start='2027-04-26', hours=[0, 0, 0, 0, 8]))
    assert (
        utilization_row().select_one('[data-booked="30.0"]').text == '%20'
        and '30 / 150 sa' in utilization_row().select_one('[data-booked="30.0"]')['title']
    )
    assert 'Kapasite girilmedi' in utilization_row().select_one('[data-booked="0"]')['title']
    print(
        'PASS: transfer + undo preserves metadata; monthly Ghost totals do not change with daily distribution; palette, toolbar and settings.'
    )

    AppSettings.set(1, 'week_start', '2027-01-04')
    AppSettings.set(1, 'week_end', '2027-02-08')
    route = '/api/team-booking/block'
    params = dict(
        person_id=1, engagement_id=1, first='2027-01-04', last='2027-01-04', action='move', target_first='2027-01-18'
    )

    def commit_block(args):
        peek = ok(route, args)
        assert peek['rows']
        return ok(route, dict(args, preview_token=peek['preview_token']))

    res = commit_block(params)
    moved = Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date(2027, 1, 18)).one()
    assert (
        moved.note == 'Müşteri teyidi'
        and moved.booking_type == 'ghost'
        and sorted(a.day.isoformat() for a in moved.daily_allocations) == ['2027-01-18', '2027-01-19']
    )
    ok('/api/booking/undo', {'token': res['undo_token']})
    res = commit_block(
        dict(params, action='resize', target_first='2027-01-04', target_last='2027-01-11', added_hours=12)
    )
    assert Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date(2027, 1, 11)).one().hours == 12
    res = commit_block(dict(params, action='split', last='2027-01-11', target_first='2027-01-11'))
    assert Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date(2027, 1, 11)).one().block_start
    assert (
        post(route, dict(params, action='transfer', target_person_id=2, target_first='2027-01-04')).status_code == 409
    )
    res = commit_block(dict(params, action='transfer', target_person_id=20, target_first='2027-01-04'))
    assert Booking.query.filter_by(person_id=20, engagement_id=1, week_start=date(2027, 1, 4)).one().hours == 16
    doc = BeautifulSoup(c.get('/availability').data, 'html.parser')
    assert (
        doc.select_one('#team-view-mode option[value=detail]')
        and doc.select_one('[data-plan-booking-type=ghost]')
        and doc.select_one('#team-booking-menu')
    )
    print('PASS: move, resize, split, transfer, collision rejection, undo, and planner templates.')

    res = commit_block(dict(params, person_id=20, action='transfer', target_person_id=2, target_first='2027-01-25'))
    b = Booking.query.filter_by(person_id=2, engagement_id=1, week_start=date(2027, 1, 25)).one()
    assert b.hours == 16 and b.booking_type == 'ghost' and b.note == 'Müşteri teyidi'
    assert sorted(a.day.isoformat() for a in b.daily_allocations) == ['2027-01-25', '2027-01-26']
    ok('/api/booking/undo', {'token': res['undo_token']})
    res = commit_block(dict(params, person_id=20, action='resize', target_first='2027-01-04', target_last='2027-01-11'))
    b = Booking.query.filter_by(person_id=20, engagement_id=1, week_start=date(2027, 1, 11)).one()
    assert b.hours == 16 and not b.daily_allocations
    assert doc.select_one('#tb-split') and not doc.select_one('#tb-first,#tb-last,#tb-action')
    print('PASS: cross-person and cross-week drop, direct edge extension and split menu markup.')

    ok('/api/booking/undo', {'token': res['undo_token']})
    args = dict(params, person_id=20, action='transfer', target_person_id=2, target_first='2027-01-25')
    pending = ok(route, args)
    ok('/api/booking', dict(booking, person_id=2, engagement_id=2, week_start='2027-01-25', hours=40))
    assert post(route, dict(args, preview_token=pending['preview_token'])).status_code == 409
    assert ok(route, args)['rows'][-1]['over'] or any(row['over'] for row in ok(route, args)['rows'])
    assert Booking.query.filter_by(person_id=20, engagement_id=1, week_start=date(2027, 1, 4)).one().hours == 16
    print('PASS: a change in target capacity usage invalidates earlier preview without moving records.')

    # Extending a block with an explicit start to the left should not leave an internal split.
    args = dict(params, person_id=20, action='move', target_first='2027-01-18')
    first_move = commit_block(args)
    left = commit_block(
        dict(
            params,
            person_id=20,
            action='resize',
            first='2027-01-18',
            last='2027-01-18',
            target_first='2027-01-11',
            target_last='2027-01-18',
        )
    )
    q = Booking.query.filter_by(person_id=20, engagement_id=1)
    assert q.filter_by(week_start=date(2027, 1, 11)).one().block_start
    assert not q.filter_by(week_start=date(2027, 1, 18)).one().block_start
    assert q.filter_by(week_start=date(2027, 1, 18)).one().note == 'Müşteri teyidi'
    ok('/api/booking/undo', {'token': left['undo_token']})
    assert q.filter_by(week_start=date(2027, 1, 18)).one().block_start
    doc = BeautifulSoup(c.get('/availability').data, 'html.parser')
    assert (
        doc.select_one('#tb-job option[selected][disabled][value=""]')
        and doc.select_one('#tb-job[aria-label]')
        and not doc.select_one('label[for=tb-job]')
    )
    print('PASS: left extension keeps one block; undo restores the previous edge; menu starts with a placeholder.')

    from io import BytesIO
    from openpyxl import load_workbook

    for path in ['/merge', '/unit/FS', '/availability']:
        page = BeautifulSoup(c.get(path).data, 'html.parser')
        assert page.select_one('#plan-export + #page-info-toggle')
        if path != '/availability':
            assert page.select_one('#eng-filter-popup') and page.select_one('#eng-filter-plus')
        if path == '/unit/FS':
            assert not page.select_one('[data-eng-filter=unit]')
    payload = dict(
        page='unit_view',
        unit='FS',
        mode='plan',
        sections=[dict(title='', rows=[[[0, 1, 1, '=1+1', True, '']]])],
        pairs=[[20, 1]],
    )
    response = c.post('/export/planner.xlsx', json=payload)
    assert response.status_code == 200, response.get_json()
    book = load_workbook(BytesIO(response.data))
    assert book.sheetnames == ['Görünüm', 'Booking verisi'] and book.active['A1'].data_type == 's'
    rows = list(book['Booking verisi'].values)
    assert len(rows) > 1 and all(row[3] == 'Audit Updated' and row[0] == 'New owner' for row in rows[1:]), rows
    assert 'Not' not in rows[0]
    hidden = c.post(
        '/export/planner.xlsx', json=dict(payload, page='availability', mode='jobly', people=[20], hideGhost=True)
    )
    assert hidden.status_code == 200
    hidden_book = load_workbook(BytesIO(hidden.data))
    assert all(row[-1] != 'Ghost' for row in list(hidden_book['Booking verisi'].values)[1:])
    print('PASS: filtered XLSX, sheet names, literal Excel values, Ghost exclusion, toolbar and filter markup.')

    page = BeautifulSoup(c.get('/merge').data, 'html.parser')
    assert page.select_one('.booking-type-ghost.booking-unallocated[data-booking-missing="30.0"]') is None
    # A stored 40-hour booking with no daily split has a distinct sol üst halka.
    assert any(
        float(cell['data-booking-missing']) == 40 for cell in page.select('.booking-unallocated[data-booking-missing]')
    )

    from io import BytesIO
    from openpyxl import load_workbook

    today = date.today()
    now = today - timedelta(days=today.weekday())
    AppSettings.set(1, 'week_start', now.isoformat())
    AppSettings.set(1, 'week_end', (now + timedelta(weeks=3)).isoformat())
    ok('/api/booking', dict(person_id=1, engagement_id=1, week_start=now.isoformat(), hours=60, booking_type='ghost'))
    dash = BeautifulSoup(c.get('/dashboard').data, 'html.parser')
    expected = round(
        sum(
            b.hours
            for b in Booking.query.filter(
                Booking.booking_type == 'ghost', Booking.week_start.between(now, now + timedelta(weeks=3))
            ).all()
        ),
        2,
    )
    assert f'{expected:g} sa Ghost dahil' in dash.get_text(' ', strip=True), dash.get_text(' ', strip=True)
    assert dash.select_one('a[href*="focus_status=over"]') and dash.select_one('a[href*="focus_status=unallocated"]')
    assert dash.get_text(' ', strip=True).count('Dört haftalık ünite görünümü') == 1
    for url in ['/merge', '/unit/FS']:
        page = BeautifulSoup(c.get(url).data, 'html.parser')
        assert len(page.select('#grid-split-actions[hidden] button')) == 2
    payload = dict(
        page='merge',
        mode='plan',
        pairs=[[1, 1]],
        sections=[
            dict(
                title='',
                rows=[
                    [[0, 1, 1, 'Engagement Adı', True, ''], [1, 1, 1, 'Müşteri Adı', True, '']],
                    [[0, 1, 1, 'Audit Updated', False, ''], [1, 1, 1, 'Client', False, '']],
                ],
            )
        ],
    )
    resp = c.post('/export/planner.xlsx', json=payload)
    assert resp.status_code == 200
    book = load_workbook(BytesIO(resp.data))
    view = book['Görünüm']
    assert (
        'Client' in [cell.value for cell in view['B']]
        and view['A1'].value == 'Engagement Planı'
        and view['A1'].font.b
        and not view.sheet_view.showGridLines
        and view.freeze_panes
        and book['Booking verisi'].tables
    )
    raw = book['Booking verisi']
    assert raw['D1'].value == 'Engagement Adı' and raw['E1'].value == 'Müşteri Adı' and raw['E2'].value == 'Client'
    assert all(not cell.alignment.wrap_text for sheet in book for row in sheet for cell in row)
    print('PASS: dashboard/action links, daily split controls, distinct XLSX columns and disabled wrapping.')

    # Verify role labels and assignments while keeping write privileges unchanged.
    db.session.add_all(
        [
            User(
                id=90,
                username='role-review',
                password=generate_password_hash('synthetic-only'),
                display_name='Role Review',
                workspace_id=1,
                role='user',
            ),
            Workspace(id=91, name='Other demo', code='OTHER91'),
        ]
    )
    db.session.flush()
    db.session.add(
        User(
            id=91,
            username='other-review',
            password=generate_password_hash('synthetic-only'),
            display_name='Other Review',
            workspace_id=91,
            role='user',
        )
    )
    db.session.commit()
    assert post('/api/user/91/role', {'role': 'planner'}).status_code == 404
    for kind in ('resourcer', 'planner', 'user', 'admin'):
        assert ok('/api/user/90/role', {'role': kind})['role'] == kind
        assert db.session.get(User, 90).is_admin() == (kind == 'admin')
    assert post('/api/user/90/role', {'role': []}).status_code == 400
    assert post('/api/user/90/role', {}).status_code == 400
    page = BeautifulSoup(c.get('/admin/settings').data, 'html.parser')
    assert {x['value'] for x in page.select('.role-select option')} == {'admin', 'resourcer', 'planner', 'user'}
    from flask import g

    for role, label in [('resourcer', 'Resourcer'), ('planner', 'Planner')]:
        ok('/api/user/90/role', {'role': role})
        viewer = app.test_client()
        g.pop('_login_user', None)
        assert viewer.post('/login', data={'username': 'role-review', 'password': 'synthetic-only'}).status_code == 302
        g.pop('_login_user', None)
        page = BeautifulSoup(viewer.get('/merge').data, 'html.parser')
        assert page.select_one('.sidebar-user-role').get_text(strip=True).startswith(label + ' ·')
        g.pop('_login_user', None)
        assert viewer.post('/api/booking', json=booking).status_code == (
            400 if role == 'resourcer' else 403
        )  # Hours are missing: only a resourcer gets as far as validation.
        g.pop('_login_user', None)
    print('PASS: role choices, correct labels, resourcer booking rights and workspace scope.')

    page = BeautifulSoup(c.get('/availability?scale=day').data, 'html.parser')
    assert page.select_one('#grid-daily-data') and c.get('/utilization').status_code == 404
    nav = [item.get_text(strip=True) for item in page.select('nav .nav-divider')]
    assert nav.index('Araçlar') < nav.index('Üniteler')
    slider = BeautifulSoup(c.get('/admin/settings').data, 'html.parser').select_one('#interface-scale')
    assert (slider['min'], slider['max'], slider['value']) == ('50', '150', '100')
    assert BeautifulSoup(c.get('/admin/settings').data, 'html.parser').select_one(
        '#interface-scale-apply.setting-save-btn'
    )
    print('PASS: daily rollback, navigation order and scale controls.')

    # Isolated visible and hidden bookings in the same week, with every scale using the same filter.
    from datetime import timedelta

    AppSettings.set(1, 'week_start', '2028-01-03')
    AppSettings.set(1, 'week_end', '2028-01-10')
    week = '2028-01-03'
    for pid, eid, h, kind in [(1, 1, 12, 'ghost'), (1, 2, 24, 'final'), (1, 3, 8, 'stock')]:
        ok('/api/booking', dict(person_id=pid, engagement_id=eid, week_start=week, hours=h, booking_type=kind))
    ok('/api/booking/daily', dict(person_id=1, engagement_id=1, week_start=week, hours=[2, 0, 0, 0, 0]))
    ok('/api/monthly-work-hours', dict(year=2028, hours=[160] + [None] * 11))
    for scale in ('week', 'month', 'year', 'day'):
        team = BeautifulSoup(
            c.get('/availability', query_string={'types': 'ghost', 'scale': scale}).data, 'html.parser'
        )
        row = team.select_one('[data-team-person-id="1"] [data-week="2028-01-03"]')
        assert (
            float(row['data-scale-hours']) == 12
            and float(row['data-scale-cap']) == 45
            and json.loads(row['data-av-daily'])[0] == 2
        )
        assert float(team.select_one('[data-util-person="1"] [data-booked]')['data-booked']) == 12
        assert team.select_one('.grid-scale-wrap + #team-settings')
        assert [ch['data-plan-booking-type'] for ch in team.select('[data-plan-booking-type][checked]')] == ['ghost']
        assert (
            team.select_one('#planner-readonly-mark[hidden]')
            if scale in ('week', 'day')
            else team.select_one('#planner-readonly-mark:not([hidden])')
        )
        for route in ['/merge', '/unit/FS']:
            view = BeautifulSoup(c.get(route, query_string={'types': 'ghost', 'scale': scale}).data, 'html.parser')
            assert (
                float(
                    view.select_one('[data-person-id="1"][data-engagement-id="1"][data-week="2028-01-03"]')[
                        'data-hours'
                    ]
                )
                == 12
            )
            assert (
                float(
                    view.select_one('[data-person-id="1"][data-engagement-id="2"][data-week="2028-01-03"]')[
                        'data-hours'
                    ]
                )
                == 0
            )
            assert view.select_one('.week-total-cell').get_text(strip=True) == '12'
            if scale == 'day':
                assert list(json.loads(view.select_one('#grid-daily-data').text)[week]['rows']) == ['1:1']
    assert c.get('/api/booking/grid-days', query_string={'week': week, 'types': 'ghost', 'display': '1'}).json[
        'rows'
    ] == {'1:1': {'weekly': 12, 'daily': [2, 0, 0, 0, 0]}}
    assert len(c.get('/api/booking/grid-days', query_string={'week': week, 'types': 'ghost'}).json['rows']) == 3
    workload = c.get(
        '/api/booking/workload', query_string={'week': week, 'person_id': 1, 'engagement_id': 1, 'types': 'ghost'}
    ).json
    assert workload['weeks'][0]['total'] == 32
    none = BeautifulSoup(c.get('/availability?types=').data, 'html.parser')
    assert float(none.select_one('[data-team-person-id="1"] [data-scale-hours]')['data-scale-hours']) == 0
    sheet = load_workbook(
        BytesIO(
            c.post(
                '/export/planner.xlsx',
                json=dict(
                    page='availability',
                    mode='utilization',
                    people=[1],
                    types=['ghost'],
                    sections=[{'rows': [[[0, 1, 1, 12, False, '']]]}],
                ),
            ).data
        )
    )['Booking verisi']
    type_col = next(cell.column for cell in sheet[1] if cell.value == 'Booking tipi')
    assert sheet.max_row == 2 and sheet.cell(2, type_col).value == 'Ghost'
    settings = BeautifulSoup(c.get('/admin/settings').data, 'html.parser')
    assert settings.select_one('#interface-scale-reset + #interface-scale-apply')
    print('PASS: booking types in all scales, day allocations, Utilization, Excel; full workload untouched.')

    assert (
        post(
            '/api/booking', dict(person_id=1, engagement_id=2, week_start=week, hours=3, visible_types=['ghost'])
        ).status_code
        == 400
    )
    assert Booking.query.filter_by(person_id=1, engagement_id=2, week_start=date.fromisoformat(week)).one().hours == 24
    assert ok('/api/booking', dict(person_id=1, engagement_id=1, week_start=week, hours=13, visible_types=['ghost']))[
        'success'
    ]
    assert c.get(
        '/api/booking/workload', query_string={'week': week, 'person_id': 1, 'engagement_id': 2, 'types': 'ghost'}
    ).json['weeks'][0]['hidden']
    route = '/api/team-booking/block'
    other = '2028-01-10'
    ok(
        '/api/booking',
        dict(person_id=1, engagement_id=1, week_start=other, hours=7, booking_type='ghost', note='Keep me'),
    )
    commit_block(dict(person_id=1, engagement_id=1, first=week, last=other, action='split', target_first=other))
    others = [
        (b.id, b.hours, b.block_start)
        for b in Booking.query.filter(Booking.person_id == 1, Booking.engagement_id != 1).order_by(Booking.id)
    ]
    assert others
    result = commit_block(
        dict(person_id=1, engagement_id=1, first=week, last=week, action='merge', visible_types=['ghost'])
    )
    assert (
        not Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(other))
        .one()
        .block_start
    )
    assert others == [
        (b.id, b.hours, b.block_start)
        for b in Booking.query.filter(Booking.person_id == 1, Booking.engagement_id != 1).order_by(Booking.id)
    ]
    assert ok('/api/booking/undo', {'token': result['undo_token']})['people'] == [1]
    print('PASS: a block merges although the person has other jobs in the same week, and those jobs stay as they were.')
    ok('/api/booking', dict(person_id=1, engagement_id=2, week_start=week, hours=0))
    ok('/api/booking', dict(person_id=1, engagement_id=3, week_start=week, hours=0))
    result = commit_block(dict(person_id=1, engagement_id=1, first=week, last=week, action='merge'))
    row = Booking.query.filter_by(person_id=1, engagement_id=1, week_start=date.fromisoformat(other)).one()
    assert not row.block_start and row.hours == 7 and row.note == 'Keep me'
    ok('/api/booking/undo', {'token': result['undo_token']})
    assert row.block_start
    print('PASS: filtered edits preserve hidden bookings; merge changes only the boundary and undo restores it.')

    ok('/api/booking', dict(person_id=1, engagement_id=1, week_start=other, hours=7, booking_type='stock'))
    assert (
        post(
            '/api/team-booking/block',
            dict(person_id=1, engagement_id=1, first=week, last=week, action='merge', target_first=other),
        ).status_code
        == 409
    )
    assert row.booking_type == 'stock' and row.block_start and row.note == 'Keep me'
    html = BeautifulSoup(c.get('/availability?types=ghost').data, 'html.parser')
    assert html.select_one('#tb-merge[disabled]') and html.select_one('script[src*="multi_filter.js"]')
    assert html.select_one('#av-table .booking-type-ghost')
    whole = BeautifulSoup(c.get('/availability').data, 'html.parser')
    part = BeautifulSoup(c.get('/availability?people=1').data, 'html.parser')
    assert len(whole.select('[data-team-person-id]')) > 1 and len(part.select('[data-team-person-id]')) == 1
    assert all(
        str(whole.select_one(s)) == str(part.select_one(s))
        for s in ('[data-team-person-id="1"]', '[data-util-person="1"]')
    )
    cells = [
        {k: v for k, v in json.loads(page.select_one('#av-detail-data').string)['cells'].items() if k.startswith('1-')}
        for page in (whole, part)
    ]
    assert cells[0] == cells[1] and cells[0]
    assert c.get('/availability?people=1,x').status_code == 400
    print('PASS: Ekip Planı returns one person exactly as in the whole page.')
    print('PASS: mismatched type cannot merge; filtered editing controls and multi-filter asset present.')

    AppSettings.set(1, 'week_start', '2028-02-07')
    AppSettings.set(1, 'week_end', '2028-04-03')
    dates = [date(2028, 2, 7) + timedelta(weeks=i) for i in range(9)]
    for i, w in enumerate(dates):
        if i == 7:
            continue
        b = Booking(
            person_id=1,
            engagement_id=1,
            week_start=w,
            hours=i + 8,
            booking_type='stock' if i == 6 else 'ghost',
            block_start=True,
            note=f'row {i}',
        )
        b.daily_allocations = [DailyAllocation(day=w, hours=2)]
        db.session.add(b)
    db.session.add(Booking(person_id=1, engagement_id=2, week_start=dates[0], hours=4, booking_type='final'))
    db.session.commit()
    query = Booking.query.filter(
        Booking.person_id == 1, Booking.engagement_id == 1, Booking.week_start >= dates[0]
    ).order_by(Booking.week_start)

    def snapshot():
        return [
            (
                b.week_start,
                b.block_start,
                b.hours,
                b.note,
                b.booking_type,
                [(d.day, d.hours) for d in b.daily_allocations],
            )
            for b in query
        ]

    before = snapshot()
    anchor = dates[3].isoformat()
    args = dict(person_id=1, engagement_id=1, first=anchor, last=anchor, action='merge', visible_types=['ghost'])
    peek = ok('/api/team-booking/block', args)
    assert len(peek['rows']) == 5 and snapshot() == before
    result = ok('/api/team-booking/block', dict(args, preview_token=peek['preview_token']))
    after = snapshot()
    assert [b[0] for b in after if not b[1]] == dates[1:6]
    assert [b[:1] + b[2:] for b in after] == [b[:1] + b[2:] for b in before]
    ok('/api/booking/undo', {'token': result['undo_token']})
    assert snapshot() == before
    print(
        'PASS: five-piece chain merged from the middle across a week shared with a hidden job; type change stops the chain; one undo restores every boundary.'
    )
