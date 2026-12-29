from copy import deepcopy
from decimal import Decimal

import pytest
from test_liquidity_protection import (
    append_cash_fill,
    cash_result,
    liquidity_payload,
    next_cash_snapshot,
    set_liquidity_cash,
)
from test_portfolio_authorization import (
    next_portfolio_proposal,
    portfolio_case_payload,
    portfolio_confirmation_command,
    portfolio_proposal,
)
from test_position_state_reconciliation import (
    position_snapshot_command,
    refresh_current_position_evidence,
)
from test_scoped_qualification import GovernanceClock

from stock_profiler.bootstrap.decision_cases import run_frozen_decision_case
from stock_profiler.bootstrap.settings import Settings


def test_failed_scope_expansion_cannot_poison_authoritative_restoration_scope(
    migrated_settings: Settings,
) -> None:
    payload = liquidity_payload(migrated_settings, "authorized-restoration-scope")
    first = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    invalid = deepcopy(payload)
    invalid["business_identity"] += ":invalid-expansion"
    invalid["case_id"] += "-invalid-expansion"
    invalid["access_scope"]["account_ids"].append("synthetic-account-8029")
    invalid["liquidity"]["position_snapshot"]["accounts"].append(
        position_snapshot_command()["accounts"][1]
    )
    failed = run_frozen_decision_case(migrated_settings, invalid, clock=GovernanceClock())
    assert failed.report is not None
    assert failed.report.result.liquidity is not None
    assert failed.report.result.liquidity.reasons == ("LIQUIDITY_POSITION_EVIDENCE_FAILED",)
    for attempt in range(2):
        valid = deepcopy(payload)
        valid["business_identity"] += f":valid-{attempt}"
        valid["case_id"] += f"-valid-{attempt}"
        execution = run_frozen_decision_case(migrated_settings, valid, clock=GovernanceClock())
        assert execution.report is not None
        outcome = execution.report.result.liquidity
        assert outcome is not None
        assert outcome.remediation_id == first.decision_event_id
        assert outcome.remediation_shortfall == Decimal("415.90")
        assert outcome.disposition == "REMEDIATION_REQUIRED"


def test_unknown_sale_terms_preserve_the_known_cash_restoration_deficit(
    migrated_settings: Settings,
) -> None:
    payload = liquidity_payload(migrated_settings, "unknown-disposal")
    payload["liquidity"]["sale_terms"] = []
    execution = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    assert execution.report is not None
    outcome = execution.report.result.liquidity
    assert outcome is not None
    assert outcome.disposition == "EVIDENCE_FAILED"
    assert outcome.maximum_fundable_cash is None
    assert outcome.remediation_shortfall == Decimal("415.90")
    assert outcome.remediation_id == execution.decision_event_id


def test_confirmed_empty_account_has_a_known_funding_gap(
    migrated_settings: Settings,
) -> None:
    payload = liquidity_payload(
        migrated_settings, "empty-account", obligations=portfolio_proposal()["cash_obligations"]
    )
    snapshot = payload["liquidity"]["position_snapshot"]
    account = snapshot["accounts"][0]
    account.update(account_equity="0", positions=[], open_orders=[], ledger_entries=[])
    for field in (
        "opening_ledger_cash",
        "ledger_cash",
        "trading_cash",
        "transferable_cash",
        "frozen_cash",
        "receivable_cash",
        "payable_cash",
    ):
        account["cash_state"][field] = "0"
    snapshot["annotations"] = []
    payload["liquidity"]["sale_terms"] = []
    execution = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    assert execution.report is not None
    outcome = execution.report.result.liquidity
    assert outcome is not None
    assert outcome.disposition == "FUNDING_INFEASIBLE"
    assert outcome.net_liquidation_equity == Decimal("0")
    assert outcome.maximum_fundable_cash == Decimal("0")
    assert outcome.uncovered_obligation_gap == Decimal("125.50")


