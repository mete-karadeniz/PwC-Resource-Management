"""The notice of a test server: nothing opens before it is accepted, and every account's acceptance is kept."""

import os

os.environ.setdefault('DATABASE_URL', 'sqlite://')
os.environ['DEMO_NOTICE'] = '1'

from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import User, Workspace  # noqa: E402
from notice import COOKIE, TEXTS, VERSION, NoticeSeen, own_address  # noqa: E402
from schema import init_planner_schema  # noqa: E402

BOTH = {'terms': '1', 'informed': '1'}

with app.app_context():
    init_planner_schema()
    ws = Workspace(name='Deneme', code='NOTICE01')
    db.session.add(ws)
    db.session.flush()
    for name, role in (('yonetici', 'admin'), ('uye', 'user')):
        db.session.add(
            User(
                username=name,
                password=generate_password_hash('deneme-sifre-1'),
                display_name=name,
                role=role,
                workspace_id=ws.id,
            )
        )
    db.session.commit()
    member = User.query.filter_by(username='uye').first().id

visitor = app.test_client()
for path in ('/', '/login', '/register', '/dashboard', '/g/1/merge'):
    answer = visitor.get(path)
    assert answer.status_code == 302 and answer.location == '/uyari', path
assert visitor.post('/login', data={'username': 'uye', 'password': 'deneme-sifre-1'}).status_code == 403
assert visitor.get('/api/whatever').status_code == 403
assert visitor.get('/static/css/legal.css').status_code == 200
page = visitor.get('/uyari').get_data(as_text=True)
assert 'test sunucusudur' in page and ' checked' not in page
for name in TEXTS:
    assert visitor.get(f'/yasal/{name}').status_code == 200
assert visitor.get('/yasal/baska').status_code == 404
print('PASS: nothing but the notice, the legal texts and the styles opens before it is accepted.')

for part in ({}, {'terms': '1'}, {'informed': '1'}):
    answer = visitor.post('/uyari', data=part)
    assert answer.status_code == 400 and visitor.get_cookie(COOKIE) is None
visitor.get('/login?next=%2Fdashboard')
answer = visitor.post('/uyari', data=BOTH)
assert answer.status_code == 302 and answer.location == '/login?next=%2Fdashboard'
assert visitor.get_cookie(COOKIE).value == VERSION and visitor.get('/login').status_code == 200
for bad in ('//evil.example', 'https://evil.example', '/\\evil.example', 'javascript:alert(1)', ''):
    assert own_address(bad) == '/'
print('PASS: both boxes are needed, and the visitor goes on to the page that was asked for, never to another site.')

assert visitor.post('/login', data={'username': 'uye', 'password': 'deneme-sifre-1'}).status_code == 302
for _ in range(3):
    visitor.get('/availability')
with app.app_context():
    assert [(seen.user_id, seen.version) for seen in NoticeSeen.query] == [(member, VERSION)]
visitor.set_cookie(COOKIE, '2000-01-01')
assert visitor.get('/availability').location == '/uyari'
print('PASS: the acceptance of an account is kept once per sign-in, and a new version of the texts asks again.')

admin = app.test_client()
admin.post('/uyari', data=BOTH)
admin.post('/login', data={'username': 'yonetici', 'password': 'deneme-sifre-1'})
assert admin.delete(f'/api/user/{member}').get_json()['success']
with app.app_context():
    assert NoticeSeen.query.filter_by(user_id=member).count() == 0
print('PASS: deleting an account deletes its acceptance.')
