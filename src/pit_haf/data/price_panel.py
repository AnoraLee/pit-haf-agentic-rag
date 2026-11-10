"""Single-feed observed OHLCV panel; unresolved bars remain visible and execution stays blocked."""

import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Bar, Contract

PROTOCOL = "observed_price_panel_v0.1"
OHLCV = ("open", "high", "low", "close", "volume")
EXECUTION_BLOCKERS = [
    "historical_availability_unverified",
    "price_revision_and_adjustment_history_unverified",
    "exchange_calendar_unverified",
    "complete_corporate_actions_unverified",
    "broker_asset_availability_unverified",
    "execution_costs_and_rules_not_bound",
]


class WindowRequest(Contract):
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9]{2}$")
    decision_session: str
    lookback: int = Field(ge=1, le=60)

    @model_validator(mode="after")
    def day(self):
        if date.fromisoformat(self.decision_session).isoformat() != self.decision_session:
            raise ValueError("Require a canonical decision session")
        return self


class Policy(Contract):
    protocol: Literal["observed_price_panel_policy_v0.1"]
    primary_vendor: Literal["VNDIRECT"]
    selection_basis: Literal["retrospective_development_choice_not_independent_gold"]
    price_basis: Literal["provider_reported_raw_ohlcv"]
    fallback: Literal["forbidden"]
    ohlcv_conflicts: Literal["quarantine_entire_bar"]
    other_conflicts: Literal["retain_in_ledger_exclude_fields"]
    missing_sessions: Literal["reject_panel"]
    max_window_sessions: Literal[60]
    windows: list[WindowRequest] = Field(max_length=30)

    @model_validator(mode="after")
    def unique(self):
        keys = [(r.symbol, r.decision_session, r.lookback) for r in self.windows]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate requested window")
        return self


class Issue(Contract):
    case_id: str
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9]{2}$")
    session_date: str
    field: Literal["open", "high", "low", "close", "volume", "reference", "ceiling", "floor"]
    SSI: str | int
    VNDIRECT: str | int
    support_status: str
    resolution_status: Literal["unresolved"]

    @model_validator(mode="after")
    def identity(self):
        if (
            date.fromisoformat(self.session_date).isoformat() != self.session_date
            or self.case_id != f"{self.symbol}_{self.session_date}_{self.field}"
        ):
            raise ValueError("Conflict case identity differs")
        for value in [self.SSI, self.VNDIRECT]:
            if isinstance(value, str) and not re.fullmatch(r"(?:0|[1-9]\d*)(?:\.\d+)?", value):
                raise ValueError("Conflict value must be an explicit nonnegative decimal")
            number = Decimal(value)
            if not number.is_finite() or not 0 <= number <= Decimal("999999999999999"):
                raise ValueError("Conflict value exceeds nonnegative finite budget")
        if Decimal(self.SSI) == Decimal(self.VNDIRECT):
            raise ValueError("Issue must preserve a disagreement")
        return self


class PanelBar(Bar):
    vendor: Literal["VNDIRECT"]
    source_id: str = Field(pattern=r"^[A-Z][A-Z0-9]{2}_VNDIRECT_001$")
    source_row: int = Field(ge=0, le=999)
    source_raw_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    available_at: None = None
    quarantine_case_ids: list[str]


