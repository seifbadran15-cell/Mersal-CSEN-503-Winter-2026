"""
routes.py — HTTP endpoints of the monitoring dashboard.
Owner: Member 1

GET  /api/metrics        -> live numbers (public/dashboard.html polls this every second)
POST /api/metrics/bench  -> a phone reports the result of its latency test
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from server.context import metrics, sessions
from server.features.auth import current_user

api = APIRouter(prefix="/api/metrics", tags=["metrics"])


@api.get("")
async def get_metrics():
    return metrics.snapshot(sessions)


class BenchResult(BaseModel):
    protocol: str
    samples: int
    avg_ms: float
    p95_ms: float
    min_ms: float
    max_ms: float
    lost: int = 0
    label: str = ""          # e.g. "near router" / "far" — typed by the tester


@api.post("/bench")
async def post_bench(result: BenchResult, user: dict = Depends(current_user)):
    metrics.record_bench({"user": user["username"], **result.model_dump()})
    return {"ok": True}
