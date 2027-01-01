"""The Flask application itself: settings, sign-in, and what every template can use. Pages import `app` from here and
add their addresses."""

import os
from datetime import timedelta

from flask import Flask, jsonify, request
from flask_login import LoginManager
from werkzeug.middleware.proxy_fix import ProxyFix

from access import date_style, grid_day
from assets import compress, mark_assets
from bookings import BOOKING_TYPES
from capacity import limits_text
from database import db
from models import USER_ROLES
from security import MAX_USERNAME, MIN_PASSWORD, protect, session_user
from space import SpacePrefix, watch

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///resource_planner.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
protect(app)
compress(app)
mark_assets(app)

db.init_app(app)
app.jinja_env.globals.update(
    user_roles=USER_ROLES, min_password=MIN_PASSWORD, max_username=MAX_USERNAME, date_style=date_style
)
app.jinja_env.filters['grid_day'] = grid_day
app.wsgi_app = SpacePrefix(app.wsgi_app)
if os.environ.get('PROXY') == '1':
    # Behind one proxy: without this every visitor has the proxy's address, and shares its wrong password attempts.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
watch(db)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Lütfen giriş yapın.'
app.jinja_env.globals['booking_type_labels'] = BOOKING_TYPES
app.jinja_env.filters['limits_text'] = limits_text


@login_manager.user_loader
def load_user(user_id):
    return session_user(user_id)


@app.errorhandler(OverflowError)
def number_too_large(_):
    # A number in the address that no record can have.
    db.session.rollback()
    return (jsonify(success=False, error='Kayıt bulunamadı.') if '/api/' in request.path else 'Kayıt bulunamadı.'), 404


def get_week_label(d):
    return f'{grid_day(d)} – {grid_day(d + timedelta(days=4))}'


def get_month_label(d):
    m = {
        1: 'Ocak',
        2: 'Şubat',
        3: 'Mart',
        4: 'Nisan',
        5: 'Mayıs',
        6: 'Haziran',
        7: 'Temmuz',
        8: 'Ağustos',
        9: 'Eylül',
        10: 'Ekim',
        11: 'Kasım',
        12: 'Aralık',
    }
    return m.get(d.month, d.strftime('%B'))


@app.template_filter('tr_number')
def tr_number(value, digits=0):
    text = f'{value:,.{digits}f}'
    return text.translate(str.maketrans(',.', '.,')).removesuffix(',0')
