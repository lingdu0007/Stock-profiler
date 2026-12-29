"""Cash reserve adjudication over retained authorization and reconciled broker facts."""

import calendar
from dataclasses import dataclass
from datetime import datetime
from decimal import Context, Decimal, localcontext
from typing import Literal

from pydantic import Field

from stock_profiler.modules.portfolio.contracts import (
    DatedCashObligation,
    PortfolioAuthorizationOutcome,
    PortfolioContract,
)
from stock_profiler.modules.portfolio.ledger_sales import NetSale, effective_sales
from stock_profiler.modules.portfolio.liquidity_funding import (
    CashTransferRoute,
    MaximumFundingLeg,
    ObligationFunding,
    SaleFundingTerms,
    assess_funding,
)
from stock_profiler.modules.position_management.contracts import (
    PositionEvidence,
    PositionReconciliationOutcome,
    PositionSnapshotCommand,
    ReconciledPositionSnapshot,
)


class SettledObligationCoverage(PortfolioContract):
    receipt_id: str = Field(min_length=1)
    kind: Literal["EXTERNAL_SETTLED_PAYMENT"]
    obligation_id: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    evidence: PositionEvidence


class LiquidityCommand(PortfolioContract):
    operation: Literal["LIQUIDITY_ASSESS"]
    contract_version: Literal["1.0.0"]
    synthetic: Literal[True]
    generator_version: str = Field(min_length=1)
    seed: int
    portfolio_id: str = Field(min_length=1)
    authorization_id: str = Field(min_length=1)
    position_snapshot: PositionSnapshotCommand
    expected_purchase_fees: Decimal = Field(ge=0)
    expected_liquidation_fees: Decimal = Field(ge=0)
    sale_terms: tuple[SaleFundingTerms, ...]
    transfer_routes: tuple[CashTransferRoute, ...]
    settled_coverage: tuple[SettledObligationCoverage, ...]
    cost_evidence: PositionEvidence | None


class LiquidityOutcome(PortfolioContract):
    disposition: Literal[
        "AVAILABLE",
        "ZERO_DEPLOYABLE_CASH",
        "REMEDIATION_REQUIRED",
        "EVIDENCE_FAILED",
        "FUNDING_INFEASIBLE",
    ]
    reasons: tuple[str, ...]
    authorization_id: str
    protection_authorization: PortfolioAuthorizationOutcome | None = None
    purchase_authorization: PortfolioAuthorizationOutcome | None = None
    position_snapshot: PositionReconciliationOutcome
    net_liquidation_equity: Decimal | None = None
    normal_cash_target: Decimal | None = None
    hard_cash_floor: Decimal | None = None
    qualified_cash: Decimal | None = None
    reserved_buy_cash: Decimal | None = None
    six_month_obligations: Decimal | None = None
    deployable_purchase_cash: Decimal | None = None
    remediation_shortfall: Decimal | None = None
    remediation_id: str | None = None
    restoration_cash_confirmed: bool = False
    retained_remediation_shortfall: Decimal | None = None
    maximum_fundable_cash: Decimal | None = None
    uncovered_obligation_gap: Decimal | None = None
    maximum_funding_plan: tuple[MaximumFundingLeg, ...] = ()
    obligation_funding: tuple[ObligationFunding, ...] = ()
    settled_coverage: tuple[SettledObligationCoverage, ...] = ()
    new_exposure_blocked: bool = True


