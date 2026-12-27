"""Arz ve talep: per title and month, the hours that are still free against the hours that are wanted but not
covered."""

from datetime import timedelta

from flask import Blueprint, render_template, request
from flask_login import current_user

from access import get_active_titles, person_sorter, visible_engagements, visible_units, ws_id
from advice import upcoming
from bookings import demand_fill, plan_editor_required, totals_and_limits
from database import db
from models import Engagement, Person, StaffingDemand

supply = Blueprint('supply', __name__)
SPANS = {'3': '3 ay', '6': '6 ay', '12': '12 ay'}
MONTHS = ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık')
ANY = 'Unvan farketmez'


def open_requests(units):
    """(title, week, hours) that waiting requests still ask for: places nobody filled yet."""
    fill, ids = demand_fill(), visible_engagements().with_entities(Engagement.id)
    query = StaffingDemand.query.options(
        db.joinedload(StaffingDemand.person), db.selectinload(StaffingDemand.week_rows)
    ).filter(
        StaffingDemand.workspace_id == ws_id(),
        StaffingDemand.status == 'pending',
        StaffingDemand.kind == 'new',
        StaffingDemand.engagement_id.in_(ids),
    )
    for d in query:
        if units is not None and not units & set(d.engagement.get_units()):
            continue
        if d.is_named:
            for row in d.week_rows:
                yield d.person.title if d.person else ANY, row.week_start, row.hours
            continue
        seats, week = d.people_count - fill.get(d.id, 0), d.first_week
        while seats > 0 and week <= d.last_week:
            yield d.title or ANY, week, d.hours * seats
            week += timedelta(weeks=1)


def supply_table(months, unit=''):
    """Rows per title: capacity, booked, free, over and asked per month. net = free hours less what is asked or lies
    above someone's capacity."""
    weeks = upcoming(200)
    keys = list(dict.fromkeys((w.year, w.month) for w in weeks))[:months]
    weeks = [w for w in weeks if (w.year, w.month) in keys]
    # An admin without a unit filter sees everyone, also people without a unit.
    units = (
        None
        if current_user.is_admin() and not unit
        else {u.short_name for u in visible_units() if not unit or u.short_name == unit}
    )
    people = sorted(
        (
            p
            for p in Person.query.options(db.selectinload(Person.departments)).filter_by(
                workspace_id=ws_id(), is_active=True
            )
            if units is None or units & set(p.get_departments())
        ),
        key=person_sorter(),
    )
    totals, caps = totals_and_limits(weeks)
    blank = lambda: dict(capacity=0, booked=0, free=0, over=0, asked=0)
    rows = {
        title: {key: blank() for key in keys}
        for title in dict.fromkeys([*(t.name for t in get_active_titles()), *(p.title for p in people)])
    }
    count = {}
    for p in people:
        count[p.title] = count.get(p.title, 0) + 1
        for w in weeks:
            cell, cap, load = rows[p.title][(w.year, w.month)], caps.week(p.id, w), totals.get((p.id, w), 0)
            cell['capacity'] += cap
            cell['booked'] += load
            cell['free'] += max(0, cap - load)
            cell['over'] += max(0, load - cap)
    for title, week, hours in open_requests(units):
        if (week.year, week.month) in keys and week in weeks:
            rows.setdefault(title, {key: blank() for key in keys})[(week.year, week.month)]['asked'] += hours
    # What one full-time person can do in a month turns hours into people.
    single = {key: sum(caps[w] for w in weeks if (w.year, w.month) == key) for key in keys}
    result = []
    for title, cells in rows.items():
        if not count.get(title) and not any(c['asked'] for c in cells.values()):
            continue
        line = []
        for key in keys:
            c = cells[key]
            net = round(c['free'] - c['over'] - c['asked'])
            line.append(
                dict(
                    {k: round(v) for k, v in c.items()},
                    key=key,
                    net=net,
                    people=round(abs(net) / single[key], 1) if single[key] else 0,
                    level='red' if net < 0 else 'yellow' if c['capacity'] and net < 0.15 * c['capacity'] else 'green',
                )
            )
        result.append(
            dict(title=title, people=count.get(title, 0), cells=line, anyone=title == ANY and not count.get(title))
        )
    return keys, result


@supply.get('/supply')
@plan_editor_required
def supply_page():
    span, unit = request.args.get('months', '6'), request.args.get('unit', '')
    span = span if span in SPANS else '6'
    keys, rows = supply_table(int(span), unit)
    cells = [dict(cell, title=row['title']) for row in rows if not row['anyone'] for cell in row['cells']]
    label = lambda key: f'{MONTHS[key[1] - 1]} {key[0]}'
    short = sorted((c for c in cells if c['net'] < 0), key=lambda c: c['net'])[:3]
    spare = sorted((c for c in cells if c['net'] > 0 and c['capacity']), key=lambda c: -c['net'] / c['capacity'])[:3]
    return render_template(
        'supply.html',
        keys=keys,
        rows=rows,
        label=label,
        short=short,
        spare=spare,
        spans=SPANS,
        span=span,
        unit=unit,
        asked=sum(c['asked'] for row in rows for c in row['cells']),
    )
