import json, os, tempfile
from datetime import date
from bs4 import BeautifulSoup
from werkzeug.security import generate_password_hash
from app import app
from database import db
from models import Workspace, User, Person, Title, Unit, Engagement, Booking, DailyAllocation, AppSettings
from schema import init_planner_schema
from capacity import Capacity, limits_text, replace_leave, suggested_holidays
from models import HubGroup, HubMember, MonthlyCapacity, PersonLeave

# Run with DATABASE_URL=sqlite:// from the project root.
app.testing = True
W = [date(2027, 1, 4), date(2027, 1, 11), date(2027, 1, 18)]
with app.app_context():
    init_planner_schema()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='T'),
            Unit(workspace_id=1, short_name='FS', long_name='F'),
            Title(workspace_id=1, name='Senior'),
            Engagement(id=1, workspace_id=1, name='Audit', category='FS'),
            Engagement(id=2, workspace_id=1, name='Tax', category='FS'),
            AppSettings(workspace_id=1, key='week_start', value='2027-01-04'),
            AppSettings(workspace_id=1, key='week_end', value='2027-01-18'),
            AppSettings(workspace_id=1, key='weekly_month_limits', value=json.dumps([40] * 12)),
            MonthlyCapacity(workspace_id=1, year=2027, month=1, hours=160),
        ]
    )
    db.session.add_all(
        [
            Person(id=1, workspace_id=1, name='Ada', title='Senior', guid='G1'),
            Person(id=2, workspace_id=1, name='Pelin', title='Senior', email='Pelin@x.com'),
            Person(id=3, workspace_id=1, name='Rana', title='Senior'),
        ]
    )
    db.session.add_all(
        [
            User(
                id=1,
                username='boss',
                password=generate_password_hash('test-only'),
                display_name='Boss',
                role='admin',
                workspace_id=1,
            ),
            User(
                id=2,
                username='ada',
                password=generate_password_hash('test-only'),
                display_name='Ada',
                role='user',
                person_id=1,
                workspace_id=1,
            ),
        ]
    )
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'test-only'}).status_code == 302
    return c


boss, ada = client('boss'), client('ada')


def caps():
    with app.test_request_context():
        from flask_login import login_user

        login_user(db.session.get(User, 1))
        c = Capacity(W)
        return [[c.week(p, w) for w in W] for p in (1, 2, 3)], c.days(1, W[1]), c


# A holiday, own weekly hours and leave each change only what they should.
assert caps()[0] == [[40, 40, 40]] * 3
RULES = dict(holidays=True, leave=True)
save = lambda c=boss, **kw: c.post(
    '/api/holidays',
    json=dict(
        dict(
            year=2027,
            rules=RULES,
            days=[dict(day='2027-01-12', name='Bayram'), dict(day='2027-01-13', name='Arife', half=True)],
        ),
        **kw,
    ),
)
assert save(ada).status_code in (302, 403) and save().json['success'] and caps()[0] == [[40, 28, 40]] * 3
for bad in (
    dict(days=[dict(day='2026-01-12', name='x')]),
    dict(days=[dict(day='2027-01-12', name=' ')]),
    dict(days=[dict(day='2027-01-12', name='a')] * 2),
    dict(days=[dict(day='oops', name='a')]),
    dict(rules={}),
    dict(days=None),
):
    assert save(**bad).status_code == 400, bad
form = dict(name='Pelin', title='Senior', units=[])
edit = lambda **kw: boss.post('/api/profile/person/2', json=dict(form, **kw))
assert (
    edit(own_limits=['20'] + [''] * 11).json['success']
    and caps()[0][1] == [20, 14, 20]
    and edit().json['success']
    and caps()[0][1][0] == 20
)
for bad in ('20', ['20'], ['abc'] + [''] * 11, ['500'] + [''] * 11):
    assert edit(own_limits=bad).status_code == 400, bad


# Months without own hours follow the system; a week over two months takes each day from its own month.
def feb():
    from flask_login import login_user

    login_user(db.session.get(User, 1))
    c = Capacity([date(2027, 1, 25), date(2027, 2, 1), date(2027, 6, 28)])
    return [c.week(2, w) for w in c.weeks], c.month(2, 2027, 2, 160)


with app.test_request_context():
    assert feb() == ([20, 40, 40], 160)
assert edit(own_limits=[20] + [None] * 5 + [10] + [None] * 5).json['success']
with app.test_request_context():
    assert (
        feb()[0] == [20, 40, 28]
        and limits_text([20, 20, None, 30.5] + [None] * 8) == 'Oca–Şub 20 sa, Nis 30,5 sa'
        and limits_text([24] * 12) == '24 sa'
    )
