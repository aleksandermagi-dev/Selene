# Selene: source to reviewed knowledge

A resettable, public-safe demonstration for potential commercial pilots.
The fictional company and both policy documents are original synthetic
fixtures in `src/selene/knowledge_reliability_demo.py`. No outside dataset is
downloaded, and no private evidence is included.

## Run it

From the repository, with Python 3.11+:

```powershell
npm run demo:knowledge
```

Open `http://127.0.0.1:8878` in a desktop browser. No npm install, production
build, sidecar, credentials, or installed Selene executable is needed for this
command. Without npm, the equivalent is:

```powershell
python scripts/run_knowledge_reliability_demo.py --serve
```

The server listens **only on loopback**. Close it with Ctrl+C. A different local
port can be selected with `--serve --port 8879`; it cannot be configured to bind
a public or LAN interface. This small recording server is not a deployed pilot
service or a replacement for Selene's authenticated runtime.

The first real run completes before the page opens. **Next**, **Back**, and
the six step tabs replay immutable snapshots of those actual state transitions;
they do not enact fresh approvals. **Replay from start** resets the presentation.
**Run fresh workflow** executes the entire real sequence again in a new empty
temporary database, deletes that database, and replaces the snapshots. Reloading
the page shows the most recent completed run.

Portable, standalone HTML for sharing or recording without a running server:

```powershell
python scripts/run_knowledge_reliability_demo.py --html aurora-knowledge-demo.html
```

This explicitly requested output contains synthetic data only. It supports step
replay but disables fresh execution. Omitting flags prints the same deterministic
report as JSON. No output file is written by default.

## Three-minute recording script

Use a desktop browser at normal zoom, preferably a full window. The screen is
responsive; a phone-width view stacks the cards and requires scrolling.
Keep technical receipts collapsed and expand the teaching-purpose section when
discussing why and uncertainty.

1. **0:00–0:25 — Source v1.** “This fictional policy says Aurora Tools batteries
   have a 30-day replacement period. The source has a version, attributed
   location, and fingerprint. Importing it has not made it usable knowledge.”
2. **0:25–1:05 — Teach & verify.** “The existing Acquire, Integrate, Express
   pathway records concepts, vocabulary, scope, and an original-language
   reconstruction. The 45-day example falls outside this window. Source
   statements stay separate from inference. The evidence includes limits and
   a counterexample, with source alignment and a non-parroting check.”
3. **1:05–1:30 — Approve v1.** “Even complete evidence does not automatically
   activate knowledge. The real reviewed retention gate records explicit
   approval. The approved-knowledge answer pathway now answers 30 days and
   supplies its provenance.”
4. **1:30–2:00 — Open correction.** “Policy v2 changes the window to 60 days.
   A real correction descendant opens. The 30-day version remains historical,
   but it is withheld from ordinary use while the correction is unresolved.
   We do not keep serving an obsolete answer or silently overwrite it.”
5. **2:00–2:30 — Review v2.** “The new version must pass its own teaching and
   evidence review. Now the same 45-day example is inside the window. It still
   does not establish refund or repair eligibility. It is not active yet.”
6. **2:30–3:00 — Approve v2.** “The same normal question now produces 60 days.
   There is exactly one active lineage winner. The 30-day ancestor and both
   source versions remain visible.”

Closing: **“This does not merely retrieve documents. It controls what becomes
usable knowledge, checks learning evidence, preserves provenance, and versions
reviewed corrections instead of silently overwriting knowledge.”**

## What actually runs

| Step | Existing owner / entry point | Visible evidence |
| --- | --- | --- |
| Source-bound proposal | `module_router.py`: `comprehension.concepts.propose` → `comprehension_integration.py` | Claim, source roles, references, class and scope |
| Acquire | `teaching.lifecycle.acquire` → `teaching_lifecycle.py` | Concepts, vocabulary, uncertainties, distinctions |
| Integrate | `teaching.lifecycle.integrate` → `teaching_lifecycle.py`, using `intelligence_os.py` | Application scope, relationship map, purpose/why, bounded confidence |
| Express / evaluate | `teaching.lifecycle.express` → existing `evaluate_understanding` | Reconstruction, distinct application, limits, counterexample, correction response, alignment, non-parroting receipt |
| Reviewed retention | `teaching.lifecycle.approve` → existing concept decision owner | Explicit Aleks approval and available knowledge resource |
| Ordinary approved-knowledge selection | `comprehension.turn.packet` | Only eligible approved knowledge, answer basis and claim evidence |
| Answer expression | `native_language_organ.py`: `realize_native_language` | Actual NLO-produced answer, not UI-authored policy text |
| Correction | `comprehension.concepts.decide`: `reopen_for_revision` | Parent/root ancestry, reason, unresolved suppression |
| Correction approval | Same complete lifecycle and approval route | Superseded parent, one active winner, ancestry receipt |

The new module only orchestrates these calls and projects their receipts. The
HTML supplies labels and navigation, not answers or a second learning engine.
The older `demo:public` showcase remains unchanged and still stops before
approval. This additional showcase exercises approval **only in disposable
synthetic state** under Aleks's request for this scenario.

## Boundaries and accurate commercial wording

- The learning evidence is **prepared original-language material** supplied to
  the real evaluator. Do not say Selene autonomously discovered the policy or
  proved semantic understanding from scratch.
- The existing checks establish **structural evidence sufficiency**, source
  alignment confirmation, and reviewed gating. They are not an infallible
  semantic fact checker. Reviewer judgment remains important.
- The demo simulates the existing **Aleks-controlled approval actor**; it does
  not implement organization-specific roles, multi-tenant permissions, or a
  commercial administrator identity.
- The answer uses the existing approved-comprehension/NLO machinery that
  supplies knowledge to Chat. It is **not a resident Chat activation**, live
  interaction with Selene, or a benchmark of general model capability.
- The fictional policies are **document-version bounded**, not claims about a
  real company's forever-current policy. A pilot needs explicit freshness,
  source authentication, scope, reviewer authority, and correction operations.
- Final answer provenance includes inherited v1 and revision v2 references.
  **v2 supports the current 60-day statement; v1 is ancestry**, not evidence that
  the new deadline was already in v1. Source roles preserve that distinction.
- No configured resident path is read. Every execution creates an explicit
  new temporary SQLite path, initializes schema without seeds/imports, closes
  the connection, and deletes the directory before returning its report.
- No personal Memory, corpus, resident conversations, identity/governance
  mutations, credentials, external requests, training, or autonomy are involved.
- The loopback screen exposes only `/` and an empty, same-origin, token-protected
  `/run`. It accepts no user teaching payload, database path, or general API call.

Safest pilot claim: **“Selene has an implemented reviewed-knowledge lifecycle
with inspectable learning evidence, explicit retention, source provenance, and
correction ancestry. This synthetic demonstration exercises that lifecycle and
its approved-knowledge answer path end to end.”**

## Focused verification

```powershell
python -m pytest tests/test_knowledge_reliability_demo.py tests/test_public_safe_showcase.py tests/test_teaching_correction_lineage.py -q
```

New checks cover isolation even with a poisoned resident-path environment,
temporary database cleanup, no Memory/corpus/Chat/Dream records, evidence and
approval prerequisites, withholding while correction is unresolved, sole v2
winner, actual 60-day answer basis, preserved parent/provenance/ancestry,
deterministic fresh runs, portable HTML escaping, and loopback endpoint guards.
The adjacent tests keep the original showcase and correction behavior intact.
These are synthetic machinery checks, not a stressful live assessment.
