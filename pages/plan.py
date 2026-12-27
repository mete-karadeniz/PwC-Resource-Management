"""Engagement Planı, the plan of one unit and Ekip Planı, with their Excel export."""

import io
import json
from datetime import date, timedelta

from flask import Response, abort, jsonify, render_template, request
from flask_login import current_user, login_required
from markupsafe import Markup
from sqlalchemy import case

from access import (
    HIDDEN_WORK,
    get_active_units,
    get_ws_weeks,
    grid_day,
    hours_per_month,
    in_units,
    person_sorter,
    turkish_sort_key,
    visible_names,
    visible_units,
    visible_work,
    ws_id,
)
from bookings import BOOKING_TYPES, plan_display_bookings, scoped_bookings, totals_and_limits, workload_color
from capacity import Capacity
from core import app, get_month_label, get_week_label
from database import db
from models import Booking, DailyAllocation, Engagement, EngagementUnit, Person
from pages.shared import allocations_by_booking, get_unit_label, requested_people
from plan_render import booking_cells, team_cell, team_detail
from space import space_subs
from space_pages import status_data


def plan_rows(categories, weeks, grid):
    # Booking rows are plain tuples: large plans hold tens of thousands of them.
    engagements = (
        Engagement.query.options(db.selectinload(Engagement.units))
        .filter(Engagement.workspace_id == ws_id(), in_units(categories), visible_work())
        .order_by(Engagement.name)
        .all()
    )
    in_plan, only = scoped_bookings().filter(in_units(categories), visible_work()), requested_people()
    rows = in_plan if only is None else in_plan.filter(Booking.person_id.in_(only))
    # A person stays listed even if a view filter or the plan range hides all of their bookings.
    team = {}
    for eid, pid in rows.with_entities(Booking.engagement_id, Booking.person_id).distinct():
        team.setdefault(eid, []).append(pid)
    if only is not None:
        engagements = [eng for eng in engagements if eng.id in team]
    booked = {}
    totals = {category: dict.fromkeys(weeks, 0) for category in categories}
    if weeks:
        in_range = Booking.week_start.between(weeks[0], weeks[-1])
        visible = plan_display_bookings(in_plan).filter(in_range)
        for b in (
            plan_display_bookings(rows)
            .filter(in_range)
            .with_entities(
                Booking.id,
                Booking.person_id,
                Booking.engagement_id,
                Booking.week_start,
                Booking.hours,
                Booking.booking_type,
                Booking.note,
            )
        ):
            booked.setdefault((b.engagement_id, b.person_id), {})[b.week_start] = b
        # An engagement in several units counts in full in each of them.
        if space_subs():
            units_of = {eng.id: eng.get_units() for eng in engagements}
            per_unit = [
                (unit, week, hours)
                for eid, week, hours in visible.with_entities(
                    Booking.engagement_id, Booking.week_start, db.func.sum(Booking.hours)
                ).group_by(Booking.engagement_id, Booking.week_start)
                for unit in units_of.get(eid, ())
                if unit in totals
            ]
        else:
            per_unit = (
                visible.join(EngagementUnit, EngagementUnit.engagement_id == Engagement.id)
                .filter(EngagementUnit.unit.in_(categories))
                .with_entities(EngagementUnit.unit, Booking.week_start, db.func.sum(Booking.hours))
                .group_by(EngagementUnit.unit, Booking.week_start)
            )
        for category, week, hours in per_unit:
            if week in totals[category]:
                totals[category][week] += hours or 0
    people = {p.id: p for p in Person.query.filter_by(workspace_id=ws_id())}
    rank = {p.id: i for i, p in enumerate(sorted(people.values(), key=person_sorter()))}
    editable = current_user.can_edit_plan()
    data = {category: [] for category in categories}
    for eng in engagements:
        entry = {
            'engagement': eng,
            'persons': [
                {
                    'person': people[pid],
                    'cells': booking_cells(
                        pid,
                        eng.id,
                        weeks,
                        booked.get((eng.id, pid), {}),
                        grid['grid_missing'],
                        grid['grid_colors'],
                        BOOKING_TYPES,
                        editable,
                        grid['grid_away'],
                        grid['grid_caps'],
                    ),
                }
                for pid in sorted(team.get(eng.id, ()), key=rank.__getitem__)
            ],
        }
        for unit in eng.get_units():
            if unit in data:
                data[unit].append(entry)
    return data, totals