page = boss.get('/search/person/2').text
assert (
    'Kişisel haftalık kapasite: Oca 20 sa, Tem 10 sa' in page
    and page.count('data-own-limit') == 12
    and 'placeholder="40"' in page
)
assert (
    edit(own_limits=[None] * 12).json['success']
    and caps()[0][1] == [40, 28, 40]
    and edit(own_limits=[20] + [None] * 11).json['success']
)
rows = [
    ('g1', date(2027, 1, 11), date(2027, 1, 12), None),
    ('pelin@x.com', date(2027, 1, 9), date(2027, 1, 18), None),
    ('G1', date(2027, 1, 14), date(2027, 1, 14), 3),
    ('nobody', date(2027, 1, 4), date(2027, 1, 4), None),
]
with app.app_context():
    assert replace_leave(1, rows) == (9, ['nobody'])
    db.session.commit()
weeks, days, cap = caps()
assert weeks == [[40, 17, 40], [20, 0, 16], [40, 28, 40]] and days == [0, 0, 4, 5, 8]
assert (
    cap.away(1, W[1]) == ['İzin', 'İzin', '', 'İzin · 3 sa', '']
    and cap.marks([1, 2, 3])[(2, W[1])] == ('away-full', 'Bütün hafta izinli')
    and (1, W[1]) in cap.marks([1])
    and cap.holidays(W[1]) == ['', 'Bayram', 'Arife (yarım gün)', '', '']
)
assert (
    cap.month(1, 2027, 1, 160) == 149
    and cap.month(2, 2027, 1, 160) == 62
    and cap.month(3, 2027, 1, 160) == 160
    and cap.month(1, 2027, 1, None) is None
)
assert (
    save(rules=dict(holidays=False, leave=False)).json['success']
    and caps()[0] == [[40, 40, 40], [20, 20, 20], [40, 40, 40]]
    and save().json['success']
)
print('PASS: holidays, leave and own weekly hours change the capacity, and each can be switched off.')

# The pages and the booking windows use it.
book = lambda pid, w, h, eid=1: (
    boss.post('/api/booking', json=dict(person_id=pid, engagement_id=eid, week_start=w.isoformat(), hours=h)).json
)
assert book(1, W[1], 20)['success'] and book(2, W[0], 20)['success']
load = boss.get('/api/booking/workload', query_string=dict(person_id=1, engagement_id=2, week=W[1].isoformat())).json[
    'weeks'
][0]
assert load['capacity'] == 17 and load['off'] == 'Bayram · Arife (yarım gün) · 3 gün izin', load
day = boss.get(
    '/api/booking/day-workload', query_string=dict(person_id=1, engagement_id=1, week_start=W[1].isoformat(), day=3)
).json
assert day['capacity'] == 5 and day['off'] == 'İzin · 3 sa'
opened = boss.get('/api/booking/grid-days?week=2027-01-11').json
assert (
    opened['capacities'] == [8, 0, 4, 8, 8]
    and opened['own']['1'] == [0, 0, 4, 5, 8]
    and '3' not in opened['own']
    and opened['off'][1] == 'Bayram'
)
soup = lambda url, c=boss: BeautifulSoup(c.get(url).data, 'html.parser')
for url in ('/merge', '/unit/FS', '/search/person/1', '/search/engagement/1'):
    cell = soup(url).select_one(f'td[data-person-id="1"][data-week="2027-01-11"]')
    assert (
        {'away-part', 'cell-red'} <= set(cell['class'])
        and '3 gün izin' in cell['title']
        and json.loads(cell['data-away'])[0] == 'İzin'
    ), url
page = soup('/availability')
cell = lambda pid, i: page.select(f'[data-team-person-id="{pid}"] .gantt-cell')[i]
assert (
    'away-full' in cell(2, 1)['class']
    and cell(2, 1)['data-scale-cap'] == '0'
    and cell(1, 1)['data-av-over'] == '1'
    and cell(3, 1)['data-scale-cap'] == '28.0'
    and 'data-away' not in cell(3, 1).attrs
    and [h.text for h in page.select('.week-total-cell')] == ['40 sa', '28 sa', '40 sa']
)
assert (
    json.loads(page.select_one('#av-detail-data').text)['caps']['1-1'] == [0, 0, 4, 5, 8]
    and page.select_one('[data-util-person="2"] [data-capacity]')['data-capacity'] == '62.0'
)
for url in (
    '/merge?scale=day',
    '/availability?scale=day',
    '/availability?scale=month',
    '/dashboard',
    '/dashboard?range=all',
    '/admin/settings?capacity_year=2027',
    '/admin/settings?capacity_year=2031',
    '/requests/mine',
):
    assert boss.get(url).status_code in (200, 404), url
