"""Synthetic ex-open inventory rule and explicit corporate delivery instants."""

from decimal import ROUND_FLOOR, Context, Decimal, localcontext
from typing import Literal

from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Scenario, instant
from pit_haf.backtest.corporate_ledger import Entitlement
from pit_haf.backtest.engine import literal
from pit_haf.backtest.timed_contracts import TimedConfig, TimedScenario


class CorporateMarket(Scenario):
    adjustment_status: Literal["synthetic_explicit_corporate_actions"]


class CorporateScenario(TimedScenario):
    market: CorporateMarket
    price_basis: Literal["synthetic_unadjusted_marks"]
    entitlement_rule: Literal["trade_inventory_before_ex_open_orders"]
    actions: list[Entitlement] = Field(max_length=10000)

    @model_validator(mode="after")
    def corporate_timeline(self):
        opens = {instant(s.open_at) for s in self.market.sessions}
        keys = [(instant(a.economic_at), a.symbol) for a in self.actions]
        if keys != sorted(set(keys)) or len({a.event_id for a in self.actions}) != len(
            self.actions
        ):
            raise ValueError("Actions must have unique IDs and sorted unique ex-open/symbol keys")
        prior_stock_release = {}
        for action in self.actions:
            at = instant(action.economic_at)
            if action.symbol not in self.market.symbols or at not in opens:
                raise ValueError(
                    "Action must name a supplied symbol and exactly its ex-session open"
                )
            if action.symbol in prior_stock_release and at < prior_stock_release[action.symbol]:
                raise ValueError("Overlapping pending stock entitlements are unsupported")
            if action.shares_available_at is not None:
                prior_stock_release[action.symbol] = instant(action.shares_available_at)
        return self


class CorporateConfig(TimedConfig):
    protocol: Literal["synthetic_corporate_execution_v0.1"]


def schedule(scenario, baseline="manual", rebalance_every=None):
    scenario = CorporateScenario.model_validate(scenario.model_dump())
    if baseline not in {"manual", "Q0", "Q1"}:
        raise ValueError("Supported corporate diagnostic policies: manual, Q0, Q1")
    if baseline == "Q1":
        if type(rebalance_every) is not int or rebalance_every < 1:
            raise ValueError("Q1 requires a positive supplied-session interval")
    elif rebalance_every is not None:
        raise ValueError("Only Q1 accepts a rebalance interval")
    if baseline == "manual":
        return scenario
    with localcontext(Context(prec=50)):
        weight = literal(
            (Decimal(1) / len(scenario.market.symbols)).quantize(
                Decimal("0.00000001"), rounding=ROUND_FLOOR
            )
        )
    selected = (
        scenario.market.sessions[:1]
        if baseline == "Q0"
        else scenario.market.sessions[::rebalance_every]
    )
    data = scenario.model_dump()
    data["market"]["targets"] = [
        {"session": s.date, "weights": dict.fromkeys(scenario.market.symbols, weight)}
        for s in selected
    ]
    return CorporateScenario.model_validate(data)
