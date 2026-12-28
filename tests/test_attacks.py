"""Run with DATABASE_URL=sqlite:// from the project root. Tries what an attacker would: broken input on every address,
records of another workspace, a deleted account's number, a copied cookie."""

import contextlib
import io
import logging
import random
import re
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

import pages.account as account
import security
from app import app
from database import db
from models import (
    BookingAudit,
    Engagement,
    HubGroup,
    HubNote,
    HubTask,
    Person,
    Scenario,
    Skill,
    StaffingDemand,
    Title,
    Unit,
    User,
    Workspace,
)
from schema import seed_data

app.config['PROPAGATE_EXCEPTIONS'] = False
logging.disable(logging.CRITICAL)
SECRET = 'GIZLI'
monday = date.today() - timedelta(days=date.today().weekday())

# ---- the example comes only into a database without accounts, with a password nobody knows
with app.app_context():
    db.create_all()
    shown = io.StringIO()
    with contextlib.redirect_stdout(shown):
        seed_data()
    first = re.search(r'şifre: (\S+)', shown.getvalue())[1]
    enter = lambda c, name, word: c.post('/login', data=dict(username=name, password=word)).status_code
    assert enter(app.test_client(), 'admin', 'admin') == 200 and enter(app.test_client(), 'admin', first) == 302
    User.query.filter_by(username='admin').update({'username': 'baska'})
    db.session.commit()
    seed_data()
    assert User.query.count() == 1 and Workspace.query.count() == 1
    db.session.remove()
    db.drop_all()
    db.create_all()
print('PASS: the first password is random, and a missing admin account is never made again.')

with app.app_context():
    rows = []
    for ws in (1, 2):
        rows += [
            Workspace(id=ws, name=f'{SECRET}{ws}', code=f'AAAA111{ws}'),
            Unit(id=ws, workspace_id=ws, short_name=f'U{ws}', long_name=f'{SECRET}{ws}'),
            Title(id=ws, workspace_id=ws, name='Manager'),
            Skill(id=ws, workspace_id=ws, name=f'{SECRET}{ws}'),
            Person(id=ws, workspace_id=ws, name=f'{SECRET}{ws}', title='Manager'),
            Engagement(id=ws, workspace_id=ws, name=f'{SECRET}{ws}', category=f'U{ws}'),
            User(
                id=ws,
                username=f'admin{ws}',
                password=generate_password_hash('test-only'),
                display_name='A',
                role='admin',
                workspace_id=ws,
                person_id=ws,
            ),
            HubGroup(id=ws, workspace_id=ws, name=f'{SECRET}{ws}', color='#112233', kind='tasks'),
            HubTask(id=ws, group_id=ws, engagement_id=ws, name=f'{SECRET}{ws}', budget=1),
            Scenario(id=ws, workspace_id=ws, user_id=ws, name=f'{SECRET}{ws}'),
            StaffingDemand(
                id=ws,
                workspace_id=ws,
                engagement_id=ws,
                hours=8,
                first_week=monday,
                last_week=monday,
                requested_by=ws,
            ),
        ]
    db.session.add_all(rows)
    db.session.commit()


def client(name, word='test-only'):
    c = app.test_client()
    assert enter(c, name, word) == 302, name
    return c


one, two = client('admin1'), client('admin2')


def address(rule, number):
    named = {'kind': 'people', 'action': 'reject', 'side': 'plan'}
    return re.sub(
        r'<(?:(int|path):)?(\w+)>', lambda m: number if m[1] == 'int' else named.get(m[2], 'person'), rule.rule
    )


def everything():
    """Every row that belongs to the first workspace, as text."""
    with app.app_context():
        return {
            table.name: [
                tuple(row)
                for row in db.session.execute(table.select().order_by(*table.primary_key))
                if table.name not in ('signed_out', 'booking_audit')
            ]
            for table in db.metadata.sorted_tables
        }


# ---- records of another workspace: not shown, not changed
before, tried = everything(), 0
for rule in app.url_map.iter_rules():
    if '<int' not in rule.rule:
        continue
    for prefix in ('', '/g/1', '/s/1'):
        for method in rule.methods & {'GET', 'POST', 'DELETE'}:
            r = two.open(prefix + address(rule, '1'), method=method, json={} if method == 'POST' else None)
            tried += 1
            assert r.status_code in (302, 400, 403, 404, 409) and f'{SECRET}1' not in r.text, (
                method,
                prefix + rule.rule,
                r.status_code,
            )
