"""Creates the tables, adds what an older database lacks, and fills a new one with a small example."""

from datetime import date, timedelta
from secrets import token_urlsafe

from sqlalchemy import MetaData, inspect, text
from sqlalchemy.schema import CreateTable
from werkzeug.security import generate_password_hash

from database import db
from models import Booking, ENGAGEMENT_ROLES, Engagement, Person, PersonDepartment, Title, Unit, User, Workspace


def get_weeks_static(start_date=None, num_weeks=52):
    if start_date is None:
        today = date.today()
        start_date = today - timedelta(days=today.weekday())
    return [start_date + timedelta(weeks=i) for i in range(num_weeks)]


def init_planner_schema():
    db.create_all()
    with db.engine.begin() as connection:
        if 'booking_type' not in {col['name'] for col in inspect(connection).get_columns('bookings')}:
            connection.execute(text("ALTER TABLE bookings ADD COLUMN booking_type VARCHAR(8) NOT NULL DEFAULT 'final'"))

        if 'block_start' not in {col['name'] for col in inspect(connection).get_columns('bookings')}:
            connection.execute(text("ALTER TABLE bookings ADD COLUMN block_start BOOLEAN NOT NULL DEFAULT FALSE"))

        columns = {col['name'] for col in inspect(connection).get_columns('staffing_demands')}
        additions = dict(
            kind="VARCHAR(10) NOT NULL DEFAULT 'new'",
            status="VARCHAR(10) NOT NULL DEFAULT 'pending'",
            person_id='INTEGER',
            person_name="VARCHAR(100) NOT NULL DEFAULT ''",
            new_person_id='INTEGER',
            new_person_name="VARCHAR(100) NOT NULL DEFAULT ''",
            requested_by='INTEGER',
            decided_by="VARCHAR(100) NOT NULL DEFAULT ''",
            decided_at='TIMESTAMP',
            decision_note='VARCHAR(200)',
            result='TEXT',
            undo_token='VARCHAR(64)',
        )
        for name, kind in additions.items():
            if name not in columns:
                connection.execute(text(f'ALTER TABLE staffing_demands ADD COLUMN {name} {kind}'))
        if 'status' not in columns:
            connection.execute(text("UPDATE staffing_demands SET status='rejected' WHERE is_closed"))

        for table, fields in dict(
            persons=dict(
                guid='VARCHAR(64)',
                title_short='VARCHAR(50)',
                title_2='VARCHAR(100)',
                city='VARCHAR(100)',
                own_limits='VARCHAR(200)',
            ),
            engagements=dict(ipower_code='VARCHAR(50)', **dict.fromkeys(ENGAGEMENT_ROLES, 'INTEGER')),
        ).items():
            columns = {col['name'] for col in inspect(connection).get_columns(table)}
            for name, kind in fields.items():
                if name not in columns:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {kind}'))
        if 'person_id' not in {col['name'] for col in inspect(connection).get_columns('users')}:
            connection.execute(text('ALTER TABLE users ADD COLUMN person_id INTEGER'))
        for index in User.__table__.indexes:
            index.create(connection, checkfirst=True)
        if 'kind' not in {col['name'] for col in inspect(connection).get_columns('hub_groups')}:
            connection.execute(text("ALTER TABLE hub_groups ADD COLUMN kind VARCHAR(10) NOT NULL DEFAULT 'tasks'"))
        if 'layout' not in {col['name'] for col in inspect(connection).get_columns('hub_groups')}:
            connection.execute(text("ALTER TABLE hub_groups ADD COLUMN layout VARCHAR(10) NOT NULL DEFAULT 'rows'"))
        if 'outcome' not in {col['name'] for col in inspect(connection).get_columns('hub_statuses')}:
            connection.execute(text("ALTER TABLE hub_statuses ADD COLUMN outcome VARCHAR(10) NOT NULL DEFAULT ''"))
            connection.execute(text("UPDATE hub_statuses SET outcome='done' WHERE is_done"))
            connection.execute(text('ALTER TABLE hub_statuses DROP COLUMN is_done'))
        connection.execute(
            text(
                'INSERT INTO engagement_units (engagement_id, unit, position) SELECT id, category, 0 FROM engagements '
                'WHERE id NOT IN (SELECT engagement_id FROM engagement_units)'
            )
        )

        add_spaces(connection)
        for index in Booking.__table__.indexes:
            index.create(connection, checkfirst=True)


