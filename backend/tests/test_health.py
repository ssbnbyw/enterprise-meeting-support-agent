from fastapi.routing import APIRoute

from app.api.health import health_check, router as health_router
from app.main import app


def test_health_check_returns_ok() -> None:
    health_route = next(
        route
        for route in health_router.routes
        if isinstance(route, APIRoute) and route.path == "/health"
    )

    assert health_route.methods == {"GET"}
    assert health_check() == {"status": "ok"}
    assert any(
        getattr(route, "original_router", None) is health_router
        for route in app.routes
    )

