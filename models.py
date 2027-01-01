import json
from database import db
from datetime import datetime
from flask_login import UserMixin
import secrets

from space import space_id as current_space, space_role, space_subs
import string


class Workspace(db.Model):
    __tablename__ = 'workspaces'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    code = db.Column(db.String(10), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    users = db.relationship('User', backref='workspace', lazy=True)
    units = db.relationship('Unit', backref='workspace', lazy=True, cascade='all, delete-orphan')
    titles = db.relationship('Title', backref='workspace', lazy=True, cascade='all, delete-orphan')
    persons = db.relationship('Person', backref='workspace', lazy=True, cascade='all, delete-orphan')
    engagements = db.relationship('Engagement', backref='workspace', lazy=True, cascade='all, delete-orphan')
    settings = db.relationship('AppSettings', backref='workspace', lazy=True, cascade='all, delete-orphan')
    monthly_capacities = db.relationship(
        'MonthlyCapacity', backref='workspace', lazy=True, cascade='all, delete-orphan'
    )

    @staticmethod
    def generate_code():
        chars = string.ascii_uppercase + string.digits
        while True:
            code = ''.join(secrets.choice(chars) for _ in range(8))
            if not Workspace.query.filter_by(code=code).first():
                return code


class WorkspaceIcon(db.Model):
    """The icon an admin chose for the light or the dark theme, as a small PNG; see pages/icons.py."""

    __tablename__ = 'workspace_icons'
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), primary_key=True)
    theme = db.Column(db.String(5), primary_key=True)
    data = db.Column(db.LargeBinary, nullable=False)
    mark = db.Column(db.String(12), nullable=False)


class AppSettings(db.Model):
    __tablename__ = 'app_settings'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    key = db.Column(db.String(100), nullable=False)
    value = db.Column(db.String(500), nullable=False)

    __table_args__ = (db.UniqueConstraint('workspace_id', 'key', name='unique_ws_setting'),)

    @staticmethod
    def get(workspace_id, key, default=''):
        s = AppSettings.query.filter_by(workspace_id=workspace_id, key=key).first()
        return s.value if s else default

    @staticmethod
    def set(workspace_id, key, value):
        s = AppSettings.query.filter_by(workspace_id=workspace_id, key=key).first()
        if s:
            s.value = value
        else:
            s = AppSettings(workspace_id=workspace_id, key=key, value=value)
            db.session.add(s)
        db.session.commit()


class MonthlyCapacity(db.Model):
    __tablename__ = 'monthly_capacities'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    hours = db.Column(db.Float, nullable=False, default=160)

    __table_args__ = (db.UniqueConstraint('workspace_id', 'year', 'month', name='unique_ws_month_cap'),)


class Holiday(db.Model):
    """A public holiday; is_half is a half working day."""

    __tablename__ = 'holidays'
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), primary_key=True)
    day = db.Column(db.Date, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    is_half = db.Column(db.Boolean, nullable=False, default=False)


class PersonLeave(db.Model):
    """One day of approved leave. The kind of leave is private and is not kept; hours is empty for a whole day."""

    __tablename__ = 'person_leave'
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True)
    day = db.Column(db.Date, primary_key=True, index=True)
    hours = db.Column(db.Float, nullable=True)


USER_ROLES = {'admin': 'Admin', 'resourcer': 'Resourcer', 'planner': 'Planner', 'user': 'User'}


