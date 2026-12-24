import os
import math
import hashlib
import csv
import unicodedata
from itsdangerous import URLSafeTimedSerializer, BadSignature
from sqlalchemy import text, inspect, case
import io
from secrets import compare_digest
from flask import abort, Flask, render_template, request, jsonify, redirect, url_for, flash, Response, session
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from database import db
from models import USER_ROLES, Workspace, AppSettings, MonthlyCapacity, User, Unit, Title, Person, PersonDepartment, Engagement, Booking, DailyAllocation, BookingUndo
from datetime import datetime, timedelta, date
from functools import wraps
from secrets import token_hex
from werkzeug.security import generate_password_hash, check_password_hash
import json

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///resource_planner.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or token_hex(32)

db.init_app(app)
app.jinja_env.globals['user_roles'] = USER_ROLES

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Lütfen giriş yapın.'


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


def ws_id():
    return current_user.workspace_id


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


def get_ws_weeks():
    wid = ws_id()
    start_str = AppSettings.get(wid, 'week_start', '')
    end_str = AppSettings.get(wid, 'week_end', '')
    start_date = None
    end_date = None
    if start_str:
        try:
            start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if end_str:
        try:
            end_date = datetime.strptime(end_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if not start_date:
        today = date.today()
        start_date = today - timedelta(days=today.weekday())
    if not end_date:
        end_date = start_date + timedelta(weeks=52)
    start_date = start_date - timedelta(days=start_date.weekday())
    end_date = end_date - timedelta(days=end_date.weekday())
    weeks = []
    current = start_date
    while current <= end_date:
        weeks.append(current)
        current += timedelta(weeks=1)
    return weeks


def get_weeks_static(start_date=None, num_weeks=52):
    if start_date is None:
        today = date.today()
        start_date = today - timedelta(days=today.weekday())
    return [start_date + timedelta(weeks=i) for i in range(num_weeks)]


def get_week_label(d):
    return f"{d.strftime('%d %b')} - {(d + timedelta(days=4)).strftime('%d %b')}"


def get_month_label(d):
    m = {1: 'Ocak', 2: 'Şubat', 3: 'Mart', 4: 'Nisan', 5: 'Mayıs', 6: 'Haziran',
         7: 'Temmuz', 8: 'Ağustos', 9: 'Eylül', 10: 'Ekim', 11: 'Kasım', 12: 'Aralık'}
    return m.get(d.month, d.strftime('%B'))


def get_active_units():
    if not current_user.is_authenticated:
        return []
    return Unit.query.filter_by(workspace_id=ws_id(), is_active=True).order_by(Unit.sort_order, Unit.short_name).all()


def get_active_titles():
    if not current_user.is_authenticated:
        return []
    return Title.query.filter_by(workspace_id=ws_id(), is_active=True).order_by(Title.sort_order, Title.name).all()


TR_ALPHABET = {c:i for i,c in enumerate('abcçdefgğhıijklmnoöprsştuüvyz')}


def turkish_sort_key(value):
    value = unicodedata.normalize('NFC', value or '').translate(str.maketrans({'I':'ı', 'İ':'i'})).casefold()
    return tuple((0, TR_ALPHABET[c]) if c in TR_ALPHABET else (1, ord(c)) for c in value)


def person_sorter():
    ranks = {t.name:t.sort_order for t in get_active_titles()}
    def key(person):
        return (ranks.get(person.title) is None, ranks.get(person.title) or 0,
                turkish_sort_key(person.title), turkish_sort_key(person.name), person.id)
    return key


def get_demand_page_name():
    if not current_user.is_authenticated:
        return 'Ana Sayfa'
    name = AppSettings.get(ws_id(), 'demand_page_name', '')
    return name if name else 'Engagement Planı'


@app.context_processor
def utility_processor():
    try:
        units = get_active_units()
        dpn = get_demand_page_name()
        titles = get_active_titles()
        ws_code = current_user.workspace.code if current_user.is_authenticated else ''
        ws_name = current_user.workspace.name if current_user.is_authenticated else ''
    except Exception:
        units, titles = [], []
        dpn = 'Ana Sayfa'
        ws_code, ws_name = '', ''
    return {
        'get_week_label': get_week_label,
        'get_month_label': get_month_label,
        'active_units': units,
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
        return redirect(url_for('merge'))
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
    return redirect(url_for('merge'))



def month_limits():
    raw = AppSettings.get(ws_id(), 'weekly_month_limits', '')
    return json.loads(raw) if raw else [45] * 4 + [40] * 8


def weekly_limit(w, limits):
    return sum(limits[(w + timedelta(days=i)).month - 1] / 5 for i in range(5))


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


def totals_and_limits(weeks, *, display=False):
    limits = month_limits()
    caps = {w: weekly_limit(w, limits) for w in weeks}
    if not weeks:
        return {}, caps
    query = plan_display_bookings(scoped_bookings()) if display else scoped_bookings()
    totals = dict(((p, w), float(h or 0)) for p, w, h in query.with_entities(
        Booking.person_id, Booking.week_start, db.func.sum(Booking.hours)).filter(
        Booking.week_start.between(min(weeks), max(weeks))).group_by(
        Booking.person_id, Booking.week_start).all())
    return totals, caps


def plan_grid(weeks):
    totals, caps = totals_and_limits(weeks, display=request.endpoint in ('merge','unit_view'))
    missing = {}
    if weeks and request.endpoint in ('merge','unit_view'):
        daily_sum = db.session.query(DailyAllocation.booking_id, db.func.sum(DailyAllocation.hours).label('allocated')).group_by(DailyAllocation.booking_id).subquery()
        bookings = scoped_bookings().outerjoin(daily_sum, daily_sum.c.booking_id == Booking.id).filter(Booking.week_start.between(weeks[0],weeks[-1]),Booking.hours>0)
        if request.endpoint == 'unit_view':
            bookings = bookings.filter(Engagement.category == request.view_args['short_name'])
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
    e = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
    w = date.fromisoformat(data['week_start'])
    if not p or not e:
        raise ValueError('Aktif kişi veya engagement bulunamadı.')
    if w.weekday() != 0:
        raise ValueError('Hafta Pazartesi başlamalı.')
    return p, e, w


@app.get('/availability')
@login_required
def availability():
    weeks = get_ws_weeks()
    limits = month_limits()
    columns = []
    for w in weeks:
        days = [w + timedelta(days=i) for i in range(5)]
        caps = [round(limits[d.month - 1] / 5, 2) for d in days]
        columns.append(dict(week=w, end=days[-1], days=days, caps=caps, cap=round(sum(caps), 2),
                            month_key=w.strftime("%Y-%m"), labels=[d.strftime("%d/%m") for d in days]))
    people = sorted(Person.query.options(db.selectinload(Person.departments)).filter_by(workspace_id=ws_id(), is_active=True).all(), key=person_sorter())
    grouped = {}
    job_counts = {}
    if weeks and people:
        active_ids = {p.id for p in people}
        # An engagement hidden by a view filter still makes this week a shared slot.
        for pid,w,count in scoped_bookings().with_entities(Booking.person_id,Booking.week_start,db.func.count(Booking.id)).filter(
            Booking.week_start.between(weeks[0],weeks[-1]),Booking.hours>0,Person.is_active.is_(True)
        ).group_by(Booking.person_id,Booking.week_start):
            job_counts[(pid,w)] = count
        records = plan_display_bookings(scoped_bookings()).options(db.selectinload(Booking.daily_allocations), db.joinedload(Booking.engagement)).filter(
            Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0).all()
        for booking in records:
            if booking.person_id in active_ids:
                grouped.setdefault((booking.person_id, booking.week_start), []).append(
                    (booking, {a.day: a.hours for a in booking.daily_allocations}))
    rows = []
    for p in people:
        cells = []
        for col in columns:
            bookings = grouped.get((p.id, col['week']), [])
            daily = [round(sum(a.get(d, 0) for _, a in bookings), 2) for d in col['days']]
            total = round(sum(b.hours for b, _ in bookings), 2)
            cells.append(dict(daily=daily, total=total, remaining=round(col['cap']-total, 2),
                              unallocated=round(total-sum(daily), 2), bookings=bookings, job_count=job_counts.get((p.id,col['week']),0)))
        rows.append(dict(person=p, cells=cells, units=p.get_departments()))
    today = date.today()
    current_week = today - timedelta(days=today.weekday())
    selected_week = min((col['week'] for col in columns), key=lambda w: abs((w-current_week).days), default=None)
    titles = list(dict.fromkeys(p.title for p in people))
    unit_labels = {u.short_name:u.long_name for u in get_active_units()}
    monthly_keys = list(dict.fromkeys((w.year, w.month) for w in weeks))
    cap_by_month = {(c.year, c.month):c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=ws_id()).all()}
    utilization_months = [dict(key=f'{y:04d}-{m:02d}', label=f'{get_month_label(date(y,m,1))} {y}', cap=cap_by_month.get((y,m)))
                          for y,m in monthly_keys]
    for row in rows:
        monthly_hours = dict.fromkeys(monthly_keys, 0)
        for w,cell in zip(weeks,row['cells']):
            monthly_hours[(w.year,w.month)] += cell['total']
        row['monthly_hours'] = [round(monthly_hours[key],2) for key in monthly_keys]
    return render_template('availability.html', columns=columns, rows=rows, current_week=current_week,
                           utilization_months=utilization_months,
                           selected_week=selected_week, selected_end=selected_week + timedelta(days=4) if selected_week else None, filter_titles=titles, filter_units=unit_labels,
                           workload_color=workload_color,
                           day_colors=[[ [workload_color(h, cap) for h, cap in zip(cell["daily"], col["caps"])] for cell, col in zip(row["cells"], columns)] for row in rows])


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
@admin_required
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
    hidden = set()
    for b in scoped_bookings().options(db.joinedload(Booking.engagement)).filter(
            Booking.person_id == p.id, Booking.week_start.in_(weeks), Booking.hours > 0):
        if b.engagement_id != e.id:
            result[b.week_start].append(dict(name=b.engagement.name, hours=b.hours))
        else:
            own[b.week_start] = b.hours
            if b.booking_type not in plan_booking_types(): hidden.add(b.week_start)
    limits = month_limits()
    return jsonify(success=True, person=p.name, engagement=e.name, weeks=[
        dict(week=w.isoformat(), label=get_week_label(w), capacity=weekly_limit(w, limits),
             own=own[w], hidden=w in hidden, others=result[w], total=round(sum(b['hours'] for b in result[w]), 2)) for w in weeks])


@app.get('/api/booking/day-workload')
@admin_required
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
    entries = []
    for booking in records:
        entries.append(dict(id=booking.engagement_id, name=booking.engagement.name,
                            hours=next((a.hours for a in booking.daily_allocations if a.day == day), 0),
                            unallocated=max(0, round(booking.hours - sum(a.hours for a in booking.daily_allocations), 2))))
    pending_ids = {int(v) for v in request.args.getlist('pending')[:100] if v.isascii() and v.isdigit() and len(v) <= 9}
    pending_names = dict(db.session.query(Engagement.id, Engagement.name).filter(
        Engagement.workspace_id == ws_id(), Engagement.id.in_(pending_ids)).all()) if pending_ids else {}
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
    return jsonify(success=True, days=[d.strftime('%d/%m') for d in days], capacities=caps, rows=grouped)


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


def remember_booking_change(before):
    db.session.flush()
    changes = []
    for (pid,eid,raw), old in before.items():
        new = booking_state(booking_at(pid,eid,date.fromisoformat(raw)))
        if old != new:
            changes.append(dict(key=[pid,eid,raw], before=old, after=new))
    if not changes:
        return None
    # Invalidate even if someone later returns the hours to the prior values.
    keys = {tuple(item['key']) for item in changes}
    for item in BookingUndo.query.join(User).filter(User.workspace_id == ws_id()).all():
        if item.expires < datetime.utcnow() or any(tuple(row['key']) in keys for row in json.loads(item.payload)):
            db.session.delete(item)
    db.session.flush()
    prior = db.session.get(BookingUndo, current_user.id)
    if prior is None:
        prior = BookingUndo(user_id=current_user.id)
        db.session.add(prior)
    prior.token = token_hex(24)
    prior.payload = json.dumps(changes, ensure_ascii=False)
    prior.expires = datetime.utcnow() + timedelta(seconds=60)
    return prior.token


@app.post('/api/booking/undo')
@admin_required
def undo_booking_change():
    lock_booking_writes()
    args = request.get_json(silent=True) or {}
    if not isinstance(args, dict) or not isinstance(args.get('token'), str):
        db.session.rollback()
        return jsonify(success=False, error='Geçersiz geri alma isteği.'), 400
    entry = db.session.get(BookingUndo, current_user.id)
    if not entry or entry.token != args['token'] or entry.expires < datetime.utcnow():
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
    db.session.delete(entry)
    db.session.commit()
    return jsonify(success=True)


def copy_preview(eid, source, target):
    weeks = get_ws_weeks()
    if source == target or source not in weeks or target not in weeks:
        raise ValueError('Planlama aralığından iki farklı hafta seç.')
    engagement = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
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
@admin_required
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
@admin_required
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
@admin_required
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
@admin_required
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
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


@app.context_processor
def grid_scale_context():
    pages = {'merge', 'unit_view', 'availability', 'person_detail', 'engagement_detail'}
    mode = request.args.get('scale', 'week') if request.endpoint in pages else 'week'
    if mode not in {'year', 'month', 'week', 'day'}:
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
            result[w.isoformat()] = {'days': [d.strftime('%d/%m') for d in days],
                                      'capacities': [round(limits[d.month-1]/5, 2) for d in days],
                                      'rows': {}}
        # Ekip Planı already includes its aggregated day values and headers in the grid.
        if request.endpoint == 'availability':
            return result
        query = scoped_bookings().options(db.selectinload(Booking.daily_allocations)).filter(
            Booking.week_start.between(weeks[0], weeks[-1]), Booking.hours > 0)
        if request.endpoint in ('merge','unit_view'):
            query = plan_display_bookings(query)
        args = request.view_args or {}
        if request.endpoint == 'person_detail':
            query = query.filter(Booking.person_id == args['person_id'])
        elif request.endpoint == 'engagement_detail':
            query = query.filter(Booking.engagement_id == args['engagement_id'])
        elif request.endpoint == 'unit_view':
            query = query.filter(Engagement.category == args['short_name'])
        for booking in query:
            w = booking.week_start
            if w in dates:
                result[w.isoformat()]['rows'][f'{booking.person_id}:{booking.engagement_id}'] = grid_day_snapshot(booking, dates[w])
        return result

    today = date.today()
    return {'grid_scale': mode, 'daily_grid_data': daily_grid_data,
            'grid_current_week': (today - timedelta(days=today.weekday())).isoformat()}


@app.route('/merge')
@login_required
def merge():
    weeks = get_ws_weeks()
    units = get_active_units()
    data = {}
    cat_weekly_totals = {}

    sort_person = person_sorter()
    for unit in units:
        engs = Engagement.query.filter_by(workspace_id=ws_id(), category=unit.short_name).order_by(Engagement.name).all()
        cat_data = []
        for eng in engs:
            booked = db.session.query(Person).join(Booking).filter(Booking.engagement_id == eng.id, Person.workspace_id == ws_id()).distinct().all()
            ei = {'engagement': eng, 'persons': []}
            for p in sorted(booked, key=sort_person):
                bks = plan_display_bookings(Booking.query).filter_by(person_id=p.id, engagement_id=eng.id).all()
                ei['persons'].append({'person': p, 'bookings': {b.week_start: b for b in bks}})
            cat_data.append(ei)
        data[unit.short_name] = cat_data
        cat_weekly_totals[unit.short_name] = {}
        eids = [e.id for e in engs]
        for w in weeks:
            cat_weekly_totals[unit.short_name][w] = (
                plan_display_bookings(scoped_bookings()).with_entities(db.func.sum(Booking.hours)).filter(
                    Booking.week_start == w, Booking.engagement_id.in_(eids)).scalar() or 0
            ) if eids else 0

    return render_template('merge.html', weeks=weeks, data=data, units=units, cat_weekly_totals=cat_weekly_totals, **plan_grid(weeks))


@app.route('/unit/<short_name>')
@login_required
def unit_view(short_name):
    unit = Unit.query.filter_by(workspace_id=ws_id(), short_name=short_name, is_active=True).first_or_404()
    weeks = get_ws_weeks()
    engs = Engagement.query.filter_by(workspace_id=ws_id(), category=unit.short_name).order_by(Engagement.name).all()
    data = []
    sort_person = person_sorter()
    for eng in engs:
        booked = db.session.query(Person).join(Booking).filter(Booking.engagement_id == eng.id, Person.workspace_id == ws_id()).distinct().all()
        ei = {'engagement': eng, 'persons': []}
        for p in sorted(booked, key=sort_person):
            bks = plan_display_bookings(Booking.query).filter_by(person_id=p.id, engagement_id=eng.id).all()
            ei['persons'].append({'person': p, 'bookings': {b.week_start: b for b in bks}})
        data.append(ei)
    eids = [e.id for e in engs]
    wt = {w: (plan_display_bookings(scoped_bookings()).with_entities(db.func.sum(Booking.hours)).filter(
        Booking.week_start == w, Booking.engagement_id.in_(eids)).scalar() or 0) if eids else 0 for w in weeks}
    return render_template('category_view.html', weeks=weeks, data=data, unit=unit, weekly_totals=wt, **plan_grid(weeks))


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
        query=scoped_bookings().options(db.selectinload(Booking.daily_allocations),db.joinedload(Booking.engagement),db.joinedload(Booking.person).selectinload(Person.departments)).filter(Booking.hours>0)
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
                unit=Unit.query.filter_by(workspace_id=ws_id(),short_name=data.get('unit'),is_active=True).first()
                if not unit: raise ValueError
                query=query.filter(Engagement.category==unit.short_name)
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
        labels=['Kişi','Unvan','Kişi ünitesi','Engagement Adı','Müşteri Adı','Engagement ünitesi','Hafta başlangıcı','Haftalık saat','Pzt','Sal','Çar','Per','Cum','Dağıtılmamış saat','Booking tipi']
        capacities={}
        if mode=='utilization':
            labels+=['Kapasite ayı','Aylık kapasite'];capacities={(c.year,c.month):c.hours for c in MonthlyCapacity.query.filter_by(workspace_id=ws_id())}
        for i,label in enumerate(labels,1):store(raw,1,i,label).font=Font(bold=True);raw.column_dimensions[get_column_letter(i)].width=23
        for r,b in enumerate(sorted(records,key=lambda b:(turkish_sort_key(b.person.name),b.week_start,turkish_sort_key(b.engagement.name),b.id)),2):
            week=b.week_start; saved={entry.day:entry.hours for entry in b.daily_allocations}; days=[saved.get(week+timedelta(days=i),0) for i in range(5)]
            values=[b.person.name,b.person.title,', '.join(b.person.get_departments()),b.engagement.name,b.engagement.client or None,b.engagement.category,week.isoformat(),b.hours,*days,max(0,round(b.hours-sum(days),2)),BOOKING_TYPES[b.booking_type]]
            if mode=='utilization': values += [week.strftime('%Y-%m'),capacities.get((week.year,week.month))]
            for c,value in enumerate(values,1):store(raw,r,c,value)
        raw.column_dimensions['D'].width=36;raw.column_dimensions['E'].width=34
        raw.freeze_panes='H2';raw.auto_filter.ref=raw.dimensions
        stream=io.BytesIO();book.save(stream)
        return Response(stream.getvalue(), mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="resource-plan.xlsx"','Cache-Control':'no-store'})
    except (KeyError,ValueError,TypeError,AttributeError,OverflowError):
        return jsonify(error='Çıktı oluşturulamadı. Filtreleri daraltıp yeniden dene.'),400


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
    loads, missing = {}, []
    for booking in owned:
        key=(booking.person_id,booking.week_start)
        loads[key]=loads.get(key,0)+booking.hours
        left=round(booking.hours-sum(d.hours for d in booking.daily_allocations),2)
        if booking.week_start==cw and left>0:
            missing.append(dict(person=booking.person,engagement=booking.engagement.name,hours=left))
    over=[]
    for person in roster:
        load=round(loads.get((person.id,cw),0),2)
        if workload_color(load,capacities[cw])=='red':
            over.append(dict(person=person,hours=load,excess=round(load-capacities[cw],2)))
    over.sort(key=lambda row:(-row['excess'],turkish_sort_key(row['person'].name)))
    missing.sort(key=lambda row:(-row['hours'],turkish_sort_key(row['person'].name),row['engagement']))
    unit_rows=[]
    for unit in get_active_units():
        members=[person for person in roster if unit.short_name in person.get_departments()]
        unit_rows.append(dict(name=unit.long_name,short=unit.short_name,cells=[
            dict(hours=round(sum(loads.get((person.id,w),0) for person in members),2),cap=round(len(members)*capacities[w],2)) for w in upcoming]))
    return render_template('dashboard.html', weeks=weeks,cw=cw,plan_end=weeks[-1]+timedelta(days=4) if weeks else None,upcoming=upcoming,
        total_people=len(active_ids),total_engagements=engagement_query.count(),active_engagements=engagement_query.filter_by(status='Active').count(),
        staffed=staffed,planned=planned or 0,ghost=ghost or 0,week_hours=round(sum(h for (_,w),h in loads.items() if w==cw),2),
        week_capacity=round(len(active_ids)*capacities[cw],2),week_missing=round(sum(row['hours'] for row in missing),2),
        over=over,missing=missing,unit_rows=unit_rows,workload_color=workload_color)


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

    capacities = {}
    for m in months:
        cap = MonthlyCapacity.query.filter_by(workspace_id=wid, year=m['year'], month=m['month']).first()
        capacities[(m['year'], m['month'])] = cap.hours if cap else 0

    persons = Person.query.filter_by(workspace_id=wid, is_active=True).order_by(Person.name).all()

    person_data = []
    for p in persons:
        monthly_hours = {}
        for m in months:
            key = (m['year'], m['month'])
            total = db.session.query(db.func.sum(Booking.hours)).join(Engagement).filter(
                Booking.person_id == p.id,
                Engagement.workspace_id == wid,
                db.extract('year', Booking.week_start) == m['year'],
                db.extract('month', Booking.week_start) == m['month'],
                Booking.hours > 0
            ).scalar() or 0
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


@app.route('/search')
@login_required
def search():
    q = request.args.get('q', '').strip()
    r = {'persons': [], 'engagements': []}
    if q:
        r['persons'] = Person.query.filter(Person.workspace_id == ws_id(), db.or_(
            Person.name.ilike(f'%{q}%'), Person.title.ilike(f'%{q}%'))).all()
        r['engagements'] = Engagement.query.filter(Engagement.workspace_id == ws_id(), db.or_(
            Engagement.name.ilike(f'%{q}%'), Engagement.client.ilike(f'%{q}%'))).all()
    return render_template('search.html', query=q, results=r)


@app.route('/search/person/<int:person_id>')
@login_required
def person_detail(person_id):
    person = Person.query.filter_by(id=person_id, workspace_id=ws_id()).first_or_404()
    weeks = get_ws_weeks()
    query = scoped_bookings().options(db.joinedload(Booking.engagement)).filter(Booking.person_id == person.id)
    bks = query.all()
    eb = {}
    for b in bks:
        if b.engagement_id not in eb:
            eb[b.engagement_id] = {'engagement': db.session.get(Engagement, b.engagement_id), 'bookings': {}}
        eb[b.engagement_id]['bookings'][b.week_start] = b
    wt = {w: sum(e['bookings'][w].hours for e in eb.values() if w in e['bookings']) for w in weeks}
    return render_template('person_detail.html', person=person, weeks=weeks, eng_bookings=eb, weekly_totals=wt, **plan_grid(weeks))


@app.route('/search/engagement/<int:engagement_id>')
@login_required
def engagement_detail(engagement_id):
    eng = Engagement.query.filter_by(id=engagement_id, workspace_id=ws_id()).first_or_404()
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


@app.post('/api/profile/<kind>/<int:record_id>')
@admin_required
def edit_profile(kind, record_id):
    lock_booking_writes()
    model = {'person':Person, 'engagement':Engagement}.get(kind)
    if model is None:
        abort(404)
    record = model.query.filter_by(id=record_id, workspace_id=ws_id()).first_or_404()
    data = request.get_json(silent=True)
    try:
        name = data['name'].strip()
        if not 0 < len(name) <= (100 if kind == 'person' else 200):
            raise ValueError('Geçerli bir ad gir.')
        units = {u.short_name for u in get_active_units()}
        if kind == 'person':
            title = data['title']
            selected = data['units']
            if title not in {t.name for t in get_active_titles()} | {record.title} or not isinstance(selected,list) or any(not isinstance(u,str) or u not in units for u in selected):
                raise ValueError('Geçerli unvan ve ünite seç.')
            record.title = title
            existing = {d.department:d for d in record.departments}
            for unit in units - set(selected):
                if unit in existing:
                    record.departments.remove(existing[unit])
            record.departments.extend(PersonDepartment(department=u) for u in set(selected)-existing.keys())
        else:
            client, unit, status = data['client'].strip(), data['unit'], data['status']
            if len(client) > 200 or unit not in units | {record.category} or status not in {'Active','Pipeline','Completed'}:
                raise ValueError('Geçerli müşteri, ünite ve durum gir.')
            record.client, record.category, record.status = client,unit,status
        record.name = name
        db.session.commit()
    except (KeyError,AttributeError,TypeError,ValueError) as exc:
        db.session.rollback()
        return jsonify(success=False,error=str(exc) if isinstance(exc,ValueError) else 'Geçersiz alan.'),400
    return jsonify(success=True)


@app.route('/manage/engagements')
@login_required
def manage_engagements():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    units = get_active_units()
    ebu = {u.short_name: Engagement.query.filter_by(workspace_id=ws_id(), category=u.short_name).order_by(Engagement.name).all() for u in units}
    return render_template('manage_engagements.html', units=units, engagements_by_unit=ebu, show_assign_popup=True)


@app.route('/manage/people')
@login_required
def manage_people():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    return render_template('manage_people.html',
                           people=Person.query.filter_by(workspace_id=ws_id()).order_by(Person.name).all(),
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
    return render_template('admin_settings.html', capacity_year=capacity_year, month_capacities=month_capacities,
                           units=Unit.query.filter_by(workspace_id=wid).order_by(Unit.sort_order).all(),
                           titles=Title.query.filter_by(workspace_id=wid).order_by(Title.sort_order).all(),
                           users=User.query.filter_by(workspace_id=wid).order_by(User.role.desc(), User.display_name).all(),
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
                        sort_order=d.get('sort_order', 0)))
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
    db.session.add(Title(workspace_id=ws_id(), name=name, sort_order=request.json.get('sort_order', 0)))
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

IMPORT_SPECS = {
    'people': dict(columns=('name', 'title'), endpoint='manage_people', label='kişi'),
    'engagements': dict(columns=('name', 'unit', 'client', 'status'), endpoint='manage_engagements', label='engagement'),
}
IMPORT_LIMIT = 512 * 1024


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
    csv.writer(output, delimiter=';').writerow(spec['columns'])
    return Response(output.getvalue().encode('utf-8-sig'), content_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="{kind}-template.csv"',
                             'Cache-Control': 'no-store'})


def import_key(value):
    return ' '.join((value or '').split()).casefold()


def parse_reference_csv(content, columns):
    if not content or len(content) > IMPORT_LIMIT:
        raise ValueError('Boş olmayan, en fazla 512 KB boyutunda bir CSV seçin.')
    text = content.decode('utf-8-sig')
    if '\x00' in text:
        raise ValueError('Geçersiz CSV dosyası.')
    first = next((line for line in text.splitlines() if line.strip()), '')
    separator = ';' if first.count(';') >= first.count(',') else ','
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=separator, strict=True)
    header = next((row for row in reader if any(cell.strip() for cell in row)), [])
    if tuple(cell.strip().lower() for cell in header) != columns:
        raise ValueError('Sütunlar şablonla aynı olmalı: ' + ', '.join(columns))
    rows = []
    for row in reader:
        if not any(cell.strip() for cell in row):
            continue
        if len(rows) >= 1000:
            raise ValueError('Bir dosyada en fazla 1.000 kayıt yüklenebilir.')
        if len(row) != len(columns):
            raise ValueError(f'Satır {reader.line_num}: sütun sayısı şablonla eşleşmiyor.')
        rows.append((reader.line_num, dict(zip(columns, (cell.strip() for cell in row)))))
    if not rows:
        raise ValueError('Şablonda yüklenecek veri satırı bulunamadı.')
    return rows


