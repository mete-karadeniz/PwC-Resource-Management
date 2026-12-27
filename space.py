"""A Hub group that works like the plan opens the plan's own pages under /g/<group id>/, on its own bookings. A scenario
does so under /s/<id>/.

The address decides which bookings a request works with: 0 is the plan, a positive number a Hub group, a negative one a
scenario. Every row of a spaced table remembers its space, and the listener below adds the matching filter to every
query, so the pages need no copies.
"""

import re

from flask import has_request_context, request
from sqlalchemy import event
from sqlalchemy.orm import with_loader_criteria

PREFIX = re.compile(r'/([gs])/([1-9]\d{0,8})(?=/|$)')
OTHER_UNIT = 'Diğer'


class SpacePrefix:
    """Moves /g/<id> or /s/<id> from the path to the script name, so routes stay the same and url_for keeps the
    prefix."""

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        path = environ.get('PATH_INFO', '')
        if match := PREFIX.match(path):
            environ['rp.space'] = int(match[2]) * (1 if match[1] == 'g' else -1)
            environ['SCRIPT_NAME'] = environ.get('SCRIPT_NAME', '') + match[0]
            environ['PATH_INFO'] = path[match.end() :] or '/'
        return self.wsgi_app(environ, start_response)


def space_id():
    return request.environ.get('rp.space', 0) if has_request_context() else 0


def group_space():
    """The open Hub group, or 0. A scenario keeps its own bookings but has the people, engagements and units of the
    plan."""
    return max(0, space_id())


class inside_space:
    """Runs a block of a plan page on the bookings of another space, such as a scenario."""

    def __init__(self, space):
        self.space = space

    def __enter__(self):
        self.kept = {key: request.environ.pop(key) for key in ('rp.space', 'rp.subs') if key in request.environ}
        request.environ['rp.space'] = self.space

    def __exit__(self, *_):
        for key in ('rp.space', 'rp.subs'):
            request.environ.pop(key, None)
        request.environ.update(self.kept)


def space_role():
    """The role of this account inside the open group; None on the plan, where the account's own role counts."""
    return request.environ.get('rp.role') if has_request_context() else None


class outside_space:
    """Runs a block of a group's page with the plan's people and engagements, for choosing new ones."""

    KEYS = ('rp.space', 'rp.role', 'rp.subs')

    def __enter__(self):
        self.kept = {key: request.environ.pop(key) for key in self.KEYS if key in request.environ}

    def __exit__(self, *_):
        request.environ.update(self.kept)


def space_subs():
    """Subhubs take the place of units inside a group: names per person and engagement. None if the group has no
    subhubs."""
    gid = group_space()
    if not gid:
        return None
    if 'rp.subs' not in request.environ:
        from models import HubEngagement, HubSub

        subs, people, jobs = HubSub.query.filter_by(group_id=gid).order_by(HubSub.position, HubSub.id).all(), {}, {}
        for sub in subs:
            for row in sub.people:
                people.setdefault(row.person_id, []).append(sub.name)
            for row in sub.engagements:
                jobs.setdefault(row.engagement_id, []).append(sub.name)
        # An engagement without a subhub must not disappear from the pages.
        loose = [
            row.engagement_id for row in HubEngagement.query.filter_by(group_id=gid) if row.engagement_id not in jobs
        ]
        jobs.update({eid: [OTHER_UNIT] for eid in loose})
        request.environ['rp.subs'] = (
            dict(subs=subs, people=people, engagements=jobs, loose=bool(loose)) if subs else None
        )
    return request.environ['rp.subs']


def watch(db):
    """Adds the space filter to every SELECT. Use execution_options(every_space=True) to see all spaces."""
    from models import Booking, BookingAudit, Engagement, HubEngagement, HubMember, Person, StaffingDemand

    @event.listens_for(db.session, 'do_orm_execute')
    def stay_in_space(state):
        if (
            not state.is_select
            or state.is_column_load
            or not has_request_context()
            or state.execution_options.get('every_space')
        ):
            return
        gid = space_id()
        rules = [
            with_loader_criteria(model, model.space_id == gid, include_aliases=True, propagate_to_loaders=False)
            for model in (Booking, StaffingDemand, BookingAudit)
        ]
        # Links such as the leader of an engagement may point outside the group; lists and searches may not.
        if gid > 0 and not state.is_relationship_load:
            for model, link, column in (
                (Person, HubMember, HubMember.person_id),
                (Engagement, HubEngagement, HubEngagement.engagement_id),
            ):
                rules.append(
                    with_loader_criteria(
                        model,
                        model.id.in_(db.select(column).where(link.group_id == gid)),
                        include_aliases=True,
                        propagate_to_loaders=False,
                    )
                )
        state.statement = state.statement.options(*rules)
