"""Run with DATABASE_URL=sqlite:// from the project root."""

import os
import re
import sqlite3
import tempfile
from bs4 import BeautifulSoup
from werkzeug.security import generate_password_hash
import backup
import security
from app import app
from database import db
from models import Workspace, User, Person, Title, Unit, Engagement

app.testing = True
with app.app_context():
    db.create_all()
    db.session.add_all(
        [
            Workspace(id=1, name='T', code='AAAA1111'),
            Workspace(id=2, name='B', code='BBBB2222'),
            Unit(id=1, workspace_id=1, short_name='FS', long_name='F'),
            Title(id=1, workspace_id=1, name='Manager'),
            Person(id=1, workspace_id=1, name='<img src=x onerror=alert(1)>', title='Manager'),
            Engagement(id=1, workspace_id=1, name='</script><b>Audit', category='FS'),
        ]
        + [
            User(username=r, password=generate_password_hash('test-only'), display_name=r, role=r, workspace_id=1)
            for r in ('admin', 'user')
        ]
    )
    db.session.commit()


def sign_in(name, password='test-only', c=None):
    c = c or app.test_client()
    return c, c.post('/login', data=dict(username=name, password=password))


admin, user = sign_in('admin')[0], sign_in('user')[0]

# ---- requests of other sites, cookies and headers
data = dict(limits=[40] * 12)
for headers, status in (
    ({'Sec-Fetch-Site': 'cross-site'}, 403),
    ({'Sec-Fetch-Site': 'same-site'}, 403),
    ({'Origin': 'https://kotu.example'}, 403),
    ({'Origin': 'null'}, 403),
    ({'Sec-Fetch-Site': 'same-origin', 'Origin': 'http://localhost'}, 200),
    ({'Origin': 'http://localhost'}, 200),
    ({}, 200),
):
    assert (
        admin.post(
            '/api/features', json=dict(on=['skills', 'warnings', 'drafts', 'task_report']), headers=headers
        ).status_code
        == status
    ), headers
