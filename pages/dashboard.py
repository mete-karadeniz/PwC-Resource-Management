"""The dashboard and the figures on it."""

from datetime import date, timedelta

from flask import render_template, request
from flask_login import login_required
from sqlalchemy import case

from access import (
    DASHBOARD_RANGES,
    HIDDEN_WORK,
    get_active_titles,
    get_ws_weeks,
    turkish_sort_key,
    visible_names,
    visible_units,
    ws_id,
)
from bookings import BOOKING_TYPES, demand_fill, scoped_bookings, workload_color
from capacity import Capacity
from core import app, get_month_label
from database import db
from models import Booking, Engagement, Person, StaffingDemand
from pages.requests import visible_demands


def executive_summary(roster, plan, current):
    """Everything above the operational tables: one period and one unit filter scope every figure."""
    period = request.args.get('range', '13')
    if period not in DASHBOARD_RANGES:
        period = '13'
    unit = request.args.get('unit', '')
    units = visible_units()
    if unit not in {u.short_name for u in units}:
        unit = ''
    ahead = plan if period == 'all' else [w for w in plan if w >= current][: int(period)]
    weeks = ahead or plan[-13:]
    people = [p for p in roster if not unit or unit in p.get_departments()]
    context = dict(
        ranges=DASHBOARD_RANGES, period=period, chosen_unit=unit, period_weeks=weeks, exec_data=None, headline=None
    )
    if not weeks or not people:
        return context
    ids = {p.id for p in people}
    caps = Capacity(weeks)
    load, by_week, by_engagement = {}, {w: dict.fromkeys(BOOKING_TYPES, 0) for w in weeks}, {}
    for pid, eid, w, kind, hours in (
        scoped_bookings()
        .filter(Booking.hours > 0, Booking.week_start.between(weeks[0], weeks[-1]))
        .with_entities(
            Booking.person_id, Booking.engagement_id, Booking.week_start, Booking.booking_type, Booking.hours
        )
    ):
        if pid not in ids or w not in caps:
            continue
        load[(pid, w)] = load.get((pid, w), 0) + hours
        by_week[w][kind] += hours
        by_engagement[eid] = by_engagement.get(eid, 0) + hours
    cap_of = {p.id: caps.total(p.id) for p in people}
    capacity = sum(cap_of.values())
    person_cap = capacity / len(people)
    booked = sum(sum(kinds.values()) for kinds in by_week.values())
    final = sum(kinds['final'] for kinds in by_week.values())
    ratio = lambda part, whole: round(100 * part / whole, 1) if whole else 0
    hours_of, free_of, over_of, over_weeks = {}, {}, {}, {}
    for p in people:
        values = [(load.get((p.id, w), 0), caps.week(p.id, w)) for w in weeks]
        hours_of[p.id] = sum(h for h, _ in values)
        free_of[p.id] = sum(max(0, c - h) for h, c in values)
        over_of[p.id] = sum(max(0, h - c) for h, c in values)
        over_weeks[p.id] = sum(round(h - c, 2) > 0 for h, c in values)
    months = list(dict.fromkeys((w.year, w.month) for w in weeks))

    def cells(members):
        result = []
        for year, month in months:
            inside = [w for w in weeks if (w.year, w.month) == (year, month)]
            cap = sum(caps.week(p.id, w) for p in members for w in inside)
            total = sum(load.get((p.id, w), 0) for p in members for w in inside)
            result.append(dict(value=ratio(total, cap), hours=round(total), cap=round(cap)))
        return result

    unit_rows = []
    for u in units:
        members = [p for p in people if u.short_name in p.get_departments()]
        if members and (not unit or u.short_name == unit):
            unit_rows.append(
                dict(
                    name=u.long_name,
                    short=u.short_name,
                    people=len(members),
                    cells=cells(members),
                    value=ratio(sum(hours_of[p.id] for p in members), sum(cap_of[p.id] for p in members)),
                )
            )
    ranks = {t.name: t.sort_order for t in get_active_titles()}
    titles = {}
    for p in people:
        titles.setdefault(p.title, []).append(p)
    title_rows = [
        dict(
            name=title,
            people=len(members),
            hours=round(sum(hours_of[p.id] for p in members)),
            cap=round(sum(cap_of[p.id] for p in members)),
            value=ratio(sum(hours_of[p.id] for p in members), sum(cap_of[p.id] for p in members)),
        )
        for title, members in sorted(
            titles.items(), key=lambda item: (ranks.get(item[0], 999), turkish_sort_key(item[0]))
        )
    ]
    clients, client_jobs = {}, {}
    engagements = {e.id: e for e in Engagement.query.filter_by(workspace_id=ws_id())}
    for eid, hours in by_engagement.items():
        name = engagements[eid].client or engagements[eid].name
        clients[name] = clients.get(name, 0) + hours
        client_jobs[name] = client_jobs.get(name, 0) + 1
    top_clients = sorted(clients.items(), key=lambda item: (-item[1], turkish_sort_key(item[0])))
    bands = [
        ('Boşta', lambda r: r == 0),
        ('%50’nin altında', lambda r: 0 < r < 0.5),
        ('%50–85', lambda r: 0.5 <= r < 0.85),
        ('%85–100', lambda r: 0.85 <= r <= 1.00001),
        ('%100’ün üstünde', lambda r: r > 1.00001),
    ]
    # Someone without any hours left who is still booked is over, not idle.
    fill = {p.id: hours_of[p.id] / cap_of[p.id] if cap_of[p.id] else 2 * bool(hours_of[p.id]) for p in people}
    spread = [dict(name=name, value=sum(test(fill[p.id]) for p in people)) for name, test in bands]
    pending = [
        d
        for d in StaffingDemand.query.filter(
            StaffingDemand.workspace_id == ws_id(), StaffingDemand.status == 'pending', visible_demands()
        )
        if not unit or unit in d.engagement.get_units()
    ]
    got = demand_fill() if pending else {}
    waiting = [d for d in pending if d.is_named or got.get(d.id, 0) < d.people_count]
    label = lambda w: f'{w.day} {get_month_label(w)[:3]}'
    weekly = [
        dict(
            week=w.isoformat(),
            label=label(w),
            full=f'{w:%d/%m/%Y} haftası',
            cap=round(sum(caps.week(p.id, w) for p in people)),
            **{kind: round(hours) for kind, hours in by_week[w].items()},
        )
        for w in weeks
    ]
    peak = max(weekly, key=lambda row: ratio(sum(row[k] for k in BOOKING_TYPES), row['cap']))
    busiest = lambda source, count: [
        dict(id=p.id, name=p.name, title=p.title, value=round(source[p.id]), weeks=over_weeks[p.id])
        for p in sorted(people, key=lambda p: (-source[p.id], turkish_sort_key(p.name)))[:count]
        if source[p.id] > 0
    ]
    context['exec_data'] = dict(weekly=weekly, spread=spread, types=BOOKING_TYPES)
    context['headline'] = dict(
        utilization=ratio(booked, capacity),
        firm=ratio(final, capacity),
        booked=round(booked),
        capacity=round(capacity),
        people=len(people),
        free=round(sum(free_of.values())),
        free_people=round(sum(free_of.values()) / person_cap, 1) if person_cap else 0,
        over_people=sum(1 for p in people if over_weeks[p.id]),
        over_hours=round(sum(over_of.values())),
        idle=spread[0]['value'],
        waiting=len(waiting),
        peak=dict(label=peak['full'], value=ratio(sum(peak[k] for k in BOOKING_TYPES), peak['cap'])),
        tentative=ratio(booked - final, booked),
        top_share=ratio(sum(h for _, h in top_clients[:5]), booked),
        client_count=len(clients),
    )
    context.update(
        months=[f'{get_month_label(date(y, m, 1))[:3]} {y % 100:02d}' for y, m in months],
        heat=unit_rows,
        title_rows=title_rows,
        clients=[
            dict(name=name, value=round(hours), share=ratio(hours, booked), jobs=client_jobs[name])
            for name, hours in top_clients[:8]
        ],
        most_over=busiest(over_of, 6),
        most_free=busiest(free_of, 6),
    )
    return context