class Panel(Contract):
    protocol: Literal["observed_price_panel_v0.1"]
    kind: Literal["observed_market_input_diagnostic"]
    primary_vendor: Literal["VNDIRECT"]
    price_basis: Literal["provider_reported_raw_ohlcv"]
    currency: Literal["VND"]
    calendar_basis: Literal["shared_observed_sessions_not_verified_exchange_calendar"]
    symbols: list[str] = Field(min_length=1, max_length=3)
    sessions: list[str] = Field(min_length=2, max_length=1000)
    bars: list[PanelBar] = Field(min_length=2, max_length=3000)
    issues: list[Issue] = Field(max_length=24000)
    research_result: Literal[False] = False
    eligible_for_execution: Literal[False] = False
    historical_availability_validated: Literal[False] = False
    independent_gold: Literal[False] = False

    @model_validator(mode="after")
    def complete(self):
        if self.symbols != sorted(set(self.symbols)) or self.sessions != sorted(set(self.sessions)):
            raise ValueError("Panel symbols/sessions must be sorted and unique")
        if any(date.fromisoformat(d).isoformat() != d for d in self.sessions):
            raise ValueError("Panel session is not canonical")
        keys = [(b.session, b.symbol) for b in self.bars]
        expected = {(d, s) for d in self.sessions for s in self.symbols}
        if keys != sorted(set(keys)) or set(keys) != expected:
            raise ValueError(
                "Missing/duplicate/unsorted panel bars; no filling or skipped sessions"
            )
        if len({(b.source_id, b.source_row) for b in self.bars}) != len(self.bars) or any(
            len({b.source_raw_sha256 for b in self.bars if b.source_id == identifier}) != 1
            for identifier in {b.source_id for b in self.bars}
        ):
            raise ValueError("Source row reused or raw hash changed within a source")
        if len({i.case_id for i in self.issues}) != len(self.issues) or any(
            (i.session_date, i.symbol) not in expected for i in self.issues
        ):
            raise ValueError("Duplicate or out-of-panel conflict cases")
        by_bar = {}
        for issue in self.issues:
            if issue.field in OHLCV:
                by_bar.setdefault((issue.session_date, issue.symbol), []).append(issue)
        for bar in self.bars:
            issues = by_bar.get((bar.session, bar.symbol), [])
            if (
                bar.source_id != f"{bar.symbol}_VNDIRECT_001"
                or bar.quarantine_case_ids != sorted(i.case_id for i in issues)
                or any(Decimal(getattr(bar, i.field)) != Decimal(i.VNDIRECT) for i in issues)
            ):
                raise ValueError(
                    "Bar provenance, quarantine or pinned primary conflict value differs"
                )
        return self


def build(policy, trade, conflicts, source_hashes):
    policy = Policy.model_validate(policy.model_dump())
    if (
        trade.get("kind") != "real_dual_trade_price_diagnostic"
        or conflicts.get("kind") != "retrospective_price_conflict_diagnostic"
        or trade.get("eligible_for_execution") is not False
        or conflicts.get("eligible_for_execution") is not False
        or trade["failures"]
    ):
        raise ValueError(
            "Require replayed trade/conflict diagnostics without trade decode failures"
        )
    keys = ["symbol", "session_date", "field", "SSI", "VNDIRECT"]
    if [{k: c[k] for k in keys} for c in conflicts["cases"]] != trade["field_disagreements"]:
        raise ValueError("Conflict ledger differs from the pinned trade disagreements")
    symbols = sorted(s["symbol"] for s in trade["symbols"])
    if not symbols or any(
        not s["both_provider_pages_complete"]
        or not s["dates_match_legacy_snapshot"]
        or not s["raw_OHLC_valid"]
        for s in trade["symbols"]
    ):
        raise ValueError("Require complete, aligned and OHLC-valid provider panels")
    primary = {f["symbol"]: f for f in trade["frames"] if f["vendor"] == policy.primary_vendor}
    if len(primary) != len(symbols) or set(primary) != set(symbols):
        raise ValueError("No fallback or missing primary equity feed")
    if sum(f["vendor"] == policy.primary_vendor for f in trade["frames"]) != len(primary):
        raise ValueError("Duplicate primary equity feed")
    issues = [
        Issue.model_validate({k: c[k] for k in Issue.model_fields}) for c in conflicts["cases"]
    ]
    rows, sessions = [], None
    for symbol in symbols:
        frame = primary[symbol]
        dates = [b["session_date"] for b in frame["bars"]]
        if (
            not frame["provider_pagination_complete"]
            or len(frame["bars"]) != frame["provider_total"]
            or frame["price_unit"] != "VND"
            or dates != sorted(set(dates))
            or (sessions is not None and dates != sessions)
        ):
            raise ValueError("Incomplete, changed-unit or misaligned primary frame")
        sessions = dates
        for b in frame["bars"]:
            rows.append(
                PanelBar(
                    session=b["session_date"],
                    symbol=symbol,
                    **{k: b[k] for k in OHLCV},
                    vendor=policy.primary_vendor,
                    source_id=f"{symbol}_VNDIRECT_{b['source_page']:03d}",
                    source_row=b["source_row"],
                    source_raw_sha256=source_hashes[(symbol, b["source_page"])],
                    quarantine_case_ids=sorted(
                        i.case_id
                        for i in issues
                        if i.symbol == symbol
                        and i.session_date == b["session_date"]
                        and i.field in OHLCV
                    ),
                )
            )
    return Panel(
        protocol=PROTOCOL,
        kind="observed_market_input_diagnostic",
        primary_vendor=policy.primary_vendor,
        price_basis=policy.price_basis,
        currency="VND",
        calendar_basis="shared_observed_sessions_not_verified_exchange_calendar",
        symbols=symbols,
        sessions=sessions,
        bars=sorted(rows, key=lambda b: (b.session, b.symbol)),
        issues=issues,
    )