assert everything() == before and tried > 100
for path in ('/api/quick-search?q=gizli', '/search?q=gizli', '/hub/api/people', '/hub/', '/merge', '/availability'):
    assert f'{SECRET}1' not in two.get(path).text, path
print('PASS: an admin of another workspace can neither see nor change a single record.')

# ---- the addresses of admins, tried with every other role
OF_ADMINS = '/admin /manage /api/user /api/settings /api/unit /api/title /api/person /api/profile /api/holidays'.split()
OF_ADMINS += '/api/monthly /api/weekly /api/order /api/features /api/skill /api/warning /api/booking-import'.split()
with app.app_context():
    word = generate_password_hash('test-only')
    db.session.add_all(
        [
            User(id=i, username=r, password=word, display_name=r, role=r, workspace_id=1)
            for i, r in ((10, 'resourcer'), (11, 'planner'), (12, 'user'))
        ]
    )
    db.session.commit()
tried = 0
for name in ('resourcer', 'planner', 'user'):
    c = client(name)
    before = everything()
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith(tuple(OF_ADMINS)) and rule.endpoint not in ('add_engagement', 'delete_engagement'):
            continue
        for method in rule.methods & {'GET', 'POST', 'DELETE'}:
            r = c.open(address(rule, '1'), method=method, json={'role': 'admin'} if method == 'POST' else None)
            tried += 1
            assert r.status_code in (302, 403), (name, method, rule.rule, r.status_code)
    assert everything() == before
assert tried > 90
print('PASS: resourcers, planners and users are refused on every address of admins.')

# ---- broken input on every address: an answer, never a crash
KEYS = (
    'name data limits role person_id pairs ids short_name long_name week_start week_end icon color year month hours '
    'days rules action bookings rows kind engagement_id weeks start people_count target_first person_ids items old new '
    'token source target source_id target_id skills planner_ids sub_ids status_id text cells scale measure sections '
    'page mode view budget end tags unit priority first last targets original status units title week on'
).split()
VALUES = [None, 5, -1, 10**30, 1.5, 'x', [], [1], {}, True, [None], [{}], 'x' * 3000]
random.seed(1)
bodies = [None, [], 5, 'x', {}] + [dict.fromkeys(KEYS, v) for v in VALUES]
bodies += [{k: random.choice([*VALUES, monday.isoformat(), '1', 'U1']) for k in KEYS} for _ in range(8)]
ASK = [*KEYS, *'capacity_year q tab people types months from to user person sub range day display engagement'.split()]
for rule in app.url_map.iter_rules():
    if rule.endpoint in ('static', 'logout', 'delete_user', 'change_user_role', 'security.change_password'):
        continue
    if rule.endpoint in ('hub.delete_group', 'delete_person', 'delete_engagement'):
        continue
    paths = {address(rule, '1'), address(rule, '9' * 25)}
    for path in paths:
        if 'GET' in rule.methods:
            for value in ('', '-1', '9' * 30, 'nan', '%00'):
                r = one.get(path + '?' + '&'.join(f'{k}={value}' for k in ASK if value))
                assert r.status_code < 500, (path, value)
        for body in bodies if 'POST' in rule.methods else ():
            r = one.post(path, json=body)
            assert r.status_code < 500, (path, str(body)[:80])
        if 'DELETE' in rule.methods and '999' in path:
            assert one.delete(path).status_code < 500, path
        if 'POST' in rule.methods:
            assert one.post(path, data=b'{bozuk', content_type='application/json').status_code < 500, path
post = lambda path, status, **body: (lambda r: (r, r.status_code == status or 1 / 0)[0])(one.post(path, json=body))
for bad in (
    dict(short_name='A' * 21, long_name='A'),
    dict(short_name='A', long_name='A', color='red;background:url(//x)'),
    dict(short_name='A', long_name='A', icon='x" onclick="y'),
):
    post('/api/unit', 400, **bad)
post('/api/unit', 200, short_name='Yeni', long_name='Yeni birim', icon='fas fa-star', color='#112233', workspace_id=2)
with app.app_context():
    assert Unit.query.filter_by(short_name='Yeni').one().workspace_id == 1
post('/api/settings/week-range', 400, week_start='2026-01-05', week_end='2199-01-05')
post('/api/settings/week-range', 400, week_start='2027-01-04', week_end='2026-01-05')
post('/api/settings/week-range', 200, week_start='2026-12-28', week_end='2027-06-28')
post('/api/settings/week-range', 200, week_end='2027-07-05')
print('PASS: broken input gets a plain answer on every address, and settings only take values that make sense.')

