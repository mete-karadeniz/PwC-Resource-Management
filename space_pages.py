"""Pages and changes that only exist inside a group that works like the plan: access, setup and the Status column."""

import math
from datetime import date

from flask import Blueprint, abort, jsonify, redirect, render_template, request
from flask_login import current_user

from access import visible_engagements, ws_id
from database import db
from hub import can_manage, group_url, hub_api, main_url, setup_context
from models import Booking, HubEngagement, HubGroup, HubMonthHours, HubPlanner, HubStatus, MonthlyCapacity
from space import group_space, outside_space

space = Blueprint('space', __name__)
# Everything else, such as people, settings and accounts, belongs to the plan and does not open inside a group.
SPACE_ENDPOINTS = {
    'index',
    'dashboard',
    'merge',
    'unit_view',
    'availability',
    'search',
    'person_detail',
    'engagement_detail',
    'my_requests',
    'demands',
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
    'add_demand',
    'review_request',
    'approve_request',
    'change_demand',
    'engagement_people_options',
    'add_person_to_engagement',
    'replace_engagement_person',
    'team_booking_options',
    'change_team_booking_block',
    'save_booking',
    'bulk_save_booking',
    'booking_action',
    'plan_column_values',
}
SPACE_ROLES = {'resourcer': 'Grup yöneticisi', 'planner': 'Planner', 'user': 'Üye'}


@space.before_app_request
def enter_space():
    """Only members and system admins get in. Managers of the group are its resourcers; planners are chosen per
    engagement."""
    gid = group_space()
    if request.blueprint == 'space' and not gid:
        abort(404)
    if not gid or request.endpoint in (None, 'static'):
        return None
    api = request.path.startswith('/api/')
    if not current_user.is_authenticated:
        return (jsonify(success=False, error='Giriş yapın'), 401) if api else redirect(main_url('login'))
    group, me = HubGroup.query.filter_by(id=gid, workspace_id=ws_id()).first(), current_user.person_id
    member = next((m for m in group.members if m.person_id == me), None) if group and me else None
    if group is None or not (member or current_user.is_admin()):
        abort(404)
    if group.kind != 'plan':
        if api:
            abort(404)
        return redirect(main_url('hub.settings' if request.endpoint == 'space.setup' else 'hub.group_page', gid=gid))
    if request.endpoint not in SPACE_ENDPOINTS and request.blueprint != 'space':
        abort(404)
    planner = bool(member) and any(row.person_id == me for row in group.planners)
    request.environ['rp.role'] = 'resourcer' if can_manage(group) else 'planner' if planner else 'user'
    request.environ['rp.group'] = group
    return None


@space.app_context_processor
def space_context():
    group = request.environ.get('rp.group')
    return dict(main_url=main_url, group_url=group_url, space_group=group, space_roles=SPACE_ROLES)


@space.get('/setup')
def setup():
    group = request.environ['rp.group']
    with outside_space():
        context = setup_context(group)
    this = date.today()
    year = request.args.get('capacity_year', this.year, type=int)
    year = year if 1900 <= year <= 2200 else this.year
    own = {row.month: row.hours for row in group.month_hours if row.year == year}
    plan = {row.month: row.hours for row in MonthlyCapacity.query.filter_by(workspace_id=ws_id(), year=year)}
    return render_template(
        'hub/group.html',
        **context,
        capacity_year=year,
        current_month=this.month if year == this.year else 0,
        own_hours=[own.get(m) for m in range(1, 13)],
        plan_hours=[plan.get(m) for m in range(1, 13)],
    )


def read_month_hours(data):
    """Checks {year, hours}: twelve numbers of hours, or null for a month without its own value."""
    year, values = data['year'], data['hours']
    if type(year) is not int or not 1900 <= year <= 2200 or not isinstance(values, list) or len(values) != 12:
        raise ValueError('Geçerli bir yıl ve 12 ay gir.')
    for hours in values:
        if hours is not None and (type(hours) not in (int, float) or not math.isfinite(hours) or not 0 <= hours <= 744):
            raise ValueError('Ay başına 0–744 saat gir.')
    return year, [None if hours is None else round(float(hours), 2) for hours in values]


@space.post('/api/month-hours')
@hub_api
def save_month_hours(data):
    """Working hours of this group. A month left empty follows the plan."""
    if not current_user.can_edit_plan():
        raise PermissionError
    year, values = read_month_hours(data)
    group = request.environ['rp.group']
    kept = {row.month: row for row in group.month_hours if row.year == year}
    for month, hours in enumerate(values, 1):
        row = kept.get(month)
        if hours is None:
            if row:
                group.month_hours.remove(row)
        elif row:
            row.hours = hours
        else:
            group.month_hours.append(HubMonthHours(year=year, month=month, hours=hours))


# ============ STATUS COLUMN ============


def writes_status(eids):
    """The engagements whose statuses this account may change: its own and planned ones, or all for managers."""
    if current_user.can_edit_plan():
        return set(eids)
    me = current_user.person_id
    planned = {
        eid for (eid,) in db.session.query(HubPlanner.engagement_id).filter_by(group_id=group_space(), person_id=me)
    }
    return set(eids) & (
        planned | {eid for (eid,) in db.session.query(Booking.engagement_id).filter(Booking.person_id == me).distinct()}
    )


def status_data(eids):
    """What the Status column needs: the statuses of the group, and the chosen one per engagement."""
    if not group_space():
        return None
    options = {
        s.id: dict(id=s.id, name=s.name, color=s.color)
        for s in HubStatus.query.filter_by(group_id=group_space()).order_by(HubStatus.position, HubStatus.id)
    }
    chosen = {
        row.engagement_id: options[row.status_id]
        for row in HubEngagement.query.filter_by(group_id=group_space())
        if row.status_id in options
    }
    return dict(options=list(options.values()), chosen=chosen, edit=writes_status(eids))


@space.post('/api/status/<int:eid>')
@hub_api
def choose_status(data, eid):
    visible_engagements().filter_by(id=eid).first() or abort(404)
    if eid not in writes_status([eid]):
        raise ValueError('Status’u bu işteki kişiler, planner’ları ve grup yöneticileri değiştirir.')
    value = data['status_id']
    if value is not None and (
        type(value) is not int or not HubStatus.query.filter_by(id=value, group_id=group_space()).first()
    ):
        raise ValueError('Status listesi değişmiş. Sayfayı yenile.')
    HubEngagement.query.filter_by(group_id=group_space(), engagement_id=eid).one().status_id = value
