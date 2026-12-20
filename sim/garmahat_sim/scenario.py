"""OPS-3: the cold-night scenario, generated deterministically from a seed.

Exactly 40 citizen donations, 60 street reports (15 of them repeats of an earlier one), 8 food lots,
12 needs, 4 collection points and 6 vans over 3 hours, 22:30 to 01:30 IST so the night crosses
midnight. Sites, orgs and vans are the contract fixtures (all fictional). Request bodies match
``garmahat_contracts.api``. Times are minutes from the start (``t``) so the replay can compress them.
"""

from __future__ import annotations

import json
import math
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from garmahat_contracts import fixtures
from pydantic import BaseModel, Field

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "scenario_cold_night.json"
START = datetime(2026, 12, 19, 17, 0, tzinfo=UTC)  # 22:30 IST
DURATION_MIN = 180
COUNTS = {"donations": 40, "reports": 60, "food_lots": 8, "needs": 12, "collection_points": 4, "vans": 6}
KIT = {"blankets": 25, "meals": 25}  # outreach vans load up before the night (fixtures carry 10)


class Donation(BaseModel):
    key: str
    t: int
    item_type: Literal["blanket", "jacket", "sweater"]
    size: Literal["adult", "child"]
    quantity: int = Field(ge=1)
    drop_site_id: str
    scan_after: int  # minutes from donation to scan-in at the collection point


class NeedSpec(BaseModel):
    key: str
    t: int
    site_id: str
    type: Literal["items", "meals"]
    items: list[dict[str, Any]] | None = None
    meals: int | None = None
    deadline_after: int  # minutes
    urgency: int = Field(ge=1, le=3)


class Report(BaseModel):
    key: str
    t: int
    lat: float
    lng: float
    repeat_of: str | None = None  # scenario truth: same person as an earlier report
    photo: str  # file in garmahat_sim/photos/; a repeat sends its original's photo


class FoodSpec(BaseModel):
    key: str
    t: int
    lat: float
    lng: float
    dishes: list[str]
    portions: int
    veg: bool
    cooked_before: int  # minutes before it is offered
    storage: Literal["hot_held", "room_temp", "chilled"]
    expect: Literal["offered", "too_late"]


class Odds(BaseModel):
    accept: float = 0.7
    decline: float = 0.2
    ignore: float = 0.1
    outcome: dict[str, float] = Field(
        default_factory=lambda: {"declined_helped": 0.5, "accepted_shelter": 0.3, "not_found": 0.15, "medical": 0.05}
    )


class Scenario(BaseModel):
    seed: int
    start: datetime
    duration_min: int
    collection_points: list[str]
    vans: list[str]
    kit: dict[str, int]
    donations: list[Donation]
    needs: list[NeedSpec]
    reports: list[Report]
    food: list[FoodSpec]
    double_claim_at: int
    need_change_at: int
    odds: Odds

    def counts(self) -> dict[str, int]:
        return {
            "donations": len(self.donations),
            "reports": len(self.reports),
            "food_lots": len(self.food),
            "needs": len(self.needs),
            "collection_points": len(self.collection_points),
            "vans": len(self.vans),
        }


# AI-generated street scenes (from services/ai/eval/golden/dedup): one adult each, no faces, no child-size
# bundles (a child alert would go to the team on every replay). Few photos: each costs AI calls to record.
PHOTOS = (
    "street_shutter.jpg",
    "street_temple_wall.jpg",
    "street_footbridge.jpg",
    "street_metro_pillar.jpg",
    "street_bench_no_blanket.jpg",
)
PHOTO_DIR = Path(__file__).resolve().parent / "photos"
# Two different people must never share a photo near each other, or dedup could merge them. The merge window
# is 150 m and 45 minutes of REAL time, and at demo speed (20x) the whole 3-hour night takes about 9 real
# minutes, so time never separates two reports: only distance does (#24). 300 m keeps a margin.
PHOTO_APART_M = 300


def metres(a_lat: float, a_lng: float, b_lat: float, b_lng: float) -> float:
    dy = (a_lat - b_lat) * 111_320
    dx = (a_lng - b_lng) * 111_320 * math.cos(math.radians((a_lat + b_lat) / 2))
    return math.hypot(dx, dy)


