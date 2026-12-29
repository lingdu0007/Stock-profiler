"""Effective broker sale quantities and proceeds shared by portfolio protections."""

from datetime import datetime
from decimal import Decimal
from typing import NamedTuple

from stock_profiler.modules.position_management.contracts import (
    ReconciledPositionSnapshot,
    ledger_entry_evidence_is_visible,
)


class NetSale(NamedTuple):
    quantity: Decimal
    proceeds: Decimal


def effective_sales(
    snapshot: ReconciledPositionSnapshot, *, after: datetime
) -> dict[tuple[str, str], NetSale]:
    """Apply visible additive corrections to their account-local original fill."""
    entries = snapshot.authoritative_ledger
    indexed = {(entry.account_id, entry.entry_id): entry for entry in entries}
    totals: dict[tuple[str, str], NetSale] = {}
    for entry in entries:
        if not ledger_entry_evidence_is_visible(entry, snapshot.cutoff_at):
            return {}
        root = entry
        visited: set[str] = set()
        while root.corrects_entry_id is not None:
            if root.entry_id in visited:
                return {}
            visited.add(root.entry_id)
            target = indexed.get((root.account_id, root.corrects_entry_id))
            if target is None:
                return {}
            root = target
        if root.entry_type == "FILL" and root.occurred_at > after:
            key = (root.account_id, root.entry_id)
            prior = totals.get(key, NetSale(Decimal(0), Decimal(0)))
            totals[key] = NetSale(
                prior.quantity + entry.quantity_delta, prior.proceeds + entry.cash_delta
            )
    return {key: sale for key, sale in totals.items() if sale.quantity < 0}
