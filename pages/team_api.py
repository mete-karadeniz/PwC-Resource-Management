"""Who works on an engagement: adding and replacing people, and moving, resizing or splitting blocks of weeks."""

import hashlib
import json
from datetime import date, timedelta

from flask import jsonify, request
from flask_login import current_user
from itsdangerous import BadSignature, URLSafeTimedSerializer

from access import HIDDEN_WORK, get_ws_weeks, person_sorter, visible_engagements, visible_names, ws_id
from bookings import (
    booking_at,
    booking_state,
    checked_hours,
    lock_booking_writes,
    plan_editor_required,
    record_audit,
    remember_booking_change,
    restore_booking_state,
    scoped_bookings,
    state_key,
    totals_and_limits,
    workload_color,
)
from core import app
from database import db
from models import Booking, BookingUndo, Engagement, Person
from pages.booking_checks import booking_context, require_visible_booking
from pages.requests import follow_demands


@app.get('/api/engagement/<int:eid>/people-options')
@plan_editor_required
def engagement_people_options(eid):
    engagement = visible_engagements().filter_by(id=eid).first()
    if not engagement:
        return jsonify(success=False, error='Engagement bulunamadı.'), 404
    assigned = {
        pid
        for (pid,) in scoped_bookings()
        .with_entities(Booking.person_id)
        .filter(Booking.engagement_id == eid)
        .distinct()
        .all()
    }
    people = (
        Person.query.options(db.selectinload(Person.departments))
        .filter_by(workspace_id=ws_id(), is_active=True)
        .order_by(Person.name, Person.id)
        .all()
    )
    return jsonify(
        success=True,
        units=engagement.get_units(),
        people=[
            dict(id=person.id, name=person.name, title=person.title, units=sorted(person.get_departments()))
            for person in sorted(people, key=person_sorter())
            if person.id not in assigned
        ],
    )


@app.route('/api/engagement/<int:eid>/add-person', methods=['POST'])
@plan_editor_required
def add_person_to_engagement(eid):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error='Geçersiz kişi seçimi.'), 400
    ids = data.get('person_ids', [data.get('person_id')])
    if (
        not isinstance(ids, list)
        or not 1 <= len(ids) <= 100
        or any(type(i) is not int or not 0 < i < 2**31 for i in ids)
    ):
        return jsonify(success=False, error='1–100 geçerli kişi seçin.'), 400
    ids = set(ids)
    lock_booking_writes()
    e = visible_engagements().filter_by(id=eid).first()
    people = Person.query.filter(Person.workspace_id == ws_id(), Person.is_active.is_(True), Person.id.in_(ids)).all()
    if not e or len(people) != len(ids):
        db.session.rollback()
        return jsonify(success=False, error='Engagement veya seçilen aktif kişiler bulunamadı.'), 404
    assigned = {
        pid
        for (pid,) in scoped_bookings()
        .with_entities(Booking.person_id)
        .filter(Booking.engagement_id == eid, Booking.person_id.in_(ids))
        .distinct()
        .all()
    }
    weeks = get_ws_weeks()
    today = date.today()
    week = weeks[0] if weeks else today - timedelta(days=today.weekday())
    db.session.add_all(
        [Booking(person_id=pid, engagement_id=eid, week_start=week, hours=0) for pid in sorted(ids - assigned)]
    )
    record_audit([dict(key=[pid, eid, None], before=None, after=None) for pid in sorted(ids - assigned)])
    db.session.commit()
    return jsonify(success=True, added=len(ids - assigned))


