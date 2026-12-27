"""Signing in and out, opening an account, and the page that opens first."""

from datetime import datetime

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from werkzeug.security import generate_password_hash

from core import app
from database import db
from hub import last_side
from models import User, Workspace
from security import password_fits, password_problem, right_attempt, wait_minutes, wrong_attempt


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
        wait = wait_minutes(username)
        if wait:
            flash(f'Çok fazla yanlış deneme. {wait} dakika sonra tekrar dene.', 'error')
            return render_template('login.html'), 429
        user = User.query.filter_by(username=username).first()
        if not password_fits(user, password):
            wrong_attempt(username)
            flash('Kullanıcı adı veya şifre hatalı.', 'error')
            return render_template('login.html')
        right_attempt(username)
        if username == password:
            flash('Şifren kullanıcı adınla aynı. Sol alttaki Kişisel ayarlar’dan değiştir.', 'error')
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
        problem = password_problem(password, username)
        if problem:
            flash(problem, 'error')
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
            user = User(
                username=username,
                password=generate_password_hash(password),
                display_name=display_name,
                email=email,
                role='admin',
                workspace_id=ws.id,
            )
            db.session.add(user)
            db.session.commit()
            flash(f'Workspace oluşturuldu! Kodunuz: {ws.code}', 'success')
            login_user(user, remember=True)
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


@app.route('/')
@login_required
def index():
    # The side that was open last, Plan or Hub, opens again.
    return redirect(url_for('hub.home' if last_side() == 'hub' else 'merge'))
