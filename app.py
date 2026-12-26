import os
import math
import hashlib
import csv
import unicodedata
from itsdangerous import URLSafeTimedSerializer, BadSignature
from sqlalchemy import MetaData, text, inspect, case
from sqlalchemy.schema import CreateTable
from markupsafe import Markup
import io
from secrets import compare_digest
from flask import abort, Flask, render_template, request, jsonify, redirect, url_for, flash, Response, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from database import db
from models import USER_ROLES, Workspace, AppSettings, MonthlyCapacity, User, Unit, Title, Person, PersonDepartment, Engagement, EngagementUnit, ENGAGEMENT_ROLES, Booking, DailyAllocation, BookingUndo, StaffingDemand, DemandAssignment, DemandWeek, BookingAudit
from datetime import datetime, timedelta, date, timezone
from functools import wraps
from secrets import token_hex
from werkzeug.security import generate_password_hash, check_password_hash
import json

from access import DASHBOARD_RANGES, date_style, HIDDEN_WORK, get_active_titles, get_active_units, get_ws_weeks, grid_day, in_units, hours_per_month, month_limits, people_in, person_sorter, requestable_engagements, turkish_sort_key, visible_engagements, visible_names, visible_units, visible_work, weekly_limit, ws_id
from hub import HUB_COOKIE, forget_hub_links, hub
import hub_tasks  # Adds the task routes to the hub blueprint.
import hub_team  # Adds the team table of groups with tasks.
import hub_dashboard  # Adds the dashboard of groups with tasks.
from space import SpacePrefix, space_id, space_subs, watch
from space_pages import read_month_hours, space, status_data
from plan_render import booking_cells, team_cell, team_detail

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///resource_planner.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or token_hex(32)

db.init_app(app)
app.jinja_env.globals.update(user_roles=USER_ROLES, date_style=date_style)
app.jinja_env.filters['grid_day'] = grid_day
app.register_blueprint(hub)
app.register_blueprint(space)
app.wsgi_app = SpacePrefix(app.wsgi_app)
watch(db)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Lütfen giriş yapın.'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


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


plan_editor_required = role_required(lambda user: user.can_edit_plan(), 'Bu işlem için Resourcer veya Admin yetkisi gerekli.')
requester_required = role_required(lambda user: user.can_request(), 'Talep açmak için Planner yetkisi gerekli.')


def get_weeks_static(start_date=None, num_weeks=52):
    if start_date is None:
        today = date.today()
        start_date = today - timedelta(days=today.weekday())
    return [start_date + timedelta(weeks=i) for i in range(num_weeks)]


def get_week_label(d):
    return f'{grid_day(d)} – {grid_day(d + timedelta(days=4))}'


def get_month_label(d):
    m = {1: 'Ocak', 2: 'Şubat', 3: 'Mart', 4: 'Nisan', 5: 'Mayıs', 6: 'Haziran',
         7: 'Temmuz', 8: 'Ağustos', 9: 'Eylül', 10: 'Ekim', 11: 'Kasım', 12: 'Aralık'}
    return m.get(d.month, d.strftime('%B'))


@app.template_filter('tr_number')
def tr_number(value, digits=0):
    text = f'{value:,.{digits}f}'
    return text.translate(str.maketrans(',.', '.,')).removesuffix(',0')


def get_demand_page_name():
    if not current_user.is_authenticated:
        return 'Ana Sayfa'
    name = AppSettings.get(ws_id(), 'demand_page_name', '')
    return name if name else 'Engagement Planı'


def get_unit_label():
    if space_subs():
        return 'Subhub'
    return AppSettings.get(ws_id(), 'unit_label', '') or 'Ünite'


@app.context_processor
def utility_processor():
    try:
        units, mine = get_active_units(), visible_units()
        dpn = get_demand_page_name()
        titles = get_active_titles()
        unit_label = get_unit_label() if current_user.is_authenticated else 'Ünite'
        ws_code = current_user.workspace.code if current_user.is_authenticated else ''
        ws_name = current_user.workspace.name if current_user.is_authenticated else ''
        pending = pending_request_count() if current_user.is_authenticated and current_user.can_edit_plan() else 0
    except Exception:
        units, mine, titles, pending = [], [], [], 0
        dpn, unit_label = 'Ana Sayfa', 'Ünite'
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
        'ws_code': ws_code,
        'ws_name': ws_name,
    }


# ============ AUTH ============

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('merge'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Kullanıcı adı ve şifre gerekli.', 'error')
            return render_template('login.html')
        user = User.query.filter_by(username=username).first()
        if not user or not check_password_hash(user.password, password):
            flash('Kullanıcı adı veya şifre hatalı.', 'error')
            return render_template('login.html')
        user.last_login = datetime.utcnow()
        db.session.commit()
        login_user(user, remember=True)
        return redirect(url_for('index'))
    return render_template('login.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('merge'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        display_name = request.form.get('display_name', '').strip()
        email = request.form.get('email', '').strip()
        action = request.form.get('action', '')
        workspace_name = request.form.get('workspace_name', '').strip()
        workspace_code = request.form.get('workspace_code', '').strip().upper()

        if not username or not password or not display_name:
            flash('Tüm alanları doldurun.', 'error')
            return render_template('register.html')
        if len(password) < 4:
            flash('Şifre en az 4 karakter olmalı.', 'error')
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash('Bu kullanıcı adı zaten alınmış.', 'error')
            return render_template('register.html')

        if action == 'create':
            if not workspace_name:
                flash('Workspace adı gerekli.', 'error')
                return render_template('register.html')
            ws = Workspace(name=workspace_name, code=Workspace.generate_code())
            db.session.add(ws)
            db.session.flush()
            user = User(username=username, password=generate_password_hash(password),
                        display_name=display_name, email=email, role='admin', workspace_id=ws.id)
            db.session.add(user)
            db.session.commit()
            flash(f'Workspace oluşturuldu! Kodunuz: {ws.code}', 'success')
            login_user(user, remember=True)
            return redirect(url_for('admin_settings'))

        elif action == 'join':
            if not workspace_code:
                flash('Workspace kodu gerekli.', 'error')
                return render_template('register.html')
            ws = Workspace.query.filter_by(code=workspace_code).first()
            if not ws:
                flash('Geçersiz workspace kodu.', 'error')
                return render_template('register.html')
            user = User(username=username, password=generate_password_hash(password),
                        display_name=display_name, email=email, role='user', workspace_id=ws.id)
            db.session.add(user)
            db.session.commit()
            flash(f'{ws.name} workspace\'ine katıldınız!', 'success')
            login_user(user, remember=True)
            return redirect(url_for('merge'))

    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


# ============ PAGES ============

@app.route('/')
@login_required
def index():
    # The side that was open last, Plan or Hub, opens again.
    return redirect(url_for('hub.home' if request.cookies.get(HUB_COOKIE) == 'hub' else 'merge'))



def workload_color(total, capacity):
    if round(total - capacity, 2) > 0:
        return 'red'
    return 'yellow' if capacity > 0 and total >= capacity * .85 else 'green'


def scoped_bookings():
    return Booking.query.join(Person, Booking.person_id == Person.id).join(
        Engagement, Booking.engagement_id == Engagement.id).filter(
        Person.workspace_id == ws_id(), Engagement.workspace_id == ws_id())


def plan_booking_types():
    raw = request.args.get('types')
    if raw is None:
        return tuple(BOOKING_TYPES)
    keys = set(raw.split(','))
    return tuple(kind for kind in BOOKING_TYPES if kind in keys)


def require_visible_booking(booking, payload):
    kinds = payload.get('visible_types')
    if kinds is None:
        return
    if not isinstance(kinds, list) or len(kinds)>3 or any(not isinstance(k,str) or k not in BOOKING_TYPES for k in kinds):
        raise ValueError('Geçersiz görünüm filtresi.')
    if booking and booking.hours > 0 and booking.booking_type not in kinds:
        raise ValueError('Bu hücrede filtreyle gizlenmiş bir booking var. Tipini görünür yapıp tekrar dene.')


def plan_display_bookings(query):
    # Only display queries use this filter. Booking mutations and workload checks use the full plan.
    kinds = plan_booking_types()
    if len(kinds) == len(BOOKING_TYPES):
        return query
    return query.filter(Booking.booking_type.in_(kinds))


@app.context_processor
def booking_visibility_context():
    if request.endpoint not in ('merge','unit_view','availability'):
        return dict(plan_type_filter_on=False,plan_types=tuple(BOOKING_TYPES))
    kinds = plan_booking_types()
    return dict(plan_type_filter_on=len(kinds)!=len(BOOKING_TYPES),plan_types=kinds)


def totals_and_limits(weeks, *, display=False, people=None):
    limits = month_limits()
    caps = {w: weekly_limit(w, limits) for w in weeks}
    if not weeks:
        return {}, caps
    query = plan_display_bookings(scoped_bookings()) if display else scoped_bookings()
    if people is not None:
        query = query.filter(Booking.person_id.in_(people))
    totals = dict(((p, w), float(h or 0)) for p, w, h in query.with_entities(
        Booking.person_id, Booking.week_start, db.func.sum(Booking.hours)).filter(
        Booking.week_start.between(min(weeks), max(weeks))).group_by(
        Booking.person_id, Booking.week_start).all())
    return totals, caps


def allocations_by_booking(query):
    grouped = {}
    for booking_id, day, hours in query.join(DailyAllocation, DailyAllocation.booking_id == Booking.id).with_entities(
            DailyAllocation.booking_id, DailyAllocation.day, DailyAllocation.hours):
        grouped.setdefault(booking_id, {})[day] = hours
    return grouped


def requested_people():
    # ?people=1,2 returns the same page with only those people's rows, so an edit can refresh them without the whole plan.
    if 'people' not in request.args:
        return None
    ids = request.args['people'].split(',')
    if len(ids) > 50 or any(not (pid.isascii() and pid.isdigit() and len(pid) < 10) for pid in ids):
        abort(400)
    return [int(pid) for pid in ids]


def plan_rows(categories, weeks, grid):
    # Booking rows are plain tuples: large plans hold tens of thousands of them.
    engagements = Engagement.query.options(db.selectinload(Engagement.units)).filter(Engagement.workspace_id == ws_id(), in_units(categories), visible_work()).order_by(Engagement.name).all()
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
        for b in plan_display_bookings(rows).filter(in_range).with_entities(Booking.id, Booking.person_id, Booking.engagement_id, Booking.week_start,
                                       Booking.hours, Booking.booking_type, Booking.note):
            booked.setdefault((b.engagement_id, b.person_id), {})[b.week_start] = b
        # An engagement in several units counts in full in each of them.
        if space_subs():
            units_of = {eng.id: eng.get_units() for eng in engagements}
            per_unit = [(unit, week, hours) for eid, week, hours in visible.with_entities(Booking.engagement_id, Booking.week_start, db.func.sum(Booking.hours)).group_by(
                Booking.engagement_id, Booking.week_start) for unit in units_of.get(eid, ()) if unit in totals]
        else:
            per_unit = visible.join(EngagementUnit, EngagementUnit.engagement_id == Engagement.id).filter(
                EngagementUnit.unit.in_(categories)).with_entities(EngagementUnit.unit, Booking.week_start, db.func.sum(Booking.hours)).group_by(
                EngagementUnit.unit, Booking.week_start)
        for category, week, hours in per_unit:
            if week in totals[category]:
                totals[category][week] += hours or 0
    people = {p.id: p for p in Person.query.filter_by(workspace_id=ws_id())}
    rank = {p.id: i for i, p in enumerate(sorted(people.values(), key=person_sorter()))}
    editable = current_user.can_edit_plan()
    data = {category: [] for category in categories}
    for eng in engagements:
        entry = {'engagement': eng, 'persons': [
            {'person': people[pid], 'cells': booking_cells(pid, eng.id, weeks, booked.get((eng.id, pid), {}),
                                                           grid['grid_missing'], grid['grid_colors'], BOOKING_TYPES, editable)}
            for pid in sorted(team.get(eng.id, ()), key=rank.__getitem__)]}
        for unit in eng.get_units():
            if unit in data:
                data[unit].append(entry)
    return data, totals


def status_column(data):
    # Only in a Hub group; the pages leave the column out when this is None.
    return dict(statuses=status_data({entry['engagement'].id for entries in data.values() for entry in entries}))


def plan_grid(weeks):
    only = requested_people() if request.endpoint in ('merge','unit_view') else None
    totals, caps = totals_and_limits(weeks, display=request.endpoint in ('merge','unit_view'), people=only)
    missing = {}
    if weeks and request.endpoint in ('merge','unit_view'):
        daily_sum = db.session.query(DailyAllocation.booking_id, db.func.sum(DailyAllocation.hours).label('allocated')).group_by(DailyAllocation.booking_id).subquery()
        bookings = scoped_bookings().outerjoin(daily_sum, daily_sum.c.booking_id == Booking.id).filter(Booking.week_start.between(weeks[0],weeks[-1]),Booking.hours>0)
        if request.endpoint == 'unit_view':
            bookings = bookings.filter(in_units([request.view_args['short_name']]))
        if only is not None:
            bookings = bookings.filter(Booking.person_id.in_(only))
        missing = {bid:max(0,round(hours-(allocated or 0),2)) for bid,hours,allocated in bookings.with_entities(Booking.id,Booking.hours,daily_sum.c.allocated)}
    return dict(grid_missing=missing, grid_colors={key: workload_color(total, caps[key[1]]) for key, total in totals.items() if key[1] in caps},
                grid_caps=caps, grid_totals=totals,
                show_assign_popup=True)


def checked_hours(value, max_hours=168):
    if isinstance(value, bool):
        raise ValueError('Geçersiz saat.')
    h = float(value)
    if not math.isfinite(h) or not 0 <= h <= max_hours:
        raise ValueError(f'Saat 0 ile {max_hours} arasında olmalı.')
    return round(h, 2)


def booking_context(data):
    pid, eid = int(data['person_id']), int(data['engagement_id'])
    p = Person.query.filter_by(id=pid, workspace_id=ws_id(), is_active=True).first()
    e = visible_engagements().filter_by(id=eid).first()
    w = date.fromisoformat(data['week_start'])
    if not p or not e:
        raise ValueError('Aktif kişi veya engagement bulunamadı.')
    if w.weekday() != 0:
        raise ValueError('Hafta Pazartesi başlamalı.')
    return p, e, w


@app.get('/availability')
@login_required
def availability():
    ids = requested_people()
    only = None if ids is None else Person.id.in_(ids)
    weeks = get_ws_weeks()
    limits = month_limits()
    columns = []
    for w in weeks:
        days = [w + timedelta(days=i) for i in range(5)]
        caps = [round(limits[d.month - 1] / 5, 2) for d in days]
        columns.append(dict(week=w, end=days[-1], days=days, caps=caps, cap=round(sum(caps), 2), label=get_week_label(w),
                            month_key=w.strftime("%Y-%m"), labels=[grid_day(d) for d in days]))
    people = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True)
    in_view, own_only = scoped_bookings(), current_user.has_limited_view()
    if only is not None:
        people, in_view = people.filter(only), in_view.filter(only)
    people = sorted(people.all(), key=person_sorter())
    grouped = {}
    job_names = {}
    if weeks and people:
        visible = plan_display_bookings(in_view).filter(
            Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0, Person.is_active.is_(True))
        allocations = allocations_by_booking(visible)
        records = visible.with_entities(
            Booking.id, Booking.person_id, Booking.engagement_id, Booking.week_start, Booking.hours, Booking.booking_type,
            (case((visible_work(), Booking.note)) if own_only else Booking.note).label('note'), Booking.block_start,
            (case((visible_work(), Engagement.name), else_=HIDDEN_WORK) if own_only else Engagement.name).label('engagement_name')).order_by(Booking.id)
        for booking in records:
            job_names[str(booking.engagement_id)] = booking.engagement_name
            grouped.setdefault((booking.person_id, booking.week_start), []).append((booking, allocations.get(booking.id, {})))
    empty_cells = {}
    details = {}
    rows = []
    for p in people:
        html = []
        monthly_hours = {}
        for i, col in enumerate(columns):
            bookings = grouped.get((p.id, col['week']), [])
            markup = None if bookings else empty_cells.get(i)
            total = 0
            if markup is None:
                daily = [round(sum(a.get(d, 0) for _, a in bookings), 2) for d in col['days']]
                total = round(sum(b.hours for b, _ in bookings), 2)
                cell = dict(daily=daily, total=total, remaining=round(col['cap']-total, 2),
                            unallocated=round(total-sum(daily), 2), bookings=bookings)
                markup = team_cell(p.id, p.name, i, col, cell, [workload_color(h, cap) for h, cap in zip(daily, col['caps'])],
                                   workload_color(total, col['cap']))
                if bookings:
                    details[f'{p.id}-{i}'] = team_detail(cell, col['days'])
                else:
                    empty_cells[i] = markup
            html.append(markup)
            month = (col['week'].year, col['week'].month)
            monthly_hours[month] = monthly_hours.get(month, 0) + total
        rows.append(dict(person=p, cells=Markup(''.join(html)), units=p.get_departments(),
                         monthly_hours=[round(hours, 2) for hours in monthly_hours.values()]))
    detail_data = dict(cells=details, jobs=job_names, people={str(p.id): p.name for p in people}, types=BOOKING_TYPES,
                       weeks=[dict(week=col['week'].isoformat(), label=col['label'], days=col['labels'],
                                   capacities=json.dumps(col['caps'])) for col in columns])
    today = date.today()
    current_week = today - timedelta(days=today.weekday())
    selected_week = min((col['week'] for col in columns), key=lambda w: abs((w-current_week).days), default=None)
    titles = list(dict.fromkeys(p.title for p in people))
    unit_labels = {u.short_name:u.long_name for u in get_active_units()}
    monthly_keys = list(dict.fromkeys((w.year, w.month) for w in weeks))
    cap_by_month = hours_per_month()
    utilization_months = [dict(key=f'{y:04d}-{m:02d}', label=f'{get_month_label(date(y,m,1))} {y}', cap=cap_by_month.get((y,m)))
                          for y,m in monthly_keys]
    return render_template('availability.html', columns=columns, rows=rows, current_week=current_week,
                           utilization_months=utilization_months,
                           selected_week=selected_week, selected_end=selected_week + timedelta(days=4) if selected_week else None, filter_titles=titles, filter_units=unit_labels,
                           workload_color=workload_color, detail_data=detail_data)


@app.post('/api/weekly-limits')
@admin_required
def weekly_limits():
    try:
        values = request.get_json()['limits']
        if not isinstance(values, list) or len(values) != 12:
            raise ValueError('12 ay için kapasite girin.')
        AppSettings.set(ws_id(), 'weekly_month_limits', json.dumps([checked_hours(v, 120) for v in values]))
    except (KeyError, TypeError, ValueError) as exc:
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True)


