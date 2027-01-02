"""Signing in and out, opening an account, and the page that opens first."""

import os
from datetime import datetime, timedelta

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import generate_password_hash

from activity import note, note_wrong_password
from core import app
from database import db
from hub import last_side
from models import User, Workspace
from pages.settings import forget_account
from security import (
    MAX_PASSWORD,
    MAX_USERNAME,
    end_session,
    password_fits,
    password_problem,
    right_attempt,
    wait_minutes,
    wrong_attempt,
)

# On a server, NEW_WORKSPACES=0 leaves only joining with a code.
NEW_WORKSPACES = os.environ.get('NEW_WORKSPACES') != '0'
NEW_PER_DAY = 50  # For everyone together. One address also has the limit of wrong attempts (security.py).
app.jinja_env.globals['new_workspaces'] = NEW_WORKSPACES


def account_problem(username, display_name, email, workspace_name):
    """What is wrong with the typed names, or None."""
    for value, label, limit in (
        (username, 'Kullanıcı adı', MAX_USERNAME),
        (display_name, 'Ad', 100),
        (email, 'Mail', 200),
        (workspace_name, 'Workspace adı', 200),
    ):
        if len(value) > limit or not value.isprintable():
            return f'{label} en fazla {limit} karakter olabilir ve özel işaret içeremez.'
    # "Admin" beside "admin" would let one account pass for another.
    if User.query.filter(db.func.lower(User.username) == username.lower()).first():
        return 'Bu kullanıcı adı zaten alınmış.'
    return None


def open_account(user):
    db.session.add(user)
    db.session.flush()
    forget_account(user.id)  # SQLite may give the number of a deleted account again.
    note(user, 'giris', f'Hesap açtı (@{user.username})')
    db.session.commit()
    login_user(user, remember=True)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Kullanıcı adı ve şifre gerekli.', 'error')
            return render_template('login.html')
        if len(username) > MAX_USERNAME or len(password) > 5 * MAX_PASSWORD:
            flash('Kullanıcı adı veya şifre hatalı.', 'error')
            return render_template('login.html')
        wait = wait_minutes(username)
        if wait:
            flash(f'Çok fazla yanlış deneme. {wait} dakika sonra tekrar dene.', 'error')
            return render_template('login.html'), 429
        user = User.query.filter_by(username=username).first()
        if not password_fits(user, password):
            wrong_attempt(username)
            flash('Kullanıcı adı veya şifre hatalı.', 'error')
            response = app.make_response(render_template('login.html'))
            return note_wrong_password(response, user.id) if user else response
        right_attempt(username)
        if username == password:
            if app.config['SESSION_COOKIE_SECURE']:
                flash(
                    'Bu hesabın şifresi kullanıcı adıyla aynı. Sunucuda bu şifreyle girilemez; yöneticine başvur.',
                    'error',
                )
                return render_template('login.html')
            flash('Şifren kullanıcı adınla aynı. Sol alttaki Kişisel ayarlar’dan değiştir.', 'error')
        user.last_login = datetime.utcnow()
        note(user, 'giris', 'Giriş yaptı')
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
        problem = password_problem(password, username) or account_problem(username, display_name, email, workspace_name)
        if problem:
            flash(problem, 'error')
            return render_template('register.html')

        if action == 'create':
            if not NEW_WORKSPACES:
                flash('Yeni workspace açmak kapalı. Yöneticinden workspace kodunu iste.', 'error')
                return render_template('register.html'), 403
            if not workspace_name:
                flash('Workspace adı gerekli.', 'error')
                return render_template('register.html')
            since = datetime.utcnow() - timedelta(days=1)
            if wait_minutes('yeni workspace') or Workspace.query.filter(Workspace.created_at > since).count() >= NEW_PER_DAY:
                flash('Kısa sürede çok fazla workspace açıldı. Daha sonra tekrar dene.', 'error')
                return render_template('register.html'), 429
            wrong_attempt('yeni workspace')  # Not wrong, only counted.
            ws = Workspace(name=workspace_name, code=Workspace.generate_code())
            db.session.add(ws)
            db.session.flush()
            user = User(
                username=username,
                password=generate_password_hash(password),
                display_name=display_name,
                email=email,
                role='admin',
                workspace_id=ws.id,
            )
            open_account(user)
            flash(f'Workspace oluşturuldu! Kodunuz: {ws.code}', 'success')
            return redirect(url_for('admin_settings'))

        elif action == 'join':
            if not workspace_code:
                flash('Workspace kodu gerekli.', 'error')
                return render_template('register.html')
            if wait_minutes('workspace kodu'):
                flash('Çok fazla yanlış kod denendi. Biraz sonra tekrar dene.', 'error')
                return render_template('register.html'), 429
            ws = Workspace.query.filter_by(code=workspace_code).first()
            if not ws:
                wrong_attempt('workspace kodu')
                flash('Geçersiz workspace kodu.', 'error')
                return render_template('register.html')
            user = User(
                username=username,
                password=generate_password_hash(password),
                display_name=display_name,
                email=email,
                role='user',
                workspace_id=ws.id,
            )
            open_account(user)
            flash(f'{ws.name} workspace\'ine katıldınız!', 'success')
            return redirect(url_for('merge'))

    return render_template('register.html')


@app.route('/logout')
@login_required
def logout():
    note(current_user, 'giris', 'Çıkış yaptı')
    end_session()
    logout_user()
    return redirect(url_for('login'))


@app.route('/')
@login_required
def index():
    # The side that was open last, Plan or Hub, opens again.
    return redirect(url_for('hub.home' if last_side() == 'hub' else 'merge'))
