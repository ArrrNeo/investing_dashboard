from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from startup import run_startup
from routers import auth, brokers, accounts, portfolio, orders, notes, groups


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_startup()
    yield


app = FastAPI(
    title="Portfolio Tracker API",
    version="0.1.0",
    description="Multi-broker portfolio tracker powered by SnapTrade",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(brokers.router)
app.include_router(accounts.router)
app.include_router(portfolio.router)
app.include_router(orders.router)
app.include_router(notes.router)
app.include_router(groups.router)


@app.get("/health")
def health():
    return {"status": "ok"}