class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    display_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(200), nullable=True)
    role = db.Column(db.String(20), default='user')
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    last_login = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    # Set by an admin only: account e-mails are typed at sign-up and never verified.
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)

    person = db.relationship('Person', foreign_keys=[person_id])

    __table_args__ = (db.Index('unique_user_person', 'person_id', unique=True),)

    def get_id(self):
        from security import new_session  # security.py needs the tables of this file.

        return new_session(self)

    @property
    def current_role(self):
        # A Hub group that works like the plan gives its members their own roles; see space_pages.py.
        return space_role() or self.role

    def is_admin(self):
        return self.current_role == 'admin'

    def can_edit_plan(self):
        # Resourcers decide on requests and change bookings; workspace settings stay with admins.
        return self.current_role in ('admin', 'resourcer')

    def has_limited_view(self):
        # Everyone but admins sees a part of the plan; visible_work() and visible_units() in access.py say which.
        # Managers see their whole group.
        return self.current_role != ('resourcer' if space_role() else 'admin')

    def can_request(self):
        return self.current_role in ('admin', 'resourcer', 'planner')


class SignedOut(db.Model):
    """Sign-ins that ended with Çıkış. Kept as long as their cookie could still be used."""

    __tablename__ = 'signed_out'
    visit = db.Column(db.String(40), primary_key=True)
    at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)


class Unit(db.Model):
    __tablename__ = 'units'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    short_name = db.Column(db.String(20), nullable=False)
    long_name = db.Column(db.String(200), nullable=False)
    icon = db.Column(db.String(50), default='fas fa-folder')
    color = db.Column(db.String(20), default='#6366f1')
    sort_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('workspace_id', 'short_name', name='unique_ws_unit'),)


class Title(db.Model):
    __tablename__ = 'titles'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint('workspace_id', 'name', name='unique_ws_title'),)


class Person(db.Model):
    __tablename__ = 'persons'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), nullable=True)
    guid = db.Column(db.String(64), nullable=True)
    title_short = db.Column(db.String(50), nullable=True)
    title_2 = db.Column(db.String(100), nullable=True)
    city = db.Column(db.String(100), nullable=True)
    own_limits = db.Column(
        db.String(200), nullable=True
    )  # Weekly hours per month as a JSON list of 12; null months follow the system.
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    departments = db.relationship('PersonDepartment', backref='person', lazy=True, cascade='all, delete-orphan')
    bookings = db.relationship('Booking', backref='person', lazy=True, cascade='all, delete-orphan')
    leave = db.relationship('PersonLeave', lazy=True, cascade='all, delete-orphan')
    skills = db.relationship('PersonSkill', lazy=True, cascade='all, delete-orphan')

    def get_own_limits(self):
        return json.loads(self.own_limits) if self.own_limits else [None] * 12

    def get_departments(self):
        subs = space_subs()
        return [d.department for d in self.departments] if subs is None else subs['people'].get(self.id, [])

    def set_departments(self, codes):
        # Existing rows are kept, so saving the same units again changes nothing.
        rows = {d.department: d for d in self.departments}
        for code, row in rows.items():
            if code not in codes:
                self.departments.remove(row)
        self.departments.extend(PersonDepartment(department=code) for code in dict.fromkeys(codes) if code not in rows)


def next_position(model, workspace):
    return (db.session.query(db.func.max(model.sort_order)).filter(model.workspace_id == workspace).scalar() or 0) + 1


class Skill(db.Model):
    """Something a person can do, such as "IFRS 16" or "Almanca". The list is written in the settings."""

    __tablename__ = 'skills'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False, index=True)
    name = db.Column(db.String(60), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)


class PersonSkill(db.Model):
    __tablename__ = 'person_skills'
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True)
    skill_id = db.Column(db.Integer, db.ForeignKey('skills.id'), primary_key=True, index=True)

    skill = db.relationship('Skill')


class PersonDepartment(db.Model):
    __tablename__ = 'person_department'
    id = db.Column(db.Integer, primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=False)
    department = db.Column(db.String(50), nullable=False)

    __table_args__ = (db.UniqueConstraint('person_id', 'department', name='unique_person_dept'),)


# Engagement column -> name shown in forms and used as the heading in upload files.
ENGAGEMENT_ROLES = {
    'leader_id': 'Engagement Leader',
    'leader2_id': 'Engagement Leader 2',
    'manager_id': 'Engagement Manager',
    'manager2_id': 'Engagement Manager 2',
}