@app.post('/admin/bulk-import/<kind>')
@admin_required
def bulk_import(kind):
    spec = IMPORT_SPECS.get(kind)
    if not spec:
        abort(404)
    target = url_for(spec['endpoint'])
    if request.content_length is not None and request.content_length > IMPORT_LIMIT + 65536:
        flash('Dosya en fazla 512 KB olmalı.', 'error')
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
    wid = ws_id()
    people = kind == 'people'
    model = Person if people else Engagement
    existing = model.query.filter_by(workspace_id=wid).all()
    seen = ({(import_key(p.name), import_key(p.title)) for p in existing} if people else
            {(import_key(e.name), import_key(e.category), import_key(e.client)) for e in existing})
    options = ({import_key(t.name):t.name for t in get_active_titles()} if people else
               {import_key(u.short_name):u.short_name for u in get_active_units()})
    statuses = {'active':'Active', 'pipeline':'Pipeline', 'completed':'Completed'}
    pending, errors = [], []
    for line, row in rows:
        name = row['name']
        if not name or len(name) > (100 if people else 200):
            errors.append(f'Satır {line}: isim zorunlu ve en fazla {100 if people else 200} karakter olabilir.')
            continue
        option = options.get(import_key(row['title' if people else 'unit']))
        if not option:
            errors.append(f'Satır {line}: Ayarlar’daki aktif {"unvanı" if people else "ünite kodunu"} kullanın.')
            continue
        if people:
            key = (import_key(name), import_key(option))
            record = Person(workspace_id=wid, name=name, title=option, is_active=True)
        else:
            client = row['client']
            status = statuses.get(import_key(row['status']) or 'active')
            if len(client) > 200 or not status:
                errors.append(f'Satır {line}: müşteri en fazla 200 karakter; durum Active, Pipeline veya Completed olmalı.')
                continue
            key = (import_key(name), import_key(option), import_key(client))
            record = Engagement(workspace_id=wid, name=name, category=option, client=client, status=status)
        if key in seen:
            errors.append(f'Satır {line}: bu kayıt dosyada tekrarlanıyor veya workspace’te zaten var.')
            continue
        seen.add(key)
        pending.append(record)
    if errors:
        # Keep feedback out of the signed session cookie even for large rejected batches.
        return render_template('bulk_import_errors.html', errors=errors[:50], error_count=len(errors), back_url=target), 400
    db.session.add_all(pending)
    db.session.commit()
    flash(f'{len(pending)} {spec["label"]} eklendi.', 'success')
    return redirect(target, code=303)


