"""The page of the person who runs the server: who gets in, from where, and what deleting does. Also packed answers."""

import gzip
import os
import tempfile

folder = tempfile.mkdtemp(prefix='planner-panel-')
os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(folder, 'panel.db').replace('\\', '/')

from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import Person, User, Workspace  # noqa: E402

app.instance_path = folder
from owner_panel import PORT, panel  # noqa: E402
from schema import init_planner_schema  # noqa: E402

HERE, WORD = f'http://127.0.0.1:{PORT}', 'deneme-sifre-1'
with app.app_context():
    init_planner_schema()
    for wid, name in ((1, 'Benim'), (2, 'Öteki'), (3, 'Üçüncü')):
        db.session.add(Workspace(id=wid, name=name, code=f'W{wid}'))
        db.session.flush()
        db.session.add(
            User(
                id=wid,
                username=f'admin{wid}',
                password=generate_password_hash(WORD),
                display_name=f'Yönetici {wid}',
                role='admin',
                workspace_id=wid,
            )
        )
        db.session.add(Person(workspace_id=wid, name=f'GİZLİKİŞİ{wid}', title='x'))
    db.session.commit()


def choose(name):
    with open(os.path.join(folder, 'panel_hesabi.txt'), 'w', encoding='utf-8') as file:
        file.write(name + '\n')


def enter(name, password=WORD):
    c = panel.test_client()
    return c, c.post('/giris', data=dict(username=name, password=password), base_url=HERE)


c = panel.test_client()
assert 'panel_hesabi.txt' in c.get('/giris', base_url=HERE).text and enter('admin1')[1].status_code == 200
choose('admin1')
for path in ('/', '/workspace/2'):
    assert c.get(path, base_url=HERE).location == '/giris'
assert c.post('/workspace/2/sil', data={'name': 'Öteki'}, base_url=HERE).location == '/giris'
for name, password in (('admin2', WORD), ('admin1', 'yanlis-sifre')):
    assert enter(name, password)[1].status_code == 200
me, answer = enter('admin1')
assert answer.location == '/' and 'Öteki' in me.get('/', base_url=HERE).text
print('PASS: only the chosen account gets in; an admin of another workspace does not.')

for host in ('http://rmtest.com.tr', 'http://evil.example:8003', 'http://127.0.0.1:8001'):
    assert me.get('/giris', base_url=host).status_code == 403, host
assert (
    me.post('/workspace/2/sil', data={'name': 'Öteki'}, base_url=HERE, headers={'Origin': 'https://evil.example'}).status_code
    == 403
)
assert me.get('/workspace/2/sil', base_url=HERE).status_code == 405
assert not {rule.rule for rule in app.url_map.iter_rules()} & {'/giris', '/cikis', '/workspace/<int:number>/sil'}
print('PASS: other addresses and other sites are refused, and the public site has no such page.')

page = me.get('/workspace/2', base_url=HERE).text
assert 'admin2' in page and 'GİZLİKİŞİ' not in page + me.get('/', base_url=HERE).text
assert me.get('/workspace/99', base_url=HERE).status_code == 404
me.post('/workspace/2/sil', data={'name': 'baska'}, base_url=HERE)
me.post('/workspace/1/sil', data={'name': 'Benim'}, base_url=HERE)
with app.app_context():
    assert Workspace.query.count() == 3
me.post('/workspace/2/sil', data={'name': 'Öteki'}, base_url=HERE)
with app.app_context():
    assert {ws.id for ws in Workspace.query} == {1, 3} and User.query.count() == 2
assert os.listdir(os.path.join(folder, 'yedekler'))
print('PASS: it shows accounts and numbers, no plans; deleting needs the name, makes a copy first and spares the own one.')

with app.app_context():
    db.session.get(User, 1).password = generate_password_hash('baska-sifre-2')
    db.session.commit()
assert me.get('/', base_url=HERE).location == '/giris'
codes = [enter('admin1', 'yanlis-sifre')[1].status_code for _ in range(9)]
assert codes[-1] == 429, codes
print('PASS: a new password ends the session, and guessing is stopped.')

c = app.test_client()
c.post('/login', data={'username': 'admin3', 'password': WORD})
plain, packed = c.get('/merge'), c.get('/merge', headers={'Accept-Encoding': 'gzip, br'})
assert 'Content-Encoding' not in plain.headers and packed.headers['Content-Encoding'] == 'gzip'
assert int(packed.headers['Content-Length']) == len(packed.data) < len(plain.data) / 2
assert '</html>' in gzip.decompress(packed.data).decode() and 'Accept-Encoding' in packed.vary and 'Cookie' in packed.vary
print('PASS: large pages travel packed for browsers that can read that.')
with app.app_context():
    db.session.remove()
    db.engine.dispose()
