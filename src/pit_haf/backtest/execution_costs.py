"""Source-bound fee/tax component arithmetic; no complete billing or execution certification."""

import hashlib
import re
from datetime import date
from decimal import Context, Decimal, localcontext
from typing import Literal

from bs4 import BeautifulSoup
from pydantic import Field, model_validator

from pit_haf.backtest.contracts import Contract
from pit_haf.backtest.engine import literal
from pit_haf.data.price_panel import Panel, PanelBar
from pit_haf.data.session_calendar import day

PROTOCOL = "execution_cost_components_v0.1"
URLS = {
    "ssi_fee_20210906": "https://www.ssi.com.vn/tin-tuc/tin-tuc-su-kien-ssi/%5Btcbc%5D-ctcp-chung-khoan-ssi-ra-mat-goi-phi-giao-dich-moi-hap-dan",
    "gov_transfer_tax_20230405": "https://chinhsachonline.chinhphu.vn/chuyen-nhuong-co-phieu-nop-thue-the-nao-67689.htm",
}


def source_text(raw, encoding):
    if encoding != "identity" or len(raw) > 8 * 1024 * 1024:
        raise ValueError("Require bounded identity-encoded source HTML")
    soup = BeautifulSoup(raw.decode("utf-8-sig"), "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    return " ".join(soup.get_text(" ", strip=True).split())


class Source(Contract):
    id: str
    url: str
    raw_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    body_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def identity(self):
        if URLS.get(self.id) != self.url:
            raise ValueError("Require fixed public broker/government source identity")
        return self


class Proof(Contract):
    role: Literal["fee_date", "fee_scope", "fee_rate", "tax_rate", "dividend_warning"]
    source_id: str
    start: int = Field(ge=0, le=8 * 1024 * 1024)
    token: str = Field(min_length=1, max_length=500)


class Probe(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,59}$")
    symbol: str = Field(pattern=r"^[A-Z][A-Z0-9]{2}$")
    session: str
    side: Literal["buy", "sell"]
    filled_quantity: int = Field(ge=0, le=10**6)
    share_origin: Literal["ordinary_purchase", "stock_dividend"]
    dividend_obligation: Literal["none_assumed", "present", "unknown"]

    @model_validator(mode="after")
    def identity(self):
        day(self.session)
        if self.side == "buy" and self.share_origin != "ordinary_purchase":
            raise ValueError("A purchase probe cannot assert dividend-origin acquisition")
        return self


def percent_bps(token):
    found = re.findall(r"(?<![\d.,+-])(\d+(?:,\d+)?)%", token)
    if len(found) != 1:
        raise ValueError("Require a single explicit source percentage")
    with localcontext(Context(prec=50)):
        value = Decimal(found[0].replace(",", ".")) * 100
    if value != value.to_integral_value() or not 0 <= value <= 1000:
        raise ValueError("Source percentage is outside whole-bps component budget")
    return int(value)


class Profile(Contract):
    protocol: Literal["execution_cost_components_v0.1"]
    currency: Literal["VND"]
    account_scope: Literal["hypothetical_new_SSI_self_directed_launch_cohort"]
    investor_scope: Literal["individual_ordinary_equity_transfer"]
    fee_claimed_from: str
    diagnostic_day: str
    fee_continuity_verified: Literal[False]
    application: Literal["symmetric_flat_per_fill_diagnostic_assumption"]
    rounding: Literal["unrounded_decimal_not_verified_broker_billing"]
    source_curation: Literal["assistant_text_locators_not_independent_gold"]
    commission_bps: int = Field(ge=0, le=1000)
    sale_transfer_tax_bps: int = Field(ge=0, le=1000)
    sources: list[Source] = Field(min_length=2, max_length=2)
    proofs: list[Proof] = Field(min_length=5, max_length=5)
    probes: list[Probe] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def scope(self):
        if day(self.fee_claimed_from) != day(self.diagnostic_day):
            raise ValueError("Only the selected launch day is in this diagnostic fee window")
        if {s.id for s in self.sources} != set(URLS) or len({p.id for p in self.probes}) != len(
            self.probes
        ):
            raise ValueError("Duplicate/missing sources or probe identities")
        mapping = {p.role: p for p in self.proofs}
        if set(mapping) != {"fee_date", "fee_scope", "fee_rate", "tax_rate", "dividend_warning"}:
            raise ValueError("Require unique date/scope/rate/tax/exclusion locators")
        for role, proof in mapping.items():
            expected = (
                "ssi_fee_20210906" if role.startswith("fee_") else "gov_transfer_tax_20230405"
            )
            if proof.source_id != expected:
                raise ValueError("Cost proof role belongs to the wrong source")
        stamp = re.fullmatch(r"từ ngày (\d{1,2})/(\d{1,2})/(\d{4})", mapping["fee_date"].token)
        if (
            not stamp
            or date(*map(int, reversed(stamp.groups()))).isoformat() != self.fee_claimed_from
        ):
            raise ValueError("Fee source date differs from the profile")
        if (
            percent_bps(mapping["fee_rate"].token) != self.commission_bps
            or percent_bps(mapping["tax_rate"].token) != self.sale_transfer_tax_bps
        ):
            raise ValueError("Profile component rates differ from source percentage locators")
        if mapping[
            "fee_scope"
        ].token != "khách hàng mở mới tài khoản và đầu tư chủ động." or not mapping[
            "dividend_warning"
        ].token.startswith("Sau khi nhận cổ tức bằng cổ phiếu"):
            raise ValueError("Required account scope or dividend-tax exclusion context differs")
        return self


def validate_evidence(profile, payloads):
    profile = Profile.model_validate(profile.model_dump())
    if set(payloads) != {s.id for s in profile.sources}:
        raise ValueError("Cost source payload set differs")
    bodies = {}
    for source in profile.sources:
        raw, encoding = payloads[source.id]
        body = source_text(raw, encoding)
        if (
            hashlib.sha256(raw).hexdigest() != source.raw_sha256
            or hashlib.sha256(body.encode()).hexdigest() != source.body_sha256
        ):
            raise ValueError("Cost source raw/body hash differs")
        bodies[source.id] = body
    for p in profile.proofs:
        if bodies[p.source_id][p.start : p.start + len(p.token)] != p.token:
            raise ValueError("Cost source text locator differs")


def quote(profile, probe, bar):
    profile = Profile.model_validate(profile.model_dump())
    probe = Probe.model_validate(probe.model_dump())
    bar = PanelBar.model_validate(bar.model_dump())
    if (bar.symbol, bar.session) != (probe.symbol, probe.session):
        raise ValueError("Cost probe and pinned price bar differ")
    blockers = []
    if probe.session < profile.fee_claimed_from:
        blockers.append("before_selected_fee_launch")
    elif probe.session != profile.diagnostic_day:
        blockers.append("fee_continuity_outside_selected_day_unverified")
    if probe.side == "sell" and (
        probe.share_origin == "stock_dividend" or probe.dividend_obligation != "none_assumed"
    ):
        blockers.append("dividend_income_tax_and_inventory_basis_not_modeled")
    if bar.quarantine_case_ids:
        blockers.append("quarantined_price_bar")
    result = {
        **probe.model_dump(),
        "assumed_fill_price": bar.open,
        "fill_price_basis": "panel_open_for_arithmetic_probe_not_observed_execution",
        "source_id": bar.source_id,
        "source_row": bar.source_row,
        "source_raw_sha256": bar.source_raw_sha256,
        "component_blockers": blockers,
        "components_computed": not blockers,
        "notional": None,
        "broker_commission": None,
        "sale_transfer_tax": None,
        "known_components_total": None,
        "cash_effect_before_unmodeled_costs": None,
        "all_in_cost": None,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "research_result": False,
    }
    if not blockers:
        with localcontext(Context(prec=50)):
            notional = Decimal(bar.open) * probe.filled_quantity
            commission = notional * profile.commission_bps / 10000
            tax = (
                notional * profile.sale_transfer_tax_bps / 10000
                if probe.side == "sell"
                else Decimal(0)
            )
            total = commission + tax
            cash = -(notional + total) if probe.side == "buy" else notional - total
            result.update(
                {
                    "notional": literal(notional),
                    "broker_commission": literal(commission),
                    "sale_transfer_tax": literal(tax),
                    "known_components_total": literal(total),
                    "cash_effect_before_unmodeled_costs": literal(cash),
                }
            )
    return result


def evaluate(profile, panel):
    profile = Profile.model_validate(profile.model_dump())
    panel = Panel.model_validate(panel.model_dump())
    bars = {(b.symbol, b.session): b for b in panel.bars}
    results = []
    for probe in profile.probes:
        if (probe.symbol, probe.session) not in bars:
            raise ValueError("Cost probe must select an actually supplied panel bar")
        results.append(quote(profile, probe, bars[(probe.symbol, probe.session)]))
    return {
        "protocol": PROTOCOL,
        "kind": "source_bound_execution_cost_component_diagnostic",
        "quotes": results,
        "counts": {
            "quote_probes": len(results),
            "known_components_computed": sum(r["components_computed"] for r in results),
            "blocked_probes": sum(not r["components_computed"] for r in results),
            "execution_ready_probes": 0,
        },
        "research_result": False,
        "eligible_for_execution": False,
        "historical_availability_validated": False,
        "independent_gold": False,
        "limitations": [
            "Components cover a hypothetical qualifying SSI cohort on one selected launch day; continuity and actual account eligibility are unverified",
            "Symmetric per-fill application and unrounded arithmetic are diagnostic assumptions, not a validated broker statement",
            "Input quantity and panel-open price are hypothetical probes; no orders, observed fills or portfolio returns are produced",
            "No all-in cost, deferred stock-dividend income tax, slippage, lot/tick validation, exchange fee inclusion or settlement/broker availability certification",
            "The government answer published in 2023 and sources captured in 2026 are retrospective evidence, not known-at inputs for 2021",
        ],
    }
