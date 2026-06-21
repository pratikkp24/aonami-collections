"""Simulation trigger (§9 POST /sim/run, dev only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.schemas import SimRunRequest, SimRunResponse
from app.sim.harness import run_simulation

router = APIRouter(tags=["sim"])


@router.post("/sim/run", response_model=SimRunResponse)
def sim_run(body: SimRunRequest, db: Session = Depends(get_db)) -> SimRunResponse:
    result = run_simulation(db, days=body.days)
    return SimRunResponse(**result)