@app.route('/api/person', methods=['POST'])
@admin_required
def add_person():
    d = request.json
    p = Person(workspace_id=ws_id(), name=d['name'], title=d['title'], email=d.get('email', ''), is_active=True)
    db.session.add(p)
    db.session.flush()
    for dept in d.get('departments', []):
        db.session.add(PersonDepartment(person_id=p.id, department=dept))
    db.session.commit()
    return jsonify({'success': True, 'id': p.id})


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
    db.session.delete(p)
    db.session.commit()
    return jsonify({'success': True})


# ============ API: ENGAGEMENT ============

@app.route('/api/engagement', methods=['POST'])
@admin_required
def add_engagement():
    d = request.json
    e = Engagement(workspace_id=ws_id(), name=d['name'], client=d.get('client', ''), category=d['category'],
                   status=d.get('status', 'Active'))
    db.session.add(e)
    db.session.commit()
    return jsonify({'success': True, 'id': e.id})


@app.route('/api/engagement/<int:eid>', methods=['DELETE'])
@admin_required
def delete_engagement(eid):
    e = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
    if not e:
        return jsonify({'success': False}), 404
    db.session.delete(e)
    db.session.commit()
    return jsonify({'success': True})


@app.get('/api/engagement/<int:eid>/people-options')
@admin_required
def engagement_people_options(eid):
    engagement = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
    if not engagement:
        return jsonify(success=False, error='Engagement bulunamadı.'), 404
    assigned = {pid for (pid,) in scoped_bookings().with_entities(Booking.person_id).filter(
        Booking.engagement_id == eid).distinct().all()}
    people = Person.query.options(db.selectinload(Person.departments)).filter_by(
        workspace_id=ws_id(), is_active=True).order_by(Person.name, Person.id).all()
    return jsonify(success=True, unit=engagement.category, people=[
        dict(id=person.id, name=person.name, title=person.title, units=sorted(person.get_departments()))
        for person in sorted(people, key=person_sorter()) if person.id not in assigned])


