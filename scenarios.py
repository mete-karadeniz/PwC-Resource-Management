"""Scenarios: a copy of the plan to try things in. /s/<id>/ opens the plan's own pages on the copy, and only the changes
made there go back to the plan.

A scenario is a space with a negative number (space.py), so every query of its pages stays inside it. The history of
that space tells what was changed and what it was before, which is how differences and conflicts with the real plan are
found.
"""

import json
from datetime import date, datetime, timezone

from flask import Blueprint, abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from access import get_ws_weeks, turkish_sort_key, visible_engagements, visible_names, ws_id
from bookings import (
    BOOKING_TYPES,
    bookings_for,
    booking_state,
    demand_fill,
    lock_booking_writes,
    plan_editor_required,
    remember_booking_change,
    restore_booking_state,
    state_key,
    totals_and_limits,
)
from database import db
from features import feature_on, need_feature
from hub import main_url
from models import (
    Booking,
    BookingAudit,
    DailyAllocation,
    DemandAssignment,
    Engagement,
    Person,
    Scenario,
    ScenarioDemand,
    StaffingDemand,
)
from space import inside_space, space_id

scenarios = Blueprint('scenarios', __name__)
# Pages of the plan that open inside a scenario. Requests, people and settings belong to the plan itself.
SCENARIO_ENDPOINTS = {
    'index',
    'dashboard',
    'merge',
    'unit_view',
    'availability',
    'search',
    'person_detail',
    'engagement_detail',
    'booking_history',
    'export_planner_excel',
    'quick_search',
    'booking_workload',
    'day_workload',
    'grid_days',
    'save_grid_days',
    'save_daily_allocation',
    'undo_booking_change',
    'copy_engagement_week',
    'paste_booking_weeks',
    'assign_available_person',
    'staffing_people',
    'engagement_team',
    'staffing_weeks',
    'engagement_people_options',
    'add_person_to_engagement',
    'replace_engagement_person',
    'team_booking_options',
    'change_team_booking_block',
    'save_booking',
    'bulk_save_booking',
    'booking_action',
    'advice.warnings_page',
    'advice.balance',
    'advice.apply_balance',
    'supply.supply_page',
}
MAX_OPEN, MAX_DEMANDS = 10, 40


@scenarios.app_template_filter('local_day')
def local_day(moment, form='%d/%m/%Y'):
    return moment.replace(tzinfo=timezone.utc).astimezone().strftime(form)


def my_scenarios():
    query = Scenario.query.filter_by(workspace_id=ws_id())
    return query if current_user.is_admin() else query.filter_by(user_id=current_user.id)


@scenarios.before_app_request
def enter_scenario():
    """The one who made a scenario and the admins get in; in it they may do what they may do in the plan."""
    if space_id() >= 0 or request.endpoint in (None, 'static'):
        return None
    api = request.path.startswith('/api/')
    if not current_user.is_authenticated:
        return (jsonify(success=False, error='Giriş yapın'), 401) if api else redirect(main_url('login'))
    scenario = my_scenarios().filter_by(id=-space_id()).first() if current_user.can_edit_plan() else None
    if scenario is None or request.endpoint not in SCENARIO_ENDPOINTS:
        abort(404)
    request.environ['rp.scenario'] = scenario
    if current_user.is_admin():
        # Everything an admin sees, without the pages that would change people or settings for real.
        request.environ['rp.role'] = 'resourcer'
    return None


@scenarios.app_context_processor
def scenario_context():
    return dict(scenario=request.environ.get('rp.scenario'))


def clear_rows(sid):
    ids = db.select(Booking.id).where(Booking.space_id == -sid).execution_options(every_space=True)
    db.session.execute(
        db.delete(DailyAllocation)
        .where(DailyAllocation.booking_id.in_(ids))
        .execution_options(synchronize_session=False)
    )
    for model in (Booking, BookingAudit):
        db.session.execute(db.delete(model).where(model.space_id == -sid).execution_options(synchronize_session=False))


