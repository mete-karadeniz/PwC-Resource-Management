"""Otomatik taslak plan: gives waiting requests to people inside a scenario. Nothing reaches the plan until the scenario
is applied."""

from datetime import timedelta

from access import get_ws_weeks
from bookings import (
    booking_at,
    booking_state,
    demand_fill,
    fitting_hours,
    rank_people,
    remember_booking_change,
    state_key,
)
from capacity import Capacity
from database import db
from models import Booking, ScenarioDemand
from scenarios import MAX_DEMANDS, pending_demands
from space import inside_space


def fill_scenario(scenario):
    """Most difficult first: a request with few people who could do it is served before one that anybody could take."""
    plan, fill = set(get_ws_weeks()), demand_fill()
    open_ = [(d, d.people_count - fill.get(d.id, 0)) for d in pending_demands() if fill.get(d.id, 0) < d.people_count]
    if not open_:
        raise ValueError('Kişi bekleyen talep yok.')
    if len(open_) > MAX_DEMANDS:
        raise ValueError(
            f'{len(open_)} talep bekliyor; bir taslakta en fazla {MAX_DEMANDS} talep dağıtılır. Önce bir kısmını sonuçlandır.'
        )
    spans = {
        d.id: [
            w
            for w in (d.first_week + timedelta(weeks=i) for i in range((d.last_week - d.first_week).days // 7 + 1))
            if w in plan
        ]
        for d, _ in open_
    }
    before = {}
    with inside_space(-scenario.id):
        ranked = {
            d.id: rank_people(spans[d.id], d.hours, d.title, '', d.engagement_id) if spans[d.id] else []
            for d, _ in open_
        }
        fits = lambda d: sum(r['fit'] == len(spans[d.id]) and not r['assigned'] for r in ranked[d.id])
        # Hours given out so far, so that the lists above stay right without asking the database for every person again.
        given = {}
        for demand, seats in sorted(
            open_, key=lambda item: (fits(item[0]) / item[1], item[0].first_week, -item[0].hours, item[0].id)
        ):
            weeks = spans[demand.id]
            caps = Capacity(weeks)
            need = {w: fitting_hours(caps, w, demand.hours) for w in weeks}
            taken = 0
            for row in ranked[demand.id]:
                pid = row['person'].id
                if taken == seats:
                    break
                if (
                    row['assigned']
                    or (pid, demand.engagement_id) in given
                    or any(s['free'] - given.get((pid, s['week']), 0) + 0.001 < need[s['week']] for s in row['slots'])
                ):
                    continue
                for w in weeks:
                    booking = booking_at(pid, demand.engagement_id, w)
                    before[state_key(pid, demand.engagement_id, w)] = booking_state(booking)
                    if booking is None:
                        booking = Booking(person_id=pid, engagement_id=demand.engagement_id, week_start=w)
                        db.session.add(booking)
                    booking.hours, booking.booking_type, booking.note = need[w], demand.booking_type, demand.note
                    given[(pid, w)] = given.get((pid, w), 0) + need[w]
                given[(pid, demand.engagement_id)] = 0
                taken += 1
                db.session.add(
                    ScenarioDemand(
                        scenario_id=scenario.id,
                        demand_id=demand.id,
                        person_id=pid,
                        text=' · '.join(row['reasons']) or 'Dönemin her haftasında yeri var',
                    )
                )
            if taken < seats:
                best = max(
                    (
                        sum(
                            s['free'] - given.get((r['person'].id, s['week']), 0) + 0.001 >= need[s['week']]
                            for s in r['slots']
                        )
                        for r in ranked[demand.id]
                        if not r['assigned'] and (r['person'].id, demand.engagement_id) not in given
                    ),
                    default=0,
                )
                why = (
                    'Dönem planlama aralığının dışında'
                    if not weeks
                    else 'Bu unvanda aktif kişi yok'
                    if not ranked[demand.id]
                    else f'Her haftaya sığan kimse yok; en iyisi {best}/{len(weeks)} hafta'
                )
                db.session.add(
                    ScenarioDemand(
                        scenario_id=scenario.id, demand_id=demand.id, person_id=None, missing=seats - taken, text=why
                    )
                )
        remember_booking_change(before)