def add_spaces(connection):
    """Groups that work like the plan got their own bookings, requests and history. Everything so far belongs to the
    plan: space 0."""
    has = lambda table, column: column in {col['name'] for col in inspect(connection).get_columns(table)}
    for table in ('staffing_demands', 'booking_audit', 'booking_undo'):
        if not has(table, 'space_id'):
            connection.execute(text(f'ALTER TABLE {table} ADD COLUMN space_id INTEGER NOT NULL DEFAULT 0'))
    if not has('bookings', 'space_id'):
        if connection.dialect.name == 'sqlite':
            # SQLite cannot change a unique rule, so the table is copied: all or nothing.
            if not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql('BEGIN')
            names = ', '.join(col['name'] for col in inspect(connection).get_columns('bookings'))
            metadata = MetaData()
            for table in db.metadata.sorted_tables:
                table.to_metadata(metadata)
            connection.execute(CreateTable(Booking.__table__.to_metadata(metadata, name='bookings_new')))
            connection.execute(text(f'INSERT INTO bookings_new ({names}) SELECT {names} FROM bookings'))
            connection.execute(text('DROP TABLE bookings'))
            connection.execute(text('ALTER TABLE bookings_new RENAME TO bookings'))
        else:
            connection.execute(text('ALTER TABLE bookings ADD COLUMN space_id INTEGER NOT NULL DEFAULT 0'))
            connection.execute(text('ALTER TABLE bookings DROP CONSTRAINT unique_booking'))
            connection.execute(
                text(
                    'ALTER TABLE bookings ADD CONSTRAINT unique_booking UNIQUE (person_id, engagement_id, week_start, space_id)'
                )
            )
    if not has('hub_members', 'roles'):
        # Everyone could prepare and review before roles came, so members keep both; planners are those who plan an
        # engagement now.
        connection.execute(text("ALTER TABLE hub_members ADD COLUMN roles VARCHAR(60) NOT NULL DEFAULT ''"))
        connection.execute(
            text(
                "UPDATE hub_members SET roles = 'reviewer,preparer' WHERE group_id IN (SELECT id FROM hub_groups WHERE kind = 'tasks')"
            )
        )
        connection.execute(
            text(
                "UPDATE hub_members SET roles = CASE WHEN roles = '' THEN 'planner' ELSE 'planner,' || roles END WHERE EXISTS "
                "(SELECT 1 FROM hub_planners p WHERE p.group_id = hub_members.group_id AND p.person_id = hub_members.person_id)"
            )
        )
    if has('hub_tasks', 'preparer_budget'):
        # The preparer and the reviewer each had a budget; now the task has one.
        connection.execute(text('ALTER TABLE hub_tasks ADD COLUMN budget FLOAT NOT NULL DEFAULT 0'))
        connection.execute(text('UPDATE hub_tasks SET budget = preparer_budget + reviewer_budget'))
        for column in ('preparer_budget', 'reviewer_budget'):
            connection.execute(text(f'ALTER TABLE hub_tasks DROP COLUMN {column}'))
    if has('hub_tasks', 'note'):
        # A task had one note; now anyone in the group can add notes.
        connection.execute(
            text(
                "INSERT INTO hub_notes (task_id, text, author, created_at) SELECT id, note, created_by, COALESCE(created_at, CURRENT_TIMESTAMP) FROM hub_tasks WHERE note <> ''"
            )
        )
        connection.execute(text('ALTER TABLE hub_tasks DROP COLUMN note'))
    if not has('hub_engagements', 'status_id'):
        connection.execute(text('ALTER TABLE hub_engagements ADD COLUMN status_id INTEGER'))
    if not has('hub_subs', 'icon'):
        connection.execute(text("ALTER TABLE hub_subs ADD COLUMN icon VARCHAR(50) NOT NULL DEFAULT 'fas fa-sitemap'"))