class EngagementUnit(db.Model):
    __tablename__ = 'engagement_units'
    id = db.Column(db.Integer, primary_key=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), nullable=False)
    unit = db.Column(db.String(50), nullable=False)
    position = db.Column(db.Integer, default=0, nullable=False)

    __table_args__ = (db.UniqueConstraint('engagement_id', 'unit', name='unique_engagement_unit'),)


class Engagement(db.Model):
    __tablename__ = 'engagements'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    client = db.Column(db.String(200), nullable=True)
    # The first unit. All units, in order, are in engagement_units; change them with set_units.
    category = db.Column(db.String(50), nullable=False, default='FS')
    ipower_code = db.Column(db.String(50), nullable=True)
    leader_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    leader2_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    manager_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    manager2_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    status = db.Column(db.String(50), default='Active')
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', backref='engagement', lazy=True, cascade='all, delete-orphan')
    units = db.relationship(
        'EngagementUnit', lazy=True, cascade='all, delete-orphan', order_by='EngagementUnit.position'
    )

    leader = db.relationship('Person', foreign_keys=[leader_id])
    leader2 = db.relationship('Person', foreign_keys=[leader2_id])
    manager = db.relationship('Person', foreign_keys=[manager_id])
    manager2 = db.relationship('Person', foreign_keys=[manager2_id])

    def __init__(self, units=None, **fields):
        super().__init__(**fields)
        if units or self.category:
            self.set_units(units or [self.category])

    def get_units(self):
        subs = space_subs()
        return [u.unit for u in self.units] if subs is None else subs['engagements'].get(self.id, [])

    def get_roles(self):
        return [
            (column, label, getattr(self, column.removesuffix('_id'))) for column, label in ENGAGEMENT_ROLES.items()
        ]

    @property
    def unit_text(self):
        return ' | '.join(self.get_units())

    def set_units(self, codes):
        codes, rows = list(dict.fromkeys(codes)), {u.unit: u for u in self.units}
        for code, row in rows.items():
            if code not in codes:
                self.units.remove(row)
        for position, code in enumerate(codes):
            if code in rows:
                rows[code].position = position
            else:
                self.units.append(EngagementUnit(unit=code, position=position))
        self.category = codes[0]


def space_column():
    # 0 is the plan; a Hub group that works like the plan keeps its own rows under its id. space.py filters on it.
    return db.Column(db.Integer, nullable=False, default=current_space, server_default='0')


class Booking(db.Model):
    __tablename__ = 'bookings'
    id = db.Column(db.Integer, primary_key=True)
    space_id = space_column()
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=False)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), nullable=False)
    week_start = db.Column(db.Date, nullable=False)
    hours = db.Column(db.Float, default=0)
    color = db.Column(db.String(20), default='green')
    note = db.Column(db.String(200), nullable=True)
    block_start = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    booking_type = db.Column(db.String(8), nullable=False, default="final", server_default="final")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('person_id', 'engagement_id', 'week_start', 'space_id', name='unique_booking'),
        db.Index('ix_bookings_engagement', 'engagement_id'),
        db.Index('ix_bookings_week', 'week_start'),
    )


class DailyAllocation(db.Model):
    __tablename__ = 'daily_allocations'
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), primary_key=True)
    day = db.Column(db.Date, primary_key=True)
    hours = db.Column(db.Float, nullable=False)


Booking.daily_allocations = db.relationship(DailyAllocation, cascade='all, delete-orphan')


class BookingUndo(db.Model):
    __tablename__ = 'booking_undo'
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    space_id = space_column()
    token = db.Column(db.String(64), nullable=False)
    payload = db.Column(db.Text, nullable=False)
    expires = db.Column(db.DateTime, nullable=False)


