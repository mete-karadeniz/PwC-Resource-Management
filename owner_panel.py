"""A page for the person who runs the server: every workspace, its accounts, and deleting one.

It is an app of its own on a port that only this computer can reach; the tunnel does not lead here and the public site
has no such address. Signing in takes the account named in instance/panel_hesabi.txt. What people plan is not shown:
only how much there is."""

import os
import secrets
from datetime import timedelta
from hashlib import sha256

from flask import Flask, abort, flash, redirect, render_template, request, session

from backup import back_up, database_file, last_copy
from core import app
from database import db
from models import User
from security import from_elsewhere, password_fits, right_attempt, session_mark, wait_minutes, wrong_attempt
from workspaces import delete_workspace, summaries

HOST, PORT = '127.0.0.1', int(os.environ.get('PANEL_PORT', 8003))
ADDRESSES = {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}

panel = Flask('owner_panel', root_path=app.root_path, static_folder=app.static_folder)
panel.config.update(
    SECRET_KEY=sha256(('panel' + app.config['SECRET_KEY']).encode()).hexdigest(),
    SQLALCHEMY_DATABASE_URI=app.config['SQLALCHEMY_DATABASE_URI'],
    SESSION_COOKIE_NAME='panel_session',
    SESSION_COOKIE_SAMESITE='Strict',
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    MAX_CONTENT_LENGTH=64 * 1024,
)
panel.instance_path = app.instance_path  # The same database file.
db.init_app(panel)


def owner_name():
    try:
        with open(os.path.join(app.instance_path, 'panel_hesabi.txt'), encoding='utf-8-sig') as file:
            return file.readline().strip()
    except OSError:
        return ''


def owner():
    """The signed-in owner. Another password or another name in the file ends the session."""
    user = db.session.get(User, session.get('owner', 0))
    if user is None or user.username != owner_name():
        return None
    return user if secrets.compare_digest(session.get('mark', ''), session_mark(user)) else None


@panel.before_request
def guard():
    # Another name for this computer means that a website is trying to reach the page through the browser.
    if request.host not in ADDRESSES or (request.method != 'GET' and from_elsewhere()):
        abort(403)
    if request.endpoint not in ('sign_in', 'static') and owner() is None:
        return redirect('/giris')
    return None


@panel.after_request
def headers(response):
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    )
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    if request.endpoint != 'static':
        response.headers['Cache-Control'] = 'no-store'
    return response


@panel.route('/giris', methods=['GET', 'POST'])
def sign_in():
    name = owner_name()
    if request.method == 'POST' and name:
        typed, password = request.form.get('username', '').strip(), request.form.get('password', '')
        wait = wait_minutes('panel')
        if wait:
            flash(f'Çok fazla yanlış deneme. {wait} dakika sonra tekrar dene.')
            return render_template('panel/giris.html', ready=True), 429
        user = User.query.filter_by(username=name).first() if typed == name else None
        if len(password) <= 1000 and password_fits(user, password):
            right_attempt('panel')
            session.clear()
            session.permanent = True
            session['owner'], session['mark'] = user.id, session_mark(user)
            return redirect('/')
        wrong_attempt('panel')
        flash('Kullanıcı adı veya şifre hatalı.')
    return render_template('panel/giris.html', ready=bool(name))


@panel.post('/cikis')
def sign_out():
    session.clear()
    return redirect('/giris')


def found(number):
    return next((ws for ws in summaries() if ws['id'] == number), None) or abort(404)


@panel.get('/')
def overview():
    rows = summaries()
    return render_template('panel/liste.html', rows=rows, own=owner().workspace_id, backup=last_copy(app))


@panel.get('/workspace/<int:number>')
def details(number):
    accounts = User.query.filter_by(workspace_id=number).order_by(User.role, User.display_name).all()
    return render_template('panel/workspace.html', ws=found(number), accounts=accounts, own=owner().workspace_id)


@panel.post('/workspace/<int:number>/sil')
def remove(number):
    ws = found(number)
    if number == owner().workspace_id:
        flash('Kendi workspace’ini buradan silemezsin.')
        return redirect(f'/workspace/{number}')
    if request.form.get('name', '').strip() != ws['name'].strip():
        flash('Ad uyuşmadı, hiçbir şey silinmedi.')
        return redirect(f'/workspace/{number}')
    path = database_file(app)
    if path is not None:
        back_up(path, again=True)
    count = delete_workspace(number)
    flash(f'“{ws["name"]}” silindi ({count} kayıt). Silmeden önce yedek alındı.')
    return redirect('/')


@panel.template_filter('moment')
def moment(value):
    return value.strftime('%d.%m.%Y %H:%M') if value else '—'
