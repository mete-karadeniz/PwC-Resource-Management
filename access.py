"""Who sees which engagements and units, and Turkish sorting. Shared by the plan (pages/) and the Hub (hub.py)."""

import json
import unicodedata
from collections import namedtuple
from datetime import date, datetime, timedelta

from flask import has_request_context, request
from flask_login import current_user

from database import db
from models import (
    ENGAGEMENT_ROLES,
    AppSettings,
    Booking,
    Engagement,
    EngagementUnit,
    HubMonthHours,
    HubPlanner,
    MonthlyCapacity,
    Person,
    PersonDepartment,
    Title,
    Unit,
)
from space import OTHER_UNIT, group_space, space_id, space_subs

SubUnit = namedtuple('SubUnit', 'short_name long_name color icon', defaults=('fas fa-sitemap',))


DASHBOARD_RANGES = {
    '4': 'Önümüzdeki 4 hafta',
    '13': 'Önümüzdeki 13 hafta',
    '26': 'Önümüzdeki 26 hafta',
    'all': 'Tüm plan',
}


DATES_COOKIE = 'planner_dates'
SHORT_MONTHS = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')


def date_style():
    # Chosen in the personal settings and kept in this browser: 28/12 (dmy) or Ara 28 (mon).
    return 'mon' if has_request_context() and request.cookies.get(DATES_COOKIE) == 'mon' else 'dmy'


def grid_day(day):
    """A day in the headings of the grids. gridDay() in main.js writes the same."""
    return f'{SHORT_MONTHS[day.month - 1]} {day.day:02d}' if date_style() == 'mon' else f'{day:%d/%m}'


def ws_id():
    return current_user.workspace_id


def get_ws_weeks():
    wid = ws_id()
    start_str = AppSettings.get(wid, 'week_start', '')
    end_str = AppSettings.get(wid, 'week_end', '')
    start_date = None
    end_date = None
    if start_str:
        try:
            start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if end_str:
        try:
            end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if not start_date:
        today = date.today()
        start_date = today - timedelta(days=today.weekday())
    if not end_date:
        end_date = start_date + timedelta(weeks=52)
    start_date = start_date - timedelta(days=start_date.weekday())
    end_date = end_date - timedelta(days=end_date.weekday())
    weeks = []
    current = start_date
    while current <= end_date:
        weeks.append(current)
        current += timedelta(weeks=1)
    return weeks


def month_limits():
    raw = AppSettings.get(ws_id(), 'weekly_month_limits', '')
    return json.loads(raw) if raw else [45] * 4 + [40] * 8


def hours_per_month():
    """Working hours per person as {(year, month): hours}, used by Utilization. A group's own months replace those of
    the plan."""
    found = {(c.year, c.month): c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=ws_id())}
    if group_space():
        found.update(
            {(row.year, row.month): row.hours for row in HubMonthHours.query.filter_by(group_id=group_space())}
        )
    return found


def weekly_limit(w, limits):
    return sum(limits[(w + timedelta(days=i)).month - 1] / 5 for i in range(5))


TR_ALPHABET = {c: i for i, c in enumerate('abcçdefgğhıijklmnoöprsştuüvyz')}


def turkish_sort_key(value):
    value = unicodedata.normalize('NFC', value or '').translate(str.maketrans({'I': 'ı', 'İ': 'i'})).casefold()
    return tuple((0, TR_ALPHABET[c]) if c in TR_ALPHABET else (1, ord(c)) for c in value)