class StaffingDemand(db.Model):
    """A request to change the plan. Nothing is booked until a resourcer approves it.

    kind: new (a named person, or a title and headcount), hours, release or swap.
    """

    __tablename__ = 'staffing_demands'
    id = db.Column(db.Integer, primary_key=True)
    space_id = space_column()
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False, index=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False, default='')
    people_count = db.Column(db.Integer, nullable=False, default=1)
    hours = db.Column(db.Float, nullable=False)
    first_week = db.Column(db.Date, nullable=False)
    last_week = db.Column(db.Date, nullable=False)
    booking_type = db.Column(db.String(8), nullable=False, default='final')
    note = db.Column(db.String(200), nullable=True)
    is_closed = db.Column(db.Boolean, nullable=False, default=False)  # Replaced by status; kept for existing databases.
    kind = db.Column(db.String(10), nullable=False, default='new', server_default='new')
    status = db.Column(db.String(10), nullable=False, default='pending', server_default='pending')
    # Names are copied so a request stays readable after a person is deleted.
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    person_name = db.Column(db.String(100), nullable=False, default='', server_default='')
    new_person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True)
    new_person_name = db.Column(db.String(100), nullable=False, default='', server_default='')
    requested_by = db.Column(db.Integer, nullable=True)
    decided_by = db.Column(db.String(100), nullable=False, default='', server_default='')
    decided_at = db.Column(db.DateTime, nullable=True)
    decision_note = db.Column(db.String(200), nullable=True)
    result = db.Column(db.Text, nullable=True)
    undo_token = db.Column(db.String(64), nullable=True)
    created_by = db.Column(db.String(100), nullable=False, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    engagement = db.relationship('Engagement', backref=db.backref('demands', cascade='all, delete-orphan'))
    assignments = db.relationship('DemandAssignment', cascade='all, delete-orphan')
    week_rows = db.relationship('DemandWeek', cascade='all, delete-orphan', order_by='DemandWeek.week_start')
    person = db.relationship('Person', foreign_keys=[person_id], backref='requests')
    new_person = db.relationship('Person', foreign_keys=[new_person_id], backref='swap_requests')

    @property
    def is_named(self):
        return self.kind != 'new' or bool(self.person_name)


class Scenario(db.Model):
    """A copy of the plan to try things in. Its bookings and history carry the number -id as their space."""

    __tablename__ = 'scenarios'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    user_name = db.Column(db.String(100), nullable=False, default='')
    name = db.Column(db.String(80), nullable=False)
    kind = db.Column(db.String(10), nullable=False, default='copy')  # copy or draft
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    applied_at = db.Column(db.DateTime, nullable=True)


class ScenarioDemand(db.Model):
    """What a draft did with a waiting request: one row per person who got it, and one without a person for the places
    left open."""

    __tablename__ = 'scenario_demands'
    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey('scenarios.id'), nullable=False, index=True)
    demand_id = db.Column(db.Integer, db.ForeignKey('staffing_demands.id', ondelete='CASCADE'), nullable=False)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id', ondelete='CASCADE'), nullable=True)
    missing = db.Column(db.Integer, nullable=False, default=0)
    text = db.Column(db.String(300), nullable=False, default='')

    demand = db.relationship('StaffingDemand', backref=db.backref('drafts', cascade='all, delete-orphan'))
    person = db.relationship('Person', backref=db.backref('drafts', cascade='all, delete-orphan'))


class DemandWeek(db.Model):
    # Requested hours per week, only for requests about a named person.
    __tablename__ = 'demand_weeks'
    demand_id = db.Column(db.Integer, db.ForeignKey('staffing_demands.id'), primary_key=True)
    week_start = db.Column(db.Date, primary_key=True)
    hours = db.Column(db.Float, nullable=False)


class DemandAssignment(db.Model):
    # A row counts only while the person still has hours there, so undo and transfers reopen the demand.
    __tablename__ = 'demand_assignments'
    demand_id = db.Column(db.Integer, db.ForeignKey('staffing_demands.id'), primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True)

    person = db.relationship('Person', backref=db.backref('demand_assignments', cascade='all, delete-orphan'))