@app.get('/api/booking/workload')
@plan_editor_required
def booking_workload():
    try:
        weeks = sorted(set(date.fromisoformat(v) for v in request.args.getlist('week')))
        if not 1 <= len(weeks) <= 100 or any(w.weekday() != 0 or not 1900 <= w.year <= 2200 for w in weeks):
            raise ValueError('Geçersiz hafta seçimi.')
        p, e, _ = booking_context(dict(request.args, week_start=weeks[0].isoformat()))
    except (KeyError, ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=str(exc)), 400
    result = {w: [] for w in weeks}
    own = {w: 0 for w in weeks}
    hidden, named = set(), visible_names()
    for b in scoped_bookings().options(db.joinedload(Booking.engagement)).filter(
            Booking.person_id == p.id, Booking.week_start.in_(weeks), Booking.hours > 0):
        if b.engagement_id != e.id:
            result[b.week_start].append(dict(name=b.engagement.name if b.engagement_id in named else HIDDEN_WORK, hours=b.hours))
        else:
            own[b.week_start] = b.hours
            if b.booking_type not in plan_booking_types(): hidden.add(b.week_start)
    limits = month_limits()
    return jsonify(success=True, person=p.name, engagement=e.name, weeks=[
        dict(week=w.isoformat(), label=get_week_label(w), capacity=weekly_limit(w, limits),
             own=own[w], hidden=w in hidden, others=result[w], total=round(sum(b['hours'] for b in result[w]), 2)) for w in weeks])


@app.get('/api/booking/day-workload')
@plan_editor_required
def day_workload():
    try:
        p, e, w = booking_context(request.args)
        day_index = int(request.args.get('day', ''))
        if not 0 <= day_index < 5 or not 1900 <= w.year <= 2200:
            raise ValueError('Geçersiz iş günü.')
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify(success=False, error='Kişi, engagement veya iş günü geçersiz.'), 400
    day = w + timedelta(days=day_index)
    records = scoped_bookings().options(db.selectinload(Booking.daily_allocations), db.joinedload(Booking.engagement)).filter(
        Booking.person_id == p.id, Booking.week_start == w, Booking.hours > 0).all()
    entries, named = [], visible_names()
    for booking in records:
        entries.append(dict(id=booking.engagement_id, name=booking.engagement.name if booking.engagement_id in named else HIDDEN_WORK,
                            hours=next((a.hours for a in booking.daily_allocations if a.day == day), 0),
                            unallocated=max(0, round(booking.hours - sum(a.hours for a in booking.daily_allocations), 2))))
    pending_ids = {int(v) for v in request.args.getlist('pending')[:100] if v.isascii() and v.isdigit() and len(v) <= 9}
    pending_names = dict(visible_engagements().filter(Engagement.id.in_(pending_ids)).with_entities(Engagement.id, Engagement.name).all()) if pending_ids else {}
    return jsonify(success=True, person=p.name, engagement=e.name,
                   hidden=any(b.engagement_id==e.id and b.booking_type not in plan_booking_types() for b in records), entries=entries,
                   pending_names=pending_names, capacity=month_limits()[day.month - 1] / 5)


@app.get('/api/booking/grid-days')
@login_required
def grid_days():
    try:
        w = date.fromisoformat(request.args.get('week', ''))
        if w.weekday() or not 1900 <= w.year <= 2200:
            raise ValueError
    except ValueError:
        return jsonify(success=False, error='Geçersiz hafta.'), 400
    days = [w + timedelta(days=i) for i in range(5)]
    limits = month_limits()
    grouped = {}
    caps = [round(limits[d.month - 1] / 5, 2) for d in days]
    query = scoped_bookings()
    if request.args.get('display') == '1':
        query = plan_display_bookings(query)
    for b in query.options(db.selectinload(Booking.daily_allocations)).filter(Booking.week_start == w):
        grouped[f'{b.person_id}:{b.engagement_id}'] = grid_day_snapshot(b, days)
    return jsonify(success=True, days=[grid_day(d) for d in days], capacities=caps, rows=grouped)


def grid_day_snapshot(b, days):
    by_day = {a.day: a.hours for a in b.daily_allocations} if b else {}
    return dict(weekly=b.hours if b else 0, daily=[by_day.get(d, 0) for d in days])


def lock_booking_writes():
    # Serialize booking mutations per workspace (SQLite has a database-wide writer lock).
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('BEGIN IMMEDIATE'))
    else:
        Workspace.query.filter_by(id=ws_id()).with_for_update().one()


def booking_at(pid, eid, w):
    return Booking.query.filter_by(person_id=pid, engagement_id=eid, week_start=w).first()


BOOKING_TYPES = {'final': 'Final', 'ghost': 'Ghost', 'stock': 'Stok'}
app.jinja_env.globals['booking_type_labels'] = BOOKING_TYPES


def booking_metadata(payload, booking):
    kind = payload.get('booking_type', booking.booking_type if booking else 'final')
    note = payload.get('note', booking.note if booking else None)
    if not isinstance(kind, str) or kind not in BOOKING_TYPES:
        raise ValueError('Geçersiz booking tipi.')
    if note is not None and (not isinstance(note, str) or len(note) > 200):
        raise ValueError('Booking notu en fazla 200 karakter olabilir.')
    return dict(booking_type=kind, note=note.strip() or None if note is not None else None)


def init_planner_schema():
    db.create_all()
    with db.engine.begin() as connection:
        if 'booking_type' not in {col['name'] for col in inspect(connection).get_columns('bookings')}:
            connection.execute(text("ALTER TABLE bookings ADD COLUMN booking_type VARCHAR(8) NOT NULL DEFAULT 'final'"))


        if 'block_start' not in {col['name'] for col in inspect(connection).get_columns('bookings')}:
            connection.execute(text("ALTER TABLE bookings ADD COLUMN block_start BOOLEAN NOT NULL DEFAULT FALSE"))

        columns = {col['name'] for col in inspect(connection).get_columns('staffing_demands')}
        additions = dict(kind="VARCHAR(10) NOT NULL DEFAULT 'new'", status="VARCHAR(10) NOT NULL DEFAULT 'pending'", person_id='INTEGER',
                         person_name="VARCHAR(100) NOT NULL DEFAULT ''", new_person_id='INTEGER', new_person_name="VARCHAR(100) NOT NULL DEFAULT ''",
                         requested_by='INTEGER', decided_by="VARCHAR(100) NOT NULL DEFAULT ''", decided_at='TIMESTAMP', decision_note='VARCHAR(200)',
                         result='TEXT', undo_token='VARCHAR(64)')
        for name, kind in additions.items():
            if name not in columns:
                connection.execute(text(f'ALTER TABLE staffing_demands ADD COLUMN {name} {kind}'))
        if 'status' not in columns:
            connection.execute(text("UPDATE staffing_demands SET status='rejected' WHERE is_closed"))

        for table, fields in dict(persons=dict(guid='VARCHAR(64)', title_short='VARCHAR(50)', title_2='VARCHAR(100)', city='VARCHAR(100)'),
                                  engagements=dict(ipower_code='VARCHAR(50)', **dict.fromkeys(ENGAGEMENT_ROLES, 'INTEGER'))).items():
            columns = {col['name'] for col in inspect(connection).get_columns(table)}
            for name, kind in fields.items():
                if name not in columns:
                    connection.execute(text(f'ALTER TABLE {table} ADD COLUMN {name} {kind}'))
        if 'person_id' not in {col['name'] for col in inspect(connection).get_columns('users')}:
            connection.execute(text('ALTER TABLE users ADD COLUMN person_id INTEGER'))
        for index in User.__table__.indexes:
            index.create(connection, checkfirst=True)
        if 'kind' not in {col['name'] for col in inspect(connection).get_columns('hub_groups')}:
            connection.execute(text("ALTER TABLE hub_groups ADD COLUMN kind VARCHAR(10) NOT NULL DEFAULT 'tasks'"))
        if 'layout' not in {col['name'] for col in inspect(connection).get_columns('hub_groups')}:
            connection.execute(text("ALTER TABLE hub_groups ADD COLUMN layout VARCHAR(10) NOT NULL DEFAULT 'rows'"))
        if 'outcome' not in {col['name'] for col in inspect(connection).get_columns('hub_statuses')}:
            connection.execute(text("ALTER TABLE hub_statuses ADD COLUMN outcome VARCHAR(10) NOT NULL DEFAULT ''"))
            connection.execute(text("UPDATE hub_statuses SET outcome='done' WHERE is_done"))
            connection.execute(text('ALTER TABLE hub_statuses DROP COLUMN is_done'))
        connection.execute(text('INSERT INTO engagement_units (engagement_id, unit, position) SELECT id, category, 0 FROM engagements '
                                'WHERE id NOT IN (SELECT engagement_id FROM engagement_units)'))

        add_spaces(connection)
        for index in Booking.__table__.indexes:
            index.create(connection, checkfirst=True)


def add_spaces(connection):
    """Groups that work like the plan got their own bookings, requests and history. Everything so far belongs to the plan: space 0."""
    has = lambda table, column: column in {col['name'] for col in inspect(connection).get_columns(table)}
    for table in ('staffing_demands', 'booking_audit', 'booking_undo'):
        if not has(table, 'space_id'):
            connection.execute(text(f'ALTER TABLE {table} ADD COLUMN space_id INTEGER NOT NULL DEFAULT 0'))
    if not has('bookings', 'space_id'):
        if connection.dialect.name == 'sqlite':
            # SQLite cannot change a unique rule, so the table is copied: all or nothing.
            if not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql('BEGIN')
            names = ', '.join(col['name'] for col in inspect(connection).get_columns('bookings'))
            metadata = MetaData()
            for table in db.metadata.sorted_tables:
                table.to_metadata(metadata)
            connection.execute(CreateTable(Booking.__table__.to_metadata(metadata, name='bookings_new')))
            connection.execute(text(f'INSERT INTO bookings_new ({names}) SELECT {names} FROM bookings'))
            connection.execute(text('DROP TABLE bookings'))
            connection.execute(text('ALTER TABLE bookings_new RENAME TO bookings'))
        else:
            connection.execute(text('ALTER TABLE bookings ADD COLUMN space_id INTEGER NOT NULL DEFAULT 0'))
            connection.execute(text('ALTER TABLE bookings DROP CONSTRAINT unique_booking'))
            connection.execute(text('ALTER TABLE bookings ADD CONSTRAINT unique_booking UNIQUE (person_id, engagement_id, week_start, space_id)'))
    if not has('hub_members', 'roles'):
        # Everyone could prepare and review before roles came, so members keep both; planners are those who plan an engagement now.
        connection.execute(text("ALTER TABLE hub_members ADD COLUMN roles VARCHAR(60) NOT NULL DEFAULT ''"))
        connection.execute(text("UPDATE hub_members SET roles = 'reviewer,preparer' WHERE group_id IN (SELECT id FROM hub_groups WHERE kind = 'tasks')"))
        connection.execute(text("UPDATE hub_members SET roles = CASE WHEN roles = '' THEN 'planner' ELSE 'planner,' || roles END WHERE EXISTS "
                                "(SELECT 1 FROM hub_planners p WHERE p.group_id = hub_members.group_id AND p.person_id = hub_members.person_id)"))
    if has('hub_tasks', 'preparer_budget'):
        # The preparer and the reviewer each had a budget; now the task has one.
        connection.execute(text('ALTER TABLE hub_tasks ADD COLUMN budget FLOAT NOT NULL DEFAULT 0'))
        connection.execute(text('UPDATE hub_tasks SET budget = preparer_budget + reviewer_budget'))
        for column in ('preparer_budget', 'reviewer_budget'):
            connection.execute(text(f'ALTER TABLE hub_tasks DROP COLUMN {column}'))
    if has('hub_tasks', 'note'):
        # A task had one note; now anyone in the group can add notes.
        connection.execute(text("INSERT INTO hub_notes (task_id, text, author, created_at) SELECT id, note, created_by, COALESCE(created_at, CURRENT_TIMESTAMP) FROM hub_tasks WHERE note <> ''"))
        connection.execute(text('ALTER TABLE hub_tasks DROP COLUMN note'))
    if not has('hub_engagements', 'status_id'):
        connection.execute(text('ALTER TABLE hub_engagements ADD COLUMN status_id INTEGER'))
    if not has('hub_subs', 'icon'):
        connection.execute(text("ALTER TABLE hub_subs ADD COLUMN icon VARCHAR(50) NOT NULL DEFAULT 'fas fa-sitemap'"))


def booking_state(b):
    if b is None:
        return None
    return dict(id=b.id, hours=b.hours, color=b.color, note=b.note, booking_type=b.booking_type, block_start=b.block_start,
                daily=sorted((a.day.isoformat(), a.hours) for a in b.daily_allocations))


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
    want = {date.fromisoformat(day):hours for day,hours in state['daily']}
    for allocation in list(booking.daily_allocations):
        if allocation.day in want:
            allocation.hours = want.pop(allocation.day)
        else:
            booking.daily_allocations.remove(allocation)
    booking.daily_allocations.extend(DailyAllocation(day=d, hours=h) for d,h in want.items())


AUDIT_ACTIONS = {
    'save_booking': 'Saat girişi', 'bulk_save_booking': 'Saat girişi', 'save_grid_days': 'Günlük saat girişi',
    'save_daily_allocation': 'Günlere dağıtma', 'copy_engagement_week': 'Hafta kopyalama', 'paste_booking_weeks': 'Yapıştırma',
    'replace_engagement_person': 'Kişi değiştirme', 'undo_booking_change': 'Geri alma', 'add_person_to_engagement': 'Kişi ekleme',
    'assign_available_person': 'Uygun kişi atama', 'approve_request': 'Talep onayı'}
BOOKING_ACTIONS = {'delete': 'Booking silme', 'even': 'Günlere eşit dağıtma', 'sequential': 'Günlere sırayla dağıtma'}
BLOCK_ACTIONS = {'move': 'Taşıma', 'resize': 'Süre değiştirme', 'split': 'Bölme', 'transfer': 'Devretme', 'merge': 'Birleştirme'}


def record_audit(entries, action=None):
    # Called inside the booking transaction, so history and plan are saved or rolled back together.
    if not entries:
        return
    if action is None and request.endpoint == 'change_team_booking_block':
        action = BLOCK_ACTIONS.get((request.get_json(silent=True) or {}).get('action'))
    if action is None and request.endpoint == 'booking_action':
        action = BOOKING_ACTIONS.get((request.get_json(silent=True) or {}).get('action'))
    action = action or AUDIT_ACTIONS.get(request.endpoint, 'Booking değişikliği')
    names = lambda model, ids: dict(db.session.query(model.id, model.name).filter(model.id.in_(ids)).all()) if ids else {}
    people = names(Person, {e['key'][0] for e in entries})
    engagements = names(Engagement, {e['key'][1] for e in entries})
    batch, now = token_hex(12), datetime.utcnow()
    dump = lambda state: json.dumps(state, ensure_ascii=False) if state is not None else None
    for entry in entries:
        pid, eid, raw = entry['key']
        db.session.add(BookingAudit(
            workspace_id=ws_id(), batch=batch, created_at=now, user_id=current_user.id, user_name=current_user.display_name, action=action,
            person_id=pid, person_name=people.get(pid, ''), engagement_id=eid, engagement_name=engagements.get(eid, ''),
            week_start=date.fromisoformat(raw) if raw else None, before=dump(entry['before']), after=dump(entry['after'])))


def record_deletion(action, person=None, engagement=None):
    record = person or engagement
    bookings = [b.hours for b in record.bookings if b.hours > 0]
    db.session.add(BookingAudit(
        workspace_id=ws_id(), batch=token_hex(12), user_id=current_user.id, user_name=current_user.display_name, action=action,
        person_id=person.id if person else None, person_name=person.name if person else '',
        engagement_id=engagement.id if engagement else None, engagement_name=engagement.name if engagement else '',
        before=json.dumps(dict(deleted=len(bookings), hours=round(sum(bookings), 2)))))


class StaleBooking(ValueError):
    """The page that sent this change was showing an older booking."""


def stale_response(exc):
    db.session.rollback()
    return jsonify(success=False, stale=True, error=str(exc)), 409


def raise_stale(p, e, w, old, new):
    last = BookingAudit.query.filter_by(workspace_id=ws_id(), person_id=p.id, engagement_id=e.id, week_start=w).order_by(BookingAudit.id.desc()).first()
    who = last.user_name if last and last.user_id != current_user.id else 'Başka bir pencere'
    change = f'saati {old:g} → {new:g} yaptı' if old != new else 'bu booking’i değiştirdi'
    raise StaleBooking(f'{p.name} · {w:%d/%m/%Y}: {who} sen bakarken {change}. Hiçbir şeyin üzerine yazılmadı.')


def check_expected_booking(payload, booking, p, e, w):
    # Optional, so older pages and scripts that do not send it keep working.
    seen = payload.get('expected')
    if seen is None:
        return
    if not isinstance(seen, dict):
        raise ValueError('Geçersiz booking karşılaştırması.')
    old, now = checked_hours(seen.get('hours', 0)), round(booking.hours, 2) if booking else 0
    same = old == now and (not now or (seen.get('booking_type', 'final') == booking.booking_type and (seen.get('note') or None) == (booking.note or None)))
    if not same:
        raise_stale(p, e, w, old, now)


def remember_booking_change(before):
    db.session.flush()
    changes = []
    for (pid,eid,raw), old in before.items():
        new = booking_state(booking_at(pid,eid,date.fromisoformat(raw)))
        if old != new:
            changes.append(dict(key=[pid,eid,raw], before=old, after=new))
    if not changes:
        return None
    record_audit(changes)
    # Invalidate even if someone later returns the hours to the prior values.
    keys = {tuple(item['key']) for item in changes}
    for item in BookingUndo.query.join(User).filter(User.workspace_id == ws_id(), BookingUndo.space_id == space_id()).all():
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


@app.post('/api/booking/undo')
@plan_editor_required
def undo_booking_change():
    lock_booking_writes()
    args = request.get_json(silent=True) or {}
    if not isinstance(args, dict) or not isinstance(args.get('token'), str):
        db.session.rollback()
        return jsonify(success=False, error='Geçersiz geri alma isteği.'), 400
    entry = db.session.get(BookingUndo, current_user.id)
    if not entry or entry.token != args['token'] or entry.space_id != space_id() or entry.expires < datetime.utcnow():
        db.session.rollback()
        return jsonify(success=False, error='Geri alma süresi dolmuş veya kayıt sonradan değişmiş.'), 409
    changes = json.loads(entry.payload)
    pending = []
    for row in changes:
        pid,eid,raw = row['key']
        try:
            p,e,w = booking_context(dict(person_id=pid, engagement_id=eid, week_start=raw))
        except (ValueError, TypeError, OverflowError, KeyError):
            db.session.rollback()
            return jsonify(success=False, error='Kişi veya engagement artık düzenlenemiyor.'), 409
        booking = booking_at(pid,eid,w)
        if row['after'] is not None:
            row['after'].setdefault('booking_type', 'final')
            row['after'].setdefault('block_start', False)
        if json.dumps(booking_state(booking),sort_keys=True) != json.dumps(row['after'],sort_keys=True):
            db.session.rollback()
            return jsonify(success=False, error='Kayıt sonradan değişmiş; üzerine yazılmadı.'), 409
        pending.append((pid,eid,w,booking,row['before']))
    for args in pending:
        restore_booking_state(*args)
    record_audit([dict(key=row['key'], before=row['after'], after=row['before']) for row in changes])
    # Undoing an approval puts the request back in the queue.
    for demand in StaffingDemand.query.filter_by(workspace_id=ws_id(), undo_token=entry.token):
        demand.status, demand.decided_by, demand.decided_at, demand.decision_note, demand.result, demand.undo_token = 'pending', '', None, None, None, None
    db.session.delete(entry)
    db.session.commit()
    return jsonify(success=True, people=sorted({row['key'][0] for row in changes}))


