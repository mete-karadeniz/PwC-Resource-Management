"""What every template can use without asking: the names of sections, waiting requests, the chosen booking types and
time scale."""

from datetime import date, timedelta
from secrets import token_hex

from flask import request, session
from flask_login import current_user

from access import get_active_titles, get_active_units, get_ws_weeks, grid_day, in_units, visible_units, visible_work
from bookings import BOOKING_TYPES, plan_booking_types, plan_display_bookings, scoped_bookings
from capacity import Capacity
from core import app, get_month_label, get_week_label
from models import Booking, ENGAGEMENT_ROLES
from pages.booking_checks import day_limits
from pages.requests import pending_request_count
from pages.shared import APP_NAME, allocations_by_booking, get_app_name, get_demand_page_name, get_unit_label


@app.context_processor
def utility_processor():
    try:
        units, mine = get_active_units(), visible_units()
        dpn, app_name = get_demand_page_name(), get_app_name()
        titles = get_active_titles()
        unit_label = get_unit_label() if current_user.is_authenticated else 'Ünite'
        ws_code = current_user.workspace.code if current_user.is_authenticated else ''
        ws_name = current_user.workspace.name if current_user.is_authenticated else ''
        pending = pending_request_count() if current_user.is_authenticated and current_user.can_edit_plan() else 0
    except Exception:
        units, mine, titles, pending = [], [], [], 0
        dpn, unit_label, app_name = 'Ana Sayfa', 'Ünite', APP_NAME
        ws_code, ws_name = '', ''
    return {
        'get_week_label': get_week_label,
        'get_month_label': get_month_label,
        'active_units': units,
        'my_units': mine,
        'unit_label': unit_label,
        'unit_label_plural': {'Ünite': 'Üniteler', 'Subhub': 'Subhub’lar'}.get(unit_label, unit_label),
        'engagement_roles': ENGAGEMENT_ROLES,
        'pending_requests': pending,
        'active_titles': titles,
        'demand_page_name': dpn,
        'app_name': app_name,
        'ws_code': ws_code,
        'ws_name': ws_name,
    }


@app.context_processor
def booking_visibility_context():
    if request.endpoint not in ('merge', 'unit_view', 'availability'):
        return dict(plan_type_filter_on=False, plan_types=tuple(BOOKING_TYPES))
    kinds = plan_booking_types()
    return dict(plan_type_filter_on=len(kinds) != len(BOOKING_TYPES), plan_types=kinds)


@app.context_processor
def grid_scale_context():
    pages = {'merge', 'unit_view', 'availability', 'person_detail', 'engagement_detail'}
    mode = request.args.get('scale', 'week') if request.endpoint in pages else 'week'
    if mode not in {'year', 'month', 'week', 'day', 'free'}:
        mode = 'week'

    def daily_grid_data():
        weeks = get_ws_weeks()
        if not weeks or mode != 'day':
            return {}
        caps = Capacity(weeks)
        result = {}
        dates = {}
        for w in weeks:
            days = [w + timedelta(days=i) for i in range(5)]
            dates[w] = days
            result[w.isoformat()] = {'days': [grid_day(d) for d in days], **day_limits(caps, w), 'rows': {}}
        # Ekip Planı already includes its aggregated day values and headers in the grid.
        if request.endpoint == 'availability':
            return result
        query = scoped_bookings().filter(Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0)
        if request.endpoint in ('merge', 'unit_view'):
            query = plan_display_bookings(query).filter(visible_work())
        args = request.view_args or {}
        if request.endpoint == 'person_detail':
            query = query.filter(Booking.person_id == args['person_id'])
        elif request.endpoint == 'engagement_detail':
            query = query.filter(Booking.engagement_id == args['engagement_id'])
        elif request.endpoint == 'unit_view':
            query = query.filter(in_units([args['short_name']]))
        allocations = allocations_by_booking(query)
        for bid, pid, eid, w, hours in query.with_entities(
            Booking.id, Booking.person_id, Booking.engagement_id, Booking.week_start, Booking.hours
        ):
            if w in dates:
                by_day = allocations.get(bid, {})
                result[w.isoformat()]['rows'][f'{pid}:{eid}'] = dict(
                    weekly=hours, daily=[by_day.get(d, 0) for d in dates[w]]
                )
        return result

    today = date.today()
    return {
        'grid_scale': mode,
        'daily_grid_data': daily_grid_data,
        'grid_current_week': (today - timedelta(days=today.weekday())).isoformat(),
    }


@app.context_processor
def bulk_import_token():
    def token():
        if 'bulk_import_token' not in session:
            session['bulk_import_token'] = token_hex(32)
        return session['bulk_import_token']

    return {'bulk_import_token': token}
