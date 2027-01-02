"""The list of sign-ins and changes: what is written down, who may see it, and that refused changes leave no entry."""

import os
from datetime import datetime, timedelta

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from werkzeug.security import generate_password_hash  # noqa: E402

from activity import EVENTS, KEPT_DAYS, Activity  # noqa: E402
from app import app  # noqa: E402
from database import db  # noqa: E402
from models import Person, Unit, User, Workspace  # noqa: E402
from schema import init_planner_schema  # noqa: E402

WORD = 'deneme-sifre-1'
with app.app_context():
    init_planner_schema()
    for wid in (1, 2):
        db.session.add(Workspace(id=wid, name=f'W{wid}', code=f'KODKOD0{wid}'))
    db.session.flush()
    for uid, name, role, wid in ((1, 'patron', 'admin', 1), (2, 'uye', 'user', 1), (3, 'res', 'resourcer', 1), (4, 'b', 'admin', 2)):
        db.session.add(
            User(id=uid, username=name, password=generate_password_hash(WORD), display_name=name.title(), role=role, workspace_id=wid)
        )
    db.session.add_all([Unit(id=1, workspace_id=1, short_name='FS', long_name='F'), Person(id=1, workspace_id=1, name='Ada', title='x')])
    db.session.add(Activity(workspace_id=1, user_name='x', kind='giris', text='ÇOK ESKİ', at=datetime.utcnow() - timedelta(days=KEPT_DAYS + 1)))
    db.session.commit()


def texts(wid=1):
    with app.app_context():
        return [f'{a.user_name}: {a.text}' for a in Activity.query.filter_by(workspace_id=wid).order_by(Activity.id)]


def client(name, password=WORD):
    c = app.test_client()
    c.post('/login', data={'username': name, 'password': password}).close()
    return c


assert set(EVENTS) <= set(app.view_functions), set(EVENTS) - set(app.view_functions)
client('uye', 'yanlis-sifre')
client('yok-boyle', 'yanlis-sifre')
boss, member, other = client('patron'), client('uye'), client('b')
assert texts() == ['Uye: Yanlış şifre denemesi', 'Patron: Giriş yaptı', 'Uye: Giriş yaptı'], texts()
assert texts(2) == ['B: Giriş yaptı']
print('PASS: sign-ins and wrong passwords are written down per workspace, and entries that are too old go.')

start = len(texts())
post = lambda c, path, **body: c.post(path, json=body)
assert post(member, '/api/user/2/role', role='admin').status_code == 403
assert post(boss, '/api/user/2/role', role='kral').status_code == 400 and post(boss, '/api/user/4/role', role='user').status_code == 404
assert post(boss, '/api/unit', short_name='FS', long_name='F').status_code == 400
assert boss.post('/api/user/2/role', data=b'{bozuk', content_type='application/json').status_code == 400
assert len(texts()) == start, texts()[start:]
post(boss, '/api/user/2/role', role='planner')
post(boss, '/api/user/2/person', person_id=1)
post(boss, '/api/user/2/person', person_id=None)
post(boss, '/api/settings/app-name', name='Masa')
post(boss, '/api/unit', short_name='TR', long_name='T')
boss.post('/api/unit/1/toggle')
boss.delete('/api/unit/1')
post(boss, '/api/features', on=['skills', 'drafts', 'task_report'])
post(boss, '/api/password', old=WORD, new='baska-sifre-2')
boss.delete('/api/user/2')
boss.get('/logout')
found = [text.split(': ', 1)[1] for text in texts()[start:]]
assert found == [
    'Uye (@uye): User → Planner',
    'Uye (@uye) “Ada” kişisine bağlandı',
    'Uye (@uye) hesabının kişi bağı kaldırıldı',
    'Menüdeki ad: Masa',
    'Ünite eklendi: TR',
    'Ünite kapatıldı: FS',
    'Ünite silindi: FS',
    'Kapalı ek özellikler: Erken uyarı',
    'Kendi şifresini değiştirdi',
    'Hesap silindi: Uye (@uye)',
    'Çıkış yaptı',
], found
with app.app_context():
    assert Activity.query.filter_by(user_id=2).count() == 0 and 'Uye: Giriş yaptı' in texts()
print('PASS: a change says what was and what is; a refused or broken request leaves nothing.')

boss = client('patron', 'baska-sifre-2')
page = boss.get('/history/accounts').text
assert 'User → Planner' in page and 'Giriş, hesap ve ayarlar' in boss.get('/history').text
only = boss.get('/history/accounts?kind=hesap').text
assert 'User → Planner' in only and 'Menüdeki ad: Masa' not in only
assert 'Masa' not in other.get('/history/accounts').text
res = client('res')
assert res.get('/history/accounts').status_code == 302 and 'Giriş, hesap ve ayarlar' not in res.get('/history').text
print('PASS: only admins see the list, and only that of their own workspace.')