@app.route('/dashboard')
@login_required
def dashboard():
    wid = ws_id()
    today = date.today()
    cw = today - timedelta(days=today.weekday())
    weeks = get_ws_weeks()
    roster = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=wid, is_active=True).all()
    active_ids = {person.id for person in roster}
    upcoming = [cw + timedelta(weeks=i) for i in range(4)]
    capacities = Capacity(upcoming)
    records_query = scoped_bookings().filter(Booking.hours > 0)
    if weeks:
        overall = records_query.filter(Booking.week_start.between(weeks[0], weeks[-1]))
        planned, ghost, staffed = overall.with_entities(
            db.func.sum(Booking.hours),
            db.func.sum(case((Booking.booking_type == 'ghost', Booking.hours), else_=0)),
            db.func.count(db.distinct(Booking.engagement_id)),
        ).one()
    else:
        planned = ghost = staffed = 0
    engagement_query = Engagement.query.filter_by(workspace_id=wid)
    owned = (
        records_query.options(
            db.selectinload(Booking.daily_allocations), db.joinedload(Booking.person), db.joinedload(Booking.engagement)
        )
        .filter(Booking.week_start.in_(upcoming), Person.is_active.is_(True))
        .all()
    )
    loads, missing, named = {}, [], visible_names()
    for booking in owned:
        key = (booking.person_id, booking.week_start)
        loads[key] = loads.get(key, 0) + booking.hours
        left = round(booking.hours - sum(d.hours for d in booking.daily_allocations), 2)
        if booking.week_start == cw and left > 0:
            missing.append(
                dict(
                    person=booking.person,
                    engagement=booking.engagement.name if booking.engagement_id in named else HIDDEN_WORK,
                    hours=left,
                )
            )
    over = []
    for person in roster:
        load = round(loads.get((person.id, cw), 0), 2)
        cap = capacities.week(person.id, cw)
        if workload_color(load, cap) == 'red':
            over.append(dict(person=person, hours=load, excess=round(load - cap, 2)))
    over.sort(key=lambda row: (-row['excess'], turkish_sort_key(row['person'].name)))
    missing.sort(key=lambda row: (-row['hours'], turkish_sort_key(row['person'].name), row['engagement']))
    unit_rows = []
    for unit in visible_units():
        members = [person for person in roster if unit.short_name in person.get_departments()]
        unit_rows.append(
            dict(
                name=unit.long_name,
                short=unit.short_name,
                cells=[
                    dict(
                        hours=round(sum(loads.get((person.id, w), 0) for person in members), 2),
                        cap=round(sum(capacities.week(person.id, w) for person in members), 2),
                    )
                    for w in upcoming
                ],
            )
        )
    return render_template(
        'dashboard.html',
        weeks=weeks,
        cw=cw,
        plan_end=weeks[-1] + timedelta(days=4) if weeks else None,
        upcoming=upcoming,
        total_people=len(active_ids),
        total_engagements=engagement_query.count(),
        active_engagements=engagement_query.filter_by(status='Active').count(),
        staffed=staffed,
        planned=planned or 0,
        ghost=ghost or 0,
        week_hours=round(sum(h for (_, w), h in loads.items() if w == cw), 2),
        week_capacity=round(sum(capacities.week(pid, cw) for pid in active_ids), 2),
        week_missing=round(sum(row['hours'] for row in missing), 2),
        over=over,
        missing=missing,
        unit_rows=unit_rows,
        workload_color=workload_color,
        **executive_summary(roster, weeks, cw),
    )