def assess_liquidity(
    command: LiquidityCommand,
    authorization: PortfolioAuthorizationOutcome,
    position: PositionReconciliationOutcome,
    *,
    purchase_authorization: PortfolioAuthorizationOutcome,
    event_id: str,
    history: tuple[LiquidityOutcome, ...],
) -> LiquidityOutcome:
    """Use explicit frozen policy only; unknown facts never become a zero balance."""
    usage = authorization.usage
    recovery = _last_restoration(history)
    prior = recovery.latest if recovery is not None else None
    history_scope_incomplete = prior is not None and not {
        cash.account_id for cash in prior.position_snapshot.snapshot.cash_states
    }.issubset(command.position_snapshot.account_ids)
    if history_scope_incomplete:
        prior = None
    prior_remediation_id = prior.remediation_id if prior is not None else None
    retained_shortfall = prior.remediation_shortfall if prior and prior_remediation_id else None
    retained_confirmation = prior is not None and prior.restoration_cash_confirmed
    coverage: tuple[SettledObligationCoverage, ...] = ()

    def evidence_failure(reasons: tuple[str, ...]) -> LiquidityOutcome:
        return LiquidityOutcome(
            disposition="EVIDENCE_FAILED",
            reasons=reasons,
            authorization_id=command.authorization_id,
            protection_authorization=authorization,
            purchase_authorization=purchase_authorization,
            position_snapshot=position,
            remediation_id=prior_remediation_id,
            retained_remediation_shortfall=retained_shortfall,
            settled_coverage=coverage,
            restoration_cash_confirmed=prior_remediation_id is not None and retained_confirmation,
        )

    if history_scope_incomplete:
        return evidence_failure(("LIQUIDITY_HISTORY_SCOPE_INCOMPLETE",))
    if usage is None or not usage.allowed:
        return evidence_failure(authorization.reasons)
    proposal = usage.authorization_snapshot.proposal
    snapshot = position.snapshot
    reconciled = (
        set(proposal.snapshot.selected_account_ids)
        == {cash.account_id for cash in snapshot.cash_states}
        and position.disposition == "RECONCILED"
    )
    sale_progress = False
    with localcontext(Context(prec=38)):
        # A verified reversal invalidates a discharge even when costs are still unknown.
        if recovery is not None and reconciled:
            retained_confirmation, sale_progress = recovery.recheck(snapshot)
            if not retained_confirmation:
                prior_remediation_id = recovery.baseline.remediation_id
        outstanding, coverage = _outstanding_obligations(
            usage.unfinished_cash_obligations, command, history
        )
    if outstanding is None:
        return evidence_failure(("SETTLED_OBLIGATION_COVERAGE_INVALID",))
    if command.cost_evidence is None or command.cost_evidence.problem_codes(
        snapshot.cutoff_at, require_current_completeness=True
    ):
        return evidence_failure(("LIQUIDITY_COST_EVIDENCE_FAILED",))
    if not reconciled or snapshot.total_account_equity is None:
        return evidence_failure(("LIQUIDITY_POSITION_EVIDENCE_FAILED",))
    with localcontext(Context(prec=38)):
        equity = snapshot.total_account_equity - command.expected_liquidation_fees
        trading = sum(
            (cash.trading_cash for cash in snapshot.cash_states if cash.trading_cash is not None),
            Decimal(0),
        )
        reserved = sum(
            (
                order.reserved_cash
                for order in snapshot.unfinished_orders
                if order.side == "BUY" and order.reserved_cash is not None
            ),
            Decimal(0),
        )
        # Final broker trading cash already excludes frozen unfinished-buy reserves.
        qualified = max(Decimal(0), trading - command.expected_purchase_fees)
        cutoff = snapshot.cutoff_at
        month_index = cutoff.month - 1 + 6
        year = cutoff.year + month_index // 12
        month = month_index % 12 + 1
        horizon = cutoff.replace(
            year=year, month=month, day=min(cutoff.day, calendar.monthrange(year, month)[1])
        )
        obligations = sum(
            (item.amount for item in outstanding if item.latest_usable_at <= horizon),
            Decimal(0),
        )
        all_obligations = sum((item.amount for item in outstanding), Decimal(0))
        remaining_equity = max(Decimal(0), equity - obligations)
        system_reserve = remaining_equity * proposal.risk_budget.cash.target_ratio
        target = obligations + system_reserve
        floor = obligations + remaining_equity * proposal.risk_budget.cash.hard_ratio
        deployable = max(Decimal(0), qualified - system_reserve - all_obligations)
        purchase_blocked = purchase_authorization.disposition != "APPROVED" or equity <= 0
        if purchase_blocked:
            deployable = Decimal(0)
        restoration = (
            max(Decimal(0), target - qualified)
            if qualified < floor or prior_remediation_id is not None
            else Decimal(0)
        )
        funding = assess_funding(snapshot, command.sale_terms, outstanding, command.transfer_routes)
        cash_restoration_confirmed = (
            prior_remediation_id is not None
            and restoration == 0
            and recovery is not None
            and (
                retained_confirmation
                or recovery.new_payment(coverage)
                or (
                    sale_progress
                    and recovery.baseline.qualified_cash is not None
                    and qualified > recovery.baseline.qualified_cash
                )
            )
        )
        remediation_active = restoration > 0 or (
            prior_remediation_id is not None
            and (bool(funding.reasons) or not cash_restoration_confirmed)
        )
        disposition: Literal["AVAILABLE", "ZERO_DEPLOYABLE_CASH", "REMEDIATION_REQUIRED"]
        if remediation_active:
            disposition = "REMEDIATION_REQUIRED"
        elif deployable == 0:
            disposition = "ZERO_DEPLOYABLE_CASH"
        else:
            disposition = "AVAILABLE"
        funding_infeasible = (
            bool(outstanding)
            and obligations >= equity
            or (funding.uncovered_gap is not None and funding.uncovered_gap > 0)
        )
        final_disposition = (
            "EVIDENCE_FAILED"
            if funding.reasons
            else "FUNDING_INFEASIBLE"
            if funding_infeasible
            else disposition
        )
        if funding.reasons or funding_infeasible or remediation_active:
            deployable = Decimal(0)
        return LiquidityOutcome(
            disposition=final_disposition,
            reasons=(
                f"LIQUIDITY_{final_disposition}",
                *(
                    purchase_authorization.reasons
                    if purchase_authorization.disposition != "APPROVED"
                    else ()
                ),
                *(("NONPOSITIVE_NET_LIQUIDATION_EQUITY",) if equity <= 0 else ()),
                *(
                    ("RESTORATION_CONFIRMATION_REQUIRED",)
                    if remediation_active and restoration == 0
                    else ()
                ),
                *funding.reasons,
            ),
            authorization_id=command.authorization_id,
            protection_authorization=authorization,
            purchase_authorization=purchase_authorization,
            position_snapshot=position,
            net_liquidation_equity=equity,
            normal_cash_target=target,
            hard_cash_floor=floor,
            qualified_cash=qualified,
            reserved_buy_cash=reserved,
            six_month_obligations=obligations,
            deployable_purchase_cash=deployable,
            remediation_shortfall=restoration,
            remediation_id=(prior_remediation_id or event_id) if remediation_active else None,
            restoration_cash_confirmed=cash_restoration_confirmed,
            retained_remediation_shortfall=retained_shortfall if funding.reasons else None,
            maximum_fundable_cash=funding.maximum_fundable_cash,
            uncovered_obligation_gap=funding.uncovered_gap,
            maximum_funding_plan=funding.plan,
            obligation_funding=funding.obligations,
            settled_coverage=coverage,
            new_exposure_blocked=qualified < target
            or purchase_blocked
            or funding_infeasible
            or remediation_active
            or bool(funding.reasons),
        )