def get_active_units():
    if not current_user.is_authenticated:
        return []
    if subs := space_subs():
        return [SubUnit(s.name, s.name, s.color, s.icon) for s in subs['subs']] + (
            [SubUnit(OTHER_UNIT, 'Subhub’ı olmayanlar', '#8a8a8a')]
            if subs['loose'] and OTHER_UNIT not in {s.name for s in subs['subs']}
            else []
        )
    units = Unit.query.filter_by(workspace_id=ws_id(), is_active=True).order_by(Unit.sort_order, Unit.short_name)
    if group_space():
        # A group without subhubs shows the units of its own engagements and members.
        units = units.filter(
            db.or_(
                Unit.short_name.in_(
                    db.select(EngagementUnit.unit).where(EngagementUnit.engagement_id.in_(db.select(Engagement.id)))
                ),
                Unit.short_name.in_(
                    db.select(PersonDepartment.department).where(PersonDepartment.person_id.in_(db.select(Person.id)))
                ),
            )
        )
    return units.all()


def get_active_titles():
    if not current_user.is_authenticated:
        return []
    return Title.query.filter_by(workspace_id=ws_id(), is_active=True).order_by(Title.sort_order, Title.name).all()


def person_sorter():
    ranks = {t.name: t.sort_order for t in get_active_titles()}

    def key(person):
        return (
            ranks.get(person.title) is None,
            ranks.get(person.title) or 0,
            turkish_sort_key(person.title),
            turkish_sort_key(person.name),
            person.id,
        )

    return key


def in_units(codes):
    # Filter for engagements that belong to at least one of these units.
    if subs := space_subs():
        return Engagement.id.in_([eid for eid, names in subs['engagements'].items() if set(names) & set(codes)])
    return Engagement.id.in_(db.select(EngagementUnit.engagement_id).where(EngagementUnit.unit.in_(codes)))


def people_in(unit):
    # Filter for people who belong to this unit.
    if subs := space_subs():
        return Person.id.in_([pid for pid, names in subs['people'].items() if unit in names])
    return Person.departments.any(PersonDepartment.department == unit)


HIDDEN_WORK = 'Başka iş'


def visible_work():
    """Filter for the engagements this account may see by name. Other people's jobs still count as load, without a
    name."""
    if not current_user.has_limited_view():
        return db.true()
    if not current_user.person_id:
        return db.false()
    if current_user.can_edit_plan():
        return in_units(current_user.person.get_departments())
    booked = Engagement.id.in_(
        db.select(Booking.engagement_id).where(
            Booking.person_id == current_user.person_id, Booking.space_id == space_id(), Booking.hours > 0
        )
    )
    if current_user.current_role != 'planner':
        return booked
    if group_space():
        return db.or_(booked, planned_here())
    return db.or_(*(getattr(Engagement, column) == current_user.person_id for column in ENGAGEMENT_ROLES))


def planned_here():
    # In a group, planners are chosen per engagement in its setup.
    return Engagement.id.in_(
        db.select(HubPlanner.engagement_id).where(
            HubPlanner.group_id == group_space(), HubPlanner.person_id == current_user.person_id
        )
    )


def requestable_engagements():
    """Engagements this account may open requests for. In a group, a planner's own bookings elsewhere do not count."""
    query = visible_engagements()
    return query.filter(planned_here()) if group_space() and not current_user.can_edit_plan() else query


def visible_engagements():
    return Engagement.query.filter(Engagement.workspace_id == ws_id(), visible_work())


def visible_names():
    # Ids of the engagements that may be shown by name; the rest is HIDDEN_WORK.
    return {eid for (eid,) in visible_engagements().with_entities(Engagement.id)}


def visible_units():
    """Units this account works with: its person's units, plus the units of its own engagements for planners and
    users."""
    units = get_active_units()
    if not units or not current_user.has_limited_view():
        return units
    if not current_user.person_id:
        return []
    own = set(current_user.person.get_departments())
    if space_subs():
        own.update(unit for e in visible_engagements() for unit in e.get_units())
    elif not current_user.can_edit_plan():
        own |= {
            unit
            for (unit,) in db.session.query(EngagementUnit.unit).filter(
                EngagementUnit.engagement_id.in_(visible_engagements().with_entities(Engagement.id))
            )
        }
    return [u for u in units if u.short_name in own]