def status_column(data):
    # Only in a Hub group; the pages leave the column out when this is None.
    return dict(statuses=status_data({entry['engagement'].id for entries in data.values() for entry in entries}))


def plan_grid(weeks):
    only = requested_people() if request.endpoint in ('merge', 'unit_view') else None
    totals, caps = totals_and_limits(weeks, display=request.endpoint in ('merge', 'unit_view'), people=only)
    missing = {}
    if weeks and request.endpoint in ('merge', 'unit_view'):
        daily_sum = (
            db.session.query(DailyAllocation.booking_id, db.func.sum(DailyAllocation.hours).label('allocated'))
            .group_by(DailyAllocation.booking_id)
            .subquery()
        )
        bookings = (
            scoped_bookings()
            .outerjoin(daily_sum, daily_sum.c.booking_id == Booking.id)
            .filter(Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0)
        )
        if request.endpoint == 'unit_view':
            bookings = bookings.filter(in_units([request.view_args['short_name']]))
        if only is not None:
            bookings = bookings.filter(Booking.person_id.in_(only))
        missing = {
            bid: max(0, round(hours - (allocated or 0), 2))
            for bid, hours, allocated in bookings.with_entities(Booking.id, Booking.hours, daily_sum.c.allocated)
        }
    return dict(
        grid_missing=missing,
        grid_colors={key: workload_color(total, caps.week(*key)) for key, total in totals.items() if key[1] in caps},
        grid_caps=caps,
        grid_totals=totals,
        grid_away=caps.marks(caps.leave),
        show_assign_popup=True,
    )


@app.get('/availability')
@login_required
def availability():
    ids = requested_people()
    only = None if ids is None else Person.id.in_(ids)
    weeks = get_ws_weeks()
    capacity = Capacity(weeks)
    columns = []
    for w in weeks:
        days = [w + timedelta(days=i) for i in range(5)]
        columns.append(
            dict(
                week=w,
                end=days[-1],
                days=days,
                caps=capacity.days(None, w),
                cap=capacity[w],
                off=capacity.holidays(w),
                note=capacity.holiday_note(w),
                label=get_week_label(w),
                month_key=w.strftime("%Y-%m"),
                labels=[grid_day(d) for d in days],
            )
        )
    people = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True)
    in_view, own_only = scoped_bookings(), current_user.has_limited_view()
    if only is not None:
        people, in_view = people.filter(only), in_view.filter(only)
    people = sorted(people.all(), key=person_sorter())
    grouped = {}
    job_names = {}
    if weeks and people:
        visible = plan_display_bookings(in_view).filter(
            Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0, Person.is_active.is_(True)
        )
        allocations = allocations_by_booking(visible)
        records = visible.with_entities(
            Booking.id,
            Booking.person_id,
            Booking.engagement_id,
            Booking.week_start,
            Booking.hours,
            Booking.booking_type,
            (case((visible_work(), Booking.note)) if own_only else Booking.note).label('note'),
            Booking.block_start,
            (case((visible_work(), Engagement.name), else_=HIDDEN_WORK) if own_only else Engagement.name).label(
                'engagement_name'
            ),
        ).order_by(Booking.id)
        for booking in records:
            job_names[str(booking.engagement_id)] = booking.engagement_name
            grouped.setdefault((booking.person_id, booking.week_start), []).append(
                (booking, allocations.get(booking.id, {}))
            )
    empty_cells = {}
    details = {}
    own_caps = {}
    marks = capacity.marks(p.id for p in people)
    month_hours = hours_per_month()
    rows = []
    for p in people:
        special = p.id in capacity.special
        html = []
        monthly_hours = {}
        for i, col in enumerate(columns):
            bookings = grouped.get((p.id, col['week']), [])
            markup = None if bookings or special else empty_cells.get(i)
            total = 0
            if markup is None:
                daily = [round(sum(a.get(d, 0) for _, a in bookings), 2) for d in col['days']]
                total = round(sum(b.hours for b, _ in bookings), 2)
                caps, cap = (
                    (capacity.days(p.id, col['week']), capacity.week(p.id, col['week']))
                    if special
                    else (col['caps'], col['cap'])
                )
                if special:
                    own_caps[f'{p.id}-{i}'] = caps
                cell = dict(
                    daily=daily,
                    total=total,
                    cap=cap,
                    remaining=round(cap - total, 2),
                    mark=marks.get((p.id, col['week'])),
                    away=capacity.away(p.id, col['week']) if special else None,
                    unallocated=round(total - sum(daily), 2),
                    bookings=bookings,
                )
                markup = team_cell(
                    p.id,
                    p.name,
                    i,
                    col,
                    cell,
                    [workload_color(h, day_cap) for h, day_cap in zip(daily, caps)],
                    workload_color(total, cap),
                )
                if bookings:
                    details[f'{p.id}-{i}'] = team_detail(cell, col['days'])
                elif not special:
                    empty_cells[i] = markup
            html.append(markup)
            month = (col['week'].year, col['week'].month)
            monthly_hours[month] = monthly_hours.get(month, 0) + total
        rows.append(
            dict(
                person=p,
                cells=Markup(''.join(html)),
                units=p.get_departments(),
                monthly_hours=[
                    (round(hours, 2), capacity.month(p.id, *month, month_hours.get(month)))
                    for month, hours in monthly_hours.items()
                ],
            )
        )
    detail_data = dict(
        caps=own_caps,
        cells=details,
        jobs=job_names,
        people={str(p.id): p.name for p in people},
        types=BOOKING_TYPES,
        weeks=[
            dict(
                week=col['week'].isoformat(), label=col['label'], days=col['labels'], capacities=json.dumps(col['caps'])
            )
            for col in columns
        ],
    )
    today = date.today()
    current_week = today - timedelta(days=today.weekday())
    selected_week = min((col['week'] for col in columns), key=lambda w: abs((w - current_week).days), default=None)
    titles = list(dict.fromkeys(p.title for p in people))
    unit_labels = {u.short_name: u.long_name for u in get_active_units()}
    monthly_keys = list(dict.fromkeys((w.year, w.month) for w in weeks))
    utilization_months = [
        dict(key=f'{y:04d}-{m:02d}', label=f'{get_month_label(date(y, m, 1))} {y}', cap=month_hours.get((y, m)))
        for y, m in monthly_keys
    ]
    return render_template(
        'availability.html',
        columns=columns,
        rows=rows,
        current_week=current_week,
        utilization_months=utilization_months,
        selected_week=selected_week,
        selected_end=selected_week + timedelta(days=4) if selected_week else None,
        filter_titles=titles,
        filter_units=unit_labels,
        workload_color=workload_color,
        detail_data=detail_data,
    )


