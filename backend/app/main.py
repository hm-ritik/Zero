import logging
from uuid import uuid4

from fastapi import FastAPI, Request, Response

from app.core import checks

logging.basicConfig(level=logging.INFO, format='{"level":"%(levelname)s","msg":"%(message)s"}')
log = logging.getLogger("api")
app = FastAPI(title="Contest Platform", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def request_id(request: Request, call_next):
    rid = str(uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    log.info("%s %s %s %s", rid, request.method, request.url.path, response.status_code)
    return response


@app.get("/api/v1/health/live")
async def live():
    return {"status": "ok"}


@app.get("/api/v1/health/ready")
async def ready(response: Response):
    results = {}
    for name, check in (("database", checks.check_db), ("redis", checks.check_redis)):
        try:
            await check()
            results[name] = "ok"
        except Exception:
            log.exception("%s check failed", name)
            results[name] = "down"
            response.status_code = 503
    return results
