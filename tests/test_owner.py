"""The commands of the person who runs the server, and the first steps of a new workspace."""

import os
from datetime import date, datetime

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from sqlalchemy import func, select  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import User, Workspace  # noqa: E402
from schema import init_planner_schema  # noqa: E402

SAMPLES = {str: 'x', int: 1, float: 1.0, bool: False, date: date(2027, 1, 4), datetime: datetime(2027, 1, 4), bytes: b'x'}
tables = [table for table in db.metadata.sorted_tables if table.name != 'signed_out']  # Sign-outs name no account.


def fill(wid):
    """One row in every table, all belonging to the workspace."""
    made = {}
    for table in tables:
        row = {}
        for column in table.c:
            key = next(iter(column.foreign_keys), None)
            if key is not None:
                row[column.name] = made[key.column.table.name][key.column.name]
            elif column.name == 'id' or column.name == 'workspace_id':
                row[column.name] = wid
            elif column.name == 'user_id':
                row[column.name] = made['users']['id'] if 'users' in made else wid
            elif column.name == 'space_id':
                row[column.name] = 0
            elif column.type.python_type is str:
                row[column.name] = f'x{wid}'
            else:
                row[column.name] = SAMPLES[column.type.python_type]
        db.session.execute(table.insert().values(row))
        made[table.name] = row


def everything():
    return {table.name: [tuple(row) for row in db.session.execute(table.select())] for table in tables}


run = lambda *words, text=None: app.test_cli_runner().invoke(args=list(words), input=text)

with app.app_context():
    init_planner_schema()
    fill(7)
    db.session.commit()
    alone = everything()
    assert all(len(rows) == 1 for rows in alone.values()), [n for n, rows in alone.items() if len(rows) != 1]
refused = run('delete-workspace', '7', text='x7\n')
assert refused.exit_code and 'Son workspace' in refused.output
with app.app_context():
    fill(8)
    db.session.commit()
    both = everything()
for number, answer in (('8', 'yanlis\n'), ('8', '\n'), ('99', 'x8\n')):
    assert run('delete-workspace', number, text=answer).exit_code
with app.app_context():
    assert everything() == both
print('PASS: a wrong name or number deletes nothing, and the last workspace stays.')

done = run('delete-workspace', '8', text='x8\n')
assert done.exit_code == 0 and f'Silindi: {len(tables)} kayıt' in done.output, done.output
with app.app_context():
    assert everything() == alone
print(f'PASS: deleting a workspace empties all {len(tables)} tables of it and leaves the other one untouched.')

with app.app_context():
    db.session.execute(User.__table__.update().values(role='admin', email='a@ornek.com'))
    db.session.commit()
listed = run('workspaces').output
assert '[7] x7' in listed and '1 hesap, 1 kişi, 1 engagement, 1 booking' in listed and 'a@ornek.com' in listed
assert 'Toplam 1 workspace.' in listed
print('PASS: the list shows every workspace with its admins and what is in it.')

# ---- the first steps
with app.app_context():
    ws = Workspace(name='Yeni', code='YENI0001')
    db.session.add(ws)
    db.session.flush()
    word = generate_password_hash('deneme-sifre-1')
    for name, role in (('patron', 'admin'), ('uye', 'user')):
        db.session.add(User(username=name, password=word, display_name=name, role=role, workspace_id=ws.id))
    db.session.commit()


def client(name):
    c = app.test_client()
    assert c.post('/login', data={'username': name, 'password': 'deneme-sifre-1'}).status_code == 302
    return c


boss, member = client('patron'), client('uye')
count = lambda path='/merge': (lambda t: t.split(' tamamlandı')[0].rsplit('>', 1)[1] if 'id="first-steps"' in t else None)(
    boss.get(path).text
)
post = lambda path, **body: (lambda r: r.status_code == 200 and r.get_json()['success'] or 1 / 0)(boss.post(path, json=body))
for path in ('/merge', '/dashboard', '/admin/settings', '/manage/people', '/manage/engagements'):
    assert count(path) == '0/5', path
assert 'id="first-steps"' not in member.get('/merge').text and count('/history') is None
settings = boss.get('/admin/settings').text
assert all(f'id="{part}"' in settings for part in ('units', 'titles', 'holidays', 'workspace'))
post('/api/unit', short_name='DN', long_name='Denetim', icon='fas fa-sitemap', color='#6366f1')
assert count() == '1/5'
post('/api/title', name='Manager')
assert count() == '2/5'
assert member.post('/api/settings/guide-closed', json={}).status_code == 403 and count() == '2/5'
post('/api/settings/guide-closed')
assert count() is None
print('PASS: an admin of a new workspace sees which steps are left and can close the list; others never see it.')