def test_valid_payment_survives_an_unrelated_cost_evidence_failure(
    migrated_settings: Settings,
) -> None:
    obligations = portfolio_proposal()["cash_obligations"]
    payload = liquidity_payload(migrated_settings, "payment-with-failure", obligations=obligations)
    payload["liquidity"]["settled_coverage"] = [
        {
            "receipt_id": "synthetic-independent-payment",
            "kind": "EXTERNAL_SETTLED_PAYMENT",
            "obligation_id": obligations[0]["obligation_id"],
            "amount": "25.50",
            "evidence": payload["liquidity"]["position_snapshot"]["snapshot_evidence"],
        }
    ]
    payload["liquidity"]["cost_evidence"] = None
    first = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    assert first.report is not None
    assert first.report.result.liquidity is not None
    assert first.report.result.liquidity.disposition == "EVIDENCE_FAILED"
    later = deepcopy(payload)
    later["business_identity"] += ":recovered"
    later["case_id"] += "-recovered"
    later["liquidity"]["cost_evidence"] = later["liquidity"]["position_snapshot"][
        "snapshot_evidence"
    ]
    later["liquidity"]["settled_coverage"] = []
    recovered = run_frozen_decision_case(migrated_settings, later, clock=GovernanceClock())
    assert recovered.report is not None
    outcome = recovered.report.result.liquidity
    assert outcome is not None
    assert outcome.six_month_obligations == Decimal("100")
    assert len(outcome.settled_coverage) == 1


def test_valuation_only_target_change_does_not_confirm_restoration(
    migrated_settings: Settings,
) -> None:
    payload = liquidity_payload(migrated_settings, "valuation-restoration")
    set_liquidity_cash(payload, "200")
    first = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    later = deepcopy(payload)
    later["business_identity"] += ":repriced"
    later["case_id"] += "-repriced"
    later["knowledge_cutoff"] = "2042-05-18T16:00:00Z"
    snapshot = later["liquidity"]["position_snapshot"]
    snapshot["cutoff_at"] = later["knowledge_cutoff"]
    refresh_current_position_evidence(snapshot, later["knowledge_cutoff"])
    snapshot["accounts"][0]["account_equity"] = "500"
    snapshot["accounts"][0]["positions"][0]["market_price"] = "3"
    repriced = run_frozen_decision_case(migrated_settings, later, clock=GovernanceClock())
    assert repriced.report is not None
    outcome = repriced.report.result.liquidity
    assert outcome is not None
    assert outcome.normal_cash_target == Decimal("195")
    assert outcome.remediation_shortfall == Decimal("0")
    assert outcome.remediation_id == first.decision_event_id
    assert "RESTORATION_CONFIRMATION_REQUIRED" in outcome.reasons
    assert outcome.disposition == "REMEDIATION_REQUIRED"
    assert outcome.new_exposure_blocked is True
    assert outcome.deployable_purchase_cash == Decimal("0")


@pytest.mark.parametrize("path", ["funding-pending", "released", "valuation-only"])
def test_reversed_sale_cannot_release_cash_restoration_after_repricing(
    migrated_settings: Settings, path: str
) -> None:
    initial = liquidity_payload(migrated_settings, "synthetic-sale-correction")
    set_liquidity_cash(initial, "200")
    first = run_frozen_decision_case(
        migrated_settings, initial, clock=GovernanceClock(initial["knowledge_cutoff"])
    )
    assert first.report is not None and first.report.result.liquidity is not None
    assert first.report.result.liquidity.remediation_shortfall == 190
    assert first.report.result.liquidity.remediation_id == first.decision_event_id
    stages = [(initial, first)]
    if path != "valuation-only":
        sale = next_cash_snapshot(initial, 18)
        append_cash_fill(sale, "synthetic-restoring-sale", -25)
        if path == "funding-pending":
            sale["liquidity"]["sale_terms"][0]["evidence"]["validated_at"] = None
        sold = run_frozen_decision_case(
            migrated_settings, sale, clock=GovernanceClock(sale["knowledge_cutoff"])
        )
        assert sold.report is not None and sold.report.result.liquidity is not None
        progress = sold.report.result.liquidity
        assert progress.qualified_cash == 400 and progress.restoration_cash_confirmed
        if path == "funding-pending":
            assert progress.disposition == "EVIDENCE_FAILED"
            assert progress.remediation_id == first.decision_event_id
        else:
            assert progress.disposition == "AVAILABLE" and progress.remediation_id is None
        stages.append((sale, sold))

    final = next_cash_snapshot(stages[-1][0], 19)
    if path != "valuation-only":
        append_cash_fill(final, "synthetic-reversal", 25, corrects="synthetic-restoring-sale")
    account = final["liquidity"]["position_snapshot"]["accounts"][0]
    account["account_equity"] = "500"
    account["positions"][0]["market_price"] = "3"
    assessed = run_frozen_decision_case(
        migrated_settings, final, clock=GovernanceClock(final["knowledge_cutoff"])
    )
    assert assessed.report is not None and assessed.report.result.liquidity is not None
    result = assessed.report.result.liquidity
    assert result.position_snapshot.disposition == "RECONCILED"
    assert result.qualified_cash == 200 and result.normal_cash_target == 195
    assert result.remediation_shortfall == 0
    assert result.disposition == "REMEDIATION_REQUIRED"
    assert result.remediation_id == first.decision_event_id
    assert not result.restoration_cash_confirmed
    assert "RESTORATION_CONFIRMATION_REQUIRED" in result.reasons
    assert result.new_exposure_blocked and result.deployable_purchase_cash == 0
    for payload, saved in [*stages, (final, assessed)]:
        replay = run_frozen_decision_case(
            migrated_settings, payload, clock=GovernanceClock("2042-05-20T16:00:00Z")
        )
        assert replay.decision_event_id == saved.decision_event_id
        assert replay.framework_run_id == saved.framework_run_id
        assert replay.report == saved.report


