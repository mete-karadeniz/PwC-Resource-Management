"""Arama, Ctrl+K and Kişi Bul, and assigning someone from its results."""

from datetime import date, timedelta

from flask import abort, jsonify, render_template, request, url_for
from flask_login import current_user, login_required

from access import get_active_units, get_ws_weeks, person_sorter, turkish_sort_key, visible_engagements, ws_id
from bookings import (
    BOOKING_TYPES,
    StaleBooking,
    booking_state,
    demand_fill,
    fitting_hours,
    lock_booking_writes,
    plan_editor_required,
    rank_people,
    remember_booking_change,
    requester_required,
    scoped_bookings,
    stale_response,
    state_key,
    totals_and_limits,
)
from core import app
from database import db
from features import all_skills
from models import Booking, DemandAssignment, Engagement, Person, StaffingDemand
from pages.booking_checks import booking_context, booking_metadata
from pages.requests import demand_weeks, request_error, workspace_request
from pages.shared import (
    FIND_WEEKS_MAX,
    current_monday,
    fold_text,
    person_weeks,
    positive_hours,
    staffing_period,
    workspace_person,
)


@app.get('/api/quick-search')
@login_required
def quick_search():
    words = fold_text(request.args.get('q', '')[:100]).split()
    if not words:
        return jsonify(success=True, people=[], engagements=[])

    def best(rows, text):
        found = []
        for row in rows:
            haystack = fold_text(text(row))
            if all(word in haystack for word in words):
                tokens = haystack.split()
                found.append(
                    (
                        sum(not any(t.startswith(word) for t in tokens) for word in words),
                        turkish_sort_key(row.name),
                        row,
                    )
                )
        return [row for _, _, row in sorted(found, key=lambda item: item[:2])[:7]]

    people = best(
        db.session.query(Person.id, Person.name, Person.title, Person.is_active).filter_by(workspace_id=ws_id()),
        lambda r: f'{r.name} {r.title}',
    )
    engagements = best(
        visible_engagements().options(db.selectinload(Engagement.units)),
        lambda r: f'{r.name} {r.client or ""} {r.ipower_code or ""}',
    )
    return jsonify(
        success=True,
        people=[
            dict(
                name=r.name,
                detail=r.title + ('' if r.is_active else ' · Deaktif'),
                url=url_for('person_detail', person_id=r.id),
            )
            for r in people
        ],
        engagements=[
            dict(
                name=r.name,
                detail=' · '.join(filter(None, [r.client, r.unit_text])),
                url=url_for('engagement_detail', engagement_id=r.id),
            )
            for r in engagements
        ],
    )


@app.route('/search')
@login_required
def search():
    if request.args.get('tab') == 'find':
        return find_people()
    q = request.args.get('q', '').strip()
    r = {'persons': [], 'engagements': []}
    if q:
        r['persons'] = (
            Person.query.options(db.selectinload(Person.departments))
            .filter(Person.workspace_id == ws_id(), db.or_(Person.name.ilike(f'%{q}%'), Person.title.ilike(f'%{q}%')))
            .all()
        )
        r['engagements'] = (
            visible_engagements()
            .filter(
                db.or_(
                    Engagement.name.ilike(f'%{q}%'),
                    Engagement.client.ilike(f'%{q}%'),
                    Engagement.ipower_code.ilike(f'%{q}%'),
                )
            )
            .all()
        )
    return render_template('search.html', tab='text', query=q, results=r)


def find_people():
    args = request.args
    demand = fill = error = None
    rows, weeks = [], []
    plan = get_ws_weeks()
    today = date.today()
    current = today - timedelta(days=today.weekday())
    form = dict(
        title=args.get('title', ''),
        unit=args.get('unit', ''),
        start=args.get('start', ''),
        weeks=args.get('weeks', '4'),
        hours=args.get('hours', '40'),
        engagement=args.get('engagement', type=int),
        type=args.get('type', 'final'),
    )
    if form['type'] not in BOOKING_TYPES:
        form['type'] = 'final'
    skills = all_skills()
    form['skills'] = [s.id for s in skills if str(s.id) in args.getlist('skill')]
    if form['engagement'] and not visible_engagements().filter_by(id=form['engagement']).first():
        form['engagement'] = None
    if args.get('demand', type=int):
        demand = workspace_request(args.get('demand', type=int)) or abort(404)
        if demand.is_named or not current_user.can_edit_plan():
            abort(404)
        fill = demand_fill().get(demand.id, 0)
        form.update(engagement=demand.engagement_id, type=demand.booking_type)
        # A demand fills the form once; anything the user then changes in the form wins.
        if 'start' not in args:
            form.update(
                title=demand.title,
                unit=next(
                    (u for u in demand.engagement.get_units() if u in {a.short_name for a in get_active_units()}), ''
                ),
                start=demand.first_week.isoformat(),
                weeks=str(demand_weeks(demand)),
                hours=f'{demand.hours:g}',
            )
    searched = 'start' in args or demand is not None
    if not form['start'] and plan:
        form['start'] = min(max(current, plan[0]), plan[-1]).isoformat()
    if searched:
        try:
            weeks = staffing_period(form['start'], form['weeks'])
            hours = positive_hours(form['hours'])
            rows = rank_people(weeks, hours, form['title'], form['unit'], form['engagement'], form['skills'])
        except (ValueError, TypeError, OverflowError) as exc:
            message = str(exc)
            error = (
                message
                if message and 'could not' not in message and 'invalid' not in message.lower()
                else 'Tarih, hafta sayısı ve saati kontrol et.'
            )
    limit = 200 if args.get('all') else 50
    engagements = visible_engagements().order_by(Engagement.name).all() if current_user.can_edit_plan() else []
    target = (
        Engagement.query.filter_by(id=form['engagement'], workspace_id=ws_id()).first() if form['engagement'] else None
    )
    return render_template(
        'search.html',
        tab='find',
        query='',
        results=None,
        form=form,
        rows=rows[:limit],
        total=len(rows),
        full=sum(row['fit'] == len(weeks) and not row['assigned'] for row in rows),
        weeks=weeks,
        searched=searched,
        error=error,
        demand=demand,
        fill=fill,
        engagements=engagements,
        target=target,
        max_weeks=FIND_WEEKS_MAX,
        skills=skills,
    )