def copy_plan(sid):
    """Copies the bookings of the plan with their days, in the database itself: plans hold tens of thousands of them."""
    columns = [
        'person_id',
        'engagement_id',
        'week_start',
        'hours',
        'color',
        'note',
        'block_start',
        'booking_type',
        'created_at',
    ]
    names = ', '.join(columns)
    db.session.execute(
        db.text(
            f'INSERT INTO bookings ({names}, space_id) SELECT {", ".join("b." + c for c in columns)}, :space FROM bookings b JOIN persons p ON p.id = b.person_id '
            'WHERE b.space_id = 0 AND p.workspace_id = :workspace'
        ),
        dict(space=-sid, workspace=ws_id()),
    )
    db.session.execute(
        db.text(
            'INSERT INTO daily_allocations (booking_id, day, hours) SELECT n.id, d.day, d.hours FROM daily_allocations d JOIN bookings o ON o.id = d.booking_id AND o.space_id = 0 '
            'JOIN bookings n ON n.person_id = o.person_id AND n.engagement_id = o.engagement_id AND n.week_start = o.week_start AND n.space_id = :space'
        ),
        dict(space=-sid),
    )


# ============ DIFFERENCES ============


def plain(state):
    """What matters of a booking, so that an empty row and no row are the same."""
    if not state or not state['hours'] and not state['daily']:
        return None
    return dict(
        hours=state['hours'],
        booking_type=state.get('booking_type', 'final'),
        note=state.get('note') or None,
        block_start=bool(state.get('block_start')),
        daily=sorted((day, h) for day, h in state['daily']),
    )


def states(space, keys):
    """{(person, engagement, week): booking} of one space."""
    if not keys:
        return {}
    people = {key[0] for key in keys}
    rows = (
        Booking.query.execution_options(every_space=True)
        .options(db.selectinload(Booking.daily_allocations))
        .filter(Booking.space_id == space, Booking.person_id.in_(people))
    )
    return {key: b for b in rows if (key := (b.person_id, b.engagement_id, b.week_start.isoformat())) in keys}


def changes(scenario):
    """[(key, before, mine, now, conflict)]: every cell that the scenario left different. A conflict means the plan
    changed there too."""
    first = {}
    for a in (
        BookingAudit.query.execution_options(every_space=True)
        .filter(
            BookingAudit.space_id == -scenario.id,
            BookingAudit.person_id.isnot(None),
            BookingAudit.engagement_id.isnot(None),
            BookingAudit.week_start.isnot(None),
        )
        .order_by(BookingAudit.id)
    ):
        first.setdefault(
            (a.person_id, a.engagement_id, a.week_start.isoformat()), json.loads(a.before) if a.before else None
        )
    mine, plan, allowed, found = states(-scenario.id, set(first)), states(0, set(first)), visible_names(), []
    for key, before in first.items():
        old, new, now = plain(before), plain(booking_state(mine.get(key))), plain(booking_state(plan.get(key)))
        if new != old and new != now and key[1] in allowed:
            found.append((key, old, new, now, now != old))
    return found


def in_words(state):
    return (
        'Boş'
        if state is None
        else f'{state["hours"]:g} sa'.replace('.', ',')
        + ('' if state['booking_type'] == 'final' else f' {BOOKING_TYPES[state["booking_type"]]}')
    )


def what_changed(old, new):
    if old and new and in_words(old) == in_words(new):
        return (
            'Günlük dağılım' if old['daily'] != new['daily'] else 'Not' if old['note'] != new['note'] else 'Blok sınırı'
        )
    return ''


def balance_sheet(weeks):
    """The figures a scenario is judged by, for the space that is open."""
    totals, caps = totals_and_limits(weeks)
    people = [pid for (pid,) in db.session.query(Person.id).filter_by(workspace_id=ws_id(), is_active=True)]
    over, extra, free, booked = 0, 0, 0, 0
    for pid in people:
        excess = 0
        for w in weeks:
            gap = totals.get((pid, w), 0) - caps.week(pid, w)
            excess, free, booked = excess + max(0, gap), free + max(0, -gap), booked + totals.get((pid, w), 0)
        over, extra = over + (excess > 0.005), extra + excess
    return dict(over=over, extra=round(extra), free=round(free), booked=round(booked))


