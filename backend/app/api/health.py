from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/")
def api_root() -> dict[str, str]:
    return {
        "service": "Meeting Support Agent API",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


@router.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}