@app.post('/api/engagement/<int:eid>/replace-person')
@plan_editor_required
def replace_engagement_person(eid):
    data = request.get_json(silent=True)
    try:
        old_id, new_id = data['source_id'], data['target_id']
        if any(type(i) is not int or not 0 < i < 2**31 for i in (old_id, new_id)) or old_id == new_id:
            raise ValueError
        token = data.get('preview_token')
        if token is not None and not isinstance(token, str):
            raise ValueError
    except (TypeError, KeyError, ValueError):
        return jsonify(success=False, error='İki farklı kişi seç.'), 400
    if token is not None:
        lock_booking_writes()

    def reject(message, status):
        db.session.rollback()
        return jsonify(success=False, error=message), status

    engagement = visible_engagements().filter_by(id=eid).first()
    people = {
        person.id: person
        for person in Person.query.filter(Person.workspace_id == ws_id(), Person.id.in_([old_id, new_id])).all()
    }
    if not engagement or len(people) != 2 or not people[new_id].is_active:
        return reject('Engagement veya seçilen aktif kişi bulunamadı.', 404)
    query = scoped_bookings().filter(Booking.engagement_id == eid)
    rows = (
        query.options(db.selectinload(Booking.daily_allocations))
        .filter(Booking.person_id == old_id)
        .order_by(Booking.week_start)
        .all()
    )
    if not rows:
        return reject('Bu kişinin engagement üzerinde devredilecek booking’i yok.', 404)
    if query.filter(Booking.person_id == new_id).first():
        return reject('Seçilen kişi bu engagement’a zaten atanmış. Mevcut kayıtların üzerine yazılmadı.', 409)
    weeks = [row.week_start for row in rows if row.hours > 0]
    totals, caps = totals_and_limits(weeks)
    load = [
        (
            row.week_start.isoformat(),
            round(totals.get((new_id, row.week_start), 0) + row.hours, 2),
            caps.week(new_id, row.week_start),
        )
        for row in rows
        if row.hours > 0
    ]
    over = [dict(week=w, hours=h, capacity=cap) for w, h, cap in load if workload_color(h, cap) == 'red']
    state = [(row.week_start.isoformat(), booking_state(row)) for row in rows]
    snapshot = hashlib.sha256(json.dumps([state, load], sort_keys=True).encode()).hexdigest()
    proof = [ws_id(), current_user.id, eid, old_id, new_id, snapshot]
    signer = URLSafeTimedSerializer(app.secret_key, salt='replace-person-v1')
    if token is None:
        by_person_week, named = {}, visible_names()
        if weeks:
            other = (
                scoped_bookings()
                .options(db.joinedload(Booking.engagement))
                .filter(
                    Booking.person_id.in_([old_id, new_id]),
                    Booking.week_start.in_(weeks),
                    Booking.engagement_id != eid,
                    Booking.hours > 0,
                )
                .order_by(Engagement.name, Booking.id)
                .all()
            )
            for item in other:
                by_person_week.setdefault((item.person_id, item.week_start), []).append(
                    dict(name=item.engagement.name if item.engagement_id in named else HIDDEN_WORK, hours=item.hours)
                )
        transfers = {row.week_start: row.hours for row in rows if row.hours > 0}
        comparison = []
        for w in weeks:
            current = round(totals.get((new_id, w), 0), 2)
            projected = round(current + transfers[w], 2)
            comparison.append(
                dict(
                    week=w.isoformat(),
                    label=w.strftime('%d/%m/%Y'),
                    transfer=transfers[w],
                    current=current,
                    projected=projected,
                    capacity=caps.week(new_id, w),
                    over=workload_color(projected, caps.week(new_id, w)) == 'red',
                    source_other=by_person_week.get((old_id, w), []),
                    target_other=by_person_week.get((new_id, w), []),
                )
            )
        return jsonify(
            success=True,
            preview_token=signer.dumps(proof),
            bookings=len(weeks),
            hours=round(sum(row.hours for row in rows), 2),
            over=over,
            comparison=comparison,
        )
    try:
        if signer.loads(token, max_age=300) != proof:
            raise BadSignature('changed')
    except BadSignature:
        return reject('Booking veya kapasite değişmiş; önizlemeyi yeniden al.', 409)
    # Move the same records, so allocations, notes, booking types and IDs are retained.
    before = {state_key(old_id, eid, row.week_start): old for row, (_, old) in zip(rows, state)}
    before.update({state_key(new_id, eid, row.week_start): None for row in rows})
    for row in rows:
        row.person_id = new_id
    follow_demands(eid, old_id, new_id)
    # Existing undo requires active owners. Deactivated sources remain replaceable, but not undoable.
    undo = remember_booking_change(before)
    if not people[old_id].is_active and undo:
        db.session.delete(db.session.get(BookingUndo, current_user.id))
        undo = None
    db.session.commit()
    return jsonify(success=True, bookings=len(weeks), undo_token=undo)