def assign_photos(reports: list[Report]) -> list[Report]:
    """One photo per person (a first report and its repeats), round-robin, skipping any photo already given
    to a different person with a report within PHOTO_APART_M of any of this person's reports. Repeats can be
    120 m from the original, so every report of both people counts. Uses no random numbers."""
    people: dict[str, list[Report]] = {}
    for r in reports:
        people.setdefault(r.repeat_of or r.key, []).append(r)
    chosen: dict[str, str] = {}
    for i, (person, own) in enumerate(people.items()):
        near = {
            chosen[other]
            for other in chosen
            if any(metres(a.lat, a.lng, b.lat, b.lng) <= PHOTO_APART_M for a in own for b in people[other])
        }
        free = [PHOTOS[(i + step) % len(PHOTOS)] for step in range(len(PHOTOS))]
        name = next((p for p in free if p not in near), None)
        if name is None:
            raise ValueError(f"no photo free near {person}: add photos or spread the reports")
        chosen[person] = name
    return [r.model_copy(update={"photo": chosen[r.repeat_of or r.key]}) for r in reports]


def _near(rng: random.Random, lat: float, lng: float, max_m: float) -> tuple[float, float]:
    d, bearing = rng.uniform(5, max_m), rng.uniform(0, 2 * math.pi)
    return (
        round(lat + d * math.cos(bearing) / 111_320, 6),
        round(lng + d * math.sin(bearing) / (111_320 * math.cos(math.radians(lat))), 6),
    )


SIZES = {
    # donations, needs (items + meals), reports (distinct + repeats), food lots, minutes, hard parts at
    "full": {"donations": 40, "item_needs": 8, "meal_needs": 4, "distinct": 45, "repeats": 15, "food": 8,
             "minutes": DURATION_MIN, "double_claim_at": 25, "need_change_at": 70},
    "mini": {"donations": 8, "item_needs": 3, "meal_needs": 1, "distinct": 4, "repeats": 0, "food": 2,
             "minutes": 40, "double_claim_at": 12, "need_change_at": 16},
}  # fmt: skip
DEMAND_MARGIN = 1.25  # needs ask for a bit more than is given, so every donated item has a home