def copy_preview(eid, source, target):
    weeks = get_ws_weeks()
    if source == target or source not in weeks or target not in weeks:
        raise ValueError('Planlama aralığından iki farklı hafta seç.')
    engagement = visible_engagements().filter_by(id=eid).first()
    if engagement is None:
        raise ValueError('Engagement bulunamadı.')
    sources = scoped_bookings().options(db.selectinload(Booking.daily_allocations), db.joinedload(Booking.person)).filter(
        Booking.engagement_id == eid, Booking.week_start == source, Booking.hours > 0).all()
    sort_person = person_sorter()
    sources = sorted(sources, key=lambda b: sort_person(b.person))
    totals,caps = totals_and_limits([target])
    rows = []
    targets = {b.person_id:b for b in scoped_bookings().options(db.selectinload(Booking.daily_allocations)).filter(
        Booking.engagement_id == eid, Booking.week_start == target).all()}
    for b in sources:
        old = targets.get(b.person_id)
        snapshot = booking_state(b)
        total = round(totals.get((b.person_id,target),0) + b.hours,2)
        status = 'inactive' if not b.person.is_active else 'occupied' if old and (old.hours or old.daily_allocations) else 'copy'
        rows.append(dict(pid=b.person_id, name=b.person.name, hours=b.hours, state=snapshot, target=booking_state(old),
                         projected=total, capacity=caps[target], over=status == 'copy' and total > caps[target], status=status))
    return rows


@app.post('/api/engagement/<int:eid>/copy-week')
@plan_editor_required
def copy_engagement_week(eid):
    args = request.get_json(silent=True)
    try:
        source,target = (date.fromisoformat(args[key]) for key in ('source','target'))
        applying = args.get('preview_token') is not None
        if applying:
            lock_booking_writes()
        rows = copy_preview(eid, source, target)
        signer = URLSafeTimedSerializer(app.secret_key, salt='copy-week-v1')
        import hashlib
        proof = [current_user.id, ws_id(), eid, source.isoformat(), target.isoformat(),
                 hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()]
        if not applying:
            public = [{key: row[key] for key in ('name','hours','projected','capacity','over','status')} for row in rows]
            return jsonify(success=True, rows=public, preview_token=signer.dumps(proof))
        if signer.loads(args['preview_token'], max_age=300) != proof:
            raise BadSignature('Preview changed')
        before = {}
        for row in rows:
            if row['status'] != 'copy':
                continue
            pid = row['pid']
            booking = booking_at(pid,eid,target)
            before[state_key(pid,eid,target)] = booking_state(booking)
            new = dict(row['state'])
            new['daily'] = [((date.fromisoformat(d) + (target-source)).isoformat(),h) for d,h in new['daily']]
            restore_booking_state(pid,eid,target,booking,new)
        token = remember_booking_change(before)
        db.session.commit()
        return jsonify(success=True, copied=len(before), undo_token=token)
    except BadSignature:
        db.session.rollback()
        return jsonify(success=False, error='Plan veya kapasite değişmiş. Önizlemeyi tekrar aç.'), 409
    except (KeyError,TypeError,ValueError,OverflowError):
        db.session.rollback()
        return jsonify(success=False, error='Planlama aralığından iki farklı hafta ve geçerli bir engagement seç.'), 400


@app.post('/api/booking/paste-weeks')
@plan_editor_required
def paste_booking_weeks():
    try:
        data = request.get_json(silent=True)
        lock_booking_writes()
        person, engagement, source = booking_context(data)
        raw = data['targets']
        if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
            raise ValueError('1–100 hedef hafta seç.')
        targets = sorted(set(date.fromisoformat(item) for item in raw))
        weeks = set(get_ws_weeks())
        if source not in weeks or any(w not in weeks for w in targets):
            raise ValueError('Kaynak ve hedefler planlama aralığında olmalı.')
        source_booking = booking_at(person.id, engagement.id, source)
        if not source_booking or source_booking.hours <= 0:
            raise ValueError('Kaynak haftada kopyalanacak saat yok.')
        days = [source + timedelta(days=i) for i in range(5)]
        snapshot = grid_day_snapshot(source_booking, days)
        if data['original'] != snapshot:
            db.session.rollback()
            return jsonify(success=False, error='Kaynak değişmiş. Haftayı yeniden kopyala.'), 409
        totals, caps = totals_and_limits(targets)
        before, skipped, over = {}, [], []
        for target in targets:
            booking = booking_at(person.id, engagement.id, target)
            if target == source or (booking and (booking.hours or booking.daily_allocations)):
                skipped.append(target.isoformat())
                continue
            before[state_key(person.id, engagement.id, target)] = booking_state(booking)
            state = dict(hours=snapshot['weekly'], color=booking.color if booking else 'green',
                         note=source_booking.note, booking_type=source_booking.booking_type, daily=[
                             ((target + timedelta(days=i)).isoformat(), hours)
                             for i, hours in enumerate(snapshot['daily']) if hours])
            restore_booking_state(person.id, engagement.id, target, booking, state)
            if workload_color(totals.get((person.id, target), 0) + snapshot['weekly'], caps[target]) == 'red':
                over.append(target.isoformat())
        undo_token = remember_booking_change(before)
        db.session.commit()
        return jsonify(success=True, pasted=[key[2] for key in before], skipped=skipped,
                       over=over, undo_token=undo_token, snapshot=snapshot)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc) if isinstance(exc, ValueError) else 'Geçersiz kopyalama isteği.'), 400


@app.post('/api/booking/grid-days')
@plan_editor_required
def save_grid_days():
    try:
        lock_booking_writes()
        payload = request.get_json(silent=True)
        rows = payload['rows']
        if not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise ValueError('Bir işlemde 1–100 satır kaydedilebilir.')
        seen = set()
        pending = []
        for row in rows:
            p, e, w = booking_context(row)
            if not 1900 <= w.year <= 2200 or (p.id, e.id, w) in seen:
                raise ValueError('Geçersiz veya yinelenen satır.')
            seen.add((p.id, e.id, w))
            values = row['daily']
            if not isinstance(values, list) or len(values) != 5:
                raise ValueError('Beş iş günü için saat girin.')
            hours = [checked_hours(v, 24) for v in values]
            days = [w + timedelta(days=i) for i in range(5)]
            b = scoped_bookings().filter(Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start == w).first()
            require_visible_booking(b,row)
            current = grid_day_snapshot(b, days)
            if row['original'] != current:
                db.session.rollback()
                return jsonify(success=False, error='Bu satır değişmiş. Sayfayı yenileyip tekrar deneyin.'), 409
            # Existing unallocated weekly hours are used before extra booking is added.
            old_assigned = round(sum(current['daily']), 2)
            assigned = round(sum(hours), 2)
            unallocated = max(0, round(current['weekly'] - old_assigned, 2))
            remaining = max(0, round(unallocated - max(0, assigned - old_assigned), 2))
            weekly = checked_hours(round(assigned + remaining, 2))
            meta = booking_metadata(row, b)
            if 'original_meta' in row and row['original_meta'] != booking_metadata({}, b):
                db.session.rollback()
                return jsonify(success=False, error='Booking tipi veya not değişmiş. Sayfayı yenileyip tekrar dene.'), 409
            pending.append((b, p, e, w, days, hours, weekly, meta))
        before = {state_key(p.id,e.id,w):booking_state(b) for b,p,e,w,_,_,_,_ in pending}
        for b, p, e, w, days, hours, weekly, meta in pending:
            if b is None:
                if not weekly:
                    continue
                b = Booking(person_id=p.id, engagement_id=e.id, week_start=w, hours=weekly)
                db.session.add(b)
            else:
                b.hours = weekly
            b.booking_type, b.note = meta['booking_type'], meta['note']
            existing = {a.day: a for a in b.daily_allocations}
            for d, h in zip(days, hours):
                if d in existing and h:
                    existing[d].hours = h
                elif d in existing:
                    b.daily_allocations.remove(existing[d])
                elif h:
                    b.daily_allocations.append(DailyAllocation(day=d, hours=h))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token, saved=[dict(person_id=p.id, engagement_id=e.id, week_start=w.isoformat(),
        weekly=weekly, daily=hours, **meta) for _, p, e, w, _, hours, weekly, meta in pending])


@app.post('/api/booking/daily')
@plan_editor_required
def save_daily_allocation():
    try:
        lock_booking_writes()
        data = request.get_json()
        p, e, w = booking_context(data)
        values = data['hours']
        if not isinstance(values, list) or len(values) != 5:
            raise ValueError('Beş iş günü için saat girin.')
        hours = [checked_hours(v, 24) for v in values]
        b = scoped_bookings().filter(Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start == w).first()
        if not b or b.hours <= 0:
            raise ValueError('Önce haftalık booking girin.')
        seen = data.get('expected')
        if seen is not None:
            now = grid_day_snapshot(b, [w + timedelta(days=i) for i in range(5)])
            if not isinstance(seen, dict) or not isinstance(seen.get('daily'), list) or len(seen['daily']) != 5:
                raise ValueError('Geçersiz booking karşılaştırması.')
            was = checked_hours(seen.get('weekly', 0))
            if was != round(now['weekly'], 2) or [checked_hours(v, 24) for v in seen['daily']] != [round(h, 2) for h in now['daily']]:
                raise_stale(p, e, w, was, now['weekly'])
        if round(sum(hours) - b.hours, 2) > 0:
            raise ValueError('Günlerin toplamı haftalık booking’i aşamaz.')
        days = [w + timedelta(days=i) for i in range(5)]
        before = {state_key(p.id,e.id,w):booking_state(b)}
        existing = {item.day: item for item in b.daily_allocations}
        for d, h in zip(days, hours):
            if d in existing:
                if h:
                    existing[d].hours = h
                else:
                    b.daily_allocations.remove(existing[d])
            elif h:
                b.daily_allocations.append(DailyAllocation(day=d, hours=h))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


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
        limits = month_limits()
        result = {}
        dates = {}
        for w in weeks:
            days = [w + timedelta(days=i) for i in range(5)]
            dates[w] = days
            result[w.isoformat()] = {'days': [grid_day(d) for d in days],
                                      'capacities': [round(limits[d.month-1]/5, 2) for d in days],
                                      'rows': {}}
        # Ekip Planı already includes its aggregated day values and headers in the grid.
        if request.endpoint == 'availability':
            return result
        query = scoped_bookings().filter(Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0)
        if request.endpoint in ('merge','unit_view'):
            query = plan_display_bookings(query).filter(visible_work())
        args = request.view_args or {}
        if request.endpoint == 'person_detail':
            query = query.filter(Booking.person_id == args['person_id'])
        elif request.endpoint == 'engagement_detail':
            query = query.filter(Booking.engagement_id == args['engagement_id'])
        elif request.endpoint == 'unit_view':
            query = query.filter(in_units([args['short_name']]))
        allocations = allocations_by_booking(query)
        for bid, pid, eid, w, hours in query.with_entities(Booking.id, Booking.person_id, Booking.engagement_id, Booking.week_start, Booking.hours):
            if w in dates:
                by_day = allocations.get(bid, {})
                result[w.isoformat()]['rows'][f'{pid}:{eid}'] = dict(weekly=hours, daily=[by_day.get(d, 0) for d in dates[w]])
        return result

    today = date.today()
    return {'grid_scale': mode, 'daily_grid_data': daily_grid_data,
            'grid_current_week': (today - timedelta(days=today.weekday())).isoformat()}


@app.route('/merge')
@login_required
def merge():
    weeks = get_ws_weeks()
    units = visible_units()
    grid = plan_grid(weeks)
    data, cat_weekly_totals = plan_rows([u.short_name for u in units], weeks, grid)
    if not current_user.can_edit_plan():
        units = [u for u in units if data[u.short_name]] or units

    return render_template('merge.html', weeks=weeks, data=data, units=units, cat_weekly_totals=cat_weekly_totals, **grid, **status_column(data))


@app.route('/unit/<path:short_name>')
@login_required
def unit_view(short_name):
    unit = next((u for u in visible_units() if u.short_name == short_name), None) or abort(404)
    weeks = get_ws_weeks()
    grid = plan_grid(weeks)
    data, totals = plan_rows([unit.short_name], weeks, grid)
    return render_template('category_view.html', weeks=weeks, data=data[unit.short_name], unit=unit, weekly_totals=totals[unit.short_name], **grid, **status_column(data))