class BookingAudit(db.Model):
    """Permanent history. Names are copied so entries survive deleted people, engagements and users."""

    __tablename__ = 'booking_audit'
    id = db.Column(db.Integer, primary_key=True)
    space_id = space_column()
    workspace_id = db.Column(db.Integer, nullable=False)
    batch = db.Column(db.String(32), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    user_id = db.Column(db.Integer, nullable=True)
    user_name = db.Column(db.String(100), nullable=False)
    action = db.Column(db.String(60), nullable=False)
    person_id = db.Column(db.Integer, nullable=True)
    person_name = db.Column(db.String(100), nullable=False, default='')
    engagement_id = db.Column(db.Integer, nullable=True)
    engagement_name = db.Column(db.String(200), nullable=False, default='')
    week_start = db.Column(db.Date, nullable=True)
    before = db.Column(db.Text, nullable=True)
    after = db.Column(db.Text, nullable=True)

    __table_args__ = (
        db.Index('ix_audit_workspace', 'workspace_id', 'id'),
        db.Index('ix_audit_cell', 'person_id', 'engagement_id', 'week_start'),
    )


# ============ HUB ============
# Groups live beside the plan: they link to its people and engagements and never change its bookings.

# How a group works: tasks under its engagements, or the pages of the plan on the group's own bookings.
HUB_KINDS = {'tasks': 'Görevli', 'plan': 'Planlamaya benzer'}
# Optional parts, switched on or off per group. Every task has an engagement, a name, a status, a preparer, budget time,
# a start and an end.
HUB_FIELDS = {'actual': 'Actual time', 'reviewer': 'Reviewer', 'priority': 'Öncelik', 'tags': 'Etiketler'}
# Where the hours of a task's preparer and reviewer are shown in the task table.
HUB_LAYOUTS = {'rows': 'Kişi başına satır', 'split': 'Bölünmüş hücre', 'detail': 'Açılır detay'}
# What a status means for reports; an empty outcome is work in progress.
HUB_OUTCOMES = {'done': 'Bitti', 'cancelled': 'İptal'}


# What a member may be chosen for. Managers set up the group; the rest says who can plan an engagement, prepare or
# review a task.
HUB_MEMBER_ROLES = {'manager': 'Yönetici', 'planner': 'Planner', 'reviewer': 'Reviewer', 'preparer': 'Preparer'}


class HubGroup(db.Model):
    __tablename__ = 'hub_groups'
    id = db.Column(db.Integer, primary_key=True)
    workspace_id = db.Column(db.Integer, db.ForeignKey('workspaces.id'), nullable=False, index=True)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(300), nullable=False, default='')
    color = db.Column(db.String(7), nullable=False, default='#d04a02')
    kind = db.Column(db.String(10), nullable=False, default='tasks')
    layout = db.Column(db.String(10), nullable=False, default='rows')
    fields = db.Column(db.String(200), nullable=False, default='reviewer')
    created_by = db.Column(db.String(100), nullable=False, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    statuses = db.relationship('HubStatus', cascade='all, delete-orphan', order_by='HubStatus.position')
    tags = db.relationship('HubTag', cascade='all, delete-orphan', order_by='HubTag.position')
    members = db.relationship('HubMember', cascade='all, delete-orphan')
    engagements = db.relationship('HubEngagement', cascade='all, delete-orphan')
    subs = db.relationship('HubSub', cascade='all, delete-orphan', order_by='HubSub.position')
    planners = db.relationship('HubPlanner', cascade='all, delete-orphan')
    month_hours = db.relationship('HubMonthHours', cascade='all, delete-orphan')
    tasks = db.relationship('HubTask', cascade='all, delete-orphan')
    task_logs = db.relationship('HubTaskLog', cascade='all, delete-orphan', lazy='dynamic')

    def get_fields(self):
        return [key for key in (self.fields or '').split(',') if key in self.field_options()]

    def role_options(self):
        # Groups that work like the plan have no tasks to prepare or review.
        hidden = (
            {'reviewer', 'preparer'}
            if self.kind != 'tasks'
            else set()
            if 'reviewer' in self.get_fields()
            else {'reviewer'}
        )
        return {key: label for key, label in HUB_MEMBER_ROLES.items() if key not in hidden}

    def field_options(self):
        return {key: label for key, label in HUB_FIELDS.items() if self.kind == 'tasks'}


class HubStatus(db.Model):
    __tablename__ = 'hub_statuses'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), nullable=False, index=True)
    name = db.Column(db.String(40), nullable=False)
    color = db.Column(db.String(7), nullable=False)
    outcome = db.Column(db.String(10), nullable=False, default='')
    position = db.Column(db.Integer, nullable=False, default=0)


