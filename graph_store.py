"""
GraphStore adapter layer for AgentCoord Graph.

Two backends implement exactly the same high-level operations:

* RelateGraphStore  -- the real thing. Uses the official `relate-db`
  Python package (import relate, v1.5.0 verified) which embeds the
  Relate engine (relatedb.ai) in-process. Every operation below is
  translated into a real openCypher statement and executed against a
  `:memory:` Relate store (pass a `.rl` path for a durable file store).

* InMemoryGraphStore -- a pure-stdlib fallback (dicts + lists) that
  implements the same operations with the same return shapes. It exists
  so the demo still runs on a machine where `relate-db` cannot be
  installed. It is NOT a Cypher engine and does not pretend to be one:
  it implements only the operations this project uses, by direct
  traversal of its internal adjacency lists.

Application code (agent_coord.py / main.py) only ever talks to the
GraphStore interface, so swapping backends changes nothing above it.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict


class GraphStore(ABC):
    name = "abstract"

    # -- writes ---------------------------------------------------------
    @abstractmethod
    def add_node(self, label: str, node_id: str, **props) -> None: ...
    @abstractmethod
    def add_edge(self, src_id: str, rel: str, dst_id: str) -> None: ...
    @abstractmethod
    def set_task_status(self, task_id: str, status: str) -> None: ...
    @abstractmethod
    def resolve_blocker(self, blocker_id: str) -> None: ...

    # -- reads ----------------------------------------------------------
    @abstractmethod
    def counts(self) -> dict: ...
    @abstractmethod
    def all_tasks(self) -> list[dict]: ...
    @abstractmethod
    def task_dependencies(self, task_id: str) -> list[dict]: ...
    @abstractmethod
    def blocked_tasks(self) -> list[dict]: ...
    @abstractmethod
    def who_can_unblock(self, task_id: str) -> list[dict]:
        """Task -BLOCKED_BY-> Blocker -REQUIRES_SKILL-> Skill <-HAS_SKILL- Agent"""
    @abstractmethod
    def ready_tasks(self) -> list[dict]:
        """Tasks not done/blocked whose DEPENDS_ON dependencies are all done."""
    @abstractmethod
    def agents_for_skill(self, skill_id: str) -> list[dict]: ...
    @abstractmethod
    def task_required_skill(self, task_id: str) -> str | None: ...
    @abstractmethod
    def agent_workload(self, agent_id: str) -> int: ...
    @abstractmethod
    def downstream_tasks(self, task_id: str) -> list[dict]:
        """Tasks that (transitively) DEPENDS_ON this task."""
    def close(self) -> None:
        pass


# ----------------------------------------------------------------------
# Real Relate backend
# ----------------------------------------------------------------------
class RelateGraphStore(GraphStore):
    name = "relate (real Relate engine, relate-db 1.5.0)"

    def __init__(self, path: str = ":memory:"):
        import relate  # relate-db; raises ImportError if unavailable

        self._relate_version = getattr(relate, "__version__", "unknown")
        self.conn = relate.connect(path)

    def _run(self, cypher: str, params: dict | None = None):
        cur = self.conn.execute(cypher, params or {})
        return [dict(row) for row in cur]

    def add_node(self, label, node_id, **props):
        props = {"id": node_id, **props}
        keys = ", ".join(f"{k}: ${k}" for k in props)
        self.conn.execute(f"CREATE (n:{label} {{{keys}}})", props)

    def add_edge(self, src_id, rel, dst_id):
        self.conn.execute(
            f"MATCH (a {{id: $a}}), (b {{id: $b}}) CREATE (a)-[:{rel}]->(b)",
            {"a": src_id, "b": dst_id},
        )

    def set_task_status(self, task_id, status):
        self._run(
            "MATCH (t:Task {id: $id}) SET t.status = $s RETURN t.id AS id",
            {"id": task_id, "s": status},
        )

    def resolve_blocker(self, blocker_id):
        self._run(
            "MATCH (b:Blocker {id: $id}) SET b.resolved = true RETURN b.id AS id",
            {"id": blocker_id},
        )

    def counts(self):
        nodes = self._run("MATCH (n) RETURN count(n) AS c")[0]["c"]
        edges = self._run("MATCH ()-[r]->() RETURN count(r) AS c")[0]["c"]
        return {"nodes": nodes, "relationships": edges}

    def all_tasks(self):
        return self._run(
            "MATCH (t:Task) RETURN t.id AS id, t.title AS title, "
            "t.status AS status ORDER BY id"
        )

    def task_dependencies(self, task_id):
        return self._run(
            "MATCH (t:Task {id: $id})-[:DEPENDS_ON]->(d:Task) "
            "RETURN d.id AS id, d.title AS title, d.status AS status ORDER BY id",
            {"id": task_id},
        )

    def blocked_tasks(self):
        return self._run(
            "MATCH (t:Task)-[:BLOCKED_BY]->(b:Blocker) WHERE b.resolved = false "
            "RETURN t.id AS id, t.title AS title, t.status AS status, "
            "b.id AS blocker_id, b.title AS blocker ORDER BY id"
        )

    def who_can_unblock(self, task_id):
        return self._run(
            "MATCH (t:Task {id: $id})-[:BLOCKED_BY]->(b:Blocker)"
            "-[:REQUIRES_SKILL]->(s:Skill)<-[:HAS_SKILL]-(a:Agent) "
            "RETURN a.id AS agent_id, a.name AS agent, s.id AS skill, "
            "b.title AS blocker ORDER BY agent",
            {"id": task_id},
        )

    def ready_tasks(self):
        # A task is ready when it is todo and no dependency is unfinished.
        rows = self.all_tasks()
        ready = []
        for t in rows:
            if t["status"] != "todo":
                continue
            deps = self.task_dependencies(t["id"])
            if all(d["status"] == "done" for d in deps):
                ready.append(t)
        return ready

    def agents_for_skill(self, skill_id):
        return self._run(
            "MATCH (a:Agent)-[:HAS_SKILL]->(s:Skill {id: $id}) "
            "RETURN a.id AS agent_id, a.name AS name ORDER BY name",
            {"id": skill_id},
        )

    def task_required_skill(self, task_id):
        rows = self._run(
            "MATCH (t:Task {id: $id})-[:REQUIRES_SKILL]->(s:Skill) RETURN s.id AS skill",
            {"id": task_id},
        )
        return rows[0]["skill"] if rows else None

    def agent_workload(self, agent_id):
        rows = self._run(
            "MATCH (a:Agent {id: $id})-[:OWNS]->(t:Task) "
            "WHERE t.status <> 'done' RETURN count(t) AS c",
            {"id": agent_id},
        )
        return rows[0]["c"]

    def downstream_tasks(self, task_id):
        return self._run(
            "MATCH (t:Task)-[:DEPENDS_ON*1..]->(up:Task {id: $id}) "
            "RETURN DISTINCT t.id AS id, t.title AS title, t.status AS status ORDER BY id",
            {"id": task_id},
        )

    def close(self):
        self.conn.close()


# ----------------------------------------------------------------------
# Pure-stdlib in-memory fallback (same operations, no Cypher engine)
# ----------------------------------------------------------------------
class InMemoryGraphStore(GraphStore):
    name = "in-memory fallback (pure stdlib, no Relate)"

    def __init__(self):
        self.nodes: dict[str, dict] = {}          # id -> {label, props}
        self.edges: list[tuple[str, str, str]] = []  # (src, rel, dst)

    def add_node(self, label, node_id, **props):
        self.nodes[node_id] = {"label": label, "props": {"id": node_id, **props}}

    def add_edge(self, src_id, rel, dst_id):
        self.edges.append((src_id, rel, dst_id))

    def _out(self, src, rel):
        return [d for s, r, d in self.edges if s == src and r == rel]

    def _in(self, dst, rel):
        return [s for s, r, d in self.edges if d == dst and r == rel]

    def _task(self, tid):
        p = self.nodes[tid]["props"]
        return {"id": p["id"], "title": p["title"], "status": p["status"]}

    def set_task_status(self, task_id, status):
        self.nodes[task_id]["props"]["status"] = status

    def resolve_blocker(self, blocker_id):
        self.nodes[blocker_id]["props"]["resolved"] = True

    def counts(self):
        return {"nodes": len(self.nodes), "relationships": len(self.edges)}

    def all_tasks(self):
        return sorted(
            (self._task(i) for i, n in self.nodes.items() if n["label"] == "Task"),
            key=lambda t: t["id"],
        )

    def task_dependencies(self, task_id):
        return sorted((self._task(d) for d in self._out(task_id, "DEPENDS_ON")),
                      key=lambda t: t["id"])

    def blocked_tasks(self):
        out = []
        for t in self.all_tasks():
            for b in self._out(t["id"], "BLOCKED_BY"):
                bp = self.nodes[b]["props"]
                if not bp.get("resolved"):
                    out.append({**t, "blocker_id": b, "blocker": bp["title"]})
        return out

    def who_can_unblock(self, task_id):
        out = []
        for b in self._out(task_id, "BLOCKED_BY"):
            for s in self._out(b, "REQUIRES_SKILL"):
                for a in self._in(s, "HAS_SKILL"):
                    out.append({"agent_id": a, "agent": self.nodes[a]["props"]["name"],
                                "skill": s, "blocker": self.nodes[b]["props"]["title"]})
        return sorted(out, key=lambda r: r["agent"])

    def ready_tasks(self):
        return [t for t in self.all_tasks()
                if t["status"] == "todo"
                and all(d["status"] == "done" for d in self.task_dependencies(t["id"]))]

    def agents_for_skill(self, skill_id):
        return sorted(
            ({"agent_id": a, "name": self.nodes[a]["props"]["name"]}
             for a in self._in(skill_id, "HAS_SKILL")),
            key=lambda r: r["name"],
        )

    def task_required_skill(self, task_id):
        skills = self._out(task_id, "REQUIRES_SKILL")
        return skills[0] if skills else None

    def agent_workload(self, agent_id):
        return sum(1 for t in self._out(agent_id, "OWNS")
                   if self.nodes[t]["props"]["status"] != "done")

    def downstream_tasks(self, task_id):
        # BFS over reverse DEPENDS_ON edges.
        seen, queue = set(), [task_id]
        while queue:
            cur = queue.pop()
            for up in self._in(cur, "DEPENDS_ON"):
                if up not in seen:
                    seen.add(up); queue.append(up)
        return sorted((self._task(t) for t in seen), key=lambda t: t["id"])


def open_store(backend: str = "auto", path: str = ":memory:") -> GraphStore:
    """auto -> real Relate if importable, else the in-memory fallback."""
    if backend in ("auto", "relate"):
        try:
            return RelateGraphStore(path)
        except Exception as exc:  # ImportError or engine failure
            if backend == "relate":
                raise
            print(f"[store] Relate unavailable ({exc!r}); using in-memory fallback.")
    return InMemoryGraphStore()