# ============ PAGES ============


def pending_demands():
    ids = visible_engagements().with_entities(Engagement.id)
    return [
        d
        for d in StaffingDemand.query.filter(
            StaffingDemand.workspace_id == ws_id(),
            StaffingDemand.status == 'pending',
            StaffingDemand.engagement_id.in_(ids),
        ).order_by(StaffingDemand.first_week, StaffingDemand.id)
        if not d.is_named
    ]


@scenarios.get('/scenarios')
@plan_editor_required
def scenario_list():
    rows = my_scenarios().order_by(Scenario.id.desc()).all()
    counts = {s.id: len(changes(s)) for s in rows}
    fill = demand_fill()
    return render_template(
        'scenarios.html',
        rows=rows,
        counts=counts,
        limit=MAX_OPEN,
        waiting=sum(fill.get(d.id, 0) < d.people_count for d in pending_demands()) if feature_on('drafts') else 0,
    )


def scenario_or_404(sid):
    return my_scenarios().filter_by(id=sid).first_or_404()


@scenarios.get('/scenarios/<int:sid>')
@plan_editor_required
def scenario_page(sid):
    scenario = scenario_or_404(sid)
    rows, today = changes(scenario), date.today().isoformat()
    people = dict(db.session.query(Person.id, Person.name).filter(Person.id.in_({r[0][0] for r in rows})))
    jobs = dict(db.session.query(Engagement.id, Engagement.name).filter(Engagement.id.in_({r[0][1] for r in rows})))
    listed = [
        dict(
            key='|'.join(map(str, key)),
            person=people[key[0]],
            person_id=key[0],
            engagement=jobs[key[1]],
            engagement_id=key[1],
            week=date.fromisoformat(key[2]),
            old=in_words(old),
            new=in_words(new),
            now=in_words(now),
            what=what_changed(old, new),
            conflict=conflict,
        )
        for key, old, new, now, conflict in rows
    ]
    listed.sort(
        key=lambda r: (not r['conflict'], turkish_sort_key(r['person']), turkish_sort_key(r['engagement']), r['week'])
    )
    weeks = [w for w in get_ws_weeks() if w.isoformat() >= today][:13] or get_ws_weeks()[-13:]
    plan = balance_sheet(weeks)
    with inside_space(-sid):
        mine = balance_sheet(weeks)
    drafted = ScenarioDemand.query.filter_by(scenario_id=sid).order_by(ScenarioDemand.id).all()
    return render_template(
        'scenario.html',
        s=scenario,
        rows=listed,
        conflicts=sum(r['conflict'] for r in listed),
        plan=plan,
        mine=mine,
        weeks=weeks,
        drafted=drafted,
    )


# ============ CHANGES ============


def scenario_name(data):
    name = ' '.join(data['name'].split())
    if not 1 <= len(name) <= 80:
        raise ValueError('Senaryoya 1–80 karakterlik bir ad ver.')
    return name


def failed(exc):
    db.session.rollback()
    return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400


def new_scenario(name, kind='copy'):
    """Adds a scenario of this account with a copy of the plan; the caller holds the lock and saves."""
    if Scenario.query.filter_by(workspace_id=ws_id(), user_id=current_user.id).count() >= MAX_OPEN:
        raise ValueError(f'En fazla {MAX_OPEN} senaryon olabilir. İşi biten birini sil.')
    scenario = Scenario(
        workspace_id=ws_id(),
        user_id=current_user.id,
        user_name=current_user.display_name,
        name=scenario_name(dict(name=name)),
        kind=kind,
    )
    db.session.add(scenario)
    db.session.flush()
    copy_plan(scenario.id)
    return scenario