def test_already_reversed_sale_is_not_fresh_evidence_when_purchase_fees_fall(
    migrated_settings: Settings,
) -> None:
    initial = liquidity_payload(migrated_settings, "synthetic-precorrected-sale")
    set_liquidity_cash(initial, "200")
    initial["liquidity"]["expected_purchase_fees"] = "5"
    first = cash_result(migrated_settings, initial)
    assert first.qualified_cash == 195 and first.remediation_id is not None
    later = next_cash_snapshot(initial, 18)
    append_cash_fill(later, "synthetic-original", -25)
    append_cash_fill(later, "synthetic-reversal", 25, corrects="synthetic-original")
    later["liquidity"]["expected_purchase_fees"] = "0"
    account = later["liquidity"]["position_snapshot"]["accounts"][0]
    account["account_equity"] = "500"
    account["positions"][0]["market_price"] = "3"
    result = cash_result(migrated_settings, later)
    assert result.qualified_cash == 200 and result.remediation_shortfall == 0
    assert result.remediation_id == first.remediation_id
    assert result.new_exposure_blocked and not result.restoration_cash_confirmed


@pytest.mark.parametrize("reverse_first", [True, False])
def test_reversing_either_contributing_sale_preserves_the_original_obligation(
    migrated_settings: Settings, reverse_first: bool
) -> None:
    initial = liquidity_payload(migrated_settings, "synthetic-earlier-sale")
    set_liquidity_cash(initial, "200")
    first = cash_result(migrated_settings, initial)
    partial = next_cash_snapshot(initial, 18)
    append_cash_fill(partial, "synthetic-partial", -10)
    assert cash_result(migrated_settings, partial).remediation_shortfall == 110
    sale = next_cash_snapshot(partial, 19)
    append_cash_fill(sale, "synthetic-completion", -15)
    assert cash_result(migrated_settings, sale).disposition == "AVAILABLE"
    reversed_sale = next_cash_snapshot(sale, 20)
    if reverse_first:
        append_cash_fill(reversed_sale, "synthetic-reversal", 10, corrects="synthetic-partial")
        reopened = cash_result(migrated_settings, reversed_sale)
        assert reopened.qualified_cash == 320 and reopened.normal_cash_target == 390
        assert reopened.remediation_id == first.remediation_id
        assert reopened.remediation_shortfall == 70
        repriced = next_cash_snapshot(reversed_sale, 21)
    else:
        append_cash_fill(reversed_sale, "synthetic-reversal", 15, corrects="synthetic-completion")
        repriced = reversed_sale
    account = repriced["liquidity"]["position_snapshot"]["accounts"][0]
    account["account_equity"] = "575" if reverse_first else "550"
    account["positions"][0]["market_price"] = "3"
    result = cash_result(migrated_settings, repriced)
    assert result.qualified_cash == (320 if reverse_first else 280)
    assert result.remediation_shortfall == 0
    assert result.disposition == "REMEDIATION_REQUIRED"
    assert result.remediation_id == first.remediation_id
    assert not result.restoration_cash_confirmed and result.deployable_purchase_cash == 0


