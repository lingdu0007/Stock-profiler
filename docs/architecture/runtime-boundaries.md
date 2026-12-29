# Runtime Boundaries

Stock Profiler is a modular monolith. HTTP, CLI, scheduler, worker, and
migration entrypoints load the same Python package and emit one version bundle.
The D0 synthetic seam exposes one replayable decision-case interface only.
Bootstrap composes adapters behind module-owned framework and ledger ports.
The decision-case module owns orchestration and domain outcomes; it does not
import adapters or SQLAlchemy. Only the persistence adapter interprets the
opaque transaction handle passed through the ledger port.

Application-owned runtime state uses one SQLite file through SQLAlchemy and
Alembic. M-Agent receives a distinct SQLite path through `SQLiteRunStore`.
There is no shared table and no cross-database transaction.

The host owns the frozen business identity, deterministic validation,
append-only decision event, stage-result ledger, correction lineage, and formal
report projection. M-Agent owns the
durable framework Run. A framework `SUCCEEDED` state is not publication: the
host validates typed output, durably commits the append-only event, then
publishes its report projection in a separate application transaction. A report
is readable only after it references that committed event; a report-projection
failure leaves the durable event without a readable report. An existing
nonterminal M-Agent Run is resumed under its original identity, while framework
states, host validation outcomes, business commits, publication, notifications,
and corrections retain their own append-only phase records.

Governed D0 cases record qualification and portfolio authorization in separate
stages. Neither approval nor denial replaces the original business or lifecycle
outcome. Non-success business prerequisites cannot create statistical
authorization; established deterministic protection remains independently
readable. Evidence must have been available by the original frozen knowledge
cutoff, even when execution is delayed. This includes portfolio snapshots,
user confirmations, risk-relaxation proof, inherited authorization evidence,
and every retained alert. A forward portfolio authorization freezes the
selected portfolio snapshot shown to the user and a complete activation snapshot
that follows that confirmation; the latter retains the same complete account
scope and selection and exactly binds the successor risk budget's effective
instant. A synthetic risk-budget relaxation proof retains at least twenty
consecutive normal-market sessions from one immutable synthetic calendar map,
including each session's ordinal and close time. It must be available before the
user's renewed confirmation, remain current at that confirmation, and bind the
successor's next calendar-defined monthly activation snapshot and cutoff. Invalid or timezone-less
governed cutoffs are rejected and audited before creating a Run. Reading a saved
qualification outcome is historical replay, not a new grant or activation.

Version 8.1 frozen cases add a distinct issuer-concentration stage using the
saved deterministic portfolio authorization and reconciled position snapshot.
Issuer exposure aggregates current market value across the selected accounts;
the denominator is reconciled account equity less explicit, evidenced
liquidation costs in the snapshot currency. Thresholds have no engine defaults.
At the target boundary there is no concentration action; above target through
the inclusive hard boundary, new exposure is blocked without a sell direction.
Above the hard boundary a persistent reduction obligation freezes per-security
quantity caps and its originating policy identity. Later price, cash or account
changes cannot relax an unexecuted cap. Open sell orders do not release exposure;
reconciled fills reduce the remaining quantity, while unavailable execution
retains the direction, target and current gap.
Asymmetric fills do not redistribute the original caps between securities.
The host tightens existing caps only when their remaining market value would
still exceed the current target. Reconciled closing fills can discharge an
obligation even when the account no longer includes zero-quantity position
rows; a transfer or an unproven security-code lineage cannot do so.
Each obligation retains account-local quantity baselines and their cutoffs.
Newly covered accounts use their forward-effective admission time from the
frozen authorization chain. Their authoritative ledger reconstructs holdings
at that instant; only later account-local fills count toward execution.
Earlier sales of separate holdings cannot explain a decrease in the original
portfolio's obligation, and internal transfers after admission are not counted
twice merely because the first concentration snapshot arrives later.

Missing evidence, incompatible prices for the same security, nonpositive net
equity and unavailable quantity-basis conversion fail closed. Quantity-changing
corporate actions after an obligation starts preserve the original target with
an unknown execution gap until its basis can be reconciled. Historical account
expansion retains covered obligations. A narrowed scope with an uncovered
obligation receives only a blocking reason, never the inaccessible obligation
details. Out-of-order snapshots cannot replace newer obligations. These saved
facts distinguish valuation eligibility from execution uncertainty: an unrelated
cost-basis defect does not suppress a hard breach supported by authoritative
current value and equity. Scope-only denial records cannot erase an existing
obligation when the full account scope is subsequently restored: incomplete-scope
denial projections do not advance persistent obligation state. The saved
facts use the existing event/publication boundary and read-only report scope;
corrections preserve them without re-adjudication. No order-writing or personal
activation capability is introduced.

