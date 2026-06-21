"""The orchestration engine (§6) — `decide_next_action`.

Pure and deterministic: same (account, now, config, ladder) always yields the same Decision,
with no DB or network access. A scheduler (services/cycle.py) adapts it to persistence and
dispatch. Every returned Decision carries a human-readable `reason` — that string IS the
compliance story written to the audit trail.

Precedence is evaluated top-down; first match wins (§6.C).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .compliance import apply_gate
from .enums import TERMINAL_STATUSES, Channel, Outcome
from .types import ComplianceConfig, Decision, EngineAccount, EngineAttempt, LadderRung

# Channels that advance the escalation ladder (climb a rung when attempted).
_LADDER_LIKE = frozenset(
    {Channel.whatsapp, Channel.sms, Channel.voicebot, Channel.agent_call, Channel.agency}
)

# Follow-up windows for override actions that have no ladder rung of their own.
DEFAULT_AGENCY_WAIT_HOURS = 96
DEFAULT_LEGAL_WAIT_HOURS = 240  # ~10 days before a second legal touch
DEFAULT_CONTACT_WAIT_HOURS = 24
PROMISE_BACKOFF_HOURS = 24


def _fmt(dt: datetime) -> str:
    return dt.strftime("%d %b %H:%M")


def _progressed(attempts: tuple[EngineAttempt, ...]) -> list[EngineAttempt]:
    return [a for a in attempts if a.channel in _LADDER_LIKE]


def _has_channel(attempts: tuple[EngineAttempt, ...], channel: Channel) -> bool:
    return any(a.channel == channel for a in attempts)


def _wait_hours_for_last(
    last: EngineAttempt, progressed_index: int, ladder: list[LadderRung]
) -> int:
    """Hours to await a response after `last`, anchored on the rung that produced it."""
    if last.channel == Channel.agency:
        for rung in ladder:
            if rung.channel == Channel.agency:
                return rung.wait_hours
        return DEFAULT_AGENCY_WAIT_HOURS
    if last.channel == Channel.legal:
        return DEFAULT_LEGAL_WAIT_HOURS
    if 0 <= progressed_index < len(ladder):
        return ladder[progressed_index].wait_hours
    return DEFAULT_CONTACT_WAIT_HOURS


def decide_next_action(
    account: EngineAccount,
    now: datetime,
    config: ComplianceConfig,
    ladder: list[LadderRung],
) -> Decision:
    """Decide the single next collections action for one account at `now`."""
    attempts = account.attempts
    last = attempts[-1] if attempts else None
    progressed = _progressed(attempts)
    n_progressed = len(progressed)

    # --- Rule 1: terminal status -> stop -------------------------------------------------
    if account.status in TERMINAL_STATUSES:
        return Decision(
            channel=Channel.stop,
            reason=f"Account is {account.status.value} — collections complete, no action",
            run_at=now,
            outcome=Outcome.skipped,
        )

    # --- Rule 2: active promise-to-pay in the future -> wait until ptp_date ---------------
    if account.ptp_date is not None and now < account.ptp_date:
        return Decision(
            channel=Channel.wait,
            reason=f"Promise-to-pay active until {_fmt(account.ptp_date)} — holding all contact",
            run_at=account.ptp_date,
            outcome=Outcome.deferred,
        )

    # --- Rule 3: DPD >= legal threshold -> legal (overrides ladder) -----------------------
    if account.dpd >= config.dpd_legal_threshold:
        if last is not None and last.channel == Channel.legal:
            window_close = last.sent_at + timedelta(hours=DEFAULT_LEGAL_WAIT_HOURS)
            if now < window_close:
                return Decision(
                    channel=Channel.wait,
                    reason=(
                        f"Legal notice already issued {_fmt(last.sent_at)} — "
                        f"awaiting response until {_fmt(window_close)}"
                    ),
                    run_at=window_close,
                    outcome=Outcome.deferred,
                )
        return Decision(
            channel=Channel.legal,
            reason=(
                f"DPD {account.dpd} ≥ legal threshold ({config.dpd_legal_threshold}) — "
                f"escalating to legal (overrides ladder)"
            ),
            run_at=now,
            outcome=Outcome.planned,
        )

    # --- Rule 4: DPD >= agency threshold and no prior agency -> agency (overrides ladder) -
    if account.dpd >= config.dpd_agency_threshold and not _has_channel(attempts, Channel.agency):
        return Decision(
            channel=Channel.agency,
            reason=(
                f"DPD {account.dpd} ≥ agency threshold ({config.dpd_agency_threshold}) — "
                f"routing to recovery agency (overrides ladder)"
            ),
            run_at=now,
            outcome=Outcome.planned,
        )

    # --- Rule 5: no prior attempt -> first rung of the bucket ladder (via gate) -----------
    if last is None:
        rung0 = ladder[0]
        bucket_label = (
            account.delinquency_bucket.value
            if account.delinquency_bucket is not None
            else account.risk_bucket.value
        )
        return apply_gate(
            channel=rung0.channel,
            account=account,
            now=now,
            config=config,
            base_reason=(
                f"First touch — opening on {rung0.channel.value} "
                f"(rung 0, {bucket_label} ladder)"
            ),
            rung_index=0,
        )

    # --- Rule 6: last attempt carried a promise -> 24h back-off (don't harass) ------------
    if last.promised:
        backoff_close = last.sent_at + timedelta(hours=PROMISE_BACKOFF_HOURS)
        if now < backoff_close:
            return Decision(
                channel=Channel.wait,
                reason=(
                    f"Borrower promised to pay on last {last.channel.value} contact — "
                    f"backing off until {_fmt(backoff_close)}"
                ),
                run_at=backoff_close,
                outcome=Outcome.deferred,
            )

    # --- Rule 7: inside the current rung's wait window -> wait ----------------------------
    wait_hours = _wait_hours_for_last(last, n_progressed - 1, ladder)
    window_close = last.sent_at + timedelta(hours=wait_hours)
    if now < window_close:
        if last.engaged:
            reason = (
                f"Engaged within window on {last.channel.value} — "
                f"awaiting payment until {_fmt(window_close)}"
            )
        else:
            reason = (
                f"Awaiting response on {last.channel.value} — "
                f"window open until {_fmt(window_close)}"
            )
        return Decision(
            channel=Channel.wait,
            reason=reason,
            run_at=window_close,
            outcome=Outcome.deferred,
        )

    # --- Rule 8: window closed, no payment -> escalate to the next rung (via gate) --------
    if n_progressed < len(ladder):
        nxt = ladder[n_progressed]
        return apply_gate(
            channel=nxt.channel,
            account=account,
            now=now,
            config=config,
            base_reason=(
                f"No response after {last.channel.value} window — "
                f"escalating to {nxt.channel.value} (rung {n_progressed})"
            ),
            rung_index=n_progressed,
        )

    # --- Rule 9: ladder exhausted -> agency, else legal ----------------------------------
    if not _has_channel(attempts, Channel.agency):
        return Decision(
            channel=Channel.agency,
            reason="Ladder exhausted with no response — handing to recovery agency",
            run_at=now,
            outcome=Outcome.planned,
        )
    return Decision(
        channel=Channel.legal,
        reason="Ladder exhausted and agency attempted — escalating to legal",
        run_at=now,
        outcome=Outcome.planned,
    )