@pytest.mark.parametrize("funding_pending", [True, False])
def test_reconciled_reversal_with_missing_costs_retains_the_original_obligation(
    migrated_settings: Settings, funding_pending: bool
) -> None:
    initial = liquidity_payload(migrated_settings, "synthetic-reversal-with-missing-costs")
    set_liquidity_cash(initial, "200")
    first = cash_result(migrated_settings, initial)
    assert first.remediation_id is not None
    sale = next_cash_snapshot(initial, 18)
    append_cash_fill(sale, "synthetic-sale", -25)
    if funding_pending:
        sale["liquidity"]["sale_terms"][0]["evidence"]["validated_at"] = None
    assert cash_result(migrated_settings, sale).restoration_cash_confirmed
    failed = next_cash_snapshot(sale, 19)
    append_cash_fill(failed, "synthetic-undo", 25, corrects="synthetic-sale")
    failed["liquidity"]["cost_evidence"] = None
    unavailable = cash_result(migrated_settings, failed)
    assert unavailable.reasons == ("LIQUIDITY_COST_EVIDENCE_FAILED",)
    assert unavailable.position_snapshot.disposition == "RECONCILED"
    assert unavailable.remediation_id == first.remediation_id
    assert not unavailable.restoration_cash_confirmed
    assert unavailable.new_exposure_blocked and unavailable.qualified_cash is None
    valid = next_cash_snapshot(failed, 20)
    snapshot = valid["liquidity"]["position_snapshot"]
    valid["liquidity"]["cost_evidence"] = snapshot["snapshot_evidence"]
    assert cash_result(migrated_settings, valid).remediation_id == first.remediation_id


@pytest.mark.parametrize("adjustment", ["unrelated-account", "extra-sale", "lost-proceeds"])
def test_only_adverse_changes_to_the_credited_account_sale_reopen_a_discharge(
    migrated_settings: Settings, adjustment: str
) -> None:
    initial = liquidity_payload(migrated_settings, "synthetic-account-sales", two_accounts=True)
    set_liquidity_cash(initial, "200")
    second = initial["liquidity"]["position_snapshot"]["accounts"][1]
    second["positions"][0]["market_price"] = "8"
    second["account_equity"] = "500"
    second["cash_state"].update(
        opening_ledger_cash="550", ledger_cash="100", trading_cash="100", transferable_cash="100"
    )
    first = cash_result(migrated_settings, initial)
    assert first.remediation_id is not None
    sale = next_cash_snapshot(initial, 18)
    # The same broker reference identifies an unrelated purchase in the second account.
    reference = second["ledger_entries"][0]["entry_id"]
    append_cash_fill(sale, reference, -40)
    assert cash_result(migrated_settings, sale).disposition == "AVAILABLE"
    intervening = next_cash_snapshot(sale, 19)
    assert cash_result(migrated_settings, intervening).disposition == "AVAILABLE"

    revised = next_cash_snapshot(intervening, 20)
    snapshot = revised["liquidity"]["position_snapshot"]
    if adjustment == "extra-sale":
        append_cash_fill(revised, "synthetic-increased-sale", -1, corrects=reference)
    else:
        account = snapshot["accounts"][1 if adjustment == "unrelated-account" else 0]
        account["ledger_entries"].append(
            {
                "entry_id": "synthetic-fee-correction",
                "entry_type": "FEE",
                "security_id": "XQZ-4017",
                "quantity_delta": "0",
                "cost_basis_delta": "0",
                "cash_delta": "-1",
                "occurred_at": "2042-05-20T15:00:00Z",
                "corrects_entry_id": reference,
                "correction_reason": "Synthetic settlement fee",
                "evidence": deepcopy(snapshot["snapshot_evidence"]),
            }
        )
        for field in ("ledger_cash", "trading_cash", "transferable_cash"):
            account["cash_state"][field] = str(Decimal(account["cash_state"][field]) - 1)
    for account in snapshot["accounts"]:
        position = account["positions"][0]
        position["market_price"] = "12"
        account["account_equity"] = str(
            Decimal(account["cash_state"]["ledger_cash"]) + Decimal(position["total_quantity"]) * 12
        )
    result = cash_result(migrated_settings, revised)
    assert result.position_snapshot.disposition == "RECONCILED"
    assert result.hard_cash_floor is not None and result.normal_cash_target is not None
    assert result.qualified_cash is not None
    assert result.hard_cash_floor < result.qualified_cash < result.normal_cash_target
    assert result.new_exposure_blocked
    if adjustment == "lost-proceeds":
        assert result.disposition == "REMEDIATION_REQUIRED"
        assert result.remediation_id == first.remediation_id
    else:
        assert result.disposition == "ZERO_DEPLOYABLE_CASH"
        assert result.remediation_id is None