@app.post('/export/planner.xlsx')
@login_required
def export_planner_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from sqlalchemy import tuple_
    if request.content_length and request.content_length > 8_000_000:
        return jsonify(error='Çıktı çok büyük. Filtrelerle planı daralt.'),413
    data = request.get_json(silent=True)
    try:
        page, mode, sections = data['page'],data['mode'],data['sections']
        if page not in ('merge','unit_view','availability') or mode not in ('plan','hourly','detail','jobly','utilization') or not isinstance(sections,list) or not 1 <= len(sections) <= 100:
            raise ValueError
        weeks=get_ws_weeks()
        query=scoped_bookings().options(db.selectinload(Booking.daily_allocations),db.joinedload(Booking.engagement).selectinload(Engagement.units),db.joinedload(Booking.person).selectinload(Person.departments)).filter(Booking.hours>0)
        if weeks: query=query.filter(Booking.week_start.between(weeks[0],weeks[-1]))
        else: query=query.filter(db.false())
        if 'types' in data:
            kinds = data['types']
            if not isinstance(kinds,list) or len(kinds)>3 or not all(isinstance(k,str) and k in BOOKING_TYPES for k in kinds):
                raise ValueError
            query = query.filter(Booking.booking_type.in_(kinds))
        requests = data['people' if page=='availability' else 'pairs']
        if not isinstance(requests,list) or len(requests)>5000: raise ValueError
        valid_id = lambda v: type(v) is int and 0 < v < 2**31
        if page=='availability':
            if not all(valid_id(v) for v in requests): raise ValueError
            query=query.filter(Person.is_active.is_(True))
            if mode=='jobly' and data.get('hideGhost') is True: query=query.filter(Booking.booking_type!='ghost')
            people=list(dict.fromkeys(requests)); records=[]
            for i in range(0,len(people),350): records.extend(query.filter(Booking.person_id.in_(people[i:i+350])).all())
        else:
            if not all(isinstance(pair,list) and len(pair)==2 and all(valid_id(v) for v in pair) for pair in requests): raise ValueError
            if page=='unit_view':
                unit=next((u for u in get_active_units() if u.short_name==data.get('unit')),None)
                if not unit: raise ValueError
                query=query.filter(in_units([unit.short_name]))
            query=query.filter(visible_work())
            pairs=list(dict.fromkeys(map(tuple,requests))); records=[]
            for i in range(0,len(pairs),350): records.extend(query.filter(tuple_(Booking.person_id,Booking.engagement_id).in_(pairs[i:i+350])).all())
        book=Workbook(); visual=book.active; visual.title='Görünüm'; raw=book.create_sheet('Booking verisi')
        def store(sheet,r,c,value):
            cell=sheet.cell(r,c,value)
            cell.alignment=Alignment(vertical='center',wrap_text=False)
            if isinstance(value,str): cell.data_type='s'
            return cell
        head_fill=PatternFill('solid',fgColor='E8EEF7'); tint={'ghost':'E9E9E9','red':'FEE2E2','yellow':'FEF3C7','green':'DCFCE7'}
        line=1; count=0; visual_width=1
        for section in sections:
            label=section.get('title',''); grid=section['rows']
            if not isinstance(label,str) or not isinstance(grid,list) or line+len(grid)>12000: raise ValueError
            if label: store(visual,line,1,label[:250]).font=Font(bold=True);line+=1
            occupied=set()
            for ri,row in enumerate(grid):
                if not isinstance(row,list): raise ValueError
                for col,width,height,value,header,color in row:
                    if not all(type(v) is int for v in (col,width,height)) or not (0<=col<2000 and 1<=width<=100 and col+width<=2000 and 1<=height<=500 and ri+height<=len(grid)) or not isinstance(value,(str,int,float)) or type(header) is not bool or not isinstance(color,str): raise ValueError
                    count+=width*height
                    if count>200000: raise ValueError
                    area={(ri+y,col+x) for x in range(width) for y in range(height)}
                    if occupied.intersection(area): raise ValueError
                    occupied.update(area)
                    cell=store(visual,line+ri,col+1,value[:2000] if isinstance(value,str) else value)
                    if header: cell.font=Font(bold=True);cell.fill=head_fill
                    elif color in tint: cell.fill=PatternFill('solid',fgColor=tint[color])
                    cell.alignment=Alignment(vertical='center',wrap_text=False)
                    if width>1 or height>1: visual.merge_cells(start_row=line+ri,start_column=col+1,end_row=line+ri+height-1,end_column=col+width)
                    visual_width=max(visual_width,col+width)
            line+=len(grid)+2
        for i in range(1,visual_width+1):visual.column_dimensions[get_column_letter(i)].width=(34 if i in (1,2) else 16) if page != 'availability' else (30 if i==1 else 16)
        visual.freeze_panes='B2'
        labels=['Kişi','Unvan','Kişi '+get_unit_label().lower(),'Engagement Adı','Müşteri Adı','Engagement '+get_unit_label().lower(),'Hafta başlangıcı','Haftalık saat','Pzt','Sal','Çar','Per','Cum','Dağıtılmamış saat','Booking tipi']
        named=visible_names()
        capacities={}
        if mode=='utilization':
            labels+=['Kapasite ayı','Aylık kapasite'];capacities=hours_per_month()
        for i,label in enumerate(labels,1):store(raw,1,i,label).font=Font(bold=True);raw.column_dimensions[get_column_letter(i)].width=23
        for r,b in enumerate(sorted(records,key=lambda b:(turkish_sort_key(b.person.name),b.week_start,turkish_sort_key(b.engagement.name if b.engagement_id in named else HIDDEN_WORK),b.id)),2):
            week=b.week_start; saved={entry.day:entry.hours for entry in b.daily_allocations}; days=[saved.get(week+timedelta(days=i),0) for i in range(5)]
            values=[b.person.name,b.person.title,' | '.join(b.person.get_departments()),*((b.engagement.name,b.engagement.client or None,b.engagement.unit_text) if b.engagement_id in named else (HIDDEN_WORK,None,None)),week.isoformat(),b.hours,*days,max(0,round(b.hours-sum(days),2)),BOOKING_TYPES[b.booking_type]]
            if mode=='utilization': values += [week.strftime('%Y-%m'),capacities.get((week.year,week.month))]
            for c,value in enumerate(values,1):store(raw,r,c,value)
        raw.column_dimensions['D'].width=36;raw.column_dimensions['E'].width=34
        raw.freeze_panes='H2';raw.auto_filter.ref=raw.dimensions
        stream=io.BytesIO();book.save(stream)
        return Response(stream.getvalue(), mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="resource-plan.xlsx"','Cache-Control':'no-store'})
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
        return jsonify(error='Çıktı oluşturulamadı. Filtreleri daraltıp yeniden dene.'),400




def executive_summary(roster, plan, current, limits):
    """Everything above the operational tables: one period and one unit filter scope every figure."""
    period = request.args.get('range', '13')
    if period not in DASHBOARD_RANGES:
        period = '13'
    unit = request.args.get('unit', '')
    units = visible_units()
    if unit not in {u.short_name for u in units}:
        unit = ''
    ahead = plan if period == 'all' else [w for w in plan if w >= current][:int(period)]
    weeks = ahead or plan[-13:]
    people = [p for p in roster if not unit or unit in p.get_departments()]
    context = dict(ranges=DASHBOARD_RANGES, period=period, chosen_unit=unit, period_weeks=weeks, exec_data=None, headline=None)
    if not weeks or not people:
        return context
    ids = {p.id for p in people}
    caps = {w: weekly_limit(w, limits) for w in weeks}
    load, by_week, by_engagement = {}, {w: dict.fromkeys(BOOKING_TYPES, 0) for w in weeks}, {}
    for pid, eid, w, kind, hours in scoped_bookings().filter(Booking.hours > 0, Booking.week_start.between(weeks[0], weeks[-1])).with_entities(
            Booking.person_id, Booking.engagement_id, Booking.week_start, Booking.booking_type, Booking.hours):
        if pid not in ids or w not in caps:
            continue
        load[(pid, w)] = load.get((pid, w), 0) + hours
        by_week[w][kind] += hours
        by_engagement[eid] = by_engagement.get(eid, 0) + hours
    person_cap = sum(caps.values())
    capacity = person_cap * len(people)
    booked = sum(sum(kinds.values()) for kinds in by_week.values())
    final = sum(kinds['final'] for kinds in by_week.values())
    ratio = lambda part, whole: round(100 * part / whole, 1) if whole else 0
    hours_of, free_of, over_of, over_weeks = {}, {}, {}, {}
    for p in people:
        values = [(load.get((p.id, w), 0), caps[w]) for w in weeks]
        hours_of[p.id] = sum(h for h, _ in values)
        free_of[p.id] = sum(max(0, c - h) for h, c in values)
        over_of[p.id] = sum(max(0, h - c) for h, c in values)
        over_weeks[p.id] = sum(round(h - c, 2) > 0 for h, c in values)
    months = list(dict.fromkeys((w.year, w.month) for w in weeks))

    def cells(members):
        result = []
        for year, month in months:
            inside = [w for w in weeks if (w.year, w.month) == (year, month)]
            cap = len(members) * sum(caps[w] for w in inside)
            total = sum(load.get((p.id, w), 0) for p in members for w in inside)
            result.append(dict(value=ratio(total, cap), hours=round(total), cap=round(cap)))
        return result

    unit_rows = []
    for u in units:
        members = [p for p in people if u.short_name in p.get_departments()]
        if members and (not unit or u.short_name == unit):
            unit_rows.append(dict(name=u.long_name, short=u.short_name, people=len(members), cells=cells(members),
                                  value=ratio(sum(hours_of[p.id] for p in members), person_cap * len(members))))
    ranks = {t.name: t.sort_order for t in get_active_titles()}
    titles = {}
    for p in people:
        titles.setdefault(p.title, []).append(p)
    title_rows = [dict(name=title, people=len(members), hours=round(sum(hours_of[p.id] for p in members)), cap=round(person_cap * len(members)),
                       value=ratio(sum(hours_of[p.id] for p in members), person_cap * len(members)))
                  for title, members in sorted(titles.items(), key=lambda item: (ranks.get(item[0], 999), turkish_sort_key(item[0])))]
    clients, client_jobs = {}, {}
    engagements = {e.id: e for e in Engagement.query.filter_by(workspace_id=ws_id())}
    for eid, hours in by_engagement.items():
        name = engagements[eid].client or engagements[eid].name
        clients[name] = clients.get(name, 0) + hours
        client_jobs[name] = client_jobs.get(name, 0) + 1
    top_clients = sorted(clients.items(), key=lambda item: (-item[1], turkish_sort_key(item[0])))
    bands = [('Boşta', lambda r: r == 0), ('%50’nin altında', lambda r: 0 < r < .5), ('%50–85', lambda r: .5 <= r < .85),
             ('%85–100', lambda r: .85 <= r <= 1.00001), ('%100’ün üstünde', lambda r: r > 1.00001)]
    fill = {p.id: hours_of[p.id] / person_cap if person_cap else 0 for p in people}
    spread = [dict(name=name, value=sum(test(fill[p.id]) for p in people)) for name, test in bands]
    pending = [d for d in StaffingDemand.query.filter(StaffingDemand.workspace_id == ws_id(), StaffingDemand.status == 'pending', visible_demands()) if not unit or unit in d.engagement.get_units()]
    got = demand_fill() if pending else {}
    waiting = [d for d in pending if d.is_named or got.get(d.id, 0) < d.people_count]
    label = lambda w: f'{w.day} {get_month_label(w)[:3]}'
    weekly = [dict(week=w.isoformat(), label=label(w), full=f'{w:%d/%m/%Y} haftası', cap=round(caps[w] * len(people)),
                   **{kind: round(hours) for kind, hours in by_week[w].items()}) for w in weeks]
    peak = max(weekly, key=lambda row: ratio(sum(row[k] for k in BOOKING_TYPES), row['cap']))
    busiest = lambda source, count: [dict(id=p.id, name=p.name, title=p.title, value=round(source[p.id]), weeks=over_weeks[p.id]) for p in
                                     sorted(people, key=lambda p: (-source[p.id], turkish_sort_key(p.name)))[:count] if source[p.id] > 0]
    context['exec_data'] = dict(weekly=weekly, spread=spread, types=BOOKING_TYPES)
    context['headline'] = dict(
        utilization=ratio(booked, capacity), firm=ratio(final, capacity), booked=round(booked), capacity=round(capacity), people=len(people),
        free=round(sum(free_of.values())), free_people=round(sum(free_of.values()) / person_cap, 1) if person_cap else 0,
        over_people=sum(1 for p in people if over_weeks[p.id]), over_hours=round(sum(over_of.values())), idle=spread[0]['value'],
        waiting=len(waiting), peak=dict(label=peak['full'], value=ratio(sum(peak[k] for k in BOOKING_TYPES), peak['cap'])),
        tentative=ratio(booked - final, booked), top_share=ratio(sum(h for _, h in top_clients[:5]), booked), client_count=len(clients))
    context.update(months=[f'{get_month_label(date(y, m, 1))[:3]} {y % 100:02d}' for y, m in months], heat=unit_rows, title_rows=title_rows,
                   clients=[dict(name=name, value=round(hours), share=ratio(hours, booked), jobs=client_jobs[name]) for name, hours in top_clients[:8]],
                   most_over=busiest(over_of, 6), most_free=busiest(free_of, 6))
    return context


@app.route('/dashboard')
@login_required
def dashboard():
    wid = ws_id()
    today = date.today()
    cw = today - timedelta(days=today.weekday())
    weeks = get_ws_weeks()
    roster = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=wid,is_active=True).all()
    active_ids = {person.id for person in roster}
    upcoming = [cw + timedelta(weeks=i) for i in range(4)]
    limits = month_limits()
    capacities = {w:weekly_limit(w,limits) for w in upcoming}
    records_query = scoped_bookings().filter(Booking.hours>0)
    if weeks:
        overall = records_query.filter(Booking.week_start.between(weeks[0],weeks[-1]))
        planned,ghost,staffed = overall.with_entities(db.func.sum(Booking.hours),
            db.func.sum(case((Booking.booking_type=='ghost',Booking.hours),else_=0)),
            db.func.count(db.distinct(Booking.engagement_id))).one()
    else:
        planned=ghost=staffed=0
    engagement_query = Engagement.query.filter_by(workspace_id=wid)
    owned = records_query.options(db.selectinload(Booking.daily_allocations),db.joinedload(Booking.person),
        db.joinedload(Booking.engagement)).filter(Booking.week_start.in_(upcoming),Person.is_active.is_(True)).all()
    loads, missing, named = {}, [], visible_names()
    for booking in owned:
        key=(booking.person_id,booking.week_start)
        loads[key]=loads.get(key,0)+booking.hours
        left=round(booking.hours-sum(d.hours for d in booking.daily_allocations),2)
        if booking.week_start==cw and left>0:
            missing.append(dict(person=booking.person,engagement=booking.engagement.name if booking.engagement_id in named else HIDDEN_WORK,hours=left))
    over=[]
    for person in roster:
        load=round(loads.get((person.id,cw),0),2)
        if workload_color(load,capacities[cw])=='red':
            over.append(dict(person=person,hours=load,excess=round(load-capacities[cw],2)))
    over.sort(key=lambda row:(-row['excess'],turkish_sort_key(row['person'].name)))
    missing.sort(key=lambda row:(-row['hours'],turkish_sort_key(row['person'].name),row['engagement']))
    unit_rows=[]
    for unit in visible_units():
        members=[person for person in roster if unit.short_name in person.get_departments()]
        unit_rows.append(dict(name=unit.long_name,short=unit.short_name,cells=[
            dict(hours=round(sum(loads.get((person.id,w),0) for person in members),2),cap=round(len(members)*capacities[w],2)) for w in upcoming]))
    return render_template('dashboard.html', weeks=weeks,cw=cw,plan_end=weeks[-1]+timedelta(days=4) if weeks else None,upcoming=upcoming,
        total_people=len(active_ids),total_engagements=engagement_query.count(),active_engagements=engagement_query.filter_by(status='Active').count(),
        staffed=staffed,planned=planned or 0,ghost=ghost or 0,week_hours=round(sum(h for (_,w),h in loads.items() if w==cw),2),
        week_capacity=round(len(active_ids)*capacities[cw],2),week_missing=round(sum(row['hours'] for row in missing),2),
        over=over,missing=missing,unit_rows=unit_rows,workload_color=workload_color,**executive_summary(roster,weeks,cw,limits))


@app.route('/utilization')
@login_required
def utilization():
    wid = ws_id()
    weeks = get_ws_weeks()

    months = []
    seen = set()
    for w in weeks:
        key = (w.year, w.month)
        if key not in seen:
            seen.add(key)
            months.append({'year': w.year, 'month': w.month})

    month_labels = {
        1: 'Ocak', 2: 'Şubat', 3: 'Mart', 4: 'Nisan', 5: 'Mayıs', 6: 'Haziran',
        7: 'Temmuz', 8: 'Ağustos', 9: 'Eylül', 10: 'Ekim', 11: 'Kasım', 12: 'Aralık'
    }

    saved = {(c.year, c.month): c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=wid)}
    capacities = {(m['year'], m['month']): saved.get((m['year'], m['month']), 0) for m in months}

    persons = Person.query.filter_by(workspace_id=wid, is_active=True).order_by(Person.name).all()
    year, month = db.extract('year', Booking.week_start), db.extract('month', Booking.week_start)
    booked = {(pid, y, mo): total for pid, y, mo, total in db.session.query(
        Booking.person_id, year, month, db.func.sum(Booking.hours)).join(Engagement).filter(
        Engagement.workspace_id == wid, Booking.hours > 0).group_by(Booking.person_id, year, month)}

    person_data = []
    for p in persons:
        monthly_hours = {}
        for m in months:
            key = (m['year'], m['month'])
            total = booked.get((p.id, *key), 0) or 0
            cap = capacities[key]
            available = cap - total if cap > 0 else 0
            pct = (total / cap * 100) if cap > 0 else 0
            monthly_hours[key] = {
                'booked': round(total, 1),
                'capacity': cap,
                'available': round(available, 1),
                'pct': round(pct, 1)
            }
        person_data.append({'person': p, 'months': monthly_hours})

    month_info = []
    for m in months:
        key = (m['year'], m['month'])
        month_info.append({
            'year': m['year'],
            'month': m['month'],
            'label': month_labels.get(m['month'], ''),
            'short': month_labels.get(m['month'], '')[:3],
            'capacity': capacities[key]
        })

    return render_template('utilization.html', person_data=person_data,
                           month_info=month_info, capacities=capacities)


def fold_text(value):
    # "ayse" finds "Ayşe"; the dotless ı has no accent to strip, so it is mapped by hand.
    text = unicodedata.normalize('NFKD', (value or '').translate(str.maketrans({'I': 'i', 'İ': 'i', 'ı': 'i'})).casefold())
    return ''.join(c for c in text if not unicodedata.combining(c))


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
                found.append((sum(not any(t.startswith(word) for t in tokens) for word in words), turkish_sort_key(row.name), row))
        return [row for _, _, row in sorted(found, key=lambda item: item[:2])[:7]]

    people = best(db.session.query(Person.id, Person.name, Person.title, Person.is_active).filter_by(workspace_id=ws_id()), lambda r: f'{r.name} {r.title}')
    engagements = best(visible_engagements().options(db.selectinload(Engagement.units)),
                       lambda r: f'{r.name} {r.client or ""} {r.ipower_code or ""}')
    return jsonify(success=True, people=[dict(name=r.name, detail=r.title + ('' if r.is_active else ' · Deaktif'), url=url_for('person_detail', person_id=r.id)) for r in people],
                   engagements=[dict(name=r.name, detail=' · '.join(filter(None, [r.client, r.unit_text])), url=url_for('engagement_detail', engagement_id=r.id)) for r in engagements])


@app.route('/search')
@login_required
def search():
    if request.args.get('tab') == 'find':
        return find_people()
    q = request.args.get('q', '').strip()
    r = {'persons': [], 'engagements': []}
    if q:
        r['persons'] = Person.query.options(db.selectinload(Person.departments)).filter(Person.workspace_id == ws_id(), db.or_(
            Person.name.ilike(f'%{q}%'), Person.title.ilike(f'%{q}%'))).all()
        r['engagements'] = visible_engagements().filter(db.or_(
            Engagement.name.ilike(f'%{q}%'), Engagement.client.ilike(f'%{q}%'), Engagement.ipower_code.ilike(f'%{q}%'))).all()
    return render_template('search.html', tab='text', query=q, results=r)


# ============ STAFFING: AVAILABLE PEOPLE AND OPEN DEMANDS ============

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
        raise ValueError(f'Dönem planlama aralığında olmalı: {plan[0]:%d/%m/%Y} – {plan[-1] + timedelta(days=4):%d/%m/%Y}.' if plan else 'Planlama aralığı boş.')
    return weeks


def positive_hours(value):
    hours = checked_hours(value)
    if not hours:
        raise ValueError('Haftalık saat 0’dan büyük olmalı.')
    return hours


def demand_fill():
    # People who were assigned to a demand and still have hours in its period.
    return dict(db.session.query(DemandAssignment.demand_id, db.func.count(db.distinct(DemandAssignment.person_id))).join(
        StaffingDemand, StaffingDemand.id == DemandAssignment.demand_id).join(
        Booking, db.and_(Booking.person_id == DemandAssignment.person_id, Booking.engagement_id == StaffingDemand.engagement_id,
                         Booking.week_start.between(StaffingDemand.first_week, StaffingDemand.last_week), Booking.hours > 0)).filter(
        StaffingDemand.workspace_id == ws_id()).group_by(DemandAssignment.demand_id).all())


def follow_demands(eid, old_id, new_id):
    # The previous person stays listed but stops counting without hours, so undo needs no extra work.
    for row in DemandAssignment.query.join(StaffingDemand).filter(StaffingDemand.engagement_id == eid, DemandAssignment.person_id == old_id):
        if db.session.get(DemandAssignment, (row.demand_id, new_id)) is None:
            db.session.add(DemandAssignment(demand_id=row.demand_id, person_id=new_id))


def demand_weeks(demand):
    return (demand.last_week - demand.first_week).days // 7 + 1


def rank_people(weeks, hours, title='', unit='', engagement_id=None):
    query = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True)
    if title:
        query = query.filter(Person.title == title)
    if unit:
        query = query.filter(people_in(unit))
    totals, caps = totals_and_limits(weeks)
    busy = set()
    if engagement_id:
        busy = {pid for (pid,) in scoped_bookings().with_entities(Booking.person_id).filter(
            Booking.engagement_id == engagement_id, Booking.week_start.in_(weeks), Booking.hours > 0).distinct()}
    rows = []
    for person in sorted(query, key=person_sorter()):
        slots = []
        for w in weeks:
            load = round(totals.get((person.id, w), 0), 2)
            free = round(max(0, caps[w] - load), 2)
            slots.append(dict(week=w, load=load, cap=round(caps[w], 2), free=free, state='green' if free >= hours else 'yellow' if free > 0 else 'red'))
        rows.append(dict(person=person, slots=slots, fit=sum(s['state'] == 'green' for s in slots),
                         free=round(sum(s['free'] for s in slots) / len(slots), 1), assigned=person.id in busy))
    # Sorting is stable: equal availability keeps the title and name order used everywhere else.
    rows.sort(key=lambda row: (row['assigned'], -row['fit'], -row['free']))
    return rows


def find_people():
    args = request.args
    demand = fill = error = None
    rows, weeks = [], []
    plan = get_ws_weeks()
    today = date.today()
    current = today - timedelta(days=today.weekday())
    form = dict(title=args.get('title', ''), unit=args.get('unit', ''), start=args.get('start', ''), weeks=args.get('weeks', '4'),
                hours=args.get('hours', '40'), engagement=args.get('engagement', type=int), type=args.get('type', 'final'))
    if form['type'] not in BOOKING_TYPES:
        form['type'] = 'final'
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
            form.update(title=demand.title, unit=next((u for u in demand.engagement.get_units() if u in {a.short_name for a in get_active_units()}), ''),
                        start=demand.first_week.isoformat(), weeks=str(demand_weeks(demand)), hours=f'{demand.hours:g}')
    searched = 'start' in args or demand is not None
    if not form['start'] and plan:
        form['start'] = min(max(current, plan[0]), plan[-1]).isoformat()
    if searched:
        try:
            weeks = staffing_period(form['start'], form['weeks'])
            hours = positive_hours(form['hours'])
            rows = rank_people(weeks, hours, form['title'], form['unit'], form['engagement'])
        except (ValueError, TypeError, OverflowError) as exc:
            message = str(exc)
            error = message if message and 'could not' not in message and 'invalid' not in message.lower() else 'Tarih, hafta sayısı ve saati kontrol et.'
    limit = 200 if args.get('all') else 50
    engagements = visible_engagements().order_by(Engagement.name).all() if current_user.can_edit_plan() else []
    target = Engagement.query.filter_by(id=form['engagement'], workspace_id=ws_id()).first() if form['engagement'] else None
    return render_template('search.html', tab='find', query='', results=None, form=form, rows=rows[:limit], total=len(rows),
                           full=sum(row['fit'] == len(weeks) and not row['assigned'] for row in rows), weeks=weeks, searched=searched, error=error,
                           demand=demand, fill=fill, engagements=engagements, target=target, max_weeks=FIND_WEEKS_MAX)


