from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from autoledge.api.routes import (
    accounts,
    businesses,
    counterparties,
    discrepancies,
    forecast,
    health,
    invoices,
    me,
    plaid,
    reconciliation,
    transactions,
)
from autoledge.core.config import settings

app = FastAPI(title="Autoledge API")

# Let the frontend call the API from the browser. Origins come from settings
# (CORS_ORIGINS: the Vite dev server by default; the deployed frontend in
# production). Auth is a Bearer token in the Authorization header, not
# cookies, so credentials stay off and Authorization is an allowed header.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=False,
    max_age=600,  # browsers may cache a preflight answer for 10 minutes
)

app.include_router(health.router)
app.include_router(me.router)
app.include_router(businesses.router)
app.include_router(businesses.scoped_router)
app.include_router(plaid.router)
app.include_router(accounts.router)
app.include_router(transactions.router)
app.include_router(forecast.router)
app.include_router(invoices.router)
app.include_router(discrepancies.router)
app.include_router(counterparties.router)
app.include_router(reconciliation.router)