# ---- the number of a deleted account is used again, what it owned is not
join = lambda name, **more: (
    lambda c: (
        c,
        c.post(
            '/register',
            data=dict(
                username=name,
                password='uzun-sifre1',
                display_name=name,
                action='join',
                workspace_code='AAAA1111',
                **more,
            ),
        ),
    )
)(app.test_client())
old, r = join('eski')
assert r.status_code == 302
with app.app_context():
    uid = User.query.filter_by(username='eski').one().id
    db.session.add_all(
        [
            StaffingDemand(
                id=50,
                workspace_id=1,
                engagement_id=1,
                hours=8,
                first_week=monday,
                last_week=monday,
                requested_by=uid,
            ),
            Scenario(id=50, workspace_id=1, user_id=uid, name='Eski senaryo'),
            HubNote(id=50, task_id=1, text='n', user_id=uid, author='eski'),
            BookingAudit(id=9999, workspace_id=1, batch='b', user_id=uid, user_name='eski', action='x'),
        ]
    )
    db.session.commit()
assert one.delete(f'/api/user/{uid}').status_code == 200 and '/login' in old.get('/merge').headers['Location']
new, r = join('yeni')
with app.app_context():
    assert User.query.filter_by(username='yeni').one().id == uid
    assert db.session.get(StaffingDemand, 50).requested_by is None and db.session.get(Scenario, 50).user_id == 0
    assert db.session.get(HubNote, 50).user_id is None and db.session.get(HubNote, 50).author == 'eski'
    assert db.session.get(BookingAudit, 9999).user_id is None
assert '/login' in old.get('/merge').headers['Location']
print('PASS: a new account inherits nothing from a deleted one with the same number.')

# ---- names at sign-up
for name, more in (
    ('ADMIN1', {}),
    ('u' * 101, {}),
    ('a\u202eb', {}),
    ('uzun', dict(email='e' * 201)),
):
    assert join(name, **more)[1].status_code == 200, name
start = lambda: app.test_client().post(
    '/register',
    data=dict(username='kurucu', password='uzun-sifre1', display_name='K', action='create', workspace_name='W'),
)
account.NEW_WORKSPACES = app.jinja_env.globals['new_workspaces'] = False
page = app.test_client().get('/register').text
assert start().status_code == 403 and 'value="join"' in page and "switchWsTab('create'" not in page
account.NEW_WORKSPACES = app.jinja_env.globals['new_workspaces'] = True
assert start().status_code == 302 and "switchWsTab('create'" in app.test_client().get('/register').text
security._wrong.clear()
app.test_client().post('/login', data=dict(username='u' * 5000, password='x'))
assert not security._wrong  # Long names are not kept in memory.
print('PASS: look-alike, endless and invisible names are refused, and opening workspaces can be switched off.')

# ---- a copied cookie
cookie = lambda c: {k: c.get_cookie(k).value for k in ('session', 'remember_token')}


def copied(values):
    c = app.test_client()
    for key, value in values.items():
        c.set_cookie(key, value)
    return c.get('/merge').status_code == 200


mine = client('admin1')
stolen = cookie(mine)
assert copied(stolen) and copied({'remember_token': stolen['remember_token']})
mine.get('/logout', headers={'Sec-Fetch-Site': 'cross-site'})
assert copied(stolen)  # Another site cannot sign anyone out,
other = cookie(client('admin1'))
assert mine.get('/logout').status_code == 302
assert not copied(stolen) and not copied({'remember_token': stolen['remember_token']})
assert copied(other)  # and signing out here leaves the other browser alone.
now = security.time.time
security.time.time = lambda: now() + (security.SESSION_DAYS + 1) * 86400
assert not copied({'remember_token': other['remember_token']})
security.time.time = now
assert copied(other)
print('PASS: a copied cookie dies with signing out and after two weeks.')

# ---- on a server
app.config['SESSION_COOKIE_SECURE'] = True
with app.app_context():
    db.session.add(
        User(username='kolay', password=generate_password_hash('kolay'), display_name='K', workspace_id=1, role='user')
    )
    db.session.commit()
r = app.test_client().post('/login', data=dict(username='kolay', password='kolay'))
assert r.status_code == 200 and 'Sunucuda bu şifreyle girilemez' in r.text
assert 'max-age' in r.headers['Strict-Transport-Security']
app.config['SESSION_COOKIE_SECURE'] = False
assert enter(app.test_client(), 'kolay', 'kolay') == 302
print('PASS: with HTTPS an account whose password is its name cannot get in.')