@app.post('/api/staffing/assign')
@plan_editor_required
def assign_available_person():
    data = request.get_json(silent=True)
    try:
        lock_booking_writes()
        weeks = staffing_period(data['start'], data['weeks'])
        p, e, _ = booking_context(dict(person_id=data['person_id'], engagement_id=data['engagement_id'], week_start=weeks[0].isoformat()))
        hours = positive_hours(data['hours'])
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        demand = None
        if data.get('demand_id') is not None:
            demand = StaffingDemand.query.filter_by(id=int(data['demand_id']), workspace_id=ws_id(), engagement_id=e.id).first()
            if demand is None or demand.is_named or demand.status != 'pending':
                raise ValueError('Talep bulunamadı veya kapatılmış.')
            if weeks[-1] < demand.first_week or weeks[0] > demand.last_week:
                raise ValueError('Seçilen dönem talebin haftalarıyla kesişmiyor.')
            if demand_fill().get(demand.id, 0) >= demand.people_count:
                raise StaleBooking('Bu talep bu arada doldu.')
        booked = {b.week_start: b for b in Booking.query.filter(
            Booking.person_id == p.id, Booking.engagement_id == e.id, Booking.week_start.in_(weeks))}
        if any(b.hours > 0 for b in booked.values()):
            raise StaleBooking(f'{p.name} bu dönemde zaten bu işte. Üzerine yazılmadı.')
        totals, caps = totals_and_limits(weeks)
        over = [w for w in weeks if round(totals.get((p.id, w), 0) + hours - caps[w], 2) > 0]
        if over and data.get('allow_over') is not True:
            db.session.rollback()
            return jsonify(success=False, over=len(over), error=f'{p.name} {len(over)} haftada kapasitesini aşacak.'), 409
        before = {state_key(p.id, e.id, w): booking_state(booked.get(w)) for w in weeks}
        for w in weeks:
            booking = booked.get(w)
            if booking is None:
                booking = Booking(person_id=p.id, engagement_id=e.id, week_start=w)
                db.session.add(booking)
            booking.hours, booking.booking_type, booking.note = hours, meta['booking_type'], meta['note']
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
    return jsonify(success=True, undo_token=token, remaining=remaining, name=p.name, engagement=e.name)


# ============ REQUESTS ============

REQUEST_KINDS = {'new': 'Yeni', 'hours': 'Saat değişikliği', 'release': 'Bırakma', 'swap': 'Kişi değişikliği'}


def current_monday():
    today = date.today()
    return today - timedelta(days=today.weekday())


def visible_demands():
    return StaffingDemand.engagement_id.in_(visible_engagements().with_entities(Engagement.id))


def pending_request_count():
    pending = StaffingDemand.query.filter(StaffingDemand.workspace_id == ws_id(), StaffingDemand.status == 'pending', visible_demands()).all()
    filled = demand_fill() if any(not d.is_named for d in pending) else {}
    return sum(d.is_named or filled.get(d.id, 0) < d.people_count for d in pending)


def hours_label(values):
    values = [v for v in values if v]
    if not values:
        return '0 sa'
    low, high = min(values), max(values)
    return f'{low:g} sa/hafta' if low == high else f'{low:g}–{high:g} sa/hafta'


def request_rows(demands):
    """Everything the two request lists need to describe a request and its outcome."""
    filled, current, rows = demand_fill(), current_monday(), []
    for d in demands:
        asked = {row.week_start.isoformat(): row.hours for row in d.week_rows}
        weeks = demand_weeks(d)
        got = filled.get(d.id, 0)
        if d.status != 'pending':
            state = d.status
        elif not d.is_named and got >= d.people_count:
            state = 'approved'
        else:
            state = 'late' if d.last_week < current else 'open'
        if not d.is_named:
            what = f"{d.people_count} {d.title or 'kişi'}"
        elif d.kind == 'swap':
            what = f"{d.person_name} → {d.new_person_name or 'resourcer seçsin'}"
        else:
            what = d.person_name
        detail = f'{weeks} hafta' + ('' if d.kind in ('release', 'swap') else ' · ' + hours_label(asked.values() if asked else [d.hours]))
        given, same = '', False
        if d.result:
            result = json.loads(d.result)
            wanted = d.new_person_name if d.kind == 'swap' else d.person_name
            same = result['person'] == wanted and all(result['weeks'].get(k, 0) == asked.get(k, 0) for k in result['weeks'].keys() | asked.keys()) and (d.kind != 'release' or result['weeks'].keys() == asked.keys())
            count = len(result['weeks']) if d.kind == 'release' else sum(1 for v in result['weeks'].values() if v)
            given = f"{result['person']} · {count} hafta" + ('' if d.kind == 'release' else ' · ' + hours_label(result['weeks'].values()))
        elif not d.is_named and got:
            given = f'{got} / {d.people_count} kişi atandı: ' + ', '.join(sorted(a.person.name for a in d.assignments))
        rows.append(dict(demand=d, kind=REQUEST_KINDS[d.kind], what=what, detail=detail, weeks=weeks, state=state, filled=got,
                         given=given, same=same, soon=state == 'open' and d.first_week <= current + timedelta(weeks=2)))
    return rows


def load_requests(**filters):
    return StaffingDemand.query.options(db.joinedload(StaffingDemand.engagement), db.selectinload(StaffingDemand.week_rows),
                                        db.selectinload(StaffingDemand.assignments).joinedload(DemandAssignment.person)).filter_by(workspace_id=ws_id(), **filters)


@app.route('/requests')
@login_required
@requester_required
def my_requests():
    plan, current = get_ws_weeks(), current_monday()
    person = Person.query.filter_by(id=request.args.get('person', type=int), workspace_id=ws_id(), is_active=True).first() if request.args.get('person') else None
    start = min(max(current, plan[0]), plan[-1]) if plan else current
    return render_template('requests.html', rows=request_rows(load_requests(requested_by=current_user.id).order_by(StaffingDemand.id.desc()).limit(200)),
                           engagements=requestable_engagements().order_by(Engagement.name).all(), person=person,
                           chosen=request.args.get('engagement', type=int), start=request.args.get('start') or start.isoformat(),
                           weeks=request.args.get('weeks', 4, type=int), hours=request.args.get('hours', 40, type=float), max_weeks=FIND_WEEKS_MAX)


@app.route('/demands')
@login_required
@plan_editor_required
def demands():
    rows = request_rows(load_requests().filter(visible_demands()).order_by(StaffingDemand.first_week, StaffingDemand.id))
    done = sorted((row for row in rows if row['state'] not in ('open', 'late')), key=lambda row: row['demand'].id, reverse=True)
    return render_template('demands.html', active=[row for row in rows if row['state'] in ('open', 'late')], done=done[:200], max_weeks=FIND_WEEKS_MAX)


def workspace_person(value, active=True):
    person = Person.query.filter_by(id=int(value), workspace_id=ws_id()).first() if value else None
    if person is None or active and not person.is_active:
        raise ValueError('Aktif bir kişi seç.')
    return person


def person_weeks(person, engagement_id, weeks):
    """Load per week: the total is shared with requesters, the other engagements' names are not."""
    totals, caps = totals_and_limits(weeks)
    own = {b.week_start: b for b in Booking.query.filter(Booking.person_id == person.id, Booking.engagement_id == engagement_id,
                                                         Booking.week_start.in_(weeks), Booking.hours > 0)}
    return [dict(week=w.isoformat(), label=w.strftime('%d/%m/%Y'), cap=round(caps[w], 2), load=round(totals.get((person.id, w), 0), 2),
                 current=round(own[w].hours, 2) if w in own else 0) for w in weeks]


@app.get('/api/staffing/people')
@requester_required
def staffing_people():
    people = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True).all()
    return jsonify(success=True, people=[dict(id=p.id, name=p.name, title=p.title, units=p.get_departments()) for p in sorted(people, key=person_sorter())])


@app.get('/api/engagement/<int:eid>/team')
@requester_required
def engagement_team(eid):
    visible_engagements().filter_by(id=eid).first_or_404()
    plan = get_ws_weeks()
    rows = scoped_bookings().filter(Booking.engagement_id == eid, Booking.hours > 0, Booking.week_start >= current_monday(),
                                    Booking.week_start <= plan[-1]).with_entities(
        Person.id, Person.name, Person.title, db.func.min(Booking.week_start), db.func.max(Booking.week_start)).group_by(Person.id) if plan else []
    return jsonify(success=True, people=sorted((dict(id=pid, name=name, title=title, first=first.isoformat(), last=last.isoformat(),
                                                     weeks=min(FIND_WEEKS_MAX, (last - first).days // 7 + 1)) for pid, name, title, first, last in rows),
                                               key=lambda row: turkish_sort_key(row['name'])))


@app.get('/api/staffing/weeks')
@requester_required
def staffing_weeks():
    try:
        person = workspace_person(request.args.get('person'), active=False)
        engagement = visible_engagements().filter_by(id=int(request.args.get('engagement') or 0)).first()
        return jsonify(success=True, rows=person_weeks(person, engagement.id if engagement else 0,
                                                       staffing_period(request.args.get('start', ''), request.args.get('weeks', ''))))
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=request_error(exc)), 400


def request_error(exc):
    text = str(exc) if isinstance(exc, ValueError) else ''
    return text if text and 'invalid' not in text.lower() and 'could not' not in text else 'Alanları kontrol et.'


def requested_hours(items):
    """Validates [{week, hours}] as one unbroken period and returns {week: hours}."""
    if not isinstance(items, list) or not 1 <= len(items) <= FIND_WEEKS_MAX or not all(isinstance(item, dict) for item in items):
        raise ValueError(f'1–{FIND_WEEKS_MAX} hafta seç.')
    result = {date.fromisoformat(item['week']): checked_hours(item['hours']) for item in items}
    weeks = sorted(result)
    if len(result) != len(items) or staffing_period(weeks[0].isoformat(), len(weeks)) != weeks:
        raise ValueError('Haftalar art arda gelmeli.')
    return {w: result[w] for w in weeks}


@app.post('/api/demand')
@requester_required
def add_demand():
    data = request.get_json(silent=True)
    try:
        kind = data.get('kind', 'new')
        if kind not in REQUEST_KINDS:
            raise ValueError('Geçerli bir talep türü seç.')
        engagement = requestable_engagements().filter_by(id=int(data['engagement_id'] or 0)).first()
        if engagement is None:
            raise ValueError('Engagement seç.')
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        demand = StaffingDemand(workspace_id=ws_id(), engagement_id=engagement.id, kind=kind, created_by=current_user.display_name, requested_by=current_user.id, **meta)
        if kind == 'new' and not data.get('person_id'):
            demand.title = data.get('title') or ''
            if demand.title and demand.title not in {t.name for t in get_active_titles()}:
                raise ValueError('Geçerli bir unvan seç.')
            demand.people_count = int(data['people_count'])
            if not 1 <= demand.people_count <= 50:
                raise ValueError('Kişi sayısı 1 ile 50 arasında olmalı.')
            weeks = staffing_period(data['start'], data['weeks'])
            demand.hours = positive_hours(data['hours'])
        else:
            person = workspace_person(data.get('person_id'), active=kind in ('new', 'hours'))
            hours = requested_hours(data['weeks'])
            weeks = list(hours)
            now = {date.fromisoformat(row['week']): row['current'] for row in person_weeks(person, engagement.id, weeks)}
            if kind == 'new':
                if not any(hours.values()):
                    raise ValueError('En az bir haftaya saat gir.')
                if any(now[w] and hours[w] for w in weeks):
                    raise ValueError(f'{person.name} bu haftaların bir kısmında zaten bu işte. “Saat veya süre” talebi aç.')
            elif kind == 'hours':
                if not scoped_bookings().filter(Booking.person_id == person.id, Booking.engagement_id == engagement.id, Booking.hours > 0).first():
                    raise ValueError(f'{person.name} bu işte değil. “Yeni” talep aç.')
                if hours == now:
                    raise ValueError('Mevcut plandan farklı bir saat gir.')
            else:
                if not any(now.values()):
                    raise ValueError(f'{person.name} seçilen haftalarda bu işte değil.')
                hours = {w: now[w] if kind == 'swap' else 0 for w in weeks}
                if kind == 'swap' and data.get('new_person_id'):
                    target = workspace_person(data['new_person_id'])
                    if target.id == person.id:
                        raise ValueError('Yerine farklı bir kişi seç.')
                    demand.new_person_id, demand.new_person_name = target.id, target.name
            demand.person_id, demand.person_name, demand.hours = person.id, person.name, max(hours.values())
            demand.week_rows = [DemandWeek(week_start=w, hours=h) for w, h in hours.items()]
        demand.first_week, demand.last_week = weeks[0], weeks[-1]
        db.session.add(demand)
        db.session.commit()
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=request_error(exc)), 400
    return jsonify(success=True, id=demand.id)


def workspace_request(did):
    # Requesters keep access to what they asked for, even when the engagement is no longer theirs.
    return StaffingDemand.query.filter(StaffingDemand.id == did, StaffingDemand.workspace_id == ws_id(),
                                       db.or_(visible_demands(), StaffingDemand.requested_by == current_user.id)).first()


@app.get('/api/demand/<int:did>/review')
@plan_editor_required
def review_request(did):
    """The request next to today's plan, for the person and period the resourcer is considering."""
    d = workspace_request(did)
    if d is None or not d.is_named:
        return jsonify(success=False, error='Talep bulunamadı.'), 404
    try:
        weeks = staffing_period(request.args.get('start') or d.first_week.isoformat(), request.args.get('weeks') or demand_weeks(d))
        fixed = d.kind in ('hours', 'release')
        chosen = d.person_id if fixed else request.args.get('person', type=int) or (d.new_person_id if d.kind == 'swap' else d.person_id)
        target = workspace_person(chosen, active=not fixed) if chosen else None
        rows = person_weeks(target, d.engagement_id, weeks) if target else [dict(week=w.isoformat(), label=w.strftime('%d/%m/%Y'), cap=0, load=0, current=0) for w in weeks]
        source = person_weeks(d.person, d.engagement_id, weeks) if d.kind == 'swap' and d.person else None
        asked = {row.week_start.isoformat(): row.hours for row in d.week_rows}
        for i, row in enumerate(rows):
            row['asked'] = asked.get(row['week'])
            row['source'] = source[i]['current'] if source else 0
            row['give'] = row['source'] if d.kind == 'swap' else row['asked'] if row['asked'] is not None else d.hours if d.kind == 'new' else row['current']
        return jsonify(success=True, rows=rows, start=weeks[0].isoformat(), weeks=len(weeks), person=dict(id=target.id, name=target.name) if target else None)
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(success=False, error=request_error(exc)), 400


def changed_state(state, hours, fallback_type):
    # Zero hours removes the booking. A daily split that no longer fits the week is cleared, not guessed.
    if not hours:
        return None
    state = dict(state) if state else dict(color='green', note=None, booking_type=fallback_type, block_start=False, daily=[])
    if round(sum(h for _, h in state['daily']) - hours, 2) > 0:
        state['daily'] = []
    return dict(state, hours=hours)


@app.post('/api/demand/<int:did>/approve')
@plan_editor_required
def approve_request(did):
    data = request.get_json(silent=True)
    try:
        lock_booking_writes()
        d = workspace_request(did)
        if d is None or not d.is_named:
            raise ValueError('Talep bulunamadı.')
        if d.status != 'pending':
            raise StaleBooking('Bu talep bu arada sonuçlandı.')
        given = requested_hours(data['weeks'])
        seen = {date.fromisoformat(item['week']): item for item in data['weeks']}
        weeks, e = list(given), d.engagement
        swap = d.kind == 'swap'
        fixed = d.kind in ('hours', 'release')
        target = workspace_person(d.person_id if fixed else data.get('person_id'), active=any(given.values()))
        if swap and (d.person is None or target.id == d.person_id):
            raise ValueError('Yerine farklı bir kişi seç.' if d.person else 'Değiştirilecek kişi artık kayıtlı değil.')
        meta = booking_metadata({key: data[key] for key in ('booking_type', 'note') if key in data}, None)
        note = (data.get('decision_note') or '').strip()
        if len(note) > 200:
            raise ValueError('Açıklama en fazla 200 karakter olabilir.')
        find = lambda pid: {b.week_start: b for b in Booking.query.options(db.selectinload(Booking.daily_allocations)).filter(
            Booking.person_id == pid, Booking.engagement_id == e.id, Booking.week_start.in_(weeks))}
        own, source = find(target.id), find(d.person_id) if swap else {}
        hours_of = lambda bookings, w: round(bookings[w].hours, 2) if w in bookings else 0
        for w in weeks:
            for person, bookings, key in [(target, own, 'current')] + ([(d.person, source, 'source')] if swap else []):
                was = checked_hours(seen[w].get(key, 0))
                if was != hours_of(bookings, w):
                    raise_stale(person, e, w, was, hours_of(bookings, w))
        last = Booking.query.filter(Booking.person_id == target.id, Booking.engagement_id == e.id, Booking.hours > 0).order_by(Booking.week_start.desc()).first()
        fallback = last.booking_type if fixed and last else meta['booking_type']
        writes = {}
        for w, hours in given.items():
            if fixed:
                if hours != hours_of(own, w):
                    writes[(target.id, w)] = changed_state(booking_state(own.get(w)), hours, fallback)
            elif hours:
                if hours_of(own, w):
                    raise ValueError(f'{target.name} {w:%d/%m/%Y} haftasında zaten bu işte. O haftanın saatini 0 yap veya başka kişi seç.')
                if swap:
                    if not hours_of(source, w):
                        raise ValueError(f'{d.person_name} {w:%d/%m/%Y} haftasında bu işte değil; o haftanın saatini 0 yap.')
                    writes[(target.id, w)] = changed_state(booking_state(source[w]), hours, fallback)
                    writes[(d.person_id, w)] = None
                else:
                    writes[(target.id, w)] = dict(changed_state(None, hours, meta['booking_type']), note=meta['note'])
        if not writes:
            raise ValueError('Bu haliyle planda hiçbir şey değişmiyor. Gerek yoksa talebi reddet.')
        totals, caps = totals_and_limits(weeks)
        over = [w for (pid, w), state in writes.items() if pid == target.id and state and state['hours'] > hours_of(own, w)
                and round(totals.get((pid, w), 0) - hours_of(own, w) + state['hours'] - caps[w], 2) > 0]
        if over and data.get('allow_over') is not True:
            db.session.rollback()
            return jsonify(success=False, over=len(over), error=f'{target.name} {len(over)} haftada kapasitesini aşacak.'), 409
        found = {(target.id, w): b for w, b in own.items()} | {(d.person_id, w): b for w, b in source.items()}
        before = {state_key(pid, e.id, w): booking_state(found.get((pid, w))) for pid, w in writes}
        for (pid, w), state in writes.items():
            restore_booking_state(pid, e.id, w, found.get((pid, w)), state)
        if swap:
            follow_demands(e.id, d.person_id, target.id)
        token = remember_booking_change(before)
        # Undo needs active people, as with the person replacement screen.
        if not target.is_active or swap and not d.person.is_active:
            db.session.delete(db.session.get(BookingUndo, current_user.id))
            token = None
        d.status, d.decided_by, d.decided_at, d.decision_note, d.undo_token = 'approved', current_user.display_name, datetime.utcnow(), note or None, token
        d.result = json.dumps(dict(person=target.name, weeks={w.isoformat(): h for w, h in given.items()}), ensure_ascii=False)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=request_error(exc)), 400
    return jsonify(success=True, undo_token=token)


