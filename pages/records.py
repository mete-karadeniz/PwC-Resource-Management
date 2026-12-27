"""People and engagements: their pages, their lists, and adding, changing and deleting them."""

import json

from flask import abort, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from access import (
    HIDDEN_WORK,
    get_active_titles,
    get_active_units,
    get_ws_weeks,
    person_sorter,
    visible_engagements,
    visible_names,
    ws_id,
)
from bookings import admin_required, checked_hours, lock_booking_writes, scoped_bookings
from core import app
from database import db
from features import all_skills, feature_on, set_skills
from hub import forget_hub_links
from models import Booking, ENGAGEMENT_ROLES, Engagement, Person, User
from pages.plan import plan_grid
from pages.shared import clean_text, get_unit_label, import_key, record_deletion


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
    return render_template(
        'person_detail.html',
        skills=all_skills(),
        person=person,
        account=account,
        weeks=weeks,
        eng_bookings=eb,
        named=named,
        hidden_work=HIDDEN_WORK,
        weekly_totals=wt,
        **plan_grid(weeks),
    )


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
    return render_template(
        'engagement_detail.html',
        engagement=eng,
        weeks=weeks,
        person_bookings=dict(sorted(pb.items(), key=lambda item: sort_person(item[1]["person"]))),
        weekly_totals=wt,
        **plan_grid(weeks),
    )


def chosen_units(data, current):
    codes = data['units']
    known = {u.short_name for u in get_active_units()}
    if not isinstance(codes, list) or any(not isinstance(code, str) or code not in known for code in codes):
        raise ValueError(f'Geçerli {get_unit_label().lower()} seç.')
    # A unit switched off in the settings is not in the form; keep it on the record.
    return codes + [code for code in current if code not in known]


def reject_duplicate(model, column, value, record, label):
    if value and any(
        rid != record.id and import_key(other) == import_key(value)
        for rid, other in db.session.query(model.id, column).filter(model.workspace_id == ws_id(), column.isnot(None))
    ):
        raise ValueError(f'{label} başka bir kayıtta kullanılıyor.')


PERSON_TEXT = {
    'email': ('Mail', 150),
    'guid': ('Guid', 64),
    'title_short': ('Title Short', 50),
    'title_2': ('Title 2', 100),
    'city': ('City', 100),
}


def fill_person(record, data):
    name = clean_text(data, 'name', 'Ad', 100)
    if not name:
        raise ValueError('Geçerli bir ad gir.')
    if not data['title'] or data['title'] not in {t.name for t in get_active_titles()} | {record.title}:
        raise ValueError('Geçerli unvan seç.')
    values = {
        key: clean_text(data, key, label, limit, getattr(record, key)) for key, (label, limit) in PERSON_TEXT.items()
    }
    own = record.own_limits
    if 'own_limits' in data:
        if not isinstance(data['own_limits'], list) or len(data['own_limits']) != 12:
            raise ValueError('Kişisel kapasite için 12 ay gönder.')
        months = [None if hours in ('', None) else checked_hours(hours, 120) for hours in data['own_limits']]
        own = json.dumps(months) if any(hours is not None for hours in months) else None
    units = chosen_units(data, record.get_departments())
    reject_duplicate(Person, Person.email, values['email'], record, 'Mail')
    reject_duplicate(Person, Person.guid, values['guid'], record, 'Guid')
    record.name, record.title, record.own_limits = name, data['title'], own
    for key, value in values.items():
        setattr(record, key, value)
    record.set_departments(units)
    if 'skills' in data and feature_on('skills'):
        set_skills(record, data['skills'])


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
    model = {'person': Person, 'engagement': Engagement}.get(kind)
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
    for eng in (
        Engagement.query.options(db.selectinload(Engagement.units))
        .filter_by(workspace_id=ws_id())
        .order_by(Engagement.name)
    ):
        for code in eng.get_units():
            if code in ebu:
                ebu[code].append(eng)
    return render_template('manage_engagements.html', units=units, engagements_by_unit=ebu, show_assign_popup=True)


@app.route('/manage/people')
@login_required
def manage_people():
    if not current_user.is_admin():
        return redirect(url_for('merge'))
    return render_template(
        'manage_people.html',
        people=Person.query.options(db.selectinload(Person.departments))
        .filter_by(workspace_id=ws_id())
        .order_by(Person.name)
        .all(),
        units=get_active_units(),
    )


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
