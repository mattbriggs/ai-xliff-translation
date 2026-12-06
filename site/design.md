# Design

Fixed stage chain, no planner:

```mermaid
flowchart LR
    A[Read] --> B[Secure parse]
    B --> C[Input schema]
    C --> D[Inventory]
    D --> E{Eligibility and profile}
    E -->|skip| R[Report]
    E -->|block| X[Blocking finding]
    E -->|eligible| F[Protect codes]
    F --> G[Bounded provider attempts]
    G --> H{Token and structure gate}
    H -->|accepted| I[Build targets locally]
    I --> J[Validate whole document]
    J --> K{Release gate}
    K -->|pass| L[Atomic publish]
    K -->|fail| X
    X --> R
    L --> R
```

| Layer | Package | Rule |
|---|---|---|
| Contracts | `xliff_ai.contracts` | Pydantic, `extra="forbid"`, frozen. No credentials or text fields in reports. |
| Domain | `xliff_ai.domain` | Eligibility, profile, token ledger, reconstruction, preservation. No transport, no publishing. |
| Ports | `xliff_ai.ports` | `TranslationProvider`, `XliffRepository`, `ReportSink` protocols. |
| Adapters | `xliff_ai.adapters` | Secure parser, local XSD validation, writer, atomic files, providers. |
| Application | `xliff_ai.application` | Stage functions and the orchestrator. |

## Unit state machine

```mermaid
stateDiagram-v2
    [*] --> Inventoried
    Inventoried --> Skipped: ineligible
    Inventoried --> Blocked: unsupported
    Inventoried --> Requested: eligible
    Requested --> Candidate: response
    Requested --> Blocked: retries exhausted
    Candidate --> Accepted: tokens and structure valid
    Candidate --> Requested: rejected, retry left
    Candidate --> Blocked: rejected, none left
    Accepted --> Validated: document checks pass
    Accepted --> Blocked: document checks fail
    Validated --> Exported
```

Invalid transitions raise `InvalidTransition`.

## Token grammar

Codes are replaced by `⟦N⟧` (open), `⟦/N⟧` (close), `⟦N/⟧` (standalone). A candidate is
accepted only if it contains exactly the expected tokens, once each, with valid nesting and
pairing. Source text containing `⟦` or `⟧` is blocked (`TOKEN_COLLISION`).

## Failure policy

* Local blockers (unsupported constructs, token collisions, locale conflicts, empty-target
  policy) are found **before the first provider call**; nothing is sent for a doomed run.
* A unit with exhausted retries is blocked; remaining units are still attempted so one report
  lists every failing unit.
* Authentication failure or an exceeded run-time limit stops the run; unattempted units are
  blocked `RUN_ABORTED`. Accepted units stay `ACCEPTED` and count as `accepted_unpublished`.
* The deadline is checked after provider return and after document validation; a late response
  or late validation cannot lead to publication. An already-running provider call is not
  preempted.
* `KeyboardInterrupt` writes the report, publishes nothing, and propagates.
* Output and report each use an atomic file replace. Their publication is not atomic as a pair;
  see [Operations](operations.md#recovery).
