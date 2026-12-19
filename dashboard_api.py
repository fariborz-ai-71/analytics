



from __future__ import annotations
from app.analytics.dashboard_self_test import dashboard_self_tester
from app.analytics.dashboard_monitoring import dashboard_monitoring_reader
import json
import logging
import os
from typing import Optional

from fastapi import APIRouter, Query, Security, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response
from fastapi.security import APIKeyHeader

from app.analytics.dashboard_reader import dashboard_reader


logger = logging.getLogger("DigiGo_DataLake")

dashboard_router = APIRouter(
    prefix="/api/v1/dashboard/analytics",
    tags=["Dashboard Analytics"],
)

dashboard_security = APIKeyHeader(name="x-api-key", auto_error=False)


def verify_dashboard_api_key(k: Optional[str] = Security(dashboard_security)) -> str:
    expected = os.getenv("API_SECRET_KEY", "").strip()
    provided = str(k or "").strip()

    if not expected:
        raise HTTPException(
            status_code=500,
            detail="Dashboard API key is not configured",
        )

    if not provided or provided != expected:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key",
        )

    return provided





def dashboard_json(payload) -> Response:
    return Response(
        content=json.dumps(
            jsonable_encoder(payload),
            ensure_ascii=False,
            default=str,
        ),
        media_type="application/json; charset=utf-8",
    )



@dashboard_router.on_event("startup")
async def dashboard_startup() -> None:
    try:
        dashboard_reader.ensure_indexes()
    except Exception as e:
        logger.warning("[DASHBOARD] ensure indexes failed: %s", e)





@dashboard_router.get("/monitoring")
async def get_dashboard_analytics_monitoring(
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    sample_user_id: Optional[str] = Query(default=None),
    sample_product_id: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_json(
        dashboard_monitoring_reader.monitoring_payload(
            from_ts=from_ts,
            to_ts=to_ts,
            sample_user_id=sample_user_id,
            sample_product_id=sample_product_id,
            limit=limit,
        )
    )






@dashboard_router.get("/components/logs")
async def get_dashboard_component_logs(
    component: Optional[str] = Query(default=None),
    user_id: Optional[str] = Query(default=None),
    session_id: Optional[str] = Query(default=None),
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_json(
        dashboard_reader.component_logs(
            component=component,
            user_id=user_id,
            session_id=session_id,
            from_ts=from_ts,
            to_ts=to_ts,
            limit=limit,
        )
    )






@dashboard_router.get("/system/self-test")
async def get_dashboard_system_self_test(
    component: Optional[str] = Query(default="all"),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_json(
        dashboard_self_tester.run(component=component)
    )






@dashboard_router.get("/summary")
async def get_dashboard_analytics_summary(
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_reader.summary(
        from_ts=from_ts,
        to_ts=to_ts,
        limit=limit,
    )


@dashboard_router.get("/events")
async def get_dashboard_analytics_events(
    event_type: Optional[str] = Query(default=None),
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    k: str = Security(verify_dashboard_api_key),
):
    return {
        "status": "ok",
        "time_field": "event_ts",
        "filters": {
            "event_type": event_type,
            "from_ts": from_ts,
            "to_ts": to_ts,
            "limit": limit,
        },
        "events": dashboard_reader.latest_events(
            event_type=event_type,
            from_ts=from_ts,
            to_ts=to_ts,
            limit=limit,
        ),
    }


@dashboard_router.get("/kpis")
async def get_dashboard_analytics_kpis(
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_reader.kpis(
        from_ts=from_ts,
        to_ts=to_ts,
    )




@dashboard_router.get("/frontend")
async def get_dashboard_analytics_frontend(
    from_ts: Optional[int] = Query(default=None),
    to_ts: Optional[int] = Query(default=None),
    k: str = Security(verify_dashboard_api_key),
):
    return dashboard_json(
        dashboard_reader.frontend_payload(
            from_ts=from_ts,
            to_ts=to_ts,
        )
    )