A changed downside grid also binds a distinct action-policy version and immutable
requalification evidence: a historical out-of-sample result and a locked
forward confirmation must both predate the user confirmation and be available
by the frozen cutoff. Reusing an action-policy version with a different grid or
substituting the user confirmation for the locked forward record fails closed.
Each requalification proof identity binds one exact retained proof regardless
of which proof-identity field carries it; any later same-owner,
same-visibility case that would attach one of those identities to different
proof content fails closed without returning retained evidence.

Governed D0 commands supply an explicit `QualificationPolicy` inside their
capability version. Its contract version, policy version, original synthetic
provenance and clock parameters have no engine defaults. The complete policy
is frozen with the case and compared with the evidence version. A policy
version cannot be redefined within an existing scoped qualification history.
Accepted policy inputs retain a separate binding even when evidence or business
prerequisites deny qualification. That binding is provenance, not authorization;
a conflicting attempted redefinition does not replace or poison the original.
Missing, invalid or mismatched policy cannot grant authority or permit new
statistical use. This host accepts synthetic D0 policy only; it exposes no
personal policy authorization path.

New governance commands reject duplicate accounts, including their nested
evidence, before creating a business mapping or Run. Historical scope matching
uses account membership while retaining exact owner, visibility and every other
scope dimension. Stored account order and historical duplicate representations
are not normalized: their snapshots, fingerprints and original authorization
remain unchanged. Only a saved mapping or validated original-Run recovery can
reuse historical inputs; caller-supplied recovery markers are not new-request
authorization.

Policy-free historical snapshots remain deserializable without inserting a
policy field or changing their fingerprint. Saved reports remain historical
facts. If an original Run still needs host adjudication, absence of its original
policy closes the qualification gate with `QUALIFICATION_POLICY_REQUIRED`;
the host does not reconstruct a policy or substitute the demonstration fixture.
Explicit recovery must match the original durable Run, including the frozen
policy identity. Replaying a published business identity returns its original
report, even if the caller supplies another policy. Corrections likewise retain
the original policy and authorization snapshot, never re-adjudicating either.

Original frozen snapshots preserve build provenance across recovery. An
unmapped historical Run from another build closes the publication gate until
the original snapshot can be validated against that exact durable Run. The
pinned M-Agent adapter uses a read-only metadata inventory solely to veto
unsafe replacement creation; it neither adopts unknown Runs from SQL nor
reconstructs missing provenance. Normal recovery uses the public Run store.

The host pins the official M-Agent 0.5.1 wheel and its digest in the dependency
lock. New synthetic cases bind that identity. Healthy Runs created by the exact
previously pinned 0.5.0 wheel can be read or resumed with their original frozen
snapshot, Definition, input, checkpoint and Run identity. The explicit recovery
input is compared against the current template without rewriting the original;
unknown release identities and missing original Runs fail closed. Saved events,
qualification evidence and report fixtures keep their original runtime identity.

The version 8 frozen case accepts `PORTFOLIO_STRESS_ASSESS` with an existing
portfolio authorization and a complete selected-account position snapshot.
Its explicit risk-budget calculation policy binds a conservative proportional
disposal-friction ratio and a simultaneous adverse price shock equal to the
highest registered downside-grid boundary. No personal thresholds or policy
fallback are supplied by the engine. Historical policy-free authorizations
remain readable but cannot establish a known stress result.
Calculation-policy identities cannot be redefined and registration must precede
confirmation. New assessments require the current effective authorization;
expired authorizations retain protection without admitting new exposure.
Lower friction or a lower stress shock invokes the existing risk-relaxation
evidence gate, which also refuses an unfinished stress restoration obligation.

