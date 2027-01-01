"""The first steps of a new workspace. Admins see the list until every step is done or they close it."""

from flask import jsonify, request, url_for
from flask_login import current_user, login_required

from access import ws_id
from bookings import admin_required
from core import app
from database import db
from models import AppSettings, Booking, Engagement, Person, Title, Unit
from space import space_id

PAGES = {'merge', 'dashboard', 'availability', 'admin_settings', 'manage_people', 'manage_engagements'}


def first_steps():
    """[(text, why, address, done)], or an empty list when there is nothing to show."""
    if request.endpoint not in PAGES or space_id() or not current_user.is_authenticated or not current_user.is_admin():
        return []
    wid = ws_id()
    if AppSettings.get(wid, 'guide_closed', ''):
        return []
    has = lambda model: db.session.query(model.query.filter_by(workspace_id=wid).exists()).scalar()
    booked = db.session.query(
        Booking.query.join(Person, Person.id == Booking.person_id)
        .filter(Person.workspace_id == wid, Booking.space_id == 0, Booking.hours > 0)
        .exists()
    ).scalar()
    settings = lambda part: url_for('admin_settings', _anchor=part)
    steps = [
        ('Üniteleri ekle', 'Ekibinin bölümleri, örneğin Denetim veya Vergi.', settings('units'), has(Unit)),
        ('Unvanları ekle', 'Örneğin Manager, Senior, Consultant.', settings('titles'), has(Title)),
        ('Kişileri ekle', 'Tek tek veya Excel şablonuyla toplu.', url_for('manage_people'), has(Person)),
        ('Engagement ekle', 'Kişilerin çalışacağı işler.', url_for('manage_engagements'), has(Engagement)),
        ('İlk booking’i yap', 'Planda “Booking başlat” ile bir kişiye saat ver.', url_for('merge'), booked),
    ]
    return [] if all(done for *_, done in steps) else steps


@app.context_processor
def guide_context():
    return dict(first_steps=first_steps)


@app.post('/api/settings/guide-closed')
@login_required
@admin_required
def close_guide():
    AppSettings.set(ws_id(), 'guide_closed', '1')
    return jsonify(success=True)
