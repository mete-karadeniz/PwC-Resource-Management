"""The list of sign-ins and changes of accounts and settings, for admins."""

from datetime import timezone

from flask import redirect, render_template, request, url_for
from flask_login import current_user, login_required

from access import ws_id
from activity import KEPT_DAYS, KINDS, Activity
from core import app
from models import User


@app.get('/history/accounts')
@login_required
def activity_page():
    if not current_user.is_admin():
        return redirect(url_for('booking_history') if current_user.can_edit_plan() else url_for('merge'))
    kind, user = request.args.get('kind', ''), request.args.get('user', type=int)
    page, size = max(1, min(request.args.get('page', 1, type=int), 100000)), 50
    query = Activity.query.filter_by(workspace_id=ws_id())
    if kind in KINDS:
        query = query.filter_by(kind=kind)
    if user:
        query = query.filter(Activity.user_id == user)
    rows = query.order_by(Activity.id.desc()).offset((page - 1) * size).limit(size + 1).all()
    return render_template(
        'activity.html',
        entries=[(row, row.at.replace(tzinfo=timezone.utc).astimezone()) for row in rows[:size]],
        more=len(rows) > size,
        page=page,
        kinds=KINDS,
        kind=kind,
        user=user,
        users=User.query.filter_by(workspace_id=ws_id()).order_by(User.display_name).all(),
        kept_days=KEPT_DAYS,
        keep={key: value for key, value in request.args.items() if key != 'page' and value},
    )
