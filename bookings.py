"""Rules every booking follows, shared by the pages of the plan and by the modules that advise on or rearrange the plan.

Every change goes through remember_booking_change(), which writes the history and the undo in the same transaction.
"""

import json
from datetime import date, datetime, timedelta
from functools import wraps
import math
from secrets import token_hex

from flask import flash, jsonify, redirect, request, url_for
from flask_login import current_user
from sqlalchemy import text

from access import people_in, person_sorter, turkish_sort_key, visible_engagements, ws_id
from capacity import Capacity
from database import db
from models import (
    Booking,
    BookingAudit,
    BookingUndo,
    DailyAllocation,
    DemandAssignment,
    Engagement,
    Person,
    PersonSkill,
    StaffingDemand,
    User,
    Workspace,
)
from space import space_id


def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Giriş yapın'}), 401
        if not current_user.is_admin():
            if request.is_json or request.path.startswith('/api/'):
                return jsonify({'success': False, 'error': 'Admin yetkisi gerekli'}), 403
            flash('Admin yetkisi gerekli.', 'error')
            return redirect(url_for('merge'))
        return f(*args, **kwargs)

    return decorated


def role_required(allowed, message):
    def decorator(f):
        @wraps(f)
        def decorated(*args, **kwargs):
            if not current_user.is_authenticated:
                return jsonify({'success': False, 'error': 'Giriş yapın'}), 401
            if not allowed(current_user):
                if request.is_json or request.path.startswith('/api/'):
                    return jsonify({'success': False, 'error': message}), 403
                flash(message, 'error')
                return redirect(url_for('merge'))
            return f(*args, **kwargs)

        return decorated

    return decorator


plan_editor_required = role_required(
    lambda user: user.can_edit_plan(), 'Bu işlem için Resourcer veya Admin yetkisi gerekli.'
)


requester_required = role_required(lambda user: user.can_request(), 'Talep açmak için Planner yetkisi gerekli.')


def workload_color(total, capacity):
    if round(total - capacity, 2) > 0:
        return 'red'
    return 'yellow' if capacity > 0 and total >= capacity * 0.85 else 'green'


def scoped_bookings():
    return (
        Booking.query.join(Person, Booking.person_id == Person.id)
        .join(Engagement, Booking.engagement_id == Engagement.id)
        .filter(Person.workspace_id == ws_id(), Engagement.workspace_id == ws_id())
    )


BOOKING_TYPES = {'final': 'Final', 'ghost': 'Ghost', 'stock': 'Stok'}


def plan_booking_types():
    raw = request.args.get('types')
    if raw is None:
        return tuple(BOOKING_TYPES)
    keys = set(raw.split(','))
    return tuple(kind for kind in BOOKING_TYPES if kind in keys)


def plan_display_bookings(query):
    # Only display queries use this filter. Booking mutations and workload checks use the full plan.
    kinds = plan_booking_types()
    if len(kinds) == len(BOOKING_TYPES):
        return query
    return query.filter(Booking.booking_type.in_(kinds))


def totals_and_limits(weeks, *, display=False, people=None):
    caps = Capacity(weeks)
    if not weeks:
        return {}, caps
    query = plan_display_bookings(scoped_bookings()) if display else scoped_bookings()
    if people is not None:
        query = query.filter(Booking.person_id.in_(people))
    totals = dict(
        ((p, w), float(h or 0))
        for p, w, h in query.with_entities(Booking.person_id, Booking.week_start, db.func.sum(Booking.hours))
        .filter(Booking.week_start.between(min(weeks), max(weeks)))
        .group_by(Booking.person_id, Booking.week_start)
        .all()
    )
    return totals, caps


def checked_hours(value, max_hours=168):
    if isinstance(value, bool):
        raise ValueError('Geçersiz saat.')
    h = float(value)
    if not math.isfinite(h) or not 0 <= h <= max_hours:
        raise ValueError(f'Saat 0 ile {max_hours} arasında olmalı.')
    return round(h, 2)


