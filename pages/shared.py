"""Small helpers that several pages need: weeks, numbers, checks of what was typed, and the undo of deletions."""

import json
import unicodedata
from datetime import date, timedelta
from secrets import token_hex

from flask import abort, request
from flask_login import current_user

from access import get_ws_weeks, ws_id
from bookings import checked_hours, totals_and_limits
from database import db
from models import AppSettings, Booking, BookingAudit, DailyAllocation, Person
from space import space_subs


APP_NAME, APP_NAME_LENGTH = 'RP Tool', 24


def get_demand_page_name():
    if not current_user.is_authenticated:
        return 'Ana Sayfa'
    name = AppSettings.get(ws_id(), 'demand_page_name', '')
    return name if name else 'Engagement Planı'


def get_unit_label():
    if space_subs():
        return 'Subhub'
    return AppSettings.get(ws_id(), 'unit_label', '') or 'Ünite'


def get_app_name():
    """What the app is called in the menu of this workspace."""
    return (AppSettings.get(ws_id(), 'app_name', '') if current_user.is_authenticated else '') or APP_NAME


def allocations_by_booking(query):
    grouped = {}
    for booking_id, day, hours in query.join(DailyAllocation, DailyAllocation.booking_id == Booking.id).with_entities(
        DailyAllocation.booking_id, DailyAllocation.day, DailyAllocation.hours
    ):
        grouped.setdefault(booking_id, {})[day] = hours
    return grouped


def requested_people():
    # ?people=1,2 returns the same page with only those people's rows, so an edit can refresh them without the whole
    # plan.
    if 'people' not in request.args:
        return None
    ids = request.args['people'].split(',')
    if len(ids) > 50 or any(not (pid.isascii() and pid.isdigit() and len(pid) < 10) for pid in ids):
        abort(400)
    return [int(pid) for pid in ids]


def record_deletion(action, person=None, engagement=None):
    record = person or engagement
    bookings = [b.hours for b in record.bookings if b.hours > 0]
    db.session.add(
        BookingAudit(
            workspace_id=ws_id(),
            batch=token_hex(12),
            user_id=current_user.id,
            user_name=current_user.display_name,
            action=action,
            person_id=person.id if person else None,
            person_name=person.name if person else '',
            engagement_id=engagement.id if engagement else None,
            engagement_name=engagement.name if engagement else '',
            before=json.dumps(dict(deleted=len(bookings), hours=round(sum(bookings), 2))),
        )
    )


def fold_text(value):
    # "ayse" finds "Ayşe"; the dotless ı has no accent to strip, so it is mapped by hand.
    text = unicodedata.normalize(
        'NFKD', (value or '').translate(str.maketrans({'I': 'i', 'İ': 'i', 'ı': 'i'})).casefold()
    )
    return ''.join(c for c in text if not unicodedata.combining(c))


FIND_WEEKS_MAX = 26


def monday(value):
    day = date.fromisoformat(value)
    return day - timedelta(days=day.weekday())


def staffing_period(first, count):
    # Accepts any day of the first week; the whole period has to be visible in the plan.
    start, count = monday(first), int(count)
    if not 1 <= count <= FIND_WEEKS_MAX:
        raise ValueError(f'Süre 1 ile {FIND_WEEKS_MAX} hafta arasında olmalı.')
    weeks = [start + timedelta(weeks=i) for i in range(count)]
    plan = get_ws_weeks()
    if not plan or weeks[0] < plan[0] or weeks[-1] > plan[-1]:
        raise ValueError(
            f'Dönem planlama aralığında olmalı: {plan[0]:%d/%m/%Y} – {plan[-1] + timedelta(days=4):%d/%m/%Y}.'
            if plan
            else 'Planlama aralığı boş.'
        )
    return weeks


def positive_hours(value):
    hours = checked_hours(value)
    if not hours:
        raise ValueError('Haftalık saat 0’dan büyük olmalı.')
    return hours


def current_monday():
    today = date.today()
    return today - timedelta(days=today.weekday())


def workspace_person(value, active=True):
    person = Person.query.filter_by(id=int(value), workspace_id=ws_id()).first() if value else None
    if person is None or active and not person.is_active:
        raise ValueError('Aktif bir kişi seç.')
    return person


def person_weeks(person, engagement_id, weeks):
    """Load per week: the total is shared with requesters, the other engagements' names are not."""
    totals, caps = totals_and_limits(weeks)
    own = {
        b.week_start: b
        for b in Booking.query.filter(
            Booking.person_id == person.id,
            Booking.engagement_id == engagement_id,
            Booking.week_start.in_(weeks),
            Booking.hours > 0,
        )
    }
    return [
        dict(
            week=w.isoformat(),
            label=w.strftime('%d/%m/%Y'),
            cap=caps.week(person.id, w),
            load=round(totals.get((person.id, w), 0), 2),
            current=round(own[w].hours, 2) if w in own else 0,
        )
        for w in weeks
    ]


def clean_text(data, key, label, limit, current=None):
    """Optional text field: a missing key keeps the saved value, an empty one clears it."""
    if key not in data:
        return current
    value = data[key]
    if value is not None and not isinstance(value, str):
        raise ValueError(f'{label} geçersiz.')
    value = ' '.join((value or '').split())
    if len(value) > limit:
        raise ValueError(f'{label} en fazla {limit} karakter olabilir.')
    return value or None


def next_position(model):
    return (db.session.query(db.func.max(model.sort_order)).filter(model.workspace_id == ws_id()).scalar() or 0) + 1


def import_key(value):
    return ' '.join((value or '').split()).casefold()