def test_authorized_scope_expansion_preserves_restoration_and_settled_payments(
    migrated_settings: Settings,
) -> None:
    obligations = portfolio_proposal()["cash_obligations"]
    payload = liquidity_payload(migrated_settings, "before-expansion", obligations=obligations)
    set_liquidity_cash(payload, "200")
    payload["liquidity"]["settled_coverage"] = [
        {
            "receipt_id": "synthetic-before-expansion-payment",
            "kind": "EXTERNAL_SETTLED_PAYMENT",
            "obligation_id": obligations[0]["obligation_id"],
            "amount": "25.50",
            "evidence": payload["liquidity"]["position_snapshot"]["snapshot_evidence"],
        }
    ]
    first = run_frozen_decision_case(migrated_settings, payload, clock=GovernanceClock())
    proposal = next_portfolio_proposal()
    for field in ("snapshot", "activation_snapshot"):
        proposal[field]["accounts"] = [
            account
            for account in proposal[field]["accounts"]
            if account["account_id"] in proposal[field]["selected_account_ids"]
        ]
    authorization = run_frozen_decision_case(
        migrated_settings,
        portfolio_case_payload(
            migrated_settings,
            "liquidity-expanded-authorization",
            portfolio_confirmation_command(
                proposal,
                previous_authorization_id=payload["liquidity"]["authorization_id"],
            ),
        ),
        clock=GovernanceClock("2042-05-19T16:01:00Z"),
    )
    assert authorization.report is not None
    assert authorization.report.result.portfolio is not None
    assert authorization.report.result.portfolio.disposition == "APPROVED"
    expanded = deepcopy(payload)
    expanded["business_identity"] += ":expanded"
    expanded["case_id"] += "-expanded"
    expanded["knowledge_cutoff"] = "2042-05-19T16:00:00Z"
    expanded["access_scope"]["account_ids"].append("synthetic-account-8029")
    command = expanded["liquidity"]
    command["authorization_id"] = authorization.decision_event_id
    command["settled_coverage"] = []
    snapshot = command["position_snapshot"]
    second = position_snapshot_command()["accounts"][1]
    second["account_equity"] = "1050"
    second["cash_state"].update(
        opening_ledger_cash="900",
        ledger_cash="450",
        trading_cash="450",
        transferable_cash="450",
    )
    snapshot["accounts"].append(second)
    snapshot["cutoff_at"] = expanded["knowledge_cutoff"]
    refresh_current_position_evidence(snapshot, expanded["knowledge_cutoff"])
    command["sale_terms"].append(
        {
            **deepcopy(command["sale_terms"][0]),
            "account_id": second["account_id"],
        }
    )
    for term in command["sale_terms"]:
        term["transferable_at"] = expanded["knowledge_cutoff"]
        term["evidence"] = snapshot["snapshot_evidence"]
    execution = run_frozen_decision_case(migrated_settings, expanded, clock=GovernanceClock())
    assert execution.report is not None
    outcome = execution.report.result.liquidity
    assert outcome is not None
    assert outcome.six_month_obligations == Decimal("100")
    assert outcome.qualified_cash == Decimal("650")
    assert outcome.disposition == "REMEDIATION_REQUIRED"
    assert outcome.remediation_shortfall == Decimal("210.50")
    assert outcome.remediation_id == first.decision_event_id
    narrowed = deepcopy(expanded)
    narrowed["access_scope"]["account_ids"].pop()
    narrowed["liquidity"]["position_snapshot"]["accounts"].pop()
    narrowed["liquidity"]["sale_terms"].pop()
    for attempt in range(2):
        narrowed["business_identity"] = f"{expanded['business_identity']}:narrowed-{attempt}"
        narrowed["case_id"] = f"{expanded['case_id']}-narrowed-{attempt}"
        denied = run_frozen_decision_case(migrated_settings, narrowed, clock=GovernanceClock())
        assert denied.report is not None
        denied_outcome = denied.report.result.liquidity
        assert denied_outcome is not None
        assert denied_outcome.reasons == ("LIQUIDITY_HISTORY_SCOPE_INCOMPLETE",)
        assert denied_outcome.new_exposure_blocked is True
        assert denied_outcome.remediation_id is None
        assert denied_outcome.retained_remediation_shortfall is None
