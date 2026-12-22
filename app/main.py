from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import config
from app.db import init_db
from app.routers import accounts, admin, listings, reviews


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title=f"{config.SITE_NAME} API", lifespan=lifespan)
app.mount("/uploads", StaticFiles(directory=config.UPLOAD_DIR), name="uploads")
app.include_router(accounts.router)
app.include_router(listings.router)
app.include_router(reviews.router)
app.include_router(admin.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