@app.post('/api/demand/<int:did>/<action>')
@requester_required
def change_demand(did, action):
    lock_booking_writes()

    def fail(message, status):
        db.session.rollback()
        return jsonify(success=False, error=message), status

    d = workspace_request(did)
    if d is None or action not in ('reject', 'reopen', 'withdraw', 'delete'):
        return fail('Talep bulunamadı.', 404)
    own = d.requested_by == current_user.id
    if not (own if action == 'withdraw' else current_user.is_admin() if action == 'delete' else current_user.can_edit_plan()):
        return fail('Bu talep için yetkin yok.', 403)
    if action == 'delete':
        db.session.delete(d)
    elif action == 'reopen':
        if d.status not in ('rejected', 'withdrawn'):
            return fail('Yalnızca reddedilen veya geri çekilen talep yeniden açılır.', 409)
        d.status, d.decided_by, d.decided_at, d.decision_note = 'pending', '', None, None
    else:
        if d.status != 'pending':
            return fail('Bu talep bu arada sonuçlandı.', 409)
        reason = (request.get_json(silent=True) or {}).get('reason')
        reason = reason.strip() if isinstance(reason, str) else ''
        if action == 'reject' and not 3 <= len(reason) <= 200:
            return fail('Kısa bir red nedeni yaz (en fazla 200 karakter).', 400)
        d.status, d.decided_by, d.decided_at = 'rejected' if action == 'reject' else 'withdrawn', current_user.display_name, datetime.utcnow()
        d.decision_note = reason or None
    db.session.commit()
    return jsonify(success=True)


# ============ CHANGE HISTORY ============

def audit_summary(before, after):
    """One readable line for a single booking change."""
    if before and 'deleted' in before:
        return f"{before['deleted']} booking · {before['hours']:g} sa ile birlikte silindi"
    if before is None and after is None:
        return 'Saatsiz eklendi'
    old, new = (before or {}).get('hours', 0), (after or {}).get('hours', 0)
    if not old and not new:
        return 'Saatsiz satır değişti'
    if not old:
        parts = [f'{new:g} sa eklendi']
    elif not new:
        parts = [f'{old:g} sa silindi']
    else:
        parts = [f'{old:g} → {new:g} sa'] if old != new else []
        if before.get('booking_type') != after.get('booking_type'):
            parts.append(' → '.join(BOOKING_TYPES.get(s.get('booking_type'), '?') for s in (before, after)))
        if (before.get('note') or '') != (after.get('note') or ''):
            parts.append('not değişti')
        if before.get('daily') != after.get('daily'):
            parts.append('günlük dağılım değişti')
        if before.get('block_start', False) != after.get('block_start', False):
            parts.append('blok sınırı değişti')
    return ' · '.join(parts) or 'değişiklik yok'


@app.route('/history')
@login_required
def booking_history():
    if not current_user.can_edit_plan():
        flash('Bu sayfa için Resourcer veya Admin yetkisi gerekli.', 'error')
        return redirect(url_for('merge'))
    q, user = request.args.get('q', '').strip(), request.args.get('user', type=int)
    page, size = max(1, min(request.args.get('page', 1, type=int), 100000)), 50
    query = BookingAudit.query.filter_by(workspace_id=ws_id())
    if current_user.has_limited_view():
        query = query.filter(BookingAudit.engagement_id.in_(visible_engagements().with_entities(Engagement.id)))
    if q:
        like = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(db.or_(BookingAudit.person_name.ilike(like, escape='\\'), BookingAudit.engagement_name.ilike(like, escape='\\')))
    if user:
        query = query.filter(BookingAudit.user_id == user)
    day = {}
    for name in ('from', 'to'):
        try:
            day[name] = date.fromisoformat(request.args.get(name, ''))
        except ValueError:
            day[name] = None
    # Dates are typed in local time and stored in UTC.
    utc = lambda d: datetime(d.year, d.month, d.day).astimezone(timezone.utc).replace(tzinfo=None)
    if day['from']:
        query = query.filter(BookingAudit.created_at >= utc(day['from']))
    if day['to']:
        query = query.filter(BookingAudit.created_at < utc(day['to'] + timedelta(days=1)))
    batches = [batch for batch, _ in query.with_entities(BookingAudit.batch, db.func.max(BookingAudit.id)).group_by(BookingAudit.batch).order_by(
        db.func.max(BookingAudit.id).desc()).offset((page - 1) * size).limit(size + 1)]
    more, batches = len(batches) > size, batches[:size]
    grouped = {batch: [] for batch in batches}
    if batches:
        for row in query.filter(BookingAudit.batch.in_(batches)).order_by(BookingAudit.id):
            before, after = (json.loads(raw) if raw else None for raw in (row.before, row.after))
            grouped[row.batch].append(dict(row=row, text=audit_summary(before, after)))
    entries = []
    for items in grouped.values():
        first = items[0]['row']
        unique = lambda key: list(dict.fromkeys(getattr(i['row'], key) for i in items if getattr(i['row'], key)))
        entries.append(dict(first=first, when=first.created_at.replace(tzinfo=timezone.utc).astimezone(), rows=items,
                            people=unique('person_name'), engagements=unique('engagement_name'), texts=list(dict.fromkeys(i['text'] for i in items))))
    users = User.query.filter_by(workspace_id=ws_id())
    if space_id():
        users = users.filter(User.id.in_([uid for (uid,) in db.session.query(BookingAudit.user_id).distinct()]))
    users = users.order_by(User.display_name).all()
    keep = {key: value for key, value in request.args.items() if key != 'page' and value}
    return render_template('history.html', entries=entries, users=users, q=q, user=user, day=day, page=page, more=more, keep=keep)


@app.route('/search/person/<int:person_id>')
@login_required
def person_detail(person_id):
    person = Person.query.filter_by(id=person_id, workspace_id=ws_id()).first_or_404()
    weeks = get_ws_weeks()
    query = scoped_bookings().options(db.joinedload(Booking.engagement)).filter(Booking.person_id == person.id)
    bks = query.all()
    named = visible_names()
    eb = {}
    for b in bks:
        if b.engagement_id not in eb:
            eb[b.engagement_id] = {'engagement': db.session.get(Engagement, b.engagement_id), 'bookings': {}}
        eb[b.engagement_id]['bookings'][b.week_start] = b
    wt = {w: sum(e['bookings'][w].hours for e in eb.values() if w in e['bookings']) for w in weeks}
    account = User.query.filter_by(person_id=person.id).first() if current_user.is_admin() else None
    return render_template('person_detail.html', person=person, account=account, weeks=weeks, eng_bookings=eb, named=named, hidden_work=HIDDEN_WORK, weekly_totals=wt, **plan_grid(weeks))


@app.route('/search/engagement/<int:engagement_id>')
@login_required
def engagement_detail(engagement_id):
    eng = visible_engagements().filter_by(id=engagement_id).first_or_404()
    weeks = get_ws_weeks()
    query = scoped_bookings().options(db.joinedload(Booking.person)).filter(Booking.engagement_id == eng.id)
    bks = query.all()
    pb = {}
    for b in bks:
        if b.person_id not in pb:
            pb[b.person_id] = {'person': db.session.get(Person, b.person_id), 'bookings': {}}
        pb[b.person_id]['bookings'][b.week_start] = b
    sort_person = person_sorter()
    wt = {w: sum(p['bookings'][w].hours for p in pb.values() if w in p['bookings']) for w in weeks}
    return render_template('engagement_detail.html', engagement=eng, weeks=weeks, person_bookings=dict(sorted(pb.items(), key=lambda item: sort_person(item[1]["person"]))), weekly_totals=wt, **plan_grid(weeks))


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


def chosen_units(data, current):
    codes = data['units']
    known = {u.short_name for u in get_active_units()}
    if not isinstance(codes, list) or any(not isinstance(code, str) or code not in known for code in codes):
        raise ValueError(f'Geçerli {get_unit_label().lower()} seç.')
    # A unit switched off in the settings is not in the form; keep it on the record.
    return codes + [code for code in current if code not in known]


def reject_duplicate(model, column, value, record, label):
    if value and any(rid != record.id and import_key(other) == import_key(value) for rid, other in
                     db.session.query(model.id, column).filter(model.workspace_id == ws_id(), column.isnot(None))):
        raise ValueError(f'{label} başka bir kayıtta kullanılıyor.')


PERSON_TEXT = {'email': ('Mail', 150), 'guid': ('Guid', 64), 'title_short': ('Title Short', 50), 'title_2': ('Title 2', 100), 'city': ('City', 100)}


def fill_person(record, data):
    name = clean_text(data, 'name', 'Ad', 100)
    if not name:
        raise ValueError('Geçerli bir ad gir.')
    if not data['title'] or data['title'] not in {t.name for t in get_active_titles()} | {record.title}:
        raise ValueError('Geçerli unvan seç.')
    values = {key: clean_text(data, key, label, limit, getattr(record, key)) for key, (label, limit) in PERSON_TEXT.items()}
    units = chosen_units(data, record.get_departments())
    reject_duplicate(Person, Person.email, values['email'], record, 'Mail')
    reject_duplicate(Person, Person.guid, values['guid'], record, 'Guid')
    record.name, record.title = name, data['title']
    for key, value in values.items():
        setattr(record, key, value)
    record.set_departments(units)


ENGAGEMENT_STATUSES = ('Active', 'Pipeline', 'Completed')


def fill_engagement(record, data):
    name = clean_text(data, 'name', 'Ad', 200)
    if not name:
        raise ValueError('Geçerli bir ad gir.')
    client = clean_text(data, 'client', 'Müşteri', 200, record.client)
    code = clean_text(data, 'ipower_code', 'iPower Code', 50, record.ipower_code)
    if data['status'] not in ENGAGEMENT_STATUSES:
        raise ValueError('Geçerli bir durum seç.')
    units = chosen_units(data, record.get_units())
    if not units:
        raise ValueError(f'En az bir {get_unit_label().lower()} seç.')
    roles = {}
    for column, label in ENGAGEMENT_ROLES.items():
        if column not in data:
            continue
        pid = int(data[column]) if data[column] else None
        if pid and not Person.query.filter_by(id=pid, workspace_id=ws_id()).first():
            raise ValueError(f'{label} için listeden bir kişi seç.')
        roles[column] = pid
    reject_duplicate(Engagement, Engagement.ipower_code, code, record, 'iPower Code')
    record.name, record.client, record.ipower_code, record.status = name, client or '', code, data['status']
    for column, pid in roles.items():
        setattr(record, column, pid)
    record.set_units(units)


def save_record(record, fill, new=False):
    lock_booking_writes()
    data = request.get_json(silent=True)
    try:
        with db.session.no_autoflush:
            fill(record, data)
        if new:
            db.session.add(record)
        db.session.commit()
    except (KeyError, AttributeError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz alan.'), 400
    return jsonify(success=True, id=record.id)


@app.post('/api/profile/<kind>/<int:record_id>')
@admin_required
def edit_profile(kind, record_id):
    model = {'person':Person, 'engagement':Engagement}.get(kind)
    if model is None:
        abort(404)
    record = model.query.filter_by(id=record_id, workspace_id=ws_id()).first_or_404()
    return save_record(record, fill_person if kind == 'person' else fill_engagement)


@app.route('/manage/engagements')
@login_required
def manage_engagements():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    units = get_active_units()
    ebu = {u.short_name: [] for u in units}
    for eng in Engagement.query.options(db.selectinload(Engagement.units)).filter_by(workspace_id=ws_id()).order_by(Engagement.name):
        for code in eng.get_units():
            if code in ebu:
                ebu[code].append(eng)
    return render_template('manage_engagements.html', units=units, engagements_by_unit=ebu, show_assign_popup=True)


@app.route('/manage/people')
@login_required
def manage_people():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    return render_template('manage_people.html',
                           people=Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id()).order_by(Person.name).all(),
                           units=get_active_units())


@app.route('/admin/settings')
@login_required
def admin_settings():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    wid = ws_id()
    capacity_year = request.args.get('capacity_year', date.today().year, type=int)
    if not 1900 <= capacity_year <= 2200:
        capacity_year = date.today().year
    month_capacities = {c.month:c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=wid, year=capacity_year).all()}
    matches = account_matches()
    return render_template('admin_settings.html', capacity_year=capacity_year, month_capacities=month_capacities, today_month=date.today().month, this_year=date.today().year,
                           units=Unit.query.filter_by(workspace_id=wid).order_by(Unit.sort_order, Unit.short_name).all(),
                           titles=Title.query.filter_by(workspace_id=wid).order_by(Title.sort_order, Title.name).all(),
                           users=User.query.options(db.joinedload(User.person)).filter_by(workspace_id=wid).order_by(User.role.desc(), User.display_name).all(),
                           person_matches=matches, match_pairs=[[uid, person.id] for uid, person in matches.items()],
                           demand_name=get_demand_page_name(),
                           workspace=current_user.workspace,
                           week_start=AppSettings.get(wid, 'week_start', ''),
                           week_end=AppSettings.get(wid, 'week_end', ''), monthly_limits=month_limits())


# ============ API: USER ============

@app.route('/api/user/<int:uid>/role', methods=['POST'])
@admin_required
def change_user_role(uid):
    u = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    data = request.get_json(silent=True)
    r = data.get('role') if isinstance(data, dict) else None
    if not isinstance(r, str) or r not in USER_ROLES:
        return jsonify({'success': False}), 400
    u.role = r
    db.session.commit()
    return jsonify({'success': True, 'role': u.role})


def account_matches():
    # Accounts without a person whose e-mail belongs to exactly one free, active person.
    users = User.query.filter_by(workspace_id=ws_id()).all()
    taken = {u.person_id for u in users if u.person_id}
    wanted, people = {}, {}
    for user in users:
        if not user.person_id and import_key(user.email):
            wanted.setdefault(import_key(user.email), []).append(user)
    if wanted:
        for person in Person.query.filter(Person.workspace_id == ws_id(), Person.is_active.is_(True), Person.email.isnot(None)):
            if import_key(person.email) in wanted and person.id not in taken:
                people.setdefault(import_key(person.email), []).append(person)
    return {wanted[mail][0].id: found[0] for mail, found in people.items() if len(found) == 1 and len(wanted[mail]) == 1}


@app.post('/api/user/<int:uid>/person')
@admin_required
def link_user_person(uid):
    lock_booking_writes()
    data = request.get_json(silent=True)
    pid = data.get('person_id', False) if isinstance(data, dict) else False
    user = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    error = None
    if user is None or not (pid is None or type(pid) is int):
        error = 'Geçersiz istek.'
    elif pid is not None:
        other = User.query.filter(User.person_id == pid, User.id != uid).first()
        if not Person.query.filter_by(id=pid, workspace_id=ws_id(), is_active=True).first():
            error = 'Aktif bir kişi seç.'
        elif other:
            error = f'Bu kişi zaten @{other.username} hesabına bağlı.'
    if error:
        db.session.rollback()
        return jsonify(success=False, error=error), 400
    user.person_id = pid
    db.session.commit()
    return jsonify(success=True)


@app.post('/api/users/link-matches')
@admin_required
def link_matching_users():
    # The page sends the pairs it showed, so only what the admin saw is linked.
    lock_booking_writes()
    data = request.get_json(silent=True)
    shown = data.get('pairs') if isinstance(data, dict) else None
    current = [[uid, person.id] for uid, person in account_matches().items()]
    if not isinstance(shown, list) or not shown or any(pair not in current for pair in shown):
        db.session.rollback()
        return jsonify(success=False, error='Eşleşmeler değişmiş. Sayfayı yenileyip tekrar dene.'), 409
    for uid, pid in shown:
        db.session.get(User, uid).person_id = pid
    db.session.commit()
    return jsonify(success=True, linked=len(shown))


@app.route('/api/user/<int:uid>', methods=['DELETE'])
@admin_required
def delete_user(uid):
    u = User.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    if u.id == current_user.id:
        return jsonify({'success': False, 'error': 'Kendinizi silemezsiniz'}), 400
    undo_entry = db.session.get(BookingUndo, u.id)
    if undo_entry:
        db.session.delete(undo_entry)
    db.session.delete(u)
    db.session.commit()
    return jsonify({'success': True})


# ============ API: SETTINGS ============

@app.route('/api/settings/demand-name', methods=['POST'])
@admin_required
def update_demand_name():
    AppSettings.set(ws_id(), 'demand_page_name', request.json.get('name', ''))
    return jsonify({'success': True})


@app.post('/api/settings/unit-label')
@admin_required
def update_unit_label():
    data = request.get_json(silent=True)
    name = data.get('name') if isinstance(data, dict) else None
    if not isinstance(name, str) or len(name.strip()) > 30:
        return jsonify(success=False, error='Ad en fazla 30 karakter olabilir.'), 400
    AppSettings.set(ws_id(), 'unit_label', name.strip())
    return jsonify(success=True)


@app.route('/api/settings/week-range', methods=['POST'])
@admin_required
def update_week_range():
    d = request.json
    wid = ws_id()
    start = d.get('week_start', '').strip()
    end = d.get('week_end', '').strip()
    if start:
        AppSettings.set(wid, 'week_start', start)
    if end:
        AppSettings.set(wid, 'week_end', end)
    return jsonify({'success': True})


# ============ API: UNITS ============

def next_position(model):
    return (db.session.query(db.func.max(model.sort_order)).filter(model.workspace_id == ws_id()).scalar() or 0) + 1


@app.post('/api/order/<kind>')
@admin_required
def save_order(kind):
    model = {'units': Unit, 'titles': Title}.get(kind) or abort(404)
    data = request.get_json(silent=True)
    ids = data.get('ids') if isinstance(data, dict) else None
    rows = {row.id: row for row in model.query.filter_by(workspace_id=ws_id())}
    if not isinstance(ids, list) or any(type(i) is not int for i in ids) or sorted(ids) != sorted(rows):
        return jsonify(success=False, error='Liste bu arada değişmiş. Sayfayı yenile.'), 409
    for position, rid in enumerate(ids, 1):
        rows[rid].sort_order = position
    db.session.commit()
    return jsonify(success=True)