assert (
    app.test_client()
    .post('/login', data=dict(username='admin', password='test-only'), headers={'Sec-Fetch-Site': 'cross-site'})
    .status_code
    == 403
    and admin.get('/merge', headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 200
)
cookies = sign_in('user')[1].headers.getlist('Set-Cookie')
assert len(cookies) == 2 and all('SameSite=Lax' in c and 'HttpOnly' in c for c in cookies)
page = admin.get('/merge')
assert (
    page.headers['X-Content-Type-Options'] == 'nosniff'
    and "frame-ancestors 'self'" in page.headers['Content-Security-Policy']
    and 'Cookie' in page.vary
    and page.headers['Cache-Control'] == 'private'
)
print('PASS: writes from other sites are refused; cookies and pages carry the protective settings.')

# ---- every address, without an account and as a plain user
open_, reads = {'login', 'register', 'static'}, {'POST', 'DELETE', 'PUT', 'PATCH'}
allowed = {'hub.', 'space.'}  # Groups have their own roles, checked in test_hub.py and test_space.py.
own = {'security.change_password', 'export_planner_excel'}  # Their own password, and a file of what they see.
seen = 0
for rule in app.url_map.iter_rules():
    path = re.sub(
        r'<(?:(int|path):)?(\w+)>', lambda m: '1' if m[1] == 'int' else 'people' if m[2] == 'kind' else 'FS', rule.rule
    )
    if rule.endpoint in open_:
        continue
    for method in rule.methods - {'HEAD', 'OPTIONS'}:
        r = app.test_client().open(path, method=method, json={} if method in reads else None)
        seen += 1
        assert r.status_code in (302, 401, 403, 404) and (r.status_code != 302 or '/login' in r.headers['Location']), (
            method,
            path,
            r.status_code,
        )
        if method in reads and rule.endpoint not in own and not any(rule.endpoint.startswith(a) for a in allowed):
            r = user.open(path, method=method, json={})
            assert r.status_code in (302, 403, 404), (method, path, r.status_code)
assert seen > 100
for path in (
    '/merge',
    '/availability',
    '/admin/settings',
    '/manage/people',
    '/search/person/1',
    '/search?tab=find',
    '/warnings',
    '/supply',
    '/history',
):
    text = admin.get(path).get_data(as_text=True)
    assert '<img src=x' not in text and '</script><b>' not in text, path
print(
    'PASS: no address works without an account, a plain user can write nothing in the plan, and names are never run as code.'
)

# ---- passwords
assert 'Çok fazla' not in sign_in('admin', 'yanlis')[1].text
for _ in range(security.TRIES):
    last = sign_in('user', 'yanlis')[1]
assert (
    last.status_code == 200
    and sign_in('user')[1].status_code == 429
    and 'Çok fazla yanlış' in sign_in('USER')[1].text
    and sign_in('admin')[1].status_code == 302
)  # Another account still gets in.
clock = security.time.monotonic
security.time.monotonic = lambda: clock() + security.WINDOW + 1
assert sign_in('user')[1].status_code == 302
security.time.monotonic = clock
security._wrong.clear()
other, change = (
    sign_in('user')[0],
    lambda c, old, new, status=200: (
        lambda r: (
            r.json,
            r.status_code == status or (_ for _ in ()).throw(AssertionError((new, r.status_code, r.json))),
        )[0]
    )(c.post('/api/password', json=dict(old=old, new=new))),
)
for new in ('kisa', 'aaaaaaaaaa', 'test-only', 'x' * 201, 7, None):
    change(user, 'test-only', new, 400)
assert (
    'yanlış' in change(user, 'bilmiyorum', 'yepyeni-sifre', 400)['error']
    and user.post('/api/password', json=[1]).status_code == 400
)
change(user, 'test-only', 'yepyeni-sifre')
assert (
    user.get('/merge').status_code == 200
    and '/login' in other.get('/merge').headers['Location']
    and sign_in('user')[1].status_code == 200
    and sign_in('user', 'yepyeni-sifre')[1].status_code == 302
)
join = lambda **kw: app.test_client().post(
    '/register',
    data=dict(
        dict(username='yeni', password='uzun-sifre1', display_name='Y', action='join', workspace_code='AAAA1111'), **kw
    ),
)
assert (
    'en az 8' in join(password='kisa1').text
    and 'kolay tahmin' in join(password='yenikisi1', username='yenikisi1').text
    and join(username='yeni2').status_code == 302
)
security._wrong.clear()
assert [join(workspace_code='YOK').status_code for _ in range(security.TRIES + 1)][
    -1
] == 429 and join().status_code == 429
security._wrong.clear()
run = app.test_cli_runner()
assert (
    run.invoke(args=['reset-password', 'user', '--password', 'baska-sifre']).exit_code == 0
    and '/login' in user.get('/merge').headers['Location']
    and run.invoke(args=['reset-password', 'yok', '--password', 'baska-sifre']).exit_code == 1
)
print('PASS: guessing is slowed down, weak passwords are refused, and a new password signs out the other browsers.')

# ---- the signing key survives a restart
with tempfile.TemporaryDirectory() as folder:
    kept = os.environ.pop('SECRET_KEY', None)
    key = security.signing_key(folder)
    assert len(key) == 64 and security.signing_key(folder) == key and os.listdir(folder) == ['secret_key']
    os.environ['SECRET_KEY'] = 'sunucudan'
    assert security.signing_key(folder) == 'sunucudan'
    del os.environ['SECRET_KEY']
    if kept:
        os.environ['SECRET_KEY'] = kept
    # ---- daily copies
    source, target = os.path.join(folder, 'plan.db'), os.path.join(folder, 'yedekler')
    live = sqlite3.connect(source)
    live.execute('create table t (a)')
    live.execute('insert into t values (1)')
    live.commit()
    os.mkdir(target)
    open(os.path.join(target, 'benim-yedegim.db'), 'w').close()
    for day in range(1, 21):
        backup.back_up(source, f'2027-01-{day:02}')
    names = sorted(os.listdir(target))
    assert len(names) == 15 and names[0] == 'benim-yedegim.db' and names[1] == 'gunluk-2027-01-07.db'
    read = lambda: [
        (c.execute('select count(*) from t').fetchone()[0], c.close())[0]
        for c in [sqlite3.connect(os.path.join(target, 'gunluk-2027-01-20.db'))]
    ][0]
    live.execute('insert into t values (2)')
    live.commit()
    backup.back_up(source, '2027-01-20')
    assert read() == 1
    backup.back_up(source, '2027-01-20', again=True)
    assert read() == 2
    live.close()
    try:
        backup.copy_database(os.path.join(folder, 'secret_key'), os.path.join(target, 'bozuk.db'))
        raise SystemExit('a broken file was copied')
    except sqlite3.DatabaseError:
        pass
    assert not [n for n in os.listdir(target) if 'yarim' in n or 'bozuk' in n]
assert (
    backup.database_file(app) is None
    and backup.keep_copies(app) is None
    and 'backup-note' not in admin.get('/admin/settings').text
)
print('PASS: the key is made once, copies are made once a day, and only the oldest daily ones are removed.')

# ---- static files are kept for good under the mark of their content
doc = BeautifulSoup(admin.get('/merge').text, 'html.parser')
address = doc.select_one('script[src*="main.js"]')['src']
assert re.search(r'main\.js\?v=[0-9a-f]{10}$', address)
hit = lambda url: admin.get(url).headers['Cache-Control']
assert (
    'immutable' in hit(address)
    and 'immutable' not in hit('/static/js/main.js')
    and 'immutable' not in hit('/static/js/main.js?v=eski')
)
assert admin.get('/api/quick-search?q=a').headers['X-App-Version'] == doc.html['data-version'] and all(
    '?v=' in tag.get('src', tag.get('href')) for tag in doc.select('script[src], link[rel=stylesheet]')
)
print('PASS: files change their address with their content, and open pages can tell that the app was updated.')