head = soup('/dashboard?range=all').text
assert '17' in head
# A full-time person still fits a week that a holiday shortens; hours of that week follow.
found = soup('/search?tab=find&start=2027-01-04&weeks=3&hours=40')
assert '1 kişi her haftaya sığıyor' in ' '.join(found.text.split())
assert boss.post(
    '/api/staffing/assign', json=dict(person_id=3, engagement_id=2, start='2027-01-04', weeks=3, hours=40)
).json['success']
with app.app_context():
    assert [b.hours for b in Booking.query.filter_by(person_id=3).order_by(Booking.week_start)] == [40, 28, 40]
# Spreading leaves holidays and leave empty.
spread = lambda action, pid, w, h, eid=1: (
    boss.post(
        '/api/booking/action',
        json=dict(
            action=action,
            bookings=[
                dict(
                    person_id=pid,
                    engagement_id=eid,
                    week_start=w.isoformat(),
                    expected=dict(hours=h, booking_type='final', note=None),
                )
            ],
        ),
    ).json
)
assert spread('even', 1, W[1], 20)['success']
with app.app_context():
    assert [
        (a.day.day, a.hours)
        for a in DailyAllocation.query.join(Booking).filter(Booking.person_id == 1).order_by(DailyAllocation.day)
    ] == [(13, 6.67), (14, 6.67), (15, 6.66)]
assert spread('sequential', 3, W[1], 28, 2)['success']
with app.app_context():
    assert [
        (a.day.day, a.hours)
        for a in DailyAllocation.query.join(Booking).filter(Booking.person_id == 3).order_by(DailyAllocation.day)
    ] == [(11, 8), (13, 4), (14, 8), (15, 8)]
print(
    'PASS: grids, booking windows, Kişi Bul, assignment, spreading and Utilization follow the capacity of the person.'
)

# The Hub uses the same rules.
with app.app_context():
    db.session.add_all(
        [
            HubGroup(id=1, workspace_id=1, name='Spirit', fields=''),
            HubMember(group_id=1, person_id=1, is_manager=True, roles='preparer'),
            HubMember(group_id=1, person_id=2, roles='preparer'),
        ]
    )
    db.session.commit()
for url in ('/hub/api/group/1/table', '/hub/api/group/1/team'):
    rules = ada.get(url).json['capacity']
    assert set(rules['own']) == {'2'} and (
        url.endswith('team')
        or rules['leave']['1'] == {'2027-01-11': None, '2027-01-12': None, '2027-01-14': 3}
        and rules['off']['2027-01-13'] == ['Arife', 0.5]
    ), rules
load = ada.get('/hub/api/group/1/load?from=2027-01-11&to=2027-01-15').json
assert (
    load['capacity'] == 28 and load['own'] == {'1': 17, '2': 0} and ada.get('/hub/group/1/dashboard').status_code == 200
)
print('PASS: the Hub grids, person picker and dashboard use the same capacity.')


# The leave file of Workday replaces everything; a broken or empty file changes nothing.
def run(text):
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, 'izin.csv')
        open(path, 'w', encoding='utf-8-sig').write(text)
        return app.test_cli_runner().invoke(args=['import-leave', path])


count = lambda: [
    (row.person_id, row.day.day, row.hours)
    for row in PersonLeave.query.order_by(PersonLeave.person_id, PersonLeave.day)
]
with app.app_context():
    before = count()
    for text in (
        'Person;Start;End\n',
        'Person;Start\nG1;2027-01-04\n',
        'Person;Start;End\nG1;2027-01-05;2027-01-04\n',
        'Person;Start;End\nG1;05.01.2027;06.01.2027\n',
        'Person;Start;End;Hours\nG1;2027-01-05;2027-01-05;40\n',
    ):
        assert run(text).exit_code == 1 and count() == before, text
    done = run(
        'Person,Start,End,Hours\nG1,2027-01-04,2027-01-04,\nG1,2027-01-05,2027-01-05,2.5\nkim,2027-01-05,2027-01-05,\n'
    )
    assert (
        done.exit_code == 0
        and '2 izin günü' in done.output
        and 'kişi: 1' in done.output
        and count() == [(1, 4, None), (1, 5, 2.5)]
    ), done.output
assert boss.delete('/api/person/1').json['success']
with app.app_context():
    assert count() == []
days = suggested_holidays(2027)
assert (
    days[date(2027, 3, 8)] == ('Ramazan Bayramı arifesi', True)
    and days[date(2027, 5, 19)][1] is False
    and len(suggested_holidays(2031)) == 8
)
print('PASS: the leave file replaces all leave, bad files change nothing, and holidays can be suggested.')
