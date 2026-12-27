"""Commands for the terminal: flask --app app backup, reset-password and import-leave."""

import csv

import click
from werkzeug.security import generate_password_hash

from backup import back_up, database_file
from capacity import read_leave_file, replace_leave
from core import app
from database import db
from models import User, Workspace
from schema import init_planner_schema
from security import password_problem


@app.cli.command('backup')
def backup_command():
    """Veritabanının bugünkü yedeğini şimdi alır."""
    path = database_file(app)
    if path is None:
        raise click.ClickException('Bu komut yalnızca SQLite içindir.')
    click.echo('Yedek alındı: yedekler/' + back_up(path, again=True))


@app.cli.command('reset-password')
@click.argument('username')
@click.password_option('--password', prompt='Yeni şifre', confirmation_prompt='Yeni şifre (tekrar)')
def reset_password(username, password):
    """Şifresini unutan bir hesaba yeni şifre verir."""
    user, problem = User.query.filter_by(username=username).first(), password_problem(password, username)
    if user is None or problem:
        raise click.ClickException(problem or 'Böyle bir hesap yok.')
    user.password = generate_password_hash(password)
    db.session.commit()
    click.echo('Şifre değişti. Hesabın açık oturumları kapandı.')


@app.cli.command('import-leave')
@click.argument('path')
@click.option('--workspace', type=int, help='Yalnızca birden fazla çalışma alanı varsa gerekir.')
def import_leave(path, workspace):
    """Workday izinlerini bir CSV dosyasından alır (Person;Start;End;Hours). Kayıtlı bütün izinlerin yerine geçer."""
    init_planner_schema()
    ids = [wid for (wid,) in db.session.query(Workspace.id)]
    if workspace is None and len(ids) == 1:
        workspace = ids[0]
    if workspace not in ids:
        raise click.ClickException('--workspace ile çalışma alanını seç: ' + ', '.join(map(str, ids)))
    try:
        count, unknown = replace_leave(workspace, read_leave_file(path))
    except (OSError, ValueError, csv.Error) as exc:
        db.session.rollback()
        raise click.ClickException(str(exc))
    db.session.commit()
    click.echo(f'{count} izin günü kaydedildi.' + (f' Bulunamayan kişi: {len(unknown)}.' if unknown else ''))