def window(panel, request):
    panel = Panel.model_validate(panel.model_dump())
    request = WindowRequest.model_validate(request.model_dump())
    if request.symbol not in panel.symbols or request.decision_session not in panel.sessions:
        raise ValueError("Window must name a supplied equity and observed decision session")
    end = panel.sessions.index(request.decision_session) + 1
    dates = panel.sessions[max(0, end - request.lookback) : end]
    selected = [b for b in panel.bars if b.symbol == request.symbol and b.session in dates]
    blocked_cases = sorted({c for b in selected for c in b.quarantine_case_ids})
    blockers = []
    if len(dates) != request.lookback:
        blockers.append("insufficient_observed_history")
    if blocked_cases:
        blockers.append("unresolved_OHLCV_conflicts_in_window")
    return {
        **request.model_dump(),
        "observed_bars": len(selected),
        "bars": [b.model_dump() for b in selected],
        "quarantine_case_ids": blocked_cases,
        "inspection_blockers": blockers,
        "retrospective_inspection_ready": not blockers,
        "execution_blockers": [*EXECUTION_BLOCKERS, *blockers],
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "research_result": False,
    }


def require_execution(panel, request):
    result = window(panel, request)
    raise ValueError("Real execution input blocked: " + ", ".join(result["execution_blockers"]))


def report(policy, panel):
    panel = Panel.model_validate(panel.model_dump())
    policy = Policy.model_validate(policy.model_dump())
    windows = [window(panel, r) for r in policy.windows]
    quarantined = sum(bool(b.quarantine_case_ids) for b in panel.bars)
    return {
        "protocol": PROTOCOL,
        "kind": panel.kind,
        "panel": panel.model_dump(),
        "windows": windows,
        "counts": {
            "selected_vendor_bars": len(panel.bars),
            "quarantined_bars": quarantined,
            "retrospective_candidate_bars": len(panel.bars) - quarantined,
            "unresolved_cases_preserved": len(panel.issues),
            "unresolved_OHLCV_cases": sum(i.field in OHLCV for i in panel.issues),
            "excluded_non_OHLCV_cases": sum(i.field not in OHLCV for i in panel.issues),
            "window_probes": len(windows),
            "retrospective_inspection_windows_ready": sum(
                w["retrospective_inspection_ready"] for w in windows
            ),
            "execution_windows_ready": 0,
        },
        "execution_blockers": [
            *EXECUTION_BLOCKERS,
            *(["quarantined_bars_present"] if quarantined else []),
        ],
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "automatic_price_repairs": 0,
        "automatic_disagreement_resolutions": 0,
        "limitations": [
            "Fixed VNDIRECT selection is a retrospective development choice; corroboration does not establish independent gold",
            "Candidate bars and clean observed windows are for inspection, not certified PiT features or executable backtest inputs",
            "Only provider-reported raw OHLCV are exported; no adjusted fields, reference prices or price limits are substituted",
            "Raw price changes include corporate-action effects; no total-return or strategy performance is computed",
        ],
    }
