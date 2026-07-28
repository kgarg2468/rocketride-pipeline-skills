# rocketride-pipeline-skills

Agent-facing [Agent Skills](https://docs.claude.com/en/docs/agents-and-tools/agent-skills) that
teach an AI agent to **build, run, and validate RocketRide pipelines** — reliably, even on a
weak/cheap model. They run against the **RocketRide MCP server** and ship into Claude Code, Codex,
Cursor, Windsurf, and other skill-aware clients, so a non-technical user's agent can turn a
plain-language request ("a chatbot that answers from my PDFs") into a valid, running pipeline.

> This is the **pipeline-builder** skill set (end-user / agent facing). It is distinct
> from `rocketride-node-skills` (developer-facing, for *authoring* RocketRide nodes). It reuses
> that repo's proven structure and Skill-Bench test harness.

> **Status: MCP v1 release candidate — not yet shipped.** 23 of a planned 26 MCP tools are
> registered in the pinned source snapshot; the final live capture is pending.
> `sql_query`, `graph_query`, and `vector_search` await final authoritative schemas, and
> `send_files` has an unresolved semantic conflict. These block `v1.0.0` / main promotion — see
> [Release status](#release-status-mcp-v1).

> **Provenance:** older briefs and tool-count references are historical. The checked-in generated
> contracts and live acceptance evidence are the v1 authority.

## Install

`install.sh` symlinks each skill in `skills/` into **both** canonical discovery directories:

| Host | Discovery directory |
|---|---|
| Claude Code | `~/.claude/skills` |
| Codex, Cursor ([docs](https://cursor.com/docs/skills)), Windsurf ([docs](https://docs.devin.ai/desktop/cascade/skills)) | `~/.agents/skills` |

```bash
./install.sh                       # symlink skills into ~/.claude/skills and ~/.agents/skills
./install.sh --check               # verify discovery, duplicates, MCP config, and contract checksums
./install.sh --check --skip-mcp-config   # same, but don't require rocketride-mcp to be configured yet
git -C <repo> pull                 # update installed skills in place (they're symlinks)
```

`--check` also confirms the skills are **not** duplicated into per-host aliases
(`~/.codex/skills`, `~/.cursor/skills`, `~/.windsurf/skills`) — the two canonical directories above
are enough. It passes only once `rocketride-mcp` is configured (or `ROCKETRIDE_MCP_CONFIGURED=1` /
`ROCKETRIDE_MCP_URL` is set for an externally managed connection); pass `--skip-mcp-config` to defer
that gate. Start a **new** agent session after installing — skills are read at session start.

## The skills

| Skill | Role |
|---|---|
| `rocketride-building-pipelines` | **Orchestrator.** Owns gate discipline + the forcing functions (canonical set in `GATE_PROTOCOL.md`); routes the lifecycle. |
| `rocketride-designing-pipelines` | Phase 1 — discover nodes + wire the DAG (Gates A, B). |
| `rocketride-configuring-pipelines` | Phase 2 — configure nodes + validate (Gates C, C.5). |
| `rocketride-running-pipelines` | Phase 3 — submit, poll, report the result (Gate D). |
| `rocketride-debugging-pipelines` | Diagnose a failed run and route the fix. |

Start at `rocketride-building-pipelines` — it reads the others as required sub-skills.

## Runtime authority: the RocketRide MCP server

**The RocketRide MCP server is the execution and acceptance authority for every capability it
exposes.** The lifecycle runs on named MCP tools — `list_components` → `describe_component` →
`validate_pipeline` → `run_pipeline` (with `send_data` / `run_dropper_pipe`, `monitor`,
`get_pipeline_trace`), plus `save_template` / `load_template` and the `deploy_*` family. Each
skill's `references/mcp-tools.md` lists the exact tool names, arguments, release states, and safety
invariants.

- **MCP is never fronted by an automatic SDK fallback.** If a tool is missing, unauthenticated,
  disconnected, or errors, the skills surface the exact MCP problem and STOP that path — a
  release-gated or unavailable tool is *not* permission to call an SDK.
- **Bundled catalogs and schemas are orientation/cache only** — never an authoritative v1 runtime
  fallback. The bundled node index and `.rocketride/schema/*` help an agent get its bearings
  offline, but the authoritative capability list is `list_components` and the authoritative schema
  is `describe_component`; `validate_pipeline` is the compiler.
- **`run_pipeline` starts a task; it is not proof of a completed run.** It composes
  `RocketRideClient.use` and returns a `task_token` — poll to a terminal state and read the result.

### Data paths and ordering

- **Cloud execution passes a parsed pipeline object** to `run_pipeline` / `run_dropper_pipe` /
  `validate_pipeline`; `filepath` is local-engine-only and server-local.
- **Inline text** goes through `send_data` (a single string).
- **Raw file bytes cannot ride an MCP tool call** — use `run_dropper_pipe`, which returns an
  `upload_url` (programmatic multipart POST) and a `dropper_url` (human drag-and-drop) over a
  separate HTTP data channel.
- **Trace before send:** start with `pipelineTraceLevel: full`, subscribe with `get_pipeline_trace`
  *before* sending work for externally-started tasks, then drain incrementally with `since`/cursor.
- **A monitor/result timeout is ambiguous** — discover status and trace; **never resend** after an
  ambiguous timeout.
- Task/public tokens and signed upload/dropper/download URLs are sensitive out-of-band credentials.

## When SDK knowledge is used (MCP stays the executor)

Python and TypeScript SDK knowledge (`references/sdk-parity.md`) supports **exact code generation
and semantic interpretation** — nothing more. Reach for it **only** when the task is explicitly
SDK-shaped: the user asks for Python or TypeScript RocketRide SDK code, a node-test fixture
genuinely needs SDK behavior outside MCP, an SDK-only capability is required, or you must explain
SDK semantics. Generating SDK code does not switch executors — MCP remains the runtime authority,
and SDK code is **never** an automatic fallback for a failed or unavailable MCP tool. Direct SDK
snippets must use the exact Python snake_case and TypeScript camelCase/options-object signatures
from `references/sdk-parity.md`.

## Reliability model (the short version)

Reliability comes from **process + tools as the judge**, not model intelligence:

- **Progressive disclosure over MCP:** `list_components` (select + wire) → `describe_component`
  (configure) → `validate_pipeline` (the compiler). Each step reads live truth from MCP; the
  bundled catalog/schemas only orient an agent between calls.
- **Forcing functions:** cite-every-node from `list_components`, fetch-schema-before-config, the
  anti-pattern checklist as a gate, a mandatory `validate_pipeline` + re-validation loop, a
  cost-approval gate before any paid run, and the "Waiting = STOP" gate discipline. See
  `skills/rocketride-building-pipelines/GATE_PROTOCOL.md`.
- **Deep docs on demand (token-economical):** a resident doc-map
  (`.rocketride/docs/ROCKETRIDE_DOC_MAP.md` — the `docs.rocketride.org` `llms.txt`, ~156 pages,
  ~2K tokens) + `fetch-doc.py` pull the **one** relevant page when needed (live-first, offline
  fallback to a bundled snapshot). The ~257K-token `llms-full.txt` is **never** fetched.

## Offline orientation tools

These read the bundled catalog/schemas for orientation and pre-flight work. They are **not** a
runtime substitute for MCP — the live tools above are authoritative.

- `tools/generate-index.py` — (re)build the bundled orientation node index from a live engine / catalog.
- `skills/rocketride-configuring-pipelines/tools/fetch-node-schema.py` — one node's schema, offline.
- `skills/rocketride-configuring-pipelines/tools/validate-pipeline.py --static` — an engine-free
  pre-flight lint (no substitute for `validate_pipeline`).
- `skills/rocketride-building-pipelines/tools/fetch-doc.py` — fetch ONE doc page by topic (resolves
  from the doc-map; refuses `llms-full.txt`; offline-falls-back to the bundled `pages/` / schema).

## Contracts

`contracts/` holds the deterministic, checksum-verified snapshot of the MCP surface and the two SDK
surfaces the skills are built against. The same four artifacts are byte-identical across this repo
and `rocketride-node-skills`.

| Artifact | Contents |
|---|---|
| `contracts/mcp-tools-list.json` | A source-derived `tools/list`-equivalent snapshot of the 23 registered tools, the release-gated tools, the `send_files` conflict, `expected_final_count: 26`, and `release_ready`. A live capture is still required for release. |
| `contracts/mcp-sdk-parity.json` | Per-tool MCP↔SDK parity: classification, exact Python/TypeScript signatures, and the `automatic_sdk_fallback: false` policy. |
| `contracts/python-sdk-surface.json` / `contracts/typescript-sdk-surface.json` | The isolated-install-verified public client methods plus relevant config, pipeline, component, service, result, and task types (both pinned at 1.3.0). |
| `contracts/SHA256SUMS` | Checksums covering the four artifacts. |

```bash
# Refresh the snapshots from a rocketride-server checkout (never mutates that checkout)
python3 tools/refresh-contracts.py --server-tree /path/to/rocketride-server
#   --tools-list-json <file>       feed a captured LIVE tools/list (else source-derived)
#   --send-files-live-proof <id>   record acceptance proof that closes the send_files conflict

python3 tools/validate-contracts.py            # offline: partition of the 26-tool contract, checksums, policy
python3 tools/validate-contracts.py --release  # enforce final v1 gates (26 live, conflicts closed, release_ready)
python3 tools/compare-contracts.py ../node-mcp-v1   # require byte-identical contracts across the two repos

python3 tools/validate-skills.py               # static skill policy: frontmatter, required references, no obsolete aliases
python3 tools/verify-sdk-examples.py --server-tree /path/to/rocketride-server   # compile/typecheck the pinned SDK examples
```

## Release status (MCP v1)

**`v1.0.0` has not shipped.** Current snapshot:

- **23 of 26 tools are registered in the pinned source snapshot.** The final live `tools/list`
  capture is pending. The three **release-gated** query tools — `sql_query`, `graph_query`,
  `vector_search` — are absent from the authoritative server registry; their final cloud-backed
  schemas must be captured live before they can be advertised or called. (Query tools require cloud
  authentication even against a local engine.)
- **`send_files` is a release blocker.** The owner contract specifies **store-relative references**
  to files already in the RocketRide store, but the current MCP code forwards strings into the
  Python SDK `send_files()`, which validates and uploads **server-local filesystem paths**. This
  conflict must be resolved with **live proof** before release.
- **Legacy provenance is preserved.** The pre-MCP skill bodies live on the `legacy/pre-http-mcp`
  branch/tag; `benchmarks/mcp-v1/legacy-red-baseline.json` freezes the RED baseline for them.

Main promotion and `v1.0.0` publication wait until **all 26 tools are live**, the **final query
schemas** are captured, **live `send_files` proof** lands, **full live acceptance** passes, and
**CI, host checks, and review** are green. `tools/validate-contracts.py --release` encodes these
gates and currently fails by design (`release_ready: false`).

`.github/workflows/mcp-v1.yml` enforces the pre-release suite, pinned SDK examples, and
cross-repository contract parity on pull requests and `main`.

## Testing

Two complementary layers:

- `benchmarks/` — the ported **Skill-Bench** harness (RED/GREEN arms, per-run isolation,
  cross-model). See `benchmarks/README.md`.
- `benchmarks/mcp-v1/` — the **MCP v1 host-evaluation** corpus and runner/judge (offline static
  checks vs. live host acceptance). See `benchmarks/mcp-v1/README.md`.

`ARCHITECTURE.md` documents the design + the adversarial debate behind it.
