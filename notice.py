"""The notice of a test server: what visitors have to accept before anything else opens, and the legal texts.

Only with DEMO_NOTICE=1; production_server.py sets it. The name and mail of the person responsible for the site are in
instance/iletisim.txt (first line name, second line mail), so that they never get into git."""

import os
from datetime import datetime, timedelta

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session
from flask_login import current_user

from database import db

ENABLED = os.environ.get('DEMO_NOTICE') == '1'
VERSION, UPDATED = '2027-01-01', '1 Ocak 2027'  # A new version asks everyone again.
COOKIE, COOKIE_DAYS = 'planner_notice', 180
TEXTS = {
    'kullanim-kosullari': 'Kullanım Koşulları ve Gizlilik Yükümlülüğü',
    'aydinlatma-metni': 'KVKK Aydınlatma Metni',
    'cerezler': 'Çerez Bilgilendirmesi',
}

notice = Blueprint('notice', __name__)


class NoticeSeen(db.Model):
    """When an account was shown and accepted which version of the texts."""

    __tablename__ = 'notice_seen'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False, index=True)
    version = db.Column(db.String(20), nullable=False)
    at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


def contact():
    """(name, mail) of the person responsible for the site; empty texts while the file is missing."""
    try:
        with open(os.path.join(current_app.instance_path, 'iletisim.txt'), encoding='utf-8-sig') as file:
            lines = [line.strip() for line in file.read().splitlines()]
    except OSError:
        lines = []
    name, mail = (lines + ['', ''])[:2]
    return name, mail


def own_address(value):
    """An address of this site to go on to, never one of another site."""
    safe = value.startswith('/') and not value.startswith('//') and '\\' not in value and value.isprintable()
    return value if safe else '/'


@notice.before_app_request
def ask_first():
    if request.endpoint == 'static' or (request.endpoint or '').startswith('notice.'):
        return None
    if request.cookies.get(COOKIE) != VERSION:
        if '/api/' in request.path or request.method not in ('GET', 'HEAD'):
            return jsonify(success=False, error='Önce kullanım koşullarını kabul et: sayfayı yenile.'), 403
        # Written out: url_for would keep the /g/<id> of a group in front.
        query = request.query_string.decode('utf-8', 'replace')
        session['notice_next'] = request.script_root + request.path + (f'?{query}' if query else '')
        return redirect('/uyari')
    if current_user.is_authenticated and session.get('notice_seen') != f'{current_user.id}:{VERSION}':
        db.session.add(NoticeSeen(user_id=current_user.id, version=VERSION))
        db.session.commit()
        session['notice_seen'] = f'{current_user.id}:{VERSION}'
    return None


@notice.route('/uyari', methods=['GET', 'POST'])
def show():
    missing = False
    if request.method == 'POST':
        if request.form.get('terms') == '1' and request.form.get('informed') == '1':
            response = redirect(own_address(session.pop('notice_next', '/')))
            response.set_cookie(
                COOKIE,
                VERSION,
                max_age=timedelta(days=COOKIE_DAYS),
                secure=current_app.config['SESSION_COOKIE_SECURE'],
                httponly=True,
                samesite='Lax',
            )
            return response
        missing = True
    return render_template('legal/notice.html', missing=missing), 400 if missing else 200


@notice.route('/yasal/<name>')
def text(name):
    if name not in TEXTS:
        return 'Sayfa bulunamadı.', 404
    owner, mail = contact()
    return render_template(
        f'legal/{name}.html', title=TEXTS[name], current=name, owner=owner, mail=mail, updated=UPDATED, days=COOKIE_DAYS
    )


def forget_notices(uid):
    NoticeSeen.query.filter_by(user_id=uid).delete(synchronize_session=False)