class HubTag(db.Model):
    __tablename__ = 'hub_tags'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), nullable=False, index=True)
    name = db.Column(db.String(40), nullable=False)
    color = db.Column(db.String(7), nullable=False)
    position = db.Column(db.Integer, nullable=False, default=0)


class HubMember(db.Model):
    __tablename__ = 'hub_members'
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True, index=True)
    is_manager = db.Column(db.Boolean, nullable=False, default=False)
    roles = db.Column(db.String(60), nullable=False, default='')  # The other roles, separated by commas.
    added_at = db.Column(db.DateTime, default=datetime.utcnow)

    person = db.relationship('Person')

    def get_roles(self):
        return (['manager'] if self.is_manager else []) + [
            key for key in HUB_MEMBER_ROLES if key in self.roles.split(',')
        ]

    def set_role(self, role, on):
        if role == 'manager':
            self.is_manager = on
            return
        kept = set(self.roles.split(',')) - {''} - {role} | ({role} if on else set())
        self.roles = ','.join(key for key in HUB_MEMBER_ROLES if key in kept)


class HubEngagement(db.Model):
    __tablename__ = 'hub_engagements'
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), primary_key=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), primary_key=True, index=True)
    # The Status column in a group that works like the plan, chosen from the statuses of the group.
    status_id = db.Column(db.Integer, db.ForeignKey('hub_statuses.id'), nullable=True)

    engagement = db.relationship('Engagement')


class HubSub(db.Model):
    # An optional part of a group, such as a team. Members and engagements may be in several.
    __tablename__ = 'hub_subs'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), nullable=False, index=True)
    name = db.Column(db.String(40), nullable=False)
    color = db.Column(db.String(7), nullable=False)
    icon = db.Column(db.String(50), nullable=False, default='fas fa-sitemap')
    position = db.Column(db.Integer, nullable=False, default=0)

    people = db.relationship('HubSubPerson', cascade='all, delete-orphan')
    engagements = db.relationship('HubSubEngagement', cascade='all, delete-orphan')


class HubSubPerson(db.Model):
    __tablename__ = 'hub_sub_people'
    sub_id = db.Column(db.Integer, db.ForeignKey('hub_subs.id'), primary_key=True)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True, index=True)


class HubSubEngagement(db.Model):
    __tablename__ = 'hub_sub_engagements'
    sub_id = db.Column(db.Integer, db.ForeignKey('hub_subs.id'), primary_key=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), primary_key=True, index=True)


class HubMonthHours(db.Model):
    # Working hours per person in a month, where a group that works like the plan differs from the plan (training, for
    # example).
    __tablename__ = 'hub_month_hours'
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), primary_key=True)
    year = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.Integer, primary_key=True)
    hours = db.Column(db.Float, nullable=False)


