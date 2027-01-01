"""All workspaces at once, for the person who runs the server: what is in them, and deleting one with everything in it.

Only the terminal commands use this (commands.py). No page does: an admin never sees another workspace."""

from sqlalchemy import func, or_, select, text

from database import db
from models import Booking, Engagement, Person, User, Workspace
from notice import NoticeSeen


def rows_of(table, wid):
    """The condition for the rows of a table that belong to the workspace, or None for a table that has none. It follows
    the links between the tables, so a new table is found by itself."""
    if table is Workspace.__table__:
        return table.c.id == wid
    if 'workspace_id' in table.c:
        return table.c.workspace_id == wid
    if table is NoticeSeen.__table__:  # Not linked, as it only notes the number of the account.
        return table.c.user_id.in_(select(User.id).where(User.workspace_id == wid))
    owners = []
    for column in table.c:
        for key in column.foreign_keys:
            inside = rows_of(key.column.table, wid)
            if inside is not None:
                owners.append(column.in_(select(key.column).where(inside)))
    return or_(*owners) if owners else None


def summaries():
    count = lambda model: dict(
        db.session.query(model.workspace_id, func.count()).group_by(model.workspace_id).all()
    )
    users, people, jobs = count(User), count(Person), count(Engagement)
    bookings = dict(
        db.session.query(Person.workspace_id, func.count())
        .join(Booking, Booking.person_id == Person.id)
        .group_by(Person.workspace_id)
        .all()
    )
    seen = dict(db.session.query(User.workspace_id, func.max(User.last_login)).group_by(User.workspace_id).all())
    admins = {}
    for user in User.query.filter_by(role='admin').order_by(User.id):
        admins.setdefault(user.workspace_id, []).append(user)
    return [
        dict(
            id=ws.id,
            name=ws.name,
            created=ws.created_at,
            last_login=seen.get(ws.id),
            admins=admins.get(ws.id, []),
            users=users.get(ws.id, 0),
            people=people.get(ws.id, 0),
            engagements=jobs.get(ws.id, 0),
            bookings=bookings.get(ws.id, 0),
        )
        for ws in Workspace.query.order_by(Workspace.id)
    ]


def delete_workspace(wid):
    """Deletes the workspace, its accounts and everything in it. Returns how many rows that were."""
    if db.engine.dialect.name == 'sqlite':
        db.session.execute(text('PRAGMA secure_delete = ON'))  # Overwrites the data in the file as well.
    count = 0
    # Rows that point to others go first. NoticeSeen points to accounts without a link the order could know of.
    order = sorted(reversed(db.metadata.sorted_tables), key=lambda table: table is not NoticeSeen.__table__)
    for table in order:
        condition = rows_of(table, wid)
        if condition is not None:
            count += db.session.execute(table.delete().where(condition)).rowcount
    db.session.commit()
    return count