@app.route('/merge')
@login_required
def merge():
    weeks = get_ws_weeks()
    units = visible_units()
    grid = plan_grid(weeks)
    data, cat_weekly_totals = plan_rows([u.short_name for u in units], weeks, grid)
    if not current_user.can_edit_plan():
        units = [u for u in units if data[u.short_name]] or units

    return render_template(
        'merge.html',
        weeks=weeks,
        data=data,
        units=units,
        cat_weekly_totals=cat_weekly_totals,
        **grid,
        **status_column(data),
    )


@app.route('/unit/<path:short_name>')
@login_required
def unit_view(short_name):
    unit = next((u for u in visible_units() if u.short_name == short_name), None) or abort(404)
    weeks = get_ws_weeks()
    grid = plan_grid(weeks)
    data, totals = plan_rows([unit.short_name], weeks, grid)
    return render_template(
        'category_view.html',
        weeks=weeks,
        data=data[unit.short_name],
        unit=unit,
        weekly_totals=totals[unit.short_name],
        **grid,
        **status_column(data),
    )


@app.post('/export/planner.xlsx')
@login_required
def export_planner_excel():
    from excel_export import describe, draw_records, draw_view, new_book  # openpyxl is only needed here.
    from sqlalchemy import tuple_

    if request.content_length and request.content_length > 8_000_000:
        return jsonify(error='Çıktı çok büyük. Filtrelerle planı daralt.'), 413
    data = request.get_json(silent=True)
    try:
        page, mode, sections = data['page'], data['mode'], data['sections']
        if (
            page not in ('merge', 'unit_view', 'availability')
            or mode not in ('plan', 'hourly', 'detail', 'jobly', 'utilization')
            or not isinstance(sections, list)
            or not 1 <= len(sections) <= 100
        ):
            raise ValueError
        weeks = get_ws_weeks()
        query = (
            scoped_bookings()
            .options(
                db.selectinload(Booking.daily_allocations),
                db.joinedload(Booking.engagement).selectinload(Engagement.units),
                db.joinedload(Booking.person).selectinload(Person.departments),
            )
            .filter(Booking.hours > 0)
        )
        if weeks:
            query = query.filter(Booking.week_start.between(weeks[0], weeks[-1]))
        else:
            query = query.filter(db.false())
        if 'types' in data:
            kinds = data['types']
            if (
                not isinstance(kinds, list)
                or len(kinds) > 3
                or not all(isinstance(k, str) and k in BOOKING_TYPES for k in kinds)
            ):
                raise ValueError
            query = query.filter(Booking.booking_type.in_(kinds))
        requests = data['people' if page == 'availability' else 'pairs']
        if not isinstance(requests, list) or len(requests) > 5000:
            raise ValueError
        valid_id = lambda v: type(v) is int and 0 < v < 2**31
        if page == 'availability':
            if not all(valid_id(v) for v in requests):
                raise ValueError
            query = query.filter(Person.is_active.is_(True))
            if mode == 'jobly' and data.get('hideGhost') is True:
                query = query.filter(Booking.booking_type != 'ghost')
            people = list(dict.fromkeys(requests))
            records = []
            for i in range(0, len(people), 350):
                records.extend(query.filter(Booking.person_id.in_(people[i : i + 350])).all())
        else:
            if not all(
                isinstance(pair, list) and len(pair) == 2 and all(valid_id(v) for v in pair) for pair in requests
            ):
                raise ValueError
            if page == 'unit_view':
                unit = next((u for u in get_active_units() if u.short_name == data.get('unit')), None)
                if not unit:
                    raise ValueError
                query = query.filter(in_units([unit.short_name]))
            query = query.filter(visible_work())
            pairs = list(dict.fromkeys(map(tuple, requests)))
            records = []
            for i in range(0, len(pairs), 350):
                records.extend(
                    query.filter(tuple_(Booking.person_id, Booking.engagement_id).in_(pairs[i : i + 350])).all()
                )
        book = new_book()
        draw_view(book, describe(data.get('view'), page, mode, weeks, records), sections)
        labels = [
            'Kişi',
            'Unvan',
            'Kişi ' + get_unit_label().lower(),
            'Engagement Adı',
            'Müşteri Adı',
            'Engagement ' + get_unit_label().lower(),
            'Hafta başlangıcı',
            'Haftalık saat',
            'Pzt',
            'Sal',
            'Çar',
            'Per',
            'Cum',
            'Dağıtılmamış saat',
            'Booking tipi',
        ]
        named = visible_names()
        capacities = {}
        if mode == 'utilization':
            labels += ['Kapasite ayı', 'Aylık kapasite']
            capacities = hours_per_month()
            own_hours = Capacity(weeks)
        rows = []
        for b in sorted(
            records,
            key=lambda b: (
                turkish_sort_key(b.person.name),
                b.week_start,
                turkish_sort_key(b.engagement.name if b.engagement_id in named else HIDDEN_WORK),
                b.id,
            ),
        ):
            week = b.week_start
            saved = {entry.day: entry.hours for entry in b.daily_allocations}
            days = [saved.get(week + timedelta(days=i), 0) for i in range(5)]
            values = [
                b.person.name,
                b.person.title,
                ' | '.join(b.person.get_departments()),
                *(
                    (b.engagement.name, b.engagement.client or None, b.engagement.unit_text)
                    if b.engagement_id in named
                    else (HIDDEN_WORK, None, None)
                ),
                week,
                b.hours,
                *days,
                max(0, round(b.hours - sum(days), 2)),
                BOOKING_TYPES[b.booking_type],
            ]
            if mode == 'utilization':
                values += [
                    week.strftime('%Y-%m'),
                    own_hours.month(b.person_id, week.year, week.month, capacities.get((week.year, week.month))),
                ]
            rows.append(values)
        draw_records(book, labels, rows)
        stream = io.BytesIO()
        book.save(stream)
        return Response(
            stream.getvalue(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={'Content-Disposition': 'attachment; filename="resource-plan.xlsx"', 'Cache-Control': 'no-store'},
        )
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        return jsonify(error='Çıktı oluşturulamadı. Filtreleri daraltıp yeniden dene.'), 400