class HubPlanner(db.Model):
    # Members who plan the tasks of one engagement of the group.
    __tablename__ = 'hub_planners'
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), primary_key=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), primary_key=True, index=True)
    person_id = db.Column(db.Integer, db.ForeignKey('persons.id'), primary_key=True, index=True)

    person = db.relationship('Person')


HUB_PRIORITIES = {'high': 'Yüksek', '': 'Normal', 'low': 'Düşük'}
HUB_ROLES = {'preparer': 'Preparer', 'reviewer': 'Reviewer'}


class HubTask(db.Model):
    __tablename__ = 'hub_tasks'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), nullable=False, index=True)
    engagement_id = db.Column(db.Integer, db.ForeignKey('engagements.id'), nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    status_id = db.Column(db.Integer, db.ForeignKey('hub_statuses.id'), nullable=True)
    preparer_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('persons.id'), nullable=True, index=True)
    # One budget for everyone on the task. The hours written on days count against it, and may be less or more.
    budget = db.Column(db.Float, nullable=False, default=0)
    start = db.Column(db.Date, nullable=True)
    end = db.Column(db.Date, nullable=True)
    priority = db.Column(db.String(10), nullable=False, default='')
    created_by = db.Column(db.String(100), nullable=False, default='')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    notes = db.relationship('HubNote', cascade='all, delete-orphan', order_by='HubNote.id')
    hours = db.relationship('HubHours', cascade='all, delete-orphan')
    loose = db.relationship('HubWeekHours', cascade='all, delete-orphan')
    tags = db.relationship('HubTaskTag', cascade='all, delete-orphan')


class HubNote(db.Model):
    # Notes under a task, oldest first. The name is copied so a note stays readable after its writer is gone.
    __tablename__ = 'hub_notes'
    id = db.Column(db.Integer, primary_key=True)
    task_id = db.Column(db.Integer, db.ForeignKey('hub_tasks.id'), nullable=False, index=True)
    text = db.Column(db.String(1000), nullable=False)
    user_id = db.Column(db.Integer, nullable=True)
    author = db.Column(db.String(100), nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class HubTaskLog(db.Model):
    """One change of a task. Names are copied, so the line stays readable after the task or the user is gone."""

    __tablename__ = 'hub_task_logs'
    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey('hub_groups.id'), nullable=False, index=True)
    task_id = db.Column(db.Integer, nullable=False, index=True)
    task_name = db.Column(db.String(200), nullable=False)
    engagement_id = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, nullable=True)
    user_name = db.Column(db.String(100), nullable=False, default='')
    action = db.Column(db.String(40), nullable=False)
    text = db.Column(db.String(1000), nullable=False, default='')
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class HubHours(db.Model):
    # Hours of one role on one day.
    __tablename__ = 'hub_hours'
    task_id = db.Column(db.Integer, db.ForeignKey('hub_tasks.id'), primary_key=True)
    role = db.Column(db.String(10), primary_key=True)
    day = db.Column(db.Date, primary_key=True, index=True)
    budget = db.Column(db.Float, nullable=False, default=0)
    actual = db.Column(db.Float, nullable=False, default=0)


class HubWeekHours(db.Model):
    # Hours written on a week that are not on a day. The week in the table is this plus its days, like a booking and its
    # daily split.
    __tablename__ = 'hub_week_hours'
    task_id = db.Column(db.Integer, db.ForeignKey('hub_tasks.id'), primary_key=True)
    role = db.Column(db.String(10), primary_key=True)
    week = db.Column(db.Date, primary_key=True, index=True)
    budget = db.Column(db.Float, nullable=False, default=0)
    actual = db.Column(db.Float, nullable=False, default=0)


class HubTaskTag(db.Model):
    __tablename__ = 'hub_task_tags'
    task_id = db.Column(db.Integer, db.ForeignKey('hub_tasks.id'), primary_key=True)
    tag_id = db.Column(db.Integer, db.ForeignKey('hub_tags.id'), primary_key=True)
