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
from testdata import add_test_data, remove_test_data
from workspaces import delete_workspace, summaries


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


def workspace_lines(ws):
    day = lambda moment: moment.strftime('%d.%m.%Y') if moment else '-'
    admins = ', '.join(f'{u.username} ({u.display_name}{", " + u.email if u.email else ""})' for u in ws['admins'])
    return [
        f'[{ws["id"]}] {ws["name"]}',
        f'    Açılış {day(ws["created"])}, son giriş {day(ws["last_login"])}',
        f'    {ws["users"]} hesap, {ws["people"]} kişi, {ws["engagements"]} engagement, {ws["bookings"]} booking',
        f'    Admin: {admins or "-"}',
    ]


@app.cli.command('workspaces')
def list_workspaces():
    """Bütün workspace'leri, adminlerini ve doluluklarını listeler."""
    init_planner_schema()
    found = summaries()
    for ws in found:
        click.echo('\n'.join(workspace_lines(ws)) + '\n')
    click.echo(f'Toplam {len(found)} workspace.')


@app.cli.command('delete-workspace')
@click.argument('number', type=int)
def remove_workspace(number):
    """Bir workspace'i, hesaplarını ve içindeki her şeyi kalıcı olarak siler. Numarası 'workspaces' listesindedir."""
    init_planner_schema()
    found = {ws['id']: ws for ws in summaries()}
    if number not in found:
        raise click.ClickException('Böyle bir workspace yok. Numaralar için: flask --app app workspaces')
    if len(found) == 1:
        raise click.ClickException('Son workspace silinemez.')
    ws = found[number]
    click.echo('\n'.join(workspace_lines(ws)))
    click.echo('Bu workspace ve içindeki her şey silinecek. Geri dönüş yalnızca yedekle olur.')
    if click.prompt('Onaylamak için workspace adını yaz', default='', show_default=False).strip() != ws['name'].strip():
        raise click.ClickException('Ad uyuşmadı, hiçbir şey silinmedi.')
    path = database_file(app)
    if path is not None:
        click.echo('Silmeden önce yedek alındı: yedekler/' + back_up(path, again=True))
    click.echo(f'Silindi: {delete_workspace(number)} kayıt.')


@app.cli.command('test-data')
@click.argument('number', type=int)
@click.option('--people', default=1000, type=click.IntRange(1, 5000), show_default=True)
@click.option('--engagements', default=1000, type=click.IntRange(1, 5000), show_default=True)
@click.option('--remove', is_flag=True, help='Yalnızca uydurma kayıtları siler.')
def test_data(number, people, engagements, remove):
    """Bir workspace'e uydurma kişi, engagement ve booking ekler ya da onları geri siler. Önce yedek alır."""
    init_planner_schema()
    ws = db.session.get(Workspace, number)
    if ws is None:
        raise click.ClickException('Böyle bir workspace yok. Numaralar için: flask --app app workspaces')
    path = database_file(app)
    if path is not None:
        click.echo('Yedek alındı: yedekler/' + back_up(path, again=True))
    if remove:
        gone = remove_test_data(number)
        click.echo(f'{ws.name}: {gone[0]} uydurma kişi ve {gone[1]} uydurma engagement silindi.')
        return
    try:
        made = add_test_data(number, people, engagements)
    except ValueError as exc:
        raise click.ClickException(str(exc))
    click.echo(f'{ws.name}: {made[0]} kişi, {made[1]} engagement ve {made[2]} booking eklendi.')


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