@app.route('/api/unit', methods=['POST'])
@admin_required
def add_unit():
    d = request.json
    s, l = d.get('short_name', '').strip(), d.get('long_name', '').strip()
    if not s or not l:
        return jsonify({'success': False, 'error': 'İsim gerekli'}), 400
    if Unit.query.filter_by(workspace_id=ws_id(), short_name=s).first():
        return jsonify({'success': False, 'error': 'Zaten var'}), 400
    db.session.add(Unit(workspace_id=ws_id(), short_name=s, long_name=l,
                        icon=d.get('icon', 'fas fa-folder'), color=d.get('color', '#6366f1'),
                        sort_order=d.get('sort_order', next_position(Unit))))
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/unit/<int:uid>/toggle', methods=['POST'])
@admin_required
def toggle_unit(uid):
    u = Unit.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    u.is_active = not u.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': u.is_active})


@app.route('/api/unit/<int:uid>', methods=['DELETE'])
@admin_required
def delete_unit(uid):
    u = Unit.query.filter_by(id=uid, workspace_id=ws_id()).first()
    if not u:
        return jsonify({'success': False}), 404
    db.session.delete(u)
    db.session.commit()
    return jsonify({'success': True})


# ============ API: TITLES ============

@app.route('/api/title', methods=['POST'])
@admin_required
def add_title():
    name = request.json.get('name', '').strip()
    if not name:
        return jsonify({'success': False, 'error': 'İsim gerekli'}), 400
    if Title.query.filter_by(workspace_id=ws_id(), name=name).first():
        return jsonify({'success': False, 'error': 'Zaten var'}), 400
    db.session.add(Title(workspace_id=ws_id(), name=name, sort_order=request.json.get('sort_order', next_position(Title))))
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/title/<int:tid>/toggle', methods=['POST'])
@admin_required
def toggle_title(tid):
    t = Title.query.filter_by(id=tid, workspace_id=ws_id()).first()
    if not t:
        return jsonify({'success': False}), 404
    t.is_active = not t.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': t.is_active})


@app.route('/api/title/<int:tid>', methods=['DELETE'])
@admin_required
def delete_title(tid):
    t = Title.query.filter_by(id=tid, workspace_id=ws_id()).first()
    if not t:
        return jsonify({'success': False}), 404
    db.session.delete(t)
    db.session.commit()
    return jsonify({'success': True})


# ============ API: PERSON ============

# CSV headings per record type. Order, case, spaces and underscores in the file do not matter.
IMPORT_SPECS = {
    'people': dict(endpoint='manage_people', label='kişi', columns={
        'name': 'Name', 'email': 'Mail', 'guid': 'Guid', 'title': 'Title', 'title_short': 'Title Short', 'title_2': 'Title 2',
        'city': 'City', 'units': 'Unit'}),
    'engagements': dict(endpoint='manage_engagements', label='engagement', columns={
        'name': 'Engagement Name', 'client': 'Client Name', **ENGAGEMENT_ROLES, 'ipower_code': 'iPower Code', 'units': 'Unit', 'status': 'Status'}),
}
IMPORT_ALIASES = {'name': 'name', 'client': 'client', 'email': 'email', 'e-mail': 'email', 'units': 'units'}
IMPORT_LIMIT = 4 * 1024 * 1024
IMPORT_ROWS = 10000


@app.context_processor
def bulk_import_token():
    def token():
        if 'bulk_import_token' not in session:
            session['bulk_import_token'] = token_hex(32)
        return session['bulk_import_token']
    return {'bulk_import_token': token}


@app.get('/admin/bulk-import/<kind>/template')
@admin_required
def bulk_import_template(kind):
    spec = IMPORT_SPECS.get(kind)
    if not spec:
        abort(404)
    output = io.StringIO(newline='')
    csv.writer(output, delimiter=';').writerow(spec['columns'].values())
    return Response(output.getvalue().encode('utf-8-sig'), content_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{kind}-template.csv"',
                             'Cache-Control': 'no-store'})


def import_key(value):
    return ' '.join((value or '').split()).casefold()


def parse_reference_csv(content, columns):
    if not content or len(content) > IMPORT_LIMIT:
        raise ValueError('Boş olmayan, en fazla 4 MB boyutunda bir CSV seçin.')
    text = content.decode('utf-8-sig')
    if '\x00' in text:
        raise ValueError('Geçersiz CSV dosyası.')
    first = next((line for line in text.splitlines() if line.strip()), '')
    separator = ';' if first.count(';') >= first.count(',') else ','
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=separator, strict=True)
    header = next((row for row in reader if any(cell.strip() for cell in row)), [])
    plain = lambda value: import_key(value).replace(' ', '').replace('_', '')
    known = {plain(label): key for key, label in columns.items()} | {alias: key for alias, key in IMPORT_ALIASES.items() if key in columns}
    while header and not header[-1].strip():
        header.pop()
    keys = [known.get(plain(cell)) for cell in header]
    if None in keys:
        raise ValueError(f'"{header[keys.index(None)].strip()}" sütunu tanınmadı. Kullanılabilecek sütunlar: ' + ', '.join(columns.values()))
    if len(set(keys)) != len(keys):
        raise ValueError('Aynı sütun iki kez yazılmış.')
    if 'name' not in keys:
        raise ValueError(f'"{columns["name"]}" sütunu zorunlu.')
    rows = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(rows) >= IMPORT_ROWS:
            raise ValueError(f'Bir dosyada en fazla {IMPORT_ROWS:,} kayıt yüklenebilir.'.replace(',', '.'))
        if any(cell.strip() for cell in row[len(keys):]) or len(row) < len(keys):
            raise ValueError(f'Satır {reader.line_num}: sütun sayısı başlıkla eşleşmiyor.')
        rows.append((reader.line_num, {key: ' '.join(cell.split()) for key, cell in zip(keys, row)}))
    if not rows:
        raise ValueError('Şablonda yüklenecek veri satırı bulunamadı.')
    return rows


class ImportMatcher:
    """Finds the saved record of a CSV row by its identifiers, then by name. Works on memory only."""

    def __init__(self, records, identifiers):
        self.identifiers, self.names, self.index, self.used = identifiers, {}, {key: {} for key in identifiers}, set()
        for record in records:
            self.add(record)

    def add(self, record):
        self.names.setdefault(import_key(record.name), []).append(record)
        self.add_ids(record)

    def add_ids(self, record):
        for key in self.identifiers:
            value = import_key(getattr(record, key))
            if value and record not in self.index[key].setdefault(value, []):
                self.index[key][value].append(record)

    def by_id(self, key, value):
        return self.index[key].get(import_key(value), [])

    def find(self, row, narrow):
        given = {key: row[key] for key in self.identifiers if row.get(key)}
        found = {id(record): record for key, value in given.items() for record in self.by_id(key, value)}
        if len(found) > 1:
            raise ValueError(f'{", ".join(self.identifiers[key] for key in given)} birden fazla kayda ait.')
        conflict = lambda record: next((key for key in given if getattr(record, key) and import_key(getattr(record, key)) != import_key(given[key])), None)
        if found:
            record = next(iter(found.values()))
            # The strongest identifier may keep its record while weaker ones, such as a mail address, change.
            if next(iter(given)) == conflict(record):
                raise ValueError(f'{record.name} kaydının {self.identifiers[conflict(record)]} bilgisi farklı.')
            return record
        same = [record for record in self.names.get(import_key(row['name']), []) if not conflict(record)]
        for test in narrow:
            if len(same) > 1 or test is narrow[0]:
                same = [record for record in same if test(record)]
        if len(same) > 1:
            raise ValueError(f'"{row["name"]}" adında birden fazla kayıt var; {" veya ".join(self.identifiers.values())} yaz.')
        return same[0] if same else None

    def use(self, record):
        if id(record) in self.used:
            raise ValueError('bu kayıt dosyada tekrarlanıyor.')
        self.used.add(id(record))


@app.post('/admin/bulk-import/<kind>')
@admin_required
def bulk_import(kind):
    spec = IMPORT_SPECS.get(kind)
    if not spec:
        abort(404)
    target = url_for(spec['endpoint'])
    if request.content_length is not None and request.content_length > IMPORT_LIMIT + 65536:
        flash('Dosya en fazla 4 MB olmalı.', 'error')
        return redirect(target, code=303)
    submitted = request.form.get('csrf_token', '')
    expected = session.get('bulk_import_token')
    if not expected or not compare_digest(submitted.encode('utf-8'), expected.encode('utf-8')):
        abort(403)
    upload = request.files.get('file')
    if not upload or not upload.filename.lower().endswith('.csv'):
        flash('Excel dosyanızı CSV UTF-8 olarak kaydedip yükleyin.', 'error')
        return redirect(target, code=303)
    try:
        rows = parse_reference_csv(upload.stream.read(IMPORT_LIMIT + 1), spec['columns'])
    except UnicodeDecodeError:
        flash('Dosyayı CSV UTF-8 biçiminde kaydedip tekrar yükleyin.', 'error')
        return redirect(target, code=303)
    except (csv.Error, ValueError) as exc:
        flash(f'CSV okunamadı: {exc}', 'error')
        return redirect(target, code=303)
    lock_booking_writes()
    wid, people = ws_id(), kind == 'people'
    staff = Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=wid).all()
    persons = ImportMatcher(staff, {'guid': 'Guid', 'email': 'Mail'})
    records = persons if people else ImportMatcher(
        Engagement.query.options(db.selectinload(Engagement.units)).filter_by(workspace_id=wid).all(), {'ipower_code': 'iPower Code'})
    units = {import_key(u.short_name): u.short_name for u in get_active_units()}
    titles = {import_key(t.name): t.name for t in get_active_titles()}
    statuses = {import_key(status): status for status in ENGAGEMENT_STATUSES}
    unknown, errors, added, updated = {}, [], 0, 0

    def listed(options, value, label):
        if import_key(value) not in options:
            unknown.setdefault(label, set()).add(value)
            raise ValueError(f'"{value}" Ayarlar’daki aktif {label} listesinde yok.')
        return options[import_key(value)]

    def person_id(value, label):
        found = persons.by_id('guid', value) or persons.by_id('email', value) or persons.names.get(import_key(value), [])
        if len(found) != 1:
            raise ValueError(f'{label}: "{value}" ' + ('adında birden fazla kişi var; mail adresini yaz.' if found else 'kişi listesinde yok.'))
        return found[0].id

    def load(row):
        """Applies one row and returns whether it was new or changed. Empty cells leave the saved value as it is."""
        if not row['name']:
            raise ValueError('isim zorunlu.')
        row = {key: value for key, value in row.items() if value}
        codes = [listed(units, code.strip(), get_unit_label().lower()) for code in row.pop('units', '').split('|') if code.strip()]
        if people:
            title = listed(titles, row['title'], 'unvan') if 'title' in row else None
            record = persons.find(row, [lambda r: not title or r.title == title])
            values = {key: clean_text(row, key, label, limit) for key, (label, limit) in {'name': ('Name', 100), **PERSON_TEXT}.items() if key in row}
            if title:
                values['title'] = title
            elif record is None:
                raise ValueError('yeni kişi için Title zorunlu.')
        else:
            if 'status' in row and import_key(row['status']) not in statuses:
                raise ValueError('durum Active, Pipeline veya Completed olmalı.')
            record = records.find(row, [lambda r: 'client' not in row or import_key(r.client) == import_key(row['client']),
                                        lambda r: not codes or set(r.get_units()) == set(codes)])
            values = {key: clean_text(row, key, label, limit) for key, (label, limit) in
                      {'name': ('Engagement Name', 200), 'client': ('Client Name', 200), 'ipower_code': ('iPower Code', 50)}.items() if key in row}
            values |= {column: person_id(row[column], label) for column, label in ENGAGEMENT_ROLES.items() if column in row}
            if 'status' in row:
                values['status'] = statuses[import_key(row['status'])]
            if record is None and not codes:
                raise ValueError('yeni engagement için Unit zorunlu.')
        if record is None:
            record = Person(workspace_id=wid, is_active=True, **values) if people else Engagement(workspace_id=wid, units=codes, **{'client': '', 'status': 'Active', **values})
            if people:
                record.set_departments(codes)
            records.use(record)
            db.session.add(record)
            records.add(record)
            return 'added'
        records.use(record)
        for key, value in values.items():
            setattr(record, key, value)
        records.add_ids(record)
        if codes and people:
            record.set_departments(codes)
        elif codes:
            record.set_units(codes)
        return 'updated' if db.session.is_modified(record) else 'same'

    with db.session.no_autoflush:
        for line, row in rows:
            try:
                result = load(row)
                added += result == 'added'
                updated += result == 'updated'
            except ValueError as exc:
                errors.append(f'Satır {line}: {exc}')
    if errors:
        db.session.rollback()
        # Keep feedback out of the signed session cookie even for large rejected batches.
        return render_template('bulk_import_errors.html', errors=errors[:50], error_count=len(errors), back_url=target,
                               unknown={label: sorted(values)[:40] for label, values in unknown.items()}), 400
    db.session.commit()
    same = len(rows) - added - updated
    flash(f'{added} {spec["label"]} eklendi, {updated} kayıt güncellendi' + (f', {same} kayıt zaten aynıydı.' if same else '.'), 'success')
    return redirect(target, code=303)


@app.route('/api/person', methods=['POST'])
@admin_required
def add_person():
    return save_record(Person(workspace_id=ws_id(), is_active=True), fill_person, new=True)


@app.route('/api/person/<int:pid>/toggle-active', methods=['POST'])
@admin_required
def toggle_person_active(pid):
    p = Person.query.filter_by(id=pid, workspace_id=ws_id()).first()
    if not p:
        return jsonify({'success': False}), 404
    p.is_active = not p.is_active
    db.session.commit()
    return jsonify({'success': True, 'is_active': p.is_active, 'name': p.name})


@app.route('/api/person/<int:pid>', methods=['DELETE'])
@admin_required
def delete_person(pid):
    p = Person.query.filter_by(id=pid, workspace_id=ws_id()).first()
    if not p:
        return jsonify({'success': False}), 404
    record_deletion('Kişi silindi', person=p)
    forget_hub_links(person=p)
    User.query.filter_by(person_id=p.id).update({'person_id': None}, synchronize_session=False)
    for column in ENGAGEMENT_ROLES:
        Engagement.query.filter(getattr(Engagement, column) == p.id).update({column: None}, synchronize_session=False)
    db.session.delete(p)
    db.session.commit()
    return jsonify({'success': True})


# ============ API: ENGAGEMENT ============

@app.route('/api/engagement', methods=['POST'])
@admin_required
def add_engagement():
    return save_record(Engagement(workspace_id=ws_id()), fill_engagement, new=True)


@app.route('/api/engagement/<int:eid>', methods=['DELETE'])
@admin_required
def delete_engagement(eid):
    e = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
    if not e:
        return jsonify({'success': False}), 404
    record_deletion('Engagement silindi', engagement=e)
    forget_hub_links(engagement=e)
    db.session.delete(e)
    db.session.commit()
    return jsonify({'success': True})


@app.get('/api/engagement/<int:eid>/people-options')
@plan_editor_required
def engagement_people_options(eid):
    engagement = visible_engagements().filter_by(id=eid).first()
    if not engagement:
        return jsonify(success=False, error='Engagement bulunamadı.'), 404
    assigned = {pid for (pid,) in scoped_bookings().with_entities(Booking.person_id).filter(
        Booking.engagement_id == eid).distinct().all()}
    people = Person.query.options(db.selectinload(Person.departments)).filter_by(
        workspace_id=ws_id(), is_active=True).order_by(Person.name, Person.id).all()
    return jsonify(success=True, units=engagement.get_units(), people=[
        dict(id=person.id, name=person.name, title=person.title, units=sorted(person.get_departments()))
        for person in sorted(people, key=person_sorter()) if person.id not in assigned])


@app.route('/api/engagement/<int:eid>/add-person', methods=['POST'])
@plan_editor_required
def add_person_to_engagement(eid):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error='Geçersiz kişi seçimi.'), 400
    ids = data.get('person_ids', [data.get('person_id')])
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(type(i) is not int or not 0 < i < 2**31 for i in ids):
        return jsonify(success=False, error='1–100 geçerli kişi seçin.'), 400
    ids = set(ids)
    lock_booking_writes()
    e = visible_engagements().filter_by(id=eid).first()
    people = Person.query.filter(Person.workspace_id == ws_id(), Person.is_active.is_(True), Person.id.in_(ids)).all()
    if not e or len(people) != len(ids):
        db.session.rollback()
        return jsonify(success=False, error='Engagement veya seçilen aktif kişiler bulunamadı.'), 404
    assigned = {pid for (pid,) in scoped_bookings().with_entities(Booking.person_id).filter(
        Booking.engagement_id == eid, Booking.person_id.in_(ids)).distinct().all()}
    weeks = get_ws_weeks()
    today = date.today()
    week = weeks[0] if weeks else today - timedelta(days=today.weekday())
    db.session.add_all([Booking(person_id=pid, engagement_id=eid, week_start=week, hours=0) for pid in sorted(ids-assigned)])
    record_audit([dict(key=[pid, eid, None], before=None, after=None) for pid in sorted(ids-assigned)])
    db.session.commit()
    return jsonify(success=True, added=len(ids-assigned))


