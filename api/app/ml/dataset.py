"""Training-dataset assembler (§4-6). Builds (account_id, as_of) rows with as-of features + a
future-window label, then splits TIME-BASED (never random) so validation is always later than
training — the only valid split for a temporal prediction problem."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AccountStateDaily

from .features import FEATURE_COLUMNS, compute_features, to_vector
from .labels import WINDOWS, compute_label

MIN_HISTORY_DAYS = 8  # need at least this much past history to build features
SAMPLE_EVERY_DAYS = 3  # sample as_of dates this often through the history


@dataclass
class Dataset:
    model: str
    rows: list[dict]  # {account_id, as_of, x, y}
    feature_list: list[str]
    train_window: dict
    data_hash: str

    @property
    def n(self) -> int:
        return len(self.rows)


def _date_bounds(db: Session, lender_id: int | None) -> tuple[date | None, date | None]:
    stmt = select(
        func.min(AccountStateDaily.snapshot_date), func.max(AccountStateDaily.snapshot_date)
    )
    if lender_id is not None:
        stmt = stmt.where(AccountStateDaily.lender_id == lender_id)
    row = db.execute(stmt).one()
    return row[0], row[1]


def build_dataset(db: Session, model: str, lender_id: int | None = None) -> Dataset:
    lo, hi = _date_bounds(db, lender_id)
    if lo is None or hi is None:
        return Dataset(model, [], FEATURE_COLUMNS, {}, "0")

    window = WINDOWS[model]
    first_asof = lo + timedelta(days=MIN_HISTORY_DAYS)
    last_asof = hi - timedelta(days=max(3, window // 3))

    acc_stmt = select(AccountStateDaily.account_id)
    if lender_id is not None:
        acc_stmt = acc_stmt.where(AccountStateDaily.lender_id == lender_id)
    account_ids = sorted(set(db.scalars(acc_stmt).all()))

    as_of_dates: list[date] = []
    d = first_asof
    while d <= last_asof:
        as_of_dates.append(d)
        d += timedelta(days=SAMPLE_EVERY_DAYS)

    rows: list[dict] = []
    for acc in account_ids:
        for as_of in as_of_dates:
            feats = compute_features(db, acc, as_of)
            if feats is None:
                continue
            label = compute_label(db, acc, as_of, model)
            if label is None:
                continue
            rows.append({"account_id": acc, "as_of": as_of, "x": to_vector(feats), "y": label})

    digest = hashlib.sha256(
        ("|".join(f"{r['account_id']}:{r['as_of']}:{r['y']}" for r in rows)).encode()
    ).hexdigest()
    return Dataset(
        model=model,
        rows=rows,
        feature_list=FEATURE_COLUMNS,
        train_window={"from": str(first_asof), "to": str(last_asof)},
        data_hash=digest,
    )


def temporal_split(ds: Dataset, train_frac: float = 0.7) -> tuple[list[dict], list[dict]]:
    """Split by `as_of` date — train on the earlier period, validate on the later one."""
    ordered = sorted(ds.rows, key=lambda r: r["as_of"])
    cut = int(len(ordered) * train_frac)
    return ordered[:cut], ordered[cut:]
