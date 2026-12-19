"""The matcher: pure functions, no AWS, no randomness. Same inputs, same plan; ties break by id.

Every allocation explains itself in words a coordinator can check.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from garmahat_contracts.enums import ItemType, NeedType, Risk, SiteKind, Size, TaskKind
from garmahat_contracts.models import FoodLot, Need, Site, StockLine, Task, Volunteer
from garmahat_contracts.rules import IST, STALE_NEED_FRESH_HOURS, STALE_NEED_OLD_HOURS

from . import food, geo, needs
from .db import stock_line_key
from .geo import Point

Eta = Callable[[Point, Point], float]
"""Minutes between two points. Callers pass a lookup over a route matrix; the default estimates."""

SPLIT_PENALTY = 10.0  # minutes: one van from a little further beats two vans
AGEING_PENALTY = 5.0
URGENCY_BONUS = 10.0


@dataclass(frozen=True)
class Allocation:
    need_id: str
    qty: int
    eta_minutes: float
    explanation: str
    source_id: str
    """Site id for items, offer id for meals."""
    item_type: ItemType | None = None
    size: Size | None = None


# --------------------------------------------------------------------------- need freshness
def age_hours(need: Need, now: datetime) -> float:
    return max(0.0, (now - need.updated_at).total_seconds() / 3600)


def is_stale(need: Need, now: datetime) -> bool:
    return age_hours(need, now) > STALE_NEED_OLD_HOURS


def age_words(need: Need, now: datetime) -> str:
    hours = age_hours(need, now)
    ago = f"{round(hours * 60)} min ago" if hours < 2 else f"{hours:.0f} h ago"
    if hours < STALE_NEED_FRESH_HOURS:
        return f"need updated {ago} (fresh)"
    return f"need updated {ago} ({'stale' if is_stale(need, now) else 'ageing'})"


def need_order(need: Need, now: datetime) -> tuple[bool, int, datetime, str]:
    """Who gets scarce stock first: fresh before stale, then urgency, then deadline."""
    return (is_stale(need, now), -need.urgency, need.deadline, need.need_id)


def words(qty: int, item_type: ItemType, size: Size) -> str:
    noun = {"cap_socks": "cap and socks sets"}.get(item_type.value, f"{item_type.value}s")
    return f"{qty} {size.value} {noun}"


# --------------------------------------------------------------------------- items
def match_items(
    need: Need,
    stock: Sequence[StockLine],
    sites: Sequence[Site],
    *,
    now: datetime | None = None,
    eta: Eta = geo.estimate_minutes,
    want: Mapping[str, int] | None = None,
    max_load: int = 120,
) -> list[Allocation]:
    """Nearest collection points holding the right item **and size**; splits only when one can't cover it.

    ``want`` is what is still uncovered per line (defaults to the whole need);
    ``max_load`` is the most one volunteer can carry.
    """
    if need.type is not NeedType.items:
        return []
    now = now or need.updated_at
    want = needs.wanted(need) if want is None else want
    by_id = {s.site_id: s for s in sites}
    target = by_id.get(need.site_id or "")
    target_name = target.name if target else "the drop point"
    plan: list[Allocation] = []
    for line, wanted_qty in sorted(want.items()):
        left = wanted_qty
        sources = [
            (eta(geo.point(by_id[s.site_id]), geo.point(need)), s)
            for s in stock
            if stock_line_key(s.item_type, s.size) == line
            and s.available > 0
            and s.site_id != need.site_id
            and s.site_id in by_id
            and by_id[s.site_id].kind is not SiteKind.shelter  # never take blankets from a shelter
        ]
        sources.sort(key=lambda x: (x[0] + (0 if x[1].available >= wanted_qty else SPLIT_PENALTY), x[1].site_id))
        for minutes, source in sources:
            on_shelf = source.available
            while left > 0 and on_shelf > 0:
                qty = min(left, on_shelf, max_load)
                plan.append(
                    Allocation(
                        need_id=need.need_id,
                        qty=qty,
                        eta_minutes=minutes,
                        source_id=source.site_id,
                        item_type=source.item_type,
                        size=source.size,
                        explanation=(
                            f"Chose {by_id[source.site_id].name}: "
                            f"{words(source.available, source.item_type, source.size)} available, "
                            f"{minutes:.0f} min to {target_name}, which needs {wanted_qty}; {age_words(need, now)}."
                        ),
                    )
                )
                left -= qty
                on_shelf -= qty
    return plan


# --------------------------------------------------------------------------- meals
def match_meals(
    lot: FoodLot,
    open_needs: Sequence[Need],
    now: datetime,
    *,
    eta: Eta = geo.estimate_minutes,
    want: Mapping[str, int] | None = None,
    names: Mapping[str, str] | None = None,
    pickup_minutes: float = 0.0,
    max_load: int = 120,
) -> list[Allocation]:
    """Split a lot over meal needs it can reach 30 min before safe-until. Never oversends.

    ``want`` maps need id to meals still uncovered; ``pickup_minutes`` is how
    long the nearest van takes to reach the kitchen.
    """
    left = lot.portions - lot.portions_allocated
    ranked: list[tuple[bool, float, str, float, int, Need]] = []
    for need in open_needs:
        if need.type is not NeedType.meals:
            continue
        missing = needs.wanted(need).get(needs.MEALS, 0) if want is None else want.get(need.need_id, 0)
        minutes = eta(geo.point(lot), geo.point(need))
        if missing <= 0 or food.is_too_late(lot.safe_until, pickup_minutes + minutes, now):
            continue
        score = minutes - URGENCY_BONUS * need.urgency
        if age_hours(need, now) >= STALE_NEED_FRESH_HOURS:
            score += AGEING_PENALTY
        ranked.append((is_stale(need, now), score, need.need_id, minutes, missing, need))
    ranked.sort(key=lambda r: r[:3])
    plan: list[Allocation] = []
    for _, _, _, minutes, missing, need in ranked:
        arrival = now + timedelta(minutes=pickup_minutes + minutes)
        spare = (lot.safe_until - arrival).total_seconds() / 60
        name = (names or {}).get(need.site_id or "", "the drop point")
        while missing > 0 and left > 0:
            qty = min(missing, left, max_load)
            plan.append(
                Allocation(
                    need_id=need.need_id,
                    qty=qty,
                    eta_minutes=minutes,
                    source_id=lot.offer_id,
                    explanation=(
                        f"Chose {name}: needs {missing} meals, {minutes:.0f} min away, arrives {spare:.0f} min before "
                        f"safe-until {lot.safe_until.astimezone(IST):%H:%M} IST; {age_words(need, now)}."
                    ),
                )
            )
            missing -= qty
            left -= qty
    return plan


# --------------------------------------------------------------------------- volunteers
def can_carry(task: Task, volunteer: Volunteer, fssai_orgs: Collection[str] | None = None) -> bool:
    """Hard rules: on shift, big enough, vetted for people, FSSAI-registered org for food."""
    if not volunteer.on_shift or volunteer.capacity < task.qty:
        return False
    if task.kind is TaskKind.outreach:
        return volunteer.vetted and volunteer.kit.blankets > 0 and volunteer.kit.meals > 0
    if task.kind is TaskKind.meals and fssai_orgs is not None:
        return volunteer.org_id in fssai_orgs
    return True


def pick_volunteer(
    task: Task,
    vols: Sequence[Volunteer],
    *,
    eta: Eta = geo.estimate_minutes,
    busy: Collection[str] = (),
    fssai_orgs: Collection[str] | None = None,
) -> list[Volunteer]:
    """Candidates in the order to ask them: free vans first, then nearest, then by id."""
    start = geo.point(task.drop if task.kind is TaskKind.outreach else task.pickup)
    ranked = [
        (v.volunteer_id in busy, eta(geo.point(v), start), v.volunteer_id, v)
        for v in vols
        if can_carry(task, v, fssai_orgs)
    ]
    return [r[3] for r in sorted(ranked, key=lambda r: r[:3])]


def explain_volunteer(task: Task, volunteer: Volunteer, minutes: float, risk: Risk | None = None) -> str:
    name = volunteer.display_name.split(" (")[0]
    if task.kind is TaskKind.outreach:
        kit = volunteer.kit
        text = f"Chose {name}: vetted, {minutes:.0f} min away, kit has {kit.blankets} blankets and {kit.meals} meals."
        return f"{text} Risk {risk.value}." if risk else text
    place = "the kitchen" if task.kind is TaskKind.meals else "pickup"
    return f"{name} is {minutes:.0f} min from {place}."
