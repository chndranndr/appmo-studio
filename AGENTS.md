# APPMO Studio — Agent Harness & Repository Map

> **Principle (Harness Engineering):** Repository knowledge is the system of record. Any decision, plan, contract, or work status that is not written in this repository does not exist in the next session. Keep this file a concise map; push deep details into the linked docs below.

---

## 1. Repository Map (Progressive Disclosure)

Read only the document that matches your current branch of work:

- **Session pickup, active tasks, blockers, next steps:** [`docs/exec-plans/active/status.md`](docs/exec-plans/active/status.md) — **read at the start of every session**.
- **Target system architecture, component boundaries, NFRs:** [`architecture.md`](architecture.md) — read before modifying API contracts, schemas, engines, or frontend/plugin bridges.
- **Product requirements, user flows, metrics, roadmap:** [`prd_appmo_studio.md`](prd_appmo_studio.md) — read when resolving scope, UX behavior, or milestone exit criteria.
- **Completed execution plans & historical decisions:** `docs/exec-plans/completed/` — consult for past context; never re-open without reason.
- **CI source of truth:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and [`.github/workflows/build-plugin.yml`](.github/workflows/build-plugin.yml).

### Codebase Layout
- `services/api/` — Python 3.12 FastAPI backend (`uv`), Pydantic v2 schemas (`app/schemas/`), Stage 1 Planner (`app/planner/`), Stage 2 Symbolic Engines (`app/engine/`), routes (`app/routes/`), SQLAlchemy 2.0 SQLite store (`app/storage/db.py`), tests (`tests/`).
- `apps/web/` — Static Vite + React 19 + TypeScript + Tailwind SPA (`pnpm`, zero SSR, `base: "./"` for JUCE embedding).
- `apps/plugin/` — V1 JUCE 8 CMake VST3/AU/Standalone wrapper embedding `apps/web/dist`.
- `ml/` — Offline 5-stage MIDI curation (`ml/scripts/01..05`), training configs (`ml/configs/`), license auditor (`ml/scripts/audit_license.py`), and strictly separated `ml/data/rd/` vs `ml/data/commercial/`.

---

## 2. Hard Invariants

1. **Runtime MIDI performance:** Use `symusic` in `services/api/`; keep `music21` out of the runtime API hot path (offline `ml/` scripts only).
2. **Static SPA portability:** Keep `apps/web/` 100% static (zero SSR) and route all export/DAW interactions through `apps/web/src/lib/hostBridge.ts`.
3. **License firewall:** Keep `ml/data/rd/` (GigaMIDI, MidiCaps, Aria-MIDI) strictly isolated from `ml/data/commercial/` and production configs. Exclude GPL/copyleft packages (e.g., `musiclang-predict`).
4. **Schema v1.1 & lock integrity:** Preserve all Pydantic v2 invariants in `blueprint.py` and guarantee 100% exact `NoteEvent` preservation on locked tracks and unselected bars during `/v1/mutate`.
5. **Local GPU safety:** Serialize GPU inference behind `asyncio.Semaphore(1)` and stay within `≤ 6.5 GB` VRAM (`bf16`, `torch.inference_mode()`).

---

## 3. Persistent Execution Status & Session Handoff

Maintain continuous context across sessions in [`docs/exec-plans/active/status.md`](docs/exec-plans/active/status.md):

1. **Session Start:** Read `docs/exec-plans/active/status.md` first to load current phase, active tasks, known gaps, and the exact next action.
2. **During Work:** Record new architectural decisions in `architecture.md` (or `docs/exec-plans/active/`) as soon as they are made.
3. **Session End / Milestone Handoff (Mandatory):** Before finishing your turn, update `docs/exec-plans/active/status.md` with:
   - Completed items and modified files.
   - Current verification status (pass/fail per gate).
   - Unresolved blockers, open questions, or architectural drift.
   - Concrete, copy-pasteable **Next Steps** so a fresh session can resume immediately with zero rediscovery.
4. **Archival:** When a milestone or plan finishes, move its detailed plan to `docs/exec-plans/completed/<YYYY-MM-DD>-<slug>.md` and keep `status.md` concise.

---

## 4. Self-Verification Loop (Mandatory Before Done)

Every code change MUST pass a **tight self-verification loop** before you report completion:

```text
Edit Code ──► Run Relevant Gates ──► Any Red? ──(Yes)──► Diagnose Root Cause ──► Fix ──► Re-run
                                        │
                                      (No — All Green)
                                        ▼
                       Update docs/exec-plans/active/status.md ──► Done
```

### Verification Commands (Run from Repo Root)

- **Backend Lint (Ruff):**
  ```powershell
  uv run --project services/api ruff check services/api/app services/api/tests ml/scripts/audit_license.py ml/scripts/train_sft_lora.py ml/scripts/train_dpo.py
  ```
- **Backend Unit & Integration Tests (Pytest):**
  ```powershell
  uv run --project services/api pytest services/api/tests -v
  ```
- **License Firewall Audit (whenever touching dependencies, `ml/configs/`, or `ml/data/commercial/`):**
  ```powershell
  uv run --project services/api python ml/scripts/audit_license.py --repo-root .
  ```
- **Frontend Typecheck & Static Production Build (`apps/web`):**
  ```powershell
  pnpm --dir apps/web run build
  ```

### Loop Rules
- **Run all gates affected by your change** (run all four when touching shared contracts, schemas, or cross-stack features).
- **Fix failures autonomously:** If any command exits non-zero, read the exact error, fix the root cause (never silence tests or weaken assertions to force green), and re-run until every gate exits `0`.
- **Add regression tests** for every bug fix or new invariant before closing the loop.
- **Blocked protocol:** If a gate cannot turn green due to an external blocker (missing GPU weights, missing API key, broken external tool), stop the loop, report the exact failing command and error, and log the blocker in `docs/exec-plans/active/status.md`.
