"""The values of the columns that can be added to the plan tables: who may see which."""

import os

os.environ.setdefault('DATABASE_URL', 'sqlite://')

from werkzeug.security import generate_password_hash  # noqa: E402

from app import app  # noqa: E402
from database import db  # noqa: E402
from models import Engagement, Person, Title, Unit, User, Workspace  # noqa: E402
from schema import init_planner_schema  # noqa: E402

with app.app_context():
    init_planner_schema()
    word = generate_password_hash('deneme-sifre-1')
    for wid in (1, 2):
        db.session.add_all(
            [
                Workspace(id=wid, name=f'W{wid}', code=f'W{wid}'),
                Unit(workspace_id=wid, short_name='FS', long_name='Financial'),
                Title(workspace_id=wid, name='Manager'),
                User(username=f'admin{wid}', password=word, display_name='a', role='admin', workspace_id=wid),
            ]
        )
        db.session.flush()
        person = Person(
            id=wid, workspace_id=wid, name=f'Kişi {wid}', title='Manager', city=f'ŞEHİR{wid}', guid=f'GUID{wid}'
        )
        person.set_departments(['FS'])
        job = Engagement(
            id=wid, workspace_id=wid, name=f'İş {wid}', client=f'MÜŞTERİ{wid}', category='FS', leader_id=wid
        )
        job.set_units(['FS'])
        db.session.add_all([person, job])
    db.session.add(User(username='user', password=word, display_name='u', role='user', workspace_id=1))
    db.session.commit()


def values(name):
    c = app.test_client()
    c.post('/login', data={'username': name, 'password': 'deneme-sifre-1'})
    return c, c.get('/api/plan-columns')


admin, answer = values('admin1')
data = answer.get_json()
assert data['person'] == {'1': {'person-city': 'ŞEHİR1', 'person-guid': 'GUID1', 'person-units': 'FS'}}, data
job = data['engagement']['1']
assert job['engagement-client'] == 'MÜŞTERİ1' and job['engagement-leader'] == 'Kişi 1' and len(data['engagement']) == 1
assert 'person-guid' in admin.get('/merge').text
print('PASS: an admin gets the details of the own workspace only.')

user, answer = values('user')
data = answer.get_json()
assert data['engagement'] == {} and 'person-guid' not in data['person']['1']
assert 'person-guid' not in user.get('/merge').text and 'engagement-client' not in user.get('/availability').text
assert app.test_client().get('/api/plan-columns').status_code == 302
print('PASS: others get neither the Guid nor engagements they may not see.')