def time_off(caps, pid, week, day=None):
    """The holidays and leave of one week or day as a line for the booking window."""
    days = range(5) if day is None else [day]
    away = caps.away(pid, week)
    holidays = list(dict.fromkeys(name for i, name in enumerate(caps.holidays(week)) if name and i in days))
    leave = [away[i] for i in days if away and away[i]]
    return ' · '.join(holidays + ([f'{len(leave)} gün izin' if day is None else leave[0]] if leave else []))


def lock_booking_writes():
    # Serialize booking mutations per workspace (SQLite has a database-wide writer lock).
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('BEGIN IMMEDIATE'))
    else:
        Workspace.query.filter_by(id=ws_id()).with_for_update().one()


def booking_at(pid, eid, w):
    return Booking.query.filter_by(person_id=pid, engagement_id=eid, week_start=w).first()


def bookings_for(keys):
    """booking_at for the cells of a change. From hundreds of weeks on, everything of these people is read at once."""
    if len(keys) < 200:
        return booking_at
    people, found = list({key[0] for key in keys}), {}
    for i in range(0, len(people), 500):
        rows = Booking.query.options(db.selectinload(Booking.daily_allocations))
        for b in rows.filter(Booking.person_id.in_(people[i : i + 500])):
            found[b.person_id, b.engagement_id, b.week_start] = b
    return lambda pid, eid, w: found.get((pid, eid, w))


def booking_state(b):
    if b is None:
        return None
    return dict(
        id=b.id,
        hours=b.hours,
        color=b.color,
        note=b.note,
        booking_type=b.booking_type,
        block_start=b.block_start,
        daily=sorted((a.day.isoformat(), a.hours) for a in b.daily_allocations),
    )


def state_key(pid, eid, week):
    return (pid, eid, week.isoformat())


def restore_booking_state(pid, eid, w, booking, state):
    if state is None:
        if booking is not None:
            db.session.delete(booking)
        return
    if booking is None:
        booking = Booking(person_id=pid, engagement_id=eid, week_start=w)
        db.session.add(booking)
    booking.hours, booking.color, booking.note = state['hours'], state['color'], state['note']
    booking.booking_type = state.get('booking_type', 'final')
    booking.block_start = state.get('block_start', False)
    want = {date.fromisoformat(day): hours for day, hours in state['daily']}
    for allocation in list(booking.daily_allocations):
        if allocation.day in want:
            allocation.hours = want.pop(allocation.day)
        else:
            booking.daily_allocations.remove(allocation)
    booking.daily_allocations.extend(DailyAllocation(day=d, hours=h) for d, h in want.items())


AUDIT_ACTIONS = {
    'save_booking': 'Saat girişi',
    'bulk_save_booking': 'Saat girişi',
    'save_grid_days': 'Günlük saat girişi',
    'save_daily_allocation': 'Günlere dağıtma',
    'copy_engagement_week': 'Hafta kopyalama',
    'paste_booking_weeks': 'Yapıştırma',
    'replace_engagement_person': 'Kişi değiştirme',
    'undo_booking_change': 'Geri alma',
    'add_person_to_engagement': 'Kişi ekleme',
    'assign_available_person': 'Uygun kişi atama',
    'advice.apply_balance': 'Yük dengeleme',
    'scenarios.apply_scenario': 'Senaryo uygulama',
    'booking_import': 'Booking yükleme',
    'scenarios.add_scenario': 'Taslak plan',
    'approve_request': 'Talep onayı',
}

BOOKING_ACTIONS = {'delete': 'Booking silme', 'even': 'Günlere eşit dağıtma', 'sequential': 'Günlere sırayla dağıtma'}

BLOCK_ACTIONS = {
    'move': 'Taşıma',
    'resize': 'Süre değiştirme',
    'split': 'Bölme',
    'transfer': 'Devretme',
    'merge': 'Birleştirme',
}