def seed_data():
    # Only a database without any account gets the example. The first password is random and shown once.
    if User.query.first():
        return
    password = token_urlsafe(9)
    ws = Workspace(name='Demo Workspace', code=Workspace.generate_code())
    db.session.add(ws)
    db.session.flush()
    admin = User(
        username='admin',
        password=generate_password_hash(password),
        display_name='Admin',
        email='admin@demo.com',
        role='admin',
        workspace_id=ws.id,
    )
    db.session.add(admin)
    db.session.flush()
    print(f'\nİlk giriş -> kullanıcı adı: admin   şifre: {password}\nBu şifre bir daha gösterilmez.\n', flush=True)

    for s, l, i, c, o in [
        ('FS', 'Financial Services', 'fas fa-building-columns', '#6366f1', 1),
        ('TR', 'Tax & Regulatory', 'fas fa-file-invoice-dollar', '#8b5cf6', 2),
        ('EoS', 'Engineering & Other Services', 'fas fa-cogs', '#06b6d4', 3),
    ]:
        db.session.add(Unit(workspace_id=ws.id, short_name=s, long_name=l, icon=i, color=c, sort_order=o))
    for idx, name in enumerate(
        ['Partner', 'Director', 'Senior Manager', 'Manager', 'Senior Consultant', 'Consultant', 'Analyst', 'Intern']
    ):
        db.session.add(Title(workspace_id=ws.id, name=name, sort_order=idx))
    db.session.commit()

    for name, title, depts in [
        ('Ahmet Yılmaz', 'Manager', ['FS']),
        ('Mehmet Kaya', 'Senior Consultant', ['FS', 'TR']),
        ('Ayşe Demir', 'Consultant', ['FS']),
        ('Ali Öztürk', 'Senior Manager', ['FS']),
        ('Zeynep Arslan', 'Partner', ['TR']),
        ('Elif Şahin', 'Senior Consultant', ['TR']),
        ('Burak Yıldız', 'Manager', ['EoS']),
        ('Deniz Eren', 'Senior Consultant', ['EoS', 'FS']),
    ]:
        p = Person(workspace_id=ws.id, name=name, title=title, is_active=True)
        db.session.add(p)
        db.session.flush()
        for d in depts:
            db.session.add(PersonDepartment(person_id=p.id, department=d))
    db.session.commit()

    for n, cl, cat in [
        ('Bank ABC Audit', 'Bank ABC', 'FS'),
        ('Tax Review', 'MegaCorp', 'TR'),
        ('IT Transform', 'TechCorp', 'EoS'),
    ]:
        db.session.add(
            Engagement(
                workspace_id=ws.id,
                name=n,
                client=cl,
                category=cat,
                status='Active',
                start_date=date.today(),
                end_date=date.today() + timedelta(days=180),
            )
        )
    db.session.commit()

    import random

    weeks = get_weeks_static(num_weeks=12)
    for eng in Engagement.query.filter_by(workspace_id=ws.id).all():
        dp = [p for p in Person.query.filter_by(workspace_id=ws.id).all() if eng.category in p.get_departments()]
        for person in random.sample(dp, min(2, len(dp))):
            c, sw = random.choice(['green', 'yellow', 'red']), random.randint(0, 4)
            for i in range(random.randint(3, 8)):
                if sw + i < len(weeks):
                    db.session.add(
                        Booking(
                            person_id=person.id,
                            engagement_id=eng.id,
                            week_start=weeks[sw + i],
                            hours=random.choice([8, 16, 24, 32, 40]),
                            color=c,
                        )
                    )
    db.session.commit()
