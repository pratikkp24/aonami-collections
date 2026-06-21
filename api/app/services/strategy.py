"""Load DB-driven ladders + compliance config into pure engine types (with safe defaults)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine import ComplianceConfig, LadderRung, RiskBucket
from app.engine.ladders import default_ladder
from app.models import ComplianceConfigRow, StrategyRung


class StrategyResolver:
    """Per-lender resolver. Loads ladders + compliance once, reusable across a cycle sweep."""

    def __init__(self, db: Session, lender_id: int) -> None:
        self.lender_id = lender_id
        self._ladders: dict[RiskBucket, list[LadderRung]] = {}
        self._config: ComplianceConfig | None = None
        self._load(db)

    def _load(self, db: Session) -> None:
        rows = db.scalars(
            select(StrategyRung)
            .where(StrategyRung.lender_id == self.lender_id)
            .order_by(StrategyRung.risk_bucket, StrategyRung.rung_index)
        ).all()
        by_bucket: dict[RiskBucket, list[LadderRung]] = {}
        for row in rows:
            by_bucket.setdefault(row.risk_bucket, []).append(
                LadderRung(
                    rung_index=row.rung_index,
                    channel=row.channel,
                    wait_hours=row.wait_hours,
                )
            )
        for bucket in RiskBucket:
            self._ladders[bucket] = by_bucket.get(bucket) or default_ladder(bucket)

        cfg = db.get(ComplianceConfigRow, self.lender_id)
        if cfg:
            self._config = ComplianceConfig(
                quiet_start=cfg.quiet_start,
                quiet_end=cfg.quiet_end,
                daily_contact_cap=cfg.daily_contact_cap,
                dpd_agency_threshold=cfg.dpd_agency_threshold,
                dpd_legal_threshold=cfg.dpd_legal_threshold,
            )
        else:
            self._config = ComplianceConfig()

    def ladder(self, bucket: RiskBucket) -> list[LadderRung]:
        return self._ladders[bucket]

    @property
    def config(self) -> ComplianceConfig:
        assert self._config is not None
        return self._config
