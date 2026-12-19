"""AI-3 merging duplicate street reports.

find_duplicate(request) -> DedupResponse
  1. candidates: OPEN cases within 150 m and 45 min (hard limits: never merged outside them),
     read from the Cases table through its ``by_gh7`` index (the cell and its 8 neighbours);
  2. embed the blurred photo (embeddings.py: Gemini now, Titan later) and store it in S3 Vectors;
  3. embed the nearest candidates that have no vector yet. Core only calls dedup when a report has
     neighbours, so the first report of a person is never embedded at intake;
  4. compare with the candidates' vectors; merge / possible / none by provider thresholds.
Without vectors (provider off or failing) distance and time alone give "possible", never
"merge": a wrong merge hides a person, so precision beats recall.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from garmahat_contracts.ai import DedupRequest, DedupResponse
from garmahat_contracts.enums import CaseStatus, DedupVerdict
from garmahat_contracts.geo import geohash_encode, geohash_neighbors, haversine_m
from garmahat_contracts.rules import DEDUP_RADIUS_M, DEDUP_WINDOW_MINUTES

from .embeddings import Embedding, cosine, embed_image, index_name

WINDOW = timedelta(minutes=DEDUP_WINDOW_MINUTES)
MAX_BACKFILL = 3  # photos embedded for candidates per call, next to our own, inside the 6 s budget
CLOSED = {CaseStatus.closed.value, CaseStatus.merged.value}


@dataclass(frozen=True)
class CaseRef:
    case_id: str
    lat: float
    lng: float
    at: datetime
    blurred_key: str | None = None


class CaseSource(Protocol):
    def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]: ...


class VectorStore(Protocol):
    def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None: ...
    def get(self, index: str, keys: list[str]) -> dict[str, list[float]]: ...


def candidates(req: DedupRequest, source: CaseSource) -> list[tuple[CaseRef, float]]:
    """Open cases within the hard limits, nearest first, with their distance in metres."""
    out = []
    for c in source.open_cases_near(req.lat, req.lng, req.at - WINDOW):
        if c.case_id == req.case_id or abs(req.at - c.at) > WINDOW:
            continue
        d = haversine_m(req.lat, req.lng, c.lat, c.lng)
        if d <= DEDUP_RADIUS_M:
            out.append((c, d))
    return sorted(out, key=lambda x: x[1])


def _metadata(lat: float, lng: float, at: datetime) -> dict[str, Any]:
    return {"lat": lat, "lng": lng, "at": at.isoformat()}


def _candidate_vectors(
    near: list[CaseRef],
    vectors: VectorStore,
    embed: Any,
    load_image: Callable[[str], bytes] | None,
    pool: ThreadPoolExecutor,
) -> dict[str, list[float]]:
    """Vectors of the open neighbours; the nearest few without one are embedded now and stored."""
    if not near:
        return {}
    try:
        stored = vectors.get(index_name(), [c.case_id for c in near])
    except Exception:  # also "no such index" before the first photo ever
        stored = {}

    def backfill(case: CaseRef) -> list[float] | None:
        assert load_image is not None and case.blurred_key is not None
        try:
            emb: Embedding = embed(load_image(case.blurred_key))
        except Exception:
            return None
        with suppress(Exception):  # not stored: still good for this comparison
            vectors.put(emb, case.case_id, _metadata(case.lat, case.lng, case.at))
        return emb.vector

    if load_image is not None:
        missing = [c for c in near if c.case_id not in stored and c.blurred_key][:MAX_BACKFILL]
        for case, vector in zip(missing, pool.map(backfill, missing), strict=True):
            if vector is not None:
                stored[case.case_id] = vector
    return stored


def find_duplicate(
    req: DedupRequest,
    *,
    source: CaseSource,
    image: bytes | None,
    vectors: VectorStore | None,
    embed: Any = embed_image,
    load_image: Callable[[str], bytes] | None = None,
) -> DedupResponse:
    near = candidates(req, source)

    emb: Embedding | None = None
    stored: dict[str, list[float]] = {}
    if image is not None and vectors is not None:
        with ThreadPoolExecutor(max_workers=1 + MAX_BACKFILL) as pool:
            # Our photo and the neighbours' are embedded side by side: one after another would not fit in 6 s.
            own = pool.submit(embed, image)
            stored = _candidate_vectors([c for c, _ in near], vectors, embed, load_image, pool)
            try:
                emb = own.result()
                vectors.put(emb, req.case_id, _metadata(req.lat, req.lng, req.at))
            except Exception:  # vectors are an improvement, never a blocker
                emb = None

    if not near:
        return DedupResponse(match_case_id=None, similarity=0.0, verdict=DedupVerdict.none)

    nearest = near[0][0].case_id
    if emb is None or vectors is None:
        return DedupResponse(match_case_id=nearest, similarity=0.0, verdict=DedupVerdict.possible)

    scored = [(c, cosine(emb.vector, stored[c.case_id])) for c, _ in near if c.case_id in stored]
    if not scored:
        return DedupResponse(match_case_id=nearest, similarity=0.0, verdict=DedupVerdict.possible)
    best, sim = max(scored, key=lambda x: x[1])
    sim = min(1.0, max(0.0, sim))
    merge_at, possible_at = emb.thresholds
    if sim >= merge_at:
        verdict = DedupVerdict.merge
    elif sim >= possible_at:
        verdict = DedupVerdict.possible
    else:
        verdict = DedupVerdict.none
    return DedupResponse(
        match_case_id=best.case_id if verdict is not DedupVerdict.none else None,
        similarity=round(sim, 4),
        verdict=verdict,
    )


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value


class DynamoCases:
    """Reads open cases from the shared Cases table (layout: core's db.TABLES, GSI ``by_gh7``)."""

    def __init__(self, table: Any) -> None:
        self.table = table  # boto3 DynamoDB Table resource

    def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]:
        from boto3.dynamodb.conditions import Key

        cell = geohash_encode(lat, lng, 7)
        since_iso = since.isoformat().replace("+00:00", "Z")
        for gh in [cell, *geohash_neighbors(cell)]:
            kwargs: dict[str, Any] = {
                "IndexName": "by_gh7",
                "KeyConditionExpression": Key("gh7").eq(gh) & Key("reported_at").gte(since_iso),
            }
            while True:
                page = self.table.query(**kwargs)
                for row in page.get("Items", []):
                    if row.get("status") in CLOSED:
                        continue
                    yield CaseRef(
                        case_id=str(row["case_id"]),
                        lat=_plain(row["lat"]),
                        lng=_plain(row["lng"]),
                        at=datetime.fromisoformat(str(row["reported_at"]).replace("Z", "+00:00")),
                        blurred_key=row.get("blurred_image_key"),
                    )
                if "LastEvaluatedKey" not in page:
                    break
                kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


class S3VectorStore:
    """Amazon S3 Vectors: one index per provider and dimension (cases-gemini-768, ...)."""

    def __init__(self, client: Any, bucket: str) -> None:
        self.client, self.bucket = client, bucket
        self._ready: set[str] = set()

    def _ensure(self, emb: Embedding) -> str:
        name = emb.index_name
        if name in self._ready:
            return name
        try:
            self.client.create_index(
                vectorBucketName=self.bucket,
                indexName=name,
                dataType="float32",
                dimension=len(emb.vector),
                distanceMetric="cosine",
            )
        except Exception as exc:
            if "Conflict" not in type(exc).__name__ and "already exists" not in str(exc):
                raise
        self._ready.add(name)
        return name

    def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None:
        self.client.put_vectors(
            vectorBucketName=self.bucket,
            indexName=self._ensure(emb),
            vectors=[{"key": key, "data": {"float32": emb.vector}, "metadata": metadata}],
        )

    def get(self, index: str, keys: list[str]) -> dict[str, list[float]]:
        if not keys:
            return {}
        resp = self.client.get_vectors(vectorBucketName=self.bucket, indexName=index, keys=keys, returnData=True)
        return {v["key"]: list(v["data"]["float32"]) for v in resp.get("vectors", [])}