@app.route('/api/engagement/<int:eid>/add-person', methods=['POST'])
@admin_required
def add_person_to_engagement(eid):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error='Geçersiz kişi seçimi.'), 400
    ids = data.get('person_ids', [data.get('person_id')])
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(type(i) is not int or not 0 < i < 2**31 for i in ids):
        return jsonify(success=False, error='1–100 geçerli kişi seçin.'), 400
    ids = set(ids)
    lock_booking_writes()
    e = Engagement.query.filter_by(id=eid, workspace_id=ws_id()).first()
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
    db.session.commit()
    return jsonify(success=True, added=len(ids-assigned))


@app.post('/api/engagement/<int:eid>/replace-person')
@admin_required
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
    engagement = Engagement.query.filter_by(id=eid,workspace_id=ws_id()).first()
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
        by_person_week = {}
        if weeks:
            other = scoped_bookings().options(db.joinedload(Booking.engagement)).filter(
                Booking.person_id.in_([old_id,new_id]), Booking.week_start.in_(weeks),
                Booking.engagement_id != eid, Booking.hours > 0).order_by(Engagement.name,Booking.id).all()
            for item in other:
                by_person_week.setdefault((item.person_id,item.week_start),[]).append(
                    dict(name=item.engagement.name,hours=item.hours))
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
    # Existing undo requires active owners. Deactivated sources remain replaceable, but not undoable.
    undo = remember_booking_change(before)
    if not people[old_id].is_active and undo:
        db.session.delete(db.session.get(BookingUndo,current_user.id)); undo=None
    db.session.commit()
    return jsonify(success=True,bookings=len(weeks),undo_token=undo)