def record_audit(entries, action=None):
    # Called inside the booking transaction, so history and plan are saved or rolled back together.
    if not entries:
        return
    if action is None and request.endpoint == 'change_team_booking_block':
        action = BLOCK_ACTIONS.get((request.get_json(silent=True) or {}).get('action'))
    if action is None and request.endpoint == 'booking_action':
        action = BOOKING_ACTIONS.get((request.get_json(silent=True) or {}).get('action'))
    action = action or AUDIT_ACTIONS.get(request.endpoint, 'Booking değişikliği')
    names = lambda model, ids: (
        dict(db.session.query(model.id, model.name).filter(model.id.in_(ids)).all()) if ids else {}
    )
    people = names(Person, {e['key'][0] for e in entries})
    engagements = names(Engagement, {e['key'][1] for e in entries})
    batch, now = token_hex(12), datetime.utcnow()
    dump = lambda state: json.dumps(state, ensure_ascii=False) if state is not None else None
    for entry in entries:
        pid, eid, raw = entry['key']
        db.session.add(
            BookingAudit(
                workspace_id=ws_id(),
                batch=batch,
                created_at=now,
                user_id=current_user.id,
                user_name=current_user.display_name,
                action=action,
                person_id=pid,
                person_name=people.get(pid, ''),
                engagement_id=eid,
                engagement_name=engagements.get(eid, ''),
                week_start=date.fromisoformat(raw) if raw else None,
                before=dump(entry['before']),
                after=dump(entry['after']),
            )
        )


class StaleBooking(ValueError):
    """The page that sent this change was showing an older booking."""


def stale_response(exc):
    db.session.rollback()
    return jsonify(success=False, stale=True, error=str(exc)), 409


def remember_booking_change(before):
    db.session.flush()
    changes = []
    find = bookings_for(before)
    for (pid, eid, raw), old in before.items():
        new = booking_state(find(pid, eid, date.fromisoformat(raw)))
        if old != new:
            changes.append(dict(key=[pid, eid, raw], before=old, after=new))
    if not changes:
        return None
    record_audit(changes)
    # Invalidate even if someone later returns the hours to the prior values.
    keys = {tuple(item['key']) for item in changes}
    for item in (
        BookingUndo.query.join(User).filter(User.workspace_id == ws_id(), BookingUndo.space_id == space_id()).all()
    ):
        if item.expires < datetime.utcnow() or any(tuple(row['key']) in keys for row in json.loads(item.payload)):
            db.session.delete(item)
    db.session.flush()
    prior = db.session.get(BookingUndo, current_user.id)
    if prior is None:
        prior = BookingUndo(user_id=current_user.id)
        db.session.add(prior)
    prior.token = token_hex(24)
    prior.space_id = space_id()
    prior.payload = json.dumps(changes, ensure_ascii=False)
    prior.expires = datetime.utcnow() + timedelta(seconds=60)
    return prior.token


def demand_fill():
    # People who were assigned to a demand and still have hours in its period.
    return dict(
        db.session.query(DemandAssignment.demand_id, db.func.count(db.distinct(DemandAssignment.person_id)))
        .join(StaffingDemand, StaffingDemand.id == DemandAssignment.demand_id)
        .join(
            Booking,
            db.and_(
                Booking.person_id == DemandAssignment.person_id,
                Booking.engagement_id == StaffingDemand.engagement_id,
                Booking.week_start.between(StaffingDemand.first_week, StaffingDemand.last_week),
                Booking.hours > 0,
            ),
        )
        .filter(StaffingDemand.workspace_id == ws_id())
        .group_by(DemandAssignment.demand_id)
        .all()
    )


def fitting_hours(caps, week, hours):
    """A public holiday shortens the week for everyone, so a full-time request asks for less in that week."""
    return min(hours, caps[week]) if any(caps.holidays(week)) else hours