@app.post('/api/staffing/assign')
@plan_editor_required
def assign_available_person():
    data = request.get_json(silent=True)
    try:
        lock_booking_writes()
        weeks = staffing_period(data['start'], data['weeks'])
        p, e, _ = booking_context(
            dict(person_id=data['person_id'], engagement_id=data['engagement_id'], week_start=weeks[0].isoformat())
        )
        hours = positive_hours(data['hours'])
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        demand = None
        if data.get('demand_id') is not None:
            demand = StaffingDemand.query.filter_by(
                id=int(data['demand_id']), workspace_id=ws_id(), engagement_id=e.id
            ).first()
            if demand is None or demand.is_named or demand.status != 'pending':
                raise ValueError('Talep bulunamadı veya kapatılmış.')
            if weeks[-1] < demand.first_week or weeks[0] > demand.last_week:
                raise ValueError('Seçilen dönem talebin haftalarıyla kesişmiyor.')
            if demand_fill().get(demand.id, 0) >= demand.people_count:
                raise StaleBooking('Bu talep bu arada doldu.')
        booked = {
            b.week_start: b
            for b in Booking.query.filter(
                Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start.in_(weeks)
            )
        }
        if any(b.hours > 0 for b in booked.values()):
            raise StaleBooking(f'{p.name} bu dönemde zaten bu işte. Üzerine yazılmadı.')
        totals, caps = totals_and_limits(weeks)
        given = {w: fitting_hours(caps, w, hours) for w in weeks}
        over = [w for w in weeks if round(totals.get((p.id, w), 0) + given[w] - caps.week(p.id, w), 2) > 0]
        if over and data.get('allow_over') is not True:
            db.session.rollback()
            return jsonify(
                success=False, over=len(over), error=f'{p.name} {len(over)} haftada kapasitesini aşacak.'
            ), 409
        before = {state_key(p.id, e.id, w): booking_state(booked.get(w)) for w in weeks}
        for w in weeks:
            booking = booked.get(w)
            if booking is None:
                booking = Booking(person_id=p.id, engagement_id=e.id, week_start=w)
                db.session.add(booking)
            booking.hours, booking.booking_type, booking.note = given[w], meta['booking_type'], meta['note']
        if demand and db.session.get(DemandAssignment, (demand.id, p.id)) is None:
            db.session.add(DemandAssignment(demand_id=demand.id, person_id=p.id))
        token = remember_booking_change(before)
        remaining = max(0, demand.people_count - demand_fill().get(demand.id, 0)) if demand else None
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc) if isinstance(exc, ValueError) else 'Geçersiz atama.'), 400
    return jsonify(
        success=True,
        undo_token=token,
        remaining=remaining,
        name=p.name,
        engagement=e.name,
        shortened=any(value < hours for value in given.values()),
    )


@app.get('/api/staffing/people')
@requester_required
def staffing_people():
    people = (
        Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True).all()
    )
    return jsonify(
        success=True,
        people=[
            dict(id=p.id, name=p.name, title=p.title, units=p.get_departments())
            for p in sorted(people, key=person_sorter())
        ],
    )


@app.get('/api/engagement/<int:eid>/team')
@requester_required
def engagement_team(eid):
    visible_engagements().filter_by(id=eid).first_or_404()
    plan = get_ws_weeks()
    rows = (
        scoped_bookings()
        .filter(
            Booking.engagement_id == eid,
            Booking.hours > 0,
            Booking.week_start >= current_monday(),
            Booking.week_start <= plan[-1],
        )
        .with_entities(
            Person.id, Person.name, Person.title, db.func.min(Booking.week_start), db.func.max(Booking.week_start)
        )
        .group_by(Person.id)
        if plan
        else []
    )
    return jsonify(
        success=True,
        people=sorted(
            (
                dict(
                    id=pid,
                    name=name,
                    title=title,
                    first=first.isoformat(),
                    last=last.isoformat(),
                    weeks=min(FIND_WEEKS_MAX, (last - first).days // 7 + 1),
                )
                for pid, name, title, first, last in rows
            ),
            key=lambda row: turkish_sort_key(row['name']),
        ),
    )


@app.get('/api/staffing/weeks')
@requester_required
def staffing_weeks():
    try:
        person = workspace_person(request.args.get('person'), active=False)
        engagement = visible_engagements().filter_by(id=int(request.args.get('engagement') or 0)).first()
        return jsonify(
            success=True,
            rows=person_weeks(
                person,
                engagement.id if engagement else 0,
                staffing_period(request.args.get('start', ''), request.args.get('weeks', '')),
            ),
        )
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=request_error(exc)), 400
