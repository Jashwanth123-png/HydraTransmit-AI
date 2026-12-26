"""Prometheus scrape endpoint (/metrics) and JSON summary (/api/monitoring/summary)."""

from __future__ import annotations

from fastapi import APIRouter, Response

from app.monitoring import get_monitoring_summary, render_prometheus_metrics

router = APIRouter(tags=["monitoring"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Expose Prometheus metrics for Grafana scraping."""
    payload, content_type = render_prometheus_metrics()
    return Response(content=payload, media_type=content_type)


@router.get("/api/monitoring/summary")
async def monitoring_summary() -> dict:
    """Return a structured JSON snapshot of all 7 Gen AI monitoring parameters."""
    return get_monitoring_summary()