@app.get('/api/team-booking/options')
@plan_editor_required
def team_booking_options():
    wid = ws_id()
    return jsonify(
        success=True,
        engagements=[
            dict(id=e.id, name=e.name, unit=e.unit_text)
            for e in visible_engagements()
            .options(db.selectinload(Engagement.units))
            .order_by(Engagement.name, Engagement.id)
        ],
        people=[
            dict(id=p.id, name=p.name)
            for p in Person.query.filter_by(workspace_id=wid, is_active=True).order_by(Person.name, Person.id)
        ],
    )


@app.post('/api/team-booking/block')
@plan_editor_required
def change_team_booking_block():
    data = request.get_json(silent=True)

    def fail(message, status=400):
        db.session.rollback()
        return jsonify(success=False, error=message), status

    try:
        action = data['action']
        commit = data.get('preview_token')
        if action not in ('move', 'resize', 'split', 'transfer', 'merge') or (
            commit is not None and not isinstance(commit, str)
        ):
            raise ValueError('Geçersiz işlem.')
        if commit is not None:
            lock_booking_writes()
        person, eng, start = booking_context(
            dict(person_id=data['person_id'], engagement_id=data['engagement_id'], week_start=data['first'])
        )
        plan = get_ws_weeks()
        position = {w: i for i, w in enumerate(plan)}

        def span(first, last):
            if first not in position or last not in position or not 0 <= position[last] - position[first] < 100:
                raise ValueError('Plan aralığından sıralı 1–100 hafta seç.')
            return plan[position[first] : position[last] + 1]

        origin = span(start, date.fromisoformat(data['last']))
        source = {w: booking_at(person.id, eng.id, w) for w in origin}
        if any(not b or b.hours <= 0 for b in source.values()):
            return fail('Blok değişmiş veya arada boş hafta var.', 409)
        if any(b.block_start or b.booking_type != source[start].booking_type for w, b in list(source.items())[1:]):
            return fail('Seçim bir blok sınırını aşıyor.', 409)
        for b in source.values():
            require_visible_booking(b, data)
        target = person
        original_states = {w: booking_state(b) for w, b in source.items()}
        old_keys = {(person.id, w) for w in origin}
        writes = {k: None for k in old_keys}
        if action == 'merge':
            # Starting at the clicked week, find the longest unbroken run of this job in both directions.
            # The person's other jobs in the same weeks neither stop the run nor change.
            by_week = {
                b.week_start: b
                for b in scoped_bookings()
                .options(db.selectinload(Booking.daily_allocations))
                .filter(
                    Booking.person_id == person.id,
                    Booking.engagement_id == eng.id,
                    Booking.week_start.between(plan[0], plan[-1]),
                    Booking.hours > 0,
                )
            }
            kind = source[start].booking_type

            def eligible(i):
                return 0 <= i < len(plan) and plan[i] in by_week and by_week[plan[i]].booking_type == kind

            lo = hi = position[start]
            while eligible(lo - 1):
                lo -= 1
            while eligible(hi + 1):
                hi += 1
            cuts = [by_week[w] for w in plan[lo + 1 : hi + 1] if by_week[w].block_start]
            if not cuts:
                return fail('Birleştirilebilir bitişik blok yok.', 409)
            old_keys = {(person.id, b.week_start) for b in cuts}
            writes = {(person.id, b.week_start): dict(booking_state(b), block_start=False) for b in cuts}
        elif action == 'split':
            cut = date.fromisoformat(data['target_first'])
            if cut not in origin[1:]:
                raise ValueError('Bölmek için blok içindeki ikinci veya sonraki haftayı seç.')
            writes = {
                (person.id, w): dict(state, block_start=True) if w == cut else state
                for w, state in original_states.items()
            }
        elif action == 'resize':
            desired = span(date.fromisoformat(data['target_first']), date.fromisoformat(data['target_last']))
            if not set(desired).intersection(origin):
                raise ValueError('Yeni aralık, bloğun en az bir haftasını içermeli.')
            additions = set(desired) - set(origin)
            hours = checked_hours(data['added_hours']) if additions and data.get('added_hours') is not None else None
            if additions and hours == 0:
                raise ValueError('Yeni haftalar için pozitif saat gir.')
            for w in desired:
                writes[(person.id, w)] = original_states.get(w) or dict(
                    hours=hours if hours is not None else source[start if w < start else origin[-1]].hours,
                    color='green',
                    note=None,
                    booking_type=source[start].booking_type,
                    daily=[],
                    block_start=False,
                )
            # Move the existing block boundary to the new edge instead of leaving a split at the old start.
            for w in desired:
                writes[(person.id, w)] = dict(writes[(person.id, w)], block_start=w == desired[0])
        else:
            if action == 'transfer':
                target = Person.query.filter_by(
                    id=int(data['target_person_id']), workspace_id=ws_id(), is_active=True
                ).first()
                if not target or target.id == person.id:
                    raise ValueError('Farklı bir aktif kişi seç.')
                first = date.fromisoformat(data.get('target_first', start.isoformat()))
                desired = span(first, first + timedelta(weeks=len(origin) - 1))
            else:
                first = date.fromisoformat(data['target_first'])
                desired = span(first, first + timedelta(weeks=len(origin) - 1))
            for src, dst in zip(origin, desired):
                state = dict(original_states[src])
                delta = dst - src
                state['daily'] = [((date.fromisoformat(d) + delta).isoformat(), h) for d, h in state['daily']]
                state['block_start'] = src == start
                writes[(target.id, dst)] = state
        keys = sorted(writes)
        before = {}
        changed = {}
        totals, caps = totals_and_limits(sorted({w for _, w in keys}))
        preview = []
        for pid, w in keys:
            b = booking_at(pid, eng.id, w)
            old = booking_state(b)
            new = writes[(pid, w)]
            if (pid, w) not in old_keys and old and (old['hours'] or old['daily']):
                return fail('Hedefte aynı işe ait booking var; üzerine yazılmadı.', 409)
            if new is not None:
                new = dict(new, id=old['id'] if old else None)
            if old == new:
                continue
            before[state_key(pid, eng.id, w)] = old
            changed[(pid, w)] = (b, new)
            current = round(totals.get((pid, w), 0), 2)
            projected = round(current - (old['hours'] if old else 0) + (new['hours'] if new else 0), 2)
            preview.append(
                dict(
                    person=(person if pid == person.id else target).name,
                    week=w.isoformat(),
                    current=current,
                    projected=projected,
                    capacity=caps.week(pid, w),
                    over=projected > current and workload_color(projected, caps.week(pid, w)) == 'red',
                )
            )
        payload = [(pid, w.isoformat(), before[state_key(pid, eng.id, w)], v) for (pid, w), (_, v) in changed.items()]
        digest = hashlib.sha256(json.dumps([payload, preview], sort_keys=True).encode()).hexdigest()
        proof = [ws_id(), current_user.id, eng.id, action, digest]
        signer = URLSafeTimedSerializer(app.secret_key, salt='team-booking-block')
        if commit is None:
            return jsonify(success=True, rows=preview, preview_token=signer.dumps(proof))
        if signer.loads(commit, max_age=300) != proof:
            raise BadSignature('changed')
        if not changed:
            return fail('Değişiklik yok.')
        for (pid, w), (b, state) in changed.items():
            restore_booking_state(pid, eng.id, w, b, state)
        if action == 'transfer':
            follow_demands(eng.id, person.id, target.id)
        token = remember_booking_change(before)
        db.session.commit()
        return jsonify(success=True, undo_token=token)
    except BadSignature:
        return fail('Booking veya kapasite değişti; yeniden önizle.', 409)
    except (TypeError, KeyError, ValueError, OverflowError) as exc:
        return fail(str(exc) if isinstance(exc, ValueError) and str(exc) else 'Geçersiz booking işlemi.')