def generate(seed: int = 42, size: str = "full") -> Scenario:
    """``full`` is the plan's night; ``mini`` is a 40-minute slice for CI, consistent by construction.

    Needs are derived from the supply: for each donated item type and size the item needs together ask
    for about 125% of it, and meal needs ask for about 110% of the food that can be offered, with
    deadlines past the end of the night. Every donated item can then end ``delivered`` (an item still
    on a shelf counts as unresolved), and leftover demand is fine (a need is not an unresolved item).
    """
    z = SIZES[size]
    rng = random.Random(seed)
    sites = fixtures.load_raw("sites.json")
    cps = [s["site_id"] for s in sites if s["kind"] == "collection_point"]
    shelters = [s["site_id"] for s in sites if s["kind"] in ("shelter", "outreach_point")]
    vans = [v["volunteer_id"] for v in fixtures.load_raw("volunteers.json")]
    minutes = z["minutes"]
    late_t = max(1, minutes * 2 // 3)  # inputs stop with a third of the night left for deliveries

    n = z["donations"]
    kinds = (["blanket/adult"] * 7 + ["blanket/child", "jacket/child", "sweater/adult"]) * (n // 10 + 1)
    kinds = kinds[:n]
    rng.shuffle(kinds)
    donations = []
    for i, kind in enumerate(kinds):
        item_type, size_ = kind.split("/")
        donations.append(
            Donation(
                key=f"don_{i + 1:02d}",
                t=rng.randint(0, max(0, late_t - 30)),
                item_type=item_type,
                size=size_,
                quantity=1,  # one item per donation: core cannot split a multi-unit code across tasks
                drop_site_id=rng.choice(cps),
                scan_after=rng.randint(5, 25),
            )
        )
    donations.sort(key=lambda d: d.t)

    supply: dict[tuple[str, str], int] = {}
    for d in donations:
        supply[(d.item_type, d.size)] = supply.get((d.item_type, d.size), 0) + d.quantity
    lines: list[list[dict[str, Any]]] = [[] for _ in range(z["item_needs"])]
    for j, ((item_type, size_), total) in enumerate(sorted(supply.items())):
        demand = math.ceil(total * DEMAND_MARGIN)
        share = [demand // len(lines) + (1 if k < demand % len(lines) else 0) for k in range(len(lines))]
        for k, qty in enumerate(share):
            if qty:
                lines[(k + j) % len(lines)].append({"item_type": item_type, "size": size_, "qty": qty})

    dishes = [["dal makhani", "roti"], ["paneer butter masala", "rice"], ["chole", "puri"], ["veg biryani"],
              ["rajma", "rice"], ["kadhi", "rice"], ["mixed veg", "roti"], ["chicken curry", "rice"]]  # fmt: skip
    food = []
    for i in range(z["food"]):
        late = i == z["food"] - 1  # cooked 95 min ago at room temperature: cannot arrive safely
        food.append(
            FoodSpec(
                key=f"food_{i + 1:02d}",
                t=rng.randint(min(5, late_t), late_t),
                lat=round(rng.uniform(28.54, 28.60), 6),
                lng=round(rng.uniform(77.20, 77.26), 6),
                dishes=dishes[i] if not late else dishes[-1],
                portions=rng.choice([40, 60, 80]),
                veg="chicken" not in (dishes[i] if not late else dishes[-1])[0],
                cooked_before=95 if late else rng.randint(20, 50),
                storage="room_temp" if late else "hot_held",
                expect="too_late" if late else "offered",
            )
        )
    food.sort(key=lambda f: f.t)
    meal_demand = math.ceil(sum(f.portions for f in food if f.expect == "offered") * 1.1 / z["meal_needs"])

    needs = [
        NeedSpec(
            key=f"need_{i + 1:02d}",
            t=0,
            site_id=shelters[i % len(shelters)],
            type="items",
            items=lines[i] or [{"item_type": "blanket", "size": "adult", "qty": 2}],
            deadline_after=minutes + 300,
            urgency=rng.choice([1, 2, 3]),
        )
        for i in range(z["item_needs"])
    ] + [
        NeedSpec(
            key=f"need_{z['item_needs'] + i + 1:02d}",
            t=0,
            site_id=shelters[(z["item_needs"] + i) % len(shelters)],
            type="meals",
            meals=meal_demand,
            deadline_after=minutes + 300,
            urgency=rng.choice([1, 2, 3]),
        )
        for i in range(z["meal_needs"])
    ]

    reports: list[Report] = []
    for i in range(z["distinct"]):
        lat, lng = round(rng.uniform(28.53, 28.62), 6), round(rng.uniform(77.19, 77.26), 6)
        t = rng.randint(min(5, late_t), late_t)
        reports.append(Report(key=f"rep_{i + 1:02d}", t=t, lat=lat, lng=lng, photo=""))
    for j, orig in enumerate(rng.sample(reports, z["repeats"])):
        lat, lng = _near(rng, orig.lat, orig.lng, 120)
        t = min(orig.t + rng.randint(2, 30), late_t)
        reports.append(Report(key=f"rep_{z['distinct'] + j + 1:02d}", t=t, lat=lat, lng=lng, repeat_of=orig.key,
                              photo=""))  # fmt: skip
    reports = assign_photos(reports)  # after the repeats exist: their positions count too
    reports.sort(key=lambda r: r.t)

    return Scenario(
        seed=seed,
        start=START,
        duration_min=minutes,
        collection_points=cps,
        vans=vans,
        kit=KIT,
        donations=donations,
        needs=needs,
        reports=reports,
        food=food,
        double_claim_at=z["double_claim_at"],
        need_change_at=z["need_change_at"],
        odds=Odds(),
    )


def load(path: Path = SCENARIO_PATH) -> Scenario:
    return Scenario.model_validate_json(path.read_text("utf-8"))


def write(scenario: Scenario, path: Path = SCENARIO_PATH) -> None:
    path.write_text(json.dumps(scenario.model_dump(mode="json"), indent=1, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    write(generate())
    print(f"wrote {SCENARIO_PATH}")