@app.get('/api/team-booking/options')
@admin_required
def team_booking_options():
    wid=ws_id()
    return jsonify(success=True, engagements=[dict(id=e.id,name=e.name,unit=e.category) for e in
                   Engagement.query.filter_by(workspace_id=wid).order_by(Engagement.name,Engagement.id)],
                   people=[dict(id=p.id,name=p.name) for p in Person.query.filter_by(workspace_id=wid,is_active=True).order_by(Person.name,Person.id)])


@app.post('/api/team-booking/block')
@admin_required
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
            # Starting at the clicked week, find the maximal eligible chain in both directions.
            # Expand against the actual workspace data, not the type-filtered display.
            all_rows = scoped_bookings().options(db.selectinload(Booking.daily_allocations)).filter(
                Booking.person_id==person.id, Booking.week_start.between(plan[0],plan[-1]), Booking.hours>0).all()
            by_week = {}
            for booking in all_rows:
                by_week.setdefault(booking.week_start,[]).append(booking)
            kind = source[start].booking_type
            def eligible(i):
                if not 0 <= i < len(plan): return False
                week_rows = by_week.get(plan[i],[])
                return len(week_rows)==1 and week_rows[0].engagement_id==eng.id and week_rows[0].booking_type==kind
            lo=hi=position[start]
            if not eligible(lo):
                return fail('Çakışan işlerin olduğu hafta birleştirilemez.',409)
            while eligible(lo-1): lo-=1
            while eligible(hi+1): hi+=1
            cuts=[by_week[w][0] for w in plan[lo+1:hi+1] if by_week[w][0].block_start]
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
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        return jsonify(success=False, error=str(exc)), 400
    return jsonify(success=True, undo_token=undo_token)


@app.post('/api/booking')
@admin_required
def save_booking():
    return write_booking_batch([request.get_json(silent=True)])


@app.post('/api/booking/bulk')
@admin_required
def bulk_save_booking():
    data = request.get_json(silent=True)
    return write_booking_batch(data.get('bookings') if isinstance(data, dict) else None)


# ============ API: MONTHLY CAPACITY ============

@app.post('/api/monthly-work-hours')
@admin_required
def save_monthly_work_hours():
    data = request.get_json(silent=True)
    try:
        year, values = data['year'], data['hours']
        if type(year) is not int or not 1900 <= year <= 2200 or not isinstance(values,list) or len(values) != 12:
            raise ValueError
        values = [checked_hours(h, 744) if h is not None else None for h in values]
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