@dataclass(frozen=True)
class _Restoration:
    triggered_at: datetime
    baseline: LiquidityOutcome
    latest: LiquidityOutcome

    def new_payment(self, coverage: tuple[SettledObligationCoverage, ...]) -> bool:
        receipts = {item.receipt_id for item in self.baseline.settled_coverage}
        return any(item.receipt_id not in receipts for item in coverage)

    def recheck(self, snapshot: ReconciledPositionSnapshot) -> tuple[bool, bool]:
        """Return whether prior proof survives and whether net sale proceeds advanced."""

        def proceeds(facts: ReconciledPositionSnapshot) -> dict[tuple[str, str], NetSale]:
            return {
                key: sale
                for key, sale in effective_sales(facts, after=self.triggered_at).items()
                if sale.proceeds > 0
            }

        previous = proceeds(self.baseline.position_snapshot.snapshot)

        def advanced(sales: dict[tuple[str, str], NetSale]) -> bool:
            return any(
                key not in previous or sale.proceeds > previous[key].proceeds
                for key, sale in sales.items()
            )

        current = proceeds(snapshot)
        if not self.latest.restoration_cash_confirmed:
            return False, advanced(current)
        # Every contributing sale must survive, including earlier partial progress.
        # Only proceeds beyond the last shortfall can count as fresh progress.
        credited = proceeds(self.latest.position_snapshot.snapshot)
        intact = all(
            key in current
            and current[key].quantity <= sale.quantity
            and current[key].proceeds >= sale.proceeds
            for key, sale in credited.items()
        )
        prior_proof = advanced(credited) or self.new_payment(self.latest.settled_coverage)
        return intact and prior_proof, advanced(current)


def _last_restoration(history: tuple[LiquidityOutcome, ...]) -> _Restoration | None:
    """A discharge drops the ID, but its original committed cash evidence remains visible."""
    recovery: _Restoration | None = None
    for item in sorted(history, key=lambda row: row.position_snapshot.snapshot.cutoff_at):
        if item.qualified_cash is None:
            continue
        if item.restoration_cash_confirmed:
            if recovery is not None:
                recovery = _Restoration(recovery.triggered_at, recovery.baseline, item)
        elif item.remediation_id is not None:
            triggered_at = item.position_snapshot.snapshot.cutoff_at
            if recovery is not None and recovery.baseline.remediation_id == item.remediation_id:
                triggered_at = recovery.triggered_at
            recovery = _Restoration(triggered_at, item, item)
    return recovery


def _outstanding_obligations(
    obligations: tuple[DatedCashObligation, ...],
    command: LiquidityCommand,
    history: tuple[LiquidityOutcome, ...],
) -> tuple[tuple[DatedCashObligation, ...] | None, tuple[SettledObligationCoverage, ...]]:
    retained: dict[str, SettledObligationCoverage] = {}
    for previous in history:
        for receipt in previous.settled_coverage:
            if receipt.receipt_id in retained and retained[receipt.receipt_id] != receipt:
                return None, ()
            retained[receipt.receipt_id] = receipt
    if len({item.receipt_id for item in command.settled_coverage}) != len(command.settled_coverage):
        return None, ()
    for receipt in command.settled_coverage:
        if (
            receipt.evidence.problem_codes(
                command.position_snapshot.cutoff_at, require_current_completeness=False
            )
            or receipt.receipt_id in retained
            and retained[receipt.receipt_id] != receipt
        ):
            return None, ()
        retained[receipt.receipt_id] = receipt
    remaining = {item.obligation_id: item.amount for item in obligations}
    for receipt in retained.values():
        if receipt.obligation_id not in remaining:
            return None, ()
        remaining[receipt.obligation_id] -= receipt.amount
        if remaining[receipt.obligation_id] < 0:
            return None, ()
    return (
        tuple(
            item.model_copy(update={"amount": remaining[item.obligation_id]})
            for item in obligations
            if remaining[item.obligation_id] > 0
        ),
        tuple(retained[key] for key in sorted(retained)),
    )
