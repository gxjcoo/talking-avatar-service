from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import router as api_router
from app.avatar.assets import list_musetalk_avatars
from app.config import BASE_DIR, ensure_directories
from app.db import init_db
from app.jobs import repository
from app.jobs.worker import worker


templates = Jinja2Templates(directory=str(BASE_DIR / "app" / "templates"))


def create_app() -> FastAPI:
    ensure_directories()
    init_db()
    app = FastAPI(title="Talking Avatar Service")
    app.include_router(api_router)
    app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")

    @app.on_event("startup")
    def startup() -> None:
        worker.start()

    @app.on_event("shutdown")
    def shutdown() -> None:
        worker.stop()

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "jobs": repository.list_jobs(),
                "queue": repository.queue_snapshot(),
                "avatars": list_musetalk_avatars(),
            },
        )

    @app.get("/jobs/{job_id}", response_class=HTMLResponse)
    def job_detail(request: Request, job_id: str) -> HTMLResponse:
        job = repository.get_job(job_id)
        return templates.TemplateResponse(
            request,
            "job_detail.html",
            {
                "job": job,
                "events": repository.list_events(job_id) if job else [],
            },
        )

    return app


app = create_app()