def experience(engagement):
    """Who worked on this engagement or for its client, in any week: ({person: weeks on it}, {person: weeks for the
    client}). Only work this account may see."""
    if engagement is None:
        return {}, {}
    weeks = lambda rule: dict(
        db.session.query(Booking.person_id, db.func.count(db.distinct(Booking.week_start)))
        .join(Engagement, Engagement.id == Booking.engagement_id)
        .filter(Booking.hours > 0, rule)
        .group_by(Booking.person_id)
        .all()
    )
    others = [
        e.id
        for e in visible_engagements()
        if e.id != engagement.id
        and e.client
        and engagement.client
        and turkish_sort_key(e.client) == turkish_sort_key(engagement.client)
    ]
    return weeks(Booking.engagement_id == engagement.id), weeks(Booking.engagement_id.in_(others)) if others else {}


def rank_people(weeks, hours, title='', unit='', engagement_id=None, skills=()):
    """People for a job, best first: those who fit every week, then by what speaks for them. Every reason is named."""
    query = Person.query.options(
        db.selectinload(Person.departments), db.selectinload(Person.skills).joinedload(PersonSkill.skill)
    ).filter_by(workspace_id=ws_id(), is_active=True)
    if title:
        query = query.filter(Person.title == title)
    if unit:
        query = query.filter(people_in(unit))
    for sid in skills:
        query = query.filter(Person.id.in_(db.select(PersonSkill.person_id).where(PersonSkill.skill_id == sid)))
    totals, caps = totals_and_limits(weeks)
    engagement = visible_engagements().filter(Engagement.id == engagement_id).first() if engagement_id else None
    busy, jobs = set(), {}
    for pid, eid, count in (
        scoped_bookings()
        .with_entities(Booking.person_id, Booking.engagement_id, db.func.count())
        .filter(Booking.week_start.in_(weeks), Booking.hours > 0)
        .group_by(Booking.person_id, Booking.engagement_id)
    ):
        jobs[pid] = jobs.get(pid, 0) + 1
        if eid == engagement_id:
            busy.add(pid)
    here, client = experience(engagement)
    units = set(engagement.get_units()) if engagement else set()
    rows = []
    for person in sorted(query, key=person_sorter()):
        slots = []
        for w in weeks:
            load = round(totals.get((person.id, w), 0), 2)
            cap = caps.week(person.id, w)
            free = round(max(0, cap - load), 2)
            slots.append(
                dict(
                    week=w,
                    load=load,
                    cap=cap,
                    free=free,
                    off=time_off(caps, person.id, w),
                    state='green' if free >= fitting_hours(caps, w, hours) else 'yellow' if free > 0 else 'red',
                )
            )
        fit, assigned, score, reasons = sum(s['state'] == 'green' for s in slots), person.id in busy, 0, []
        if engagement and not assigned:
            if person.id in here:
                score += 40
                reasons.append(f'Bu işte {here[person.id]} haftası var')
            if person.id in client:
                score += 20 + min(10, client[person.id])
                reasons.append(f'{engagement.client} için {client[person.id]} haftası var')
            if units & set(person.get_departments()):
                score += 8
                reasons.append('Aynı ünite')
        if skills:
            reasons.append(', '.join(row.skill.name for row in person.skills if row.skill_id in skills))
        # Few other jobs in the period: less switching between clients.
        others = jobs.get(person.id, 0) - assigned
        if engagement and not assigned:
            score += max(0, 6 - 2 * others)
            reasons.append('Dönemde başka işi yok' if not others else f'Dönemde {others} işi daha var')
        rows.append(
            dict(
                person=person,
                slots=slots,
                fit=fit,
                free=round(sum(s['free'] for s in slots) / len(slots), 1),
                assigned=assigned,
                score=score,
                reasons=reasons,
            )
        )
    # Sorting is stable: equal people keep the title and name order used everywhere else.
    rows.sort(key=lambda row: (row['assigned'], -row['fit'], -row['score'], -row['free']))
    return rows