@scenarios.post('/api/scenarios')
@plan_editor_required
def add_scenario():
    """A plain copy, or with draft: a copy in which waiting requests are given to people."""
    try:
        lock_booking_writes()
        data = request.get_json(silent=True)
        draft = data.get('draft') is True
        if draft:
            need_feature('drafts')
        scenario = new_scenario(data['name'], 'draft' if draft else 'copy')
        if draft:
            from drafts import fill_scenario

            fill_scenario(scenario)
        db.session.commit()
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return failed(exc)
    return jsonify(
        success=True,
        id=scenario.id,
        url=url_for('scenarios.scenario_page', sid=scenario.id)
        if draft
        else f'{request.script_root}/s/{scenario.id}/availability',
    )


@scenarios.post('/api/scenario/<int:sid>')
@plan_editor_required
def rename_scenario(sid):
    scenario = scenario_or_404(sid)
    try:
        scenario.name = scenario_name(request.get_json(silent=True))
        db.session.commit()
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return failed(exc)
    return jsonify(success=True)


@scenarios.delete('/api/scenario/<int:sid>')
@plan_editor_required
def delete_scenario(sid):
    scenario = scenario_or_404(sid)
    lock_booking_writes()
    clear_rows(sid)
    ScenarioDemand.query.filter_by(scenario_id=sid).delete(synchronize_session=False)
    db.session.delete(scenario)
    db.session.commit()
    return jsonify(success=True)


@scenarios.post('/api/scenario/<int:sid>/apply')
@plan_editor_required
def apply_scenario(sid):
    """Writes the chosen changes to the plan. keys: the cells the person saw and left ticked; anything that changed
    since is refused."""
    scenario = scenario_or_404(sid)
    try:
        lock_booking_writes()
        data = request.get_json(silent=True)
        chosen = data['rows']
        if not isinstance(chosen, dict) or not chosen:
            raise ValueError('Uygulanacak en az bir değişiklik seç.')
        rows = {'|'.join(map(str, key)): (key, new, now) for key, old, new, now, _ in changes(scenario)}
        if any(name not in rows or in_words(rows[name][2]) != seen for name, seen in chosen.items()):
            db.session.rollback()
            return jsonify(
                success=False, stale=True, error='Plan veya senaryo bu arada değişmiş. Sayfayı yenileyip yeniden bak.'
            ), 409
        picked = [rows[name] for name in chosen]
        inactive = {
            pid
            for (pid,) in db.session.query(Person.id).filter(
                Person.id.in_({key[0] for key, _, _ in picked}), Person.is_active.is_(False)
            )
        }
        before, find = {}, bookings_for([key for key, _, _ in picked])
        for (pid, eid, raw), new, _ in picked:
            if pid in inactive and new:
                raise ValueError(
                    'Seçilenlerin içinde artık aktif olmayan bir kişi var. Onun satırlarının işaretini kaldır.'
                )
            w = date.fromisoformat(raw)
            booking = find(pid, eid, w)
            was = booking_state(booking)
            before[state_key(pid, eid, w)] = was
            restore_booking_state(
                pid,
                eid,
                w,
                booking,
                dict(color=was['color'] if was else 'green', **new)
                if new
                else dict(was, hours=0.0, note=None, booking_type='final', block_start=False, daily=[])
                if was
                else None,
            )
        token = remember_booking_change(before)
        # A drafted request counts as filled by the people who really got its hours.
        written = {(key[0], key[1]) for key, new, _ in picked if new}
        for row in ScenarioDemand.query.filter(ScenarioDemand.scenario_id == sid, ScenarioDemand.person_id.isnot(None)):
            demand = db.session.get(StaffingDemand, row.demand_id)
            if (
                demand
                and demand.status == 'pending'
                and (row.person_id, demand.engagement_id) in written
                and db.session.get(DemandAssignment, (demand.id, row.person_id)) is None
            ):
                db.session.add(DemandAssignment(demand_id=demand.id, person_id=row.person_id))
        scenario.applied_at = datetime.utcnow()
        db.session.commit()
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return failed(exc)
    return jsonify(success=True, undo_token=token, done=len(picked))
