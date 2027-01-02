"""The columns someone can add to the plan tables, and their values.

To offer another detail, add it here; a new text field of a person (PERSON_TEXT in records.py) appears by itself."""

from datetime import date, timedelta

from flask import jsonify
from flask_login import current_user, login_required

from access import get_active_titles, visible_engagements, ws_id
from core import app
from database import db
from features import feature_on
from models import ENGAGEMENT_ROLES, Engagement, Person, PersonSkill
from pages.records import PERSON_TEXT
from pages.shared import get_unit_label

WEEKS = 13  # How far the hours of the Ekip Planı are added up; the dashboard starts with the same period.
# Added up by the page from its own cells, so they follow every change at once.
HOURS = {
    'team': [
        ('person-total', 'person', 'Toplam saat', f'Bu haftadan başlayarak {WEEKS} haftanın dolu saati'),
        ('person-free', 'person', 'Boş saat', f'Bu haftadan başlayarak {WEEKS} haftanın boş saati'),
    ],
    'plan': [
        ('person-total', 'person', 'Kişi saati', 'Kişinin bu işteki saatleri, planın bütün haftaları'),
        ('engagement-total', 'engagement', 'İş saati', 'İşteki herkesin saatleri, planın bütün haftaları'),
    ],
}
ADMINS_ONLY = {'guid'}  # Shown to admins only, as on the page of a person.


def person_columns():
    found = {'units': (f'{get_unit_label()} (kişi)', lambda p: ', '.join(p.get_departments()))}
    for key, (label, _) in PERSON_TEXT.items():
        if key not in ADMINS_ONLY or current_user.is_admin():
            found[key] = (label, lambda p, key=key: getattr(p, key))
    if feature_on('skills'):
        found['skills'] = ('Yetkinlikler', lambda p: ', '.join(sorted(row.skill.name for row in p.skills)))
    return found


def engagement_columns():
    found = {
        'client': ('Müşteri', lambda e: e.client),
        'ipower_code': ('iPower Code', lambda e: e.ipower_code),
        'status': ('Durum', lambda e: e.status),
        'units': (f'{get_unit_label()} (iş)', lambda e: ', '.join(e.get_units())),
    }
    for column, label in ENGAGEMENT_ROLES.items():
        name = column.removesuffix('_id')
        found[name] = (label, lambda e, name=name: getattr(getattr(e, name), 'name', None))
    return found


def column_name(kind, key):
    # Also part of a class and of a CSS variable.
    return f'{kind}-{key.replace("_", "-")}'


@app.context_processor
def column_context():
    def plan_columns(page):
        kinds = [('person', person_columns)] + ([('engagement', engagement_columns)] if page != 'availability' else [])
        name, monday = 'team' if page == 'availability' else 'plan', date.today() - timedelta(date.today().weekday())
        return dict(
            page=name,
            hours_from=monday.isoformat(),
            hours_to=(monday + timedelta(weeks=WEEKS - 1)).isoformat(),
            fields=[dict(name=key, of=of, label=label, hint=hint, hours=True) for key, of, label, hint in HOURS[name]]
            + [
                dict(name=column_name(kind, key), of=kind, label=label)
                for kind, columns in kinds
                for key, (label, _) in columns().items()
            ],
            titles=[t.name for t in get_active_titles()],  # Titles sort by rank, as in the settings.
        )

    return dict(plan_columns=plan_columns)


def column_values(kind, columns, records):
    return {
        record.id: {column_name(kind, key): value for key, (_, read) in columns.items() if (value := read(record))}
        for record in records
    }


@app.get('/api/plan-columns')
@login_required
def plan_column_values():
    people = Person.query.filter_by(workspace_id=ws_id()).options(
        db.selectinload(Person.departments), db.selectinload(Person.skills).joinedload(PersonSkill.skill)
    )
    jobs = visible_engagements().options(
        db.selectinload(Engagement.units),
        *(db.joinedload(getattr(Engagement, column.removesuffix('_id'))) for column in ENGAGEMENT_ROLES),
    )
    return jsonify(
        success=True,
        person=column_values('person', person_columns(), people),
        engagement=column_values('engagement', engagement_columns(), jobs),
    )
