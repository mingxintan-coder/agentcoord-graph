# AgentCoord Graph

**Multi-agent coordination through a shared graph — powered by Relate, the embedded Cypher graph database from Neo4j's Relate project (relatedb.ai).**

Five AI agents shipping a software release don't coordinate well from a flat task list: the list says a task is "blocked", but not *who can unblock it*; it says a task is "todo", but not whether its dependencies are actually done. AgentCoord puts the whole plan — agents, tasks, skills, blockers, and how they connect — into one shared Relate graph that every agent reads and writes. Coordination questions become graph traversals.

## The demo (runs end-to-end, no APIs, no credentials)

A seeded release-v2.4 scenario — 5 agents, 7 tasks, 7 skills, 1 blocker, 20 nodes / 31 relationships — demonstrates:

1. **Who can unblock a blocked task?** `Integrate payments` is blocked by expired payment-provider credentials. One traversal — `Task -BLOCKED_BY-> Blocker -REQUIRES_SKILL-> Skill <-HAS_SKILL- Agent` — names **Priya** (she holds the `devops` skill the blocker requires). A flat list only ever says "blocked".
2. **Dependency-aware assignment.** A task is *ready* only when every `DEPENDS_ON` dependency is `done`. Ready tasks are matched to the least-loaded agent holding the required skill (database migration → Ana). Not-ready tasks report exactly what they're waiting on.
3. **Propagation.** Each status change re-evaluates the downstream graph: resolving the blocker makes payments ready; finishing payments makes the e2e suite ready; finishing that makes the deploy ready. The release runs to 7/7 done with every hand-off derived from the graph, not from a coordinator's stale copy of the plan.

Real captured output (both backends): see [`demo_output.txt`](demo_output.txt).

## Setup

Relate — either the CLI or the Python package (the package embeds the same engine; this project uses the package):

```bash
# Option A: Relate CLI (verifies release signature + SHA-256)
curl -sSfL https://relatedb.ai/install.sh | bash
export PATH="$HOME/.local/bin:$PATH"   # if needed
relate --version                       # verified here: Relate v1.5.0

# Option B (used by the code): Python package in a venv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # relate-db==1.5.0
```

## Run

```bash
.venv/bin/python main.py                    # real Relate engine (auto-detected)
.venv/bin/python main.py --backend memory   # pure-stdlib fallback, same output
python3 main.py                             # also works: falls back automatically
                                            # if relate-db is not installed
.venv/bin/python main.py --database ./coord.rl   # durable single-file Relate store
                                            # (note: seeding a non-empty store twice
                                            #  will duplicate nodes -- use a fresh file)
```

## Architecture

```
main.py          demo script: seed -> (a) unblock -> (b) assign -> (c) propagate
seed.py          the release-v2.4 scenario (agents, tasks, skills, blocker)
agent_coord.py   coordination logic, expressed only as graph traversals
graph_store.py   GraphStore interface with two interchangeable backends:
                   - RelateGraphStore   real Relate, via relate-db; every
                                        operation is a real openCypher statement
                   - InMemoryGraphStore pure-stdlib fallback implementing the
                                        same operations (not a Cypher engine)
```

Graph schema:

| Nodes | Edges |
|---|---|
| `Agent`, `Task`, `Skill`, `Blocker` | `OWNS` (Agent→Task), `DEPENDS_ON` (Task→Task), `HAS_SKILL` (Agent→Skill), `REQUIRES_SKILL` (Task/Blocker→Skill), `BLOCKED_BY` (Task→Blocker) |

Key Cypher (Relate backend):

```cypher
-- who can unblock a task?
MATCH (t:Task {id: $id})-[:BLOCKED_BY]->(b:Blocker)
      -[:REQUIRES_SKILL]->(s:Skill)<-[:HAS_SKILL]-(a:Agent)
RETURN a.name AS agent, s.id AS skill, b.title AS blocker

-- everything downstream of a finished task (variable-length traversal)
MATCH (t:Task)-[:DEPENDS_ON*1..]->(up:Task {id: $id})
RETURN DISTINCT t.id, t.title, t.status
```

## How Relate / connected context is used

Relate is the agents' shared memory: embedded, in-process, no server, queryable in Cypher. Because the context is *connected*, an agent doesn't need the whole plan pasted into its prompt — it asks the graph the exact question it faces ("who can clear this blocker?", "what did my finishing this task unlock?") and gets rows that already account for everyone else's updates. That is what makes the agents more reliable than agents working from independent flat lists: there is one source of truth, and it is the relationships.

## Limitations

- The "agents" are simulated roles in a single process; the point is the shared-graph coordination pattern, not an LLM framework integration (Relate + LangGraph etc. would be the next step).
- Assignment policy is deliberately simple: skill match, then lowest open workload.
- The in-memory fallback implements only the operations this project uses; it is not a general Cypher engine. With `relate-db` installed (the normal path) the real Relate engine runs everything.
- Seeding is not idempotent — use a fresh `:memory:` store (default) or a fresh `.rl` file per run.
- Verified 2026-12-07 with Relate / relate-db 1.5.0 on Linux x86_64; both backends produce identical demo output (see `demo_output.txt`).

## License

MIT (project code). Relate itself is Apache-2.0.