Gross stress includes every reconciled stock exposure, independently of its
origin, sellability, cost basis, or model result. Estimated disposal friction
also reduces the reconciled account equity to net liquidation equity.
Target-inclusive normal and hard-inclusive buffer states preserve the
original business result. A hard breach records a portfolio-level restoration
obligation rather than selecting a security for liquidation. Subsequent
snapshots retain that obligation through missing valuation evidence; a
reconciled sale and a satisfied target are required to mark it satisfied.
Additive broker corrections are applied before counting an effective sale;
a later reversal or corrected monetary evidence reopens its retained obligation
for target reevaluation. Saved effective fill quantities, proceeds, and ledger
correction identities distinguish corrections from ordinary market changes.
Cost-only corrections do not reactivate obligations; the correction gate tracks
added stock quantity or reduced cash, not bookkeeping cost basis.
Stricter successor targets
apply to outstanding obligations. A residual restoration gap describes the
shortfall even after all verified sellable quantities, without creating a
security allocation or treating hypothetical sales as completed execution.
Reports expose the saved calculation policy, contribution amounts, cutoff,
blocking state, and obligation. Report corrections retain the original
stress decision. The authenticated report view does not recalculate it.

The upstream store performs its own atomic schema migration. Before opening a
real old store, stop every writer, take a consistent backup and upgrade every
process together. Mixed writers, downgrade of a migrated file, and reconstructing
damaged history are unsupported. Historical ownership collisions or unsupported
schemas raise `RunStoreIntegrityError`; they require an explicit recovery
decision using retained evidence, not a replacement Run. Rollback requires the
pre-upgrade backup and must not silently discard later Runs. The synthetic
compatibility tests install the exact official historical wheel in an isolated
environment to generate history; no neighboring runtime source is used.

Corrections append changed evidence, its source and reason, and independent
evidence clocks and cutoff. They reference the original event and evidence
without rewriting the original Run, report, outcome, or cutoff. Each report
version remains independently readable.
Scoped corrections retain the original projection contract and qualification
snapshot. They do not re-adjudicate authorization or add qualification history.

Liquidity D0 cases use the explicit `8.2.0` frozen host contract. The host
reconciles their complete position snapshot before applying a retained,
parameterized reserve policy. Broker-final trading cash already excludes
unfinished-buy reserves; the report preserves those reserves separately rather
than deducting them twice. Cash reserve calculations and deadline funding use
fixed-context decimal arithmetic, never browser arithmetic or model estimates.
Deadline funding is hypothetical: legal quantities, cost terms and settlement
times do not credit current cash. A time-expanded account network enforces
verified transfer capacity and timing without reusing money across obligations.
Each disposal distinguishes its net proceeds from its deadline-funding contribution.
Unknown funding evidence is distinct from a known funding gap.

Liquidity outcomes, their original remediation identity, external settled-payment
receipts and frozen authorization evidence are retained in original committed
events. Business failure or authorization expiry cannot release deterministic
protection or grant new exposure. Partial restoration retains the original
obligation identity. The normal target is recalculated from the current
reconciled equity under the frozen formula, not latched as a nominal amount.
A valuation-only change cannot discharge the obligation: release requires
confirmed cash restoration backed by a retained sale fill or a newly settled
external obligation payment, as well as complete funding evidence.
Discharge checks use the latest confirmed cash progress; an earlier insufficient
partial fill cannot be reused to discharge the obligation after repricing.
The host retains confirmed cash progress while funding evidence is repaired.
It rechecks the credited fills even after discharge, applying broker corrections
to the original fill in the same account. Only net sales with positive proceeds
can support cash restoration. If a correction removes that support, the host
reassesses the original obligation against the current target and any independent
sales or settled payments. Replays still return the original reports.
Rejected snapshots cannot broaden the authoritative protection scope.
Unknown disposal terms preserve independently known cash deficits and valid
settled payments. Account expansion retains same-owner, same-visibility
protection history; omitting accounts with retained protection fails closed
without returning those accounts' historical shortfalls.
Report corrections preserve the original adjudication.
The report-only contract neither submits orders nor treats future income,
unsettled deposits, unused credit or outside assets as available funding.

The HTTP transport returns Pydantic DTOs from `/api/v1`. Version diagnostics
identify the installed build, while the static safety-capabilities diagnostic
reports the official single-user, non-public-recommendation, and no-order-
writing invariants without offering an action. A read-only report route requires
an opaque Passkey session; browser enrollment requires a ten-minute
host-console bootstrap or recovery grant and has no public registration page.
The host console is a direct CLI operation, not a public HTTP endpoint. Caddy
terminates same-origin TLS for the configured private hostname before serving
the PWA and `/api/v1`.
The React client is generated from the OpenAPI 3.1 document and renders only
the committed report projection and its saved stage outcomes. The PWA precaches static assets only, has no
runtime API cache configuration, and private API responses use `no-store`.
