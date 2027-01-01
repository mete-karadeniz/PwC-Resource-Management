"""A workspace of one's own: opening one, its limits, and the name shown in the menu."""

import os

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import User, Workspace  # noqa: E402
from pages import account  # noqa: E402
from schema import init_planner_schema  # noqa: E402

with app.app_context():
    init_planner_schema()


def register(name, address='10.0.0.1', **more):
    c = app.test_client()
    data = dict(username=name, password='deneme-sifre-1', display_name=name, action='create', workspace_name=f'Alan {name}')
    return c, c.post('/register', data=data | more, environ_base={'REMOTE_ADDR': address})


first, answer = register('ilk')
second, other = register('ikinci')
assert answer.status_code == other.status_code == 302
with app.app_context():
    assert {u.role for u in User.query} == {'admin'} and len({u.workspace_id for u in User.query}) == 2
for path in ('/merge', '/availability', '/dashboard', '/admin/settings', '/manage/people', '/manage/engagements', '/search',
             '/supply', '/warnings', '/scenarios', '/history', '/demands', '/requests', '/hub/'):
    assert first.get(path, follow_redirects=True).status_code == 200, path
print('PASS: anyone can open a workspace, is its admin, and every page opens while it is still empty.')

name = lambda c: c.get('/admin/settings').text.split('class="app-name"')[1].split('</span>')[0].split('>', 1)[1].strip()
save = lambda c, value: c.post('/api/settings/app-name', json={'name': value})
assert name(first) == name(second) == 'RP Tool'
assert save(first, '  Kaynak   Masası ').get_json()['success']
assert name(first) == 'Kaynak Masası' and name(second) == 'RP Tool'
assert save(first, '<b>x</b>').get_json()['success'] and name(first) == '&lt;b&gt;x&lt;/b&gt;'
for bad in (None, 5, [], 'x' * 25, 'a\x00b'):
    assert save(first, bad).status_code == 400, bad
with app.app_context():
    code = db.session.get(Workspace, 1).code
member, answer = register('uye', action='join', workspace_code=code)
assert answer.status_code == 302 and save(member, 'Benim').status_code == 403
assert save(first, '').get_json()['success'] and name(first) == 'RP Tool'
print('PASS: an admin names the app for the own workspace only; an empty name brings back the default.')

for i in range(6):
    assert register(f'cok{i}')[1].status_code == 302
assert register('fazla')[1].status_code == 429 and register('baska', '10.0.0.2')[1].status_code == 302
account.NEW_PER_DAY = 9
assert register('dolu', '10.0.0.3')[1].status_code == 429
with app.app_context():
    assert Workspace.query.count() == 9 and User.query.filter(User.username.in_(['fazla', 'dolu'])).count() == 0
assert register('katilan', '10.0.0.3', action='join', workspace_code=code)[1].status_code == 302
print('PASS: one address and one day have a limit for new workspaces; joining with a code still works.')