@app.post('/api/engagement/<int:eid>/replace-person')
@plan_editor_required
def replace_engagement_person(eid):
    data = request.get_json(silent=True)
    try:
        old_id,new_id = data['source_id'],data['target_id']
        if any(type(i) is not int or not 0 < i < 2**31 for i in (old_id,new_id)) or old_id == new_id:
            raise ValueError
        token = data.get('preview_token')
        if token is not None and not isinstance(token,str):
            raise ValueError
    except (TypeError,KeyError,ValueError):
        return jsonify(success=False,error='İki farklı kişi seç.'),400
    if token is not None:
        lock_booking_writes()
    def reject(message,status):
        db.session.rollback()
        return jsonify(success=False,error=message),status
    engagement = visible_engagements().filter_by(id=eid).first()
    people = {person.id:person for person in Person.query.filter(Person.workspace_id==ws_id(),Person.id.in_([old_id,new_id])).all()}
    if not engagement or len(people)!=2 or not people[new_id].is_active:
        return reject('Engagement veya seçilen aktif kişi bulunamadı.',404)
    query = scoped_bookings().filter(Booking.engagement_id==eid)
    rows = query.options(db.selectinload(Booking.daily_allocations)).filter(Booking.person_id==old_id).order_by(Booking.week_start).all()
    if not rows:
        return reject('Bu kişinin engagement üzerinde devredilecek booking’i yok.',404)
    if query.filter(Booking.person_id==new_id).first():
        return reject('Seçilen kişi bu engagement’a zaten atanmış. Mevcut kayıtların üzerine yazılmadı.',409)
    weeks = [row.week_start for row in rows if row.hours>0]
    totals,caps = totals_and_limits(weeks)
    load = [(row.week_start.isoformat(),round(totals.get((new_id,row.week_start),0)+row.hours,2),caps[row.week_start])
            for row in rows if row.hours>0]
    over = [dict(week=w,hours=h,capacity=cap) for w,h,cap in load if workload_color(h,cap)=='red']
    state = [(row.week_start.isoformat(),booking_state(row)) for row in rows]
    snapshot = hashlib.sha256(json.dumps([state,load],sort_keys=True).encode()).hexdigest()
    proof = [ws_id(),current_user.id,eid,old_id,new_id,snapshot]
    signer = URLSafeTimedSerializer(app.secret_key,salt='replace-person-v1')
    if token is None:
        by_person_week, named = {}, visible_names()
        if weeks:
            other = scoped_bookings().options(db.joinedload(Booking.engagement)).filter(
                Booking.person_id.in_([old_id,new_id]), Booking.week_start.in_(weeks),
                Booking.engagement_id != eid, Booking.hours > 0).order_by(Engagement.name,Booking.id).all()
            for item in other:
                by_person_week.setdefault((item.person_id,item.week_start),[]).append(
                    dict(name=item.engagement.name if item.engagement_id in named else HIDDEN_WORK,hours=item.hours))
        transfers = {row.week_start:row.hours for row in rows if row.hours>0}
        comparison = []
        for w in weeks:
            current = round(totals.get((new_id,w),0),2)
            projected = round(current+transfers[w],2)
            comparison.append(dict(week=w.isoformat(), label=w.strftime('%d/%m/%Y'), transfer=transfers[w],
                                   current=current, projected=projected, capacity=caps[w],
                                   over=workload_color(projected,caps[w])=='red',
                                   source_other=by_person_week.get((old_id,w),[]),
                                   target_other=by_person_week.get((new_id,w),[])))
        return jsonify(success=True,preview_token=signer.dumps(proof),bookings=len(weeks),
                       hours=round(sum(row.hours for row in rows),2),over=over,comparison=comparison)
    try:
        if signer.loads(token,max_age=300)!=proof:
            raise BadSignature('changed')
    except BadSignature:
        return reject('Booking veya kapasite değişmiş; önizlemeyi yeniden al.',409)
    # Move the same records, so allocations, notes, booking types and IDs are retained.
    before = {state_key(old_id,eid,row.week_start):old for row,(_,old) in zip(rows,state)}
    before.update({state_key(new_id,eid,row.week_start):None for row in rows})
    for row in rows:
        row.person_id=new_id
    follow_demands(eid,old_id,new_id)
    # Existing undo requires active owners. Deactivated sources remain replaceable, but not undoable.
    undo = remember_booking_change(before)
    if not people[old_id].is_active and undo:
        db.session.delete(db.session.get(BookingUndo,current_user.id)); undo=None
    db.session.commit()
    return jsonify(success=True,bookings=len(weeks),undo_token=undo)


@app.get('/api/team-booking/options')
@plan_editor_required
def team_booking_options():
    wid=ws_id()
    return jsonify(success=True, engagements=[dict(id=e.id,name=e.name,unit=e.unit_text) for e in
                   visible_engagements().options(db.selectinload(Engagement.units)).order_by(Engagement.name,Engagement.id)],
                   people=[dict(id=p.id,name=p.name) for p in Person.query.filter_by(workspace_id=wid,is_active=True).order_by(Person.name,Person.id)])


@app.post('/api/team-booking/block')
@plan_editor_required
def change_team_booking_block():
    data=request.get_json(silent=True)
    def fail(message,status=400):
        db.session.rollback()
        return jsonify(success=False,error=message),status
    try:
        action=data['action']; commit=data.get('preview_token')
        if action not in ('move','resize','split','transfer','merge') or (commit is not None and not isinstance(commit,str)):
            raise ValueError('Geçersiz işlem.')
        if commit is not None: lock_booking_writes()
        person,eng,start=booking_context(dict(person_id=data['person_id'],engagement_id=data['engagement_id'],week_start=data['first']))
        plan=get_ws_weeks(); position={w:i for i,w in enumerate(plan)}
        def span(first,last):
            if first not in position or last not in position or not 0 <= position[last]-position[first] < 100:
                raise ValueError('Plan aralığından sıralı 1–100 hafta seç.')
            return plan[position[first]:position[last]+1]
        origin=span(start,date.fromisoformat(data['last']))
        source={w:booking_at(person.id,eng.id,w) for w in origin}
        if any(not b or b.hours<=0 for b in source.values()):
            return fail('Blok değişmiş veya arada boş hafta var.',409)
        if any(b.block_start or b.booking_type!=source[start].booking_type for w,b in list(source.items())[1:]):
            return fail('Seçim bir blok sınırını aşıyor.',409)
        for b in source.values(): require_visible_booking(b,data)
        target=person
        original_states={w:booking_state(b) for w,b in source.items()}
        old_keys={(person.id,w) for w in origin}
        writes={k:None for k in old_keys}
        if action=='merge':
            # Starting at the clicked week, find the longest unbroken run of this job in both directions.
            # The person's other jobs in the same weeks neither stop the run nor change.
            by_week = {b.week_start:b for b in scoped_bookings().options(db.selectinload(Booking.daily_allocations)).filter(
                Booking.person_id==person.id, Booking.engagement_id==eng.id,
                Booking.week_start.between(plan[0],plan[-1]), Booking.hours>0)}
            kind = source[start].booking_type
            def eligible(i):
                return 0 <= i < len(plan) and plan[i] in by_week and by_week[plan[i]].booking_type==kind
            lo=hi=position[start]
            while eligible(lo-1): lo-=1
            while eligible(hi+1): hi+=1
            cuts=[by_week[w] for w in plan[lo+1:hi+1] if by_week[w].block_start]
            if not cuts:
                return fail('Birleştirilebilir bitişik blok yok.',409)
            old_keys={(person.id,b.week_start) for b in cuts}
            writes={(person.id,b.week_start):dict(booking_state(b),block_start=False) for b in cuts}
        elif action=='split':
            cut=date.fromisoformat(data['target_first'])
            if cut not in origin[1:]: raise ValueError('Bölmek için blok içindeki ikinci veya sonraki haftayı seç.')
            writes={(person.id,w):dict(state,block_start=True) if w==cut else state for w,state in original_states.items()}
        elif action=='resize':
            desired=span(date.fromisoformat(data['target_first']),date.fromisoformat(data['target_last']))
            if not set(desired).intersection(origin): raise ValueError('Yeni aralık, bloğun en az bir haftasını içermeli.')
            additions=set(desired)-set(origin)
            hours=checked_hours(data['added_hours']) if additions and data.get('added_hours') is not None else None
            if additions and hours==0: raise ValueError('Yeni haftalar için pozitif saat gir.')
            for w in desired:
                writes[(person.id,w)]=original_states.get(w) or dict(hours=hours if hours is not None else source[start if w<start else origin[-1]].hours,color='green',note=None,booking_type=source[start].booking_type,daily=[],block_start=False)
            # Move the existing block boundary to the new edge instead of leaving a split at the old start.
            for w in desired:
                writes[(person.id,w)] = dict(writes[(person.id,w)], block_start=w == desired[0])
        else:
            if action=='transfer':
                target=Person.query.filter_by(id=int(data['target_person_id']),workspace_id=ws_id(),is_active=True).first()
                if not target or target.id==person.id: raise ValueError('Farklı bir aktif kişi seç.')
                first=date.fromisoformat(data.get('target_first',start.isoformat()))
                desired=span(first,first+timedelta(weeks=len(origin)-1))
            else:
                first=date.fromisoformat(data['target_first'])
                desired=span(first,first+timedelta(weeks=len(origin)-1))
            for src,dst in zip(origin,desired):
                state=dict(original_states[src]); delta=dst-src
                state['daily']=[((date.fromisoformat(d)+delta).isoformat(),h) for d,h in state['daily']]
                state['block_start']=src==start
                writes[(target.id,dst)]=state
        keys=sorted(writes); before={}; changed={}
        totals,caps=totals_and_limits(sorted({w for _,w in keys})); preview=[]
        for pid,w in keys:
            b=booking_at(pid,eng.id,w); old=booking_state(b); new=writes[(pid,w)]
            if (pid,w) not in old_keys and old and (old['hours'] or old['daily']):
                return fail('Hedefte aynı işe ait booking var; üzerine yazılmadı.',409)
            if new is not None:
                new=dict(new,id=old['id'] if old else None)
            if old==new: continue
            before[state_key(pid,eng.id,w)]=old; changed[(pid,w)]=(b,new)
            current=round(totals.get((pid,w),0),2)
            projected=round(current-(old['hours'] if old else 0)+(new['hours'] if new else 0),2)
            preview.append(dict(person=(person if pid==person.id else target).name, week=w.isoformat(),
                                current=current, projected=projected, capacity=caps[w],
                                over=projected>current and workload_color(projected,caps[w])=='red'))
        payload=[(pid,w.isoformat(),before[state_key(pid,eng.id,w)],v) for (pid,w),(_,v) in changed.items()]
        digest=hashlib.sha256(json.dumps([payload,preview],sort_keys=True).encode()).hexdigest()
        proof=[ws_id(),current_user.id,eng.id,action,digest]
        signer=URLSafeTimedSerializer(app.secret_key,salt='team-booking-block')
        if commit is None:
            return jsonify(success=True,rows=preview,preview_token=signer.dumps(proof))
        if signer.loads(commit,max_age=300)!=proof: raise BadSignature('changed')
        if not changed: return fail('Değişiklik yok.')
        for (pid,w),(b,state) in changed.items(): restore_booking_state(pid,eng.id,w,b,state)
        if action=='transfer': follow_demands(eng.id,person.id,target.id)
        token=remember_booking_change(before); db.session.commit()
        return jsonify(success=True,undo_token=token)
    except BadSignature:
        return fail('Booking veya kapasite değişti; yeniden önizle.',409)
    except (TypeError, KeyError, ValueError, OverflowError) as exc:
        return fail(str(exc) if isinstance(exc,ValueError) and str(exc) else 'Geçersiz booking işlemi.')


def write_booking_batch(items):
    try:
        lock_booking_writes()
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise ValueError('1–100 booking satırı girin.')
        validated = []
        seen = set()
        for data in items:
            p, e, w = booking_context(data)
            key = (p.id, e.id, w)
            if key in seen:
                raise ValueError('Aynı booking iki kez gönderilemez.')
            seen.add(key)
            hours = checked_hours(data['hours'])
            b = Booking.query.filter_by(person_id=p.id, engagement_id=e.id, week_start=w).first()
            require_visible_booking(b, data)
            check_expected_booking(data, b, p, e, w)
            if b and round(sum(a.hours for a in b.daily_allocations) - hours, 2) > 0:
                raise ValueError(f'{w:%d/%m/%Y}: Önce Ekip Planı ekranından günlük dağılımı azaltın.')
            validated.append((b, p, e, w, hours, booking_metadata(data, b)))
        before = {state_key(p.id,e.id,w):booking_state(b) for b,p,e,w,_,_ in validated}
        for b, p, e, w, hours, meta in validated:
            if b:
                b.hours = hours  # Keep zero-hour rows so the person stays in the engagement grid.
                b.booking_type, b.note = meta['booking_type'], meta['note']
            elif hours:
                db.session.add(Booking(person_id=p.id, engagement_id=e.id, week_start=w, hours=hours, **meta))
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


@app.post('/api/booking')
@plan_editor_required
def save_booking():
    return write_booking_batch([request.get_json(silent=True)])


@app.post('/api/booking/bulk')
@plan_editor_required
def bulk_save_booking():
    data = request.get_json(silent=True)
    return write_booking_batch(data.get('bookings') if isinstance(data, dict) else None)


def spread_over_week(hours, week, limits, sequential):
    """Splits weekly hours over Monday-Friday in hundredths, or returns None when a day cannot hold its share."""
    cents = round(hours * 100)
    if sequential:
        parts = []
        for i in range(5):
            part = min(cents, 2400, round(limits[(week + timedelta(days=i)).month - 1] / 5 * 100))
            parts.append(part)
            cents -= part
        if cents:
            return None
    else:
        parts = [cents // 5 + (i < cents % 5) for i in range(5)]
        if parts[0] > 2400:
            return None
    return [((week + timedelta(days=i)).isoformat(), part / 100) for i, part in enumerate(parts) if part]


@app.post('/api/booking/action')
@plan_editor_required
def booking_action():
    """Deletes bookings or spreads their hours over the days; one call is one undo step."""
    try:
        lock_booking_writes()
        data = request.get_json(silent=True)
        action, rows = data['action'], data['bookings']
        if action not in BOOKING_ACTIONS or not isinstance(rows, list) or not 1 <= len(rows) <= 100:
            raise ValueError('1–100 booking seç.')
        limits, seen, writes, skipped = month_limits(), set(), [], []
        for row in rows:
            p, e, w = booking_context(row)
            if (p.id, e.id, w) in seen:
                raise ValueError('Aynı booking iki kez gönderilemez.')
            seen.add((p.id, e.id, w))
            b = booking_at(p.id, e.id, w)
            require_visible_booking(b, row)
            check_expected_booking(row, b, p, e, w)
            if b is None or b.hours <= 0:
                raise ValueError(f'{w:%d/%m/%Y} haftasında booking yok.')
            if action == 'delete':
                # The empty row keeps the person in the engagement grid, as clearing the hours does.
                state = dict(booking_state(b), hours=0.0, note=None, booking_type='final', block_start=False, daily=[])
            else:
                hours = checked_hours(row['hours']) if 'hours' in row else b.hours
                daily = spread_over_week(hours, w, limits, action == 'sequential') if hours else None
                if daily is None:
                    skipped.append(grid_day(w))
                    continue
                state = dict(booking_state(b), hours=hours, daily=daily, **booking_metadata(row, b))
            writes.append((p.id, e.id, w, b, state))
        if not writes:
            raise ValueError('Saatler günlük kapasiteye sığmıyor. Eşit dağıtmayı dene.' if action == 'sequential' else 'Dağıtılacak saat yok veya günde 24 saati aşıyor.')
        before = {state_key(pid, eid, w): booking_state(b) for pid, eid, w, b, _ in writes}
        for write in writes:
            restore_booking_state(*write)
        undo_token = remember_booking_change(before)
        db.session.commit()
    except StaleBooking as exc:
        return stale_response(exc)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc) if type(exc) is ValueError else 'Geçersiz istek.'), 400
    return jsonify(success=True, undo_token=undo_token, done=len(writes), skipped=skipped)


# ============ API: MONTHLY CAPACITY ============

@app.post('/api/monthly-work-hours')
@admin_required
def save_monthly_work_hours():
    try:
        year, values = read_month_hours(request.get_json(silent=True))
    except (KeyError, TypeError, ValueError, OverflowError):
        return jsonify(success=False,error='Geçerli bir yıl ve ay başına 0–744 saat gir.'),400
    lock_booking_writes()
    current = {c.month:c for c in MonthlyCapacity.query.filter_by(workspace_id=ws_id(),year=year).all()}
    for month,hours in enumerate(values,1):
        row = current.get(month)
        if hours is None:
            if row: db.session.delete(row)
        elif row:
            row.hours = hours
        else:
            db.session.add(MonthlyCapacity(workspace_id=ws_id(),year=year,month=month,hours=hours))
    db.session.commit()
    return jsonify(success=True)


@app.route('/api/capacity', methods=['POST'])
@admin_required
def save_capacity():
    d = request.json
    wid = ws_id()
    year, month, hours = int(d['year']), int(d['month']), float(d['hours'])
    cap = MonthlyCapacity.query.filter_by(workspace_id=wid, year=year, month=month).first()
    if cap:
        cap.hours = hours
    else:
        cap = MonthlyCapacity(workspace_id=wid, year=year, month=month, hours=hours)
        db.session.add(cap)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/capacity/bulk', methods=['POST'])
@admin_required
def save_capacity_bulk():
    d = request.json
    wid = ws_id()
    for item in d.get('capacities', []):
        year, month, hours = int(item['year']), int(item['month']), float(item['hours'])
        cap = MonthlyCapacity.query.filter_by(workspace_id=wid, year=year, month=month).first()
        if cap:
            cap.hours = hours
        else:
            cap = MonthlyCapacity(workspace_id=wid, year=year, month=month, hours=hours)
            db.session.add(cap)
    db.session.commit()
    return jsonify({'success': True})


# ============ SEED ============

def seed_data():
    if User.query.filter_by(username='admin').first():
        return
    ws = Workspace(name='Demo Workspace', code=Workspace.generate_code())
    db.session.add(ws)
    db.session.flush()
    admin = User(username='admin', password=generate_password_hash('admin'),
                 display_name='Admin', email='admin@demo.com', role='admin', workspace_id=ws.id)
    db.session.add(admin)
    db.session.flush()

    for s, l, i, c, o in [
        ('FS', 'Financial Services', 'fas fa-building-columns', '#6366f1', 1),
        ('TR', 'Tax & Regulatory', 'fas fa-file-invoice-dollar', '#8b5cf6', 2),
        ('EoS', 'Engineering & Other Services', 'fas fa-cogs', '#06b6d4', 3),
    ]:
        db.session.add(Unit(workspace_id=ws.id, short_name=s, long_name=l, icon=i, color=c, sort_order=o))
    for idx, name in enumerate(['Partner', 'Director', 'Senior Manager', 'Manager',
                                 'Senior Consultant', 'Consultant', 'Analyst', 'Intern']):
        db.session.add(Title(workspace_id=ws.id, name=name, sort_order=idx))
    db.session.commit()

    for name, title, depts in [
        ('Ahmet Yılmaz', 'Manager', ['FS']), ('Mehmet Kaya', 'Senior Consultant', ['FS', 'TR']),
        ('Ayşe Demir', 'Consultant', ['FS']), ('Ali Öztürk', 'Senior Manager', ['FS']),
        ('Zeynep Arslan', 'Partner', ['TR']), ('Elif Şahin', 'Senior Consultant', ['TR']),
        ('Burak Yıldız', 'Manager', ['EoS']), ('Deniz Eren', 'Senior Consultant', ['EoS', 'FS']),
    ]:
        p = Person(workspace_id=ws.id, name=name, title=title, is_active=True)
        db.session.add(p)
        db.session.flush()
        for d in depts:
            db.session.add(PersonDepartment(person_id=p.id, department=d))
    db.session.commit()

    for n, cl, cat in [('Bank ABC Audit', 'Bank ABC', 'FS'), ('Tax Review', 'MegaCorp', 'TR'),
                        ('IT Transform', 'TechCorp', 'EoS')]:
        db.session.add(Engagement(workspace_id=ws.id, name=n, client=cl, category=cat, status='Active',
                                  start_date=date.today(), end_date=date.today() + timedelta(days=180)))
    db.session.commit()

    import random
    weeks = get_weeks_static(num_weeks=12)
    for eng in Engagement.query.filter_by(workspace_id=ws.id).all():
        dp = [p for p in Person.query.filter_by(workspace_id=ws.id).all() if eng.category in p.get_departments()]
        for person in random.sample(dp, min(2, len(dp))):
            c, sw = random.choice(['green', 'yellow', 'red']), random.randint(0, 4)
            for i in range(random.randint(3, 8)):
                if sw + i < len(weeks):
                    db.session.add(Booking(person_id=person.id, engagement_id=eng.id,
                                           week_start=weeks[sw + i], hours=random.choice([8, 16, 24, 32, 40]), color=c))
    db.session.commit()


if __name__ == '__main__':
    with app.app_context():
        init_planner_schema()
        seed_data()
    app.run(host='127.0.0.1', port=5000)