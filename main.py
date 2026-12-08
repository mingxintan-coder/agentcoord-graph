#!/usr/bin/env python3
"""AgentCoord Graph -- demo entry point.

Usage:
    python3 main.py                 # real Relate if available, else fallback
    python3 main.py --backend relate
    python3 main.py --backend memory
    python3 main.py --database ./coord.rl   # durable Relate file store

Scenario: five agents shipping release v2.4, coordinating only through
a shared Relate graph. Three questions a flat task list answers badly,
and a graph answers with a traversal, are demonstrated live.
"""
import argparse

from agent_coord import assign_ready_tasks, complete_task
from graph_store import open_store
from seed import seed


def show_tasks(store, heading):
    print(f"\n{heading}")
    for t in store.all_tasks():
        deps = store.task_dependencies(t["id"])
        dep_str = ", ".join(f"{d['id']}={d['status']}" for d in deps) or "-"
        print(f"  [{t['status']:<11}] {t['id']:<15} {t['title']:<26} deps: {dep_str}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["auto", "relate", "memory"], default="auto")
    ap.add_argument("--database", default=":memory:")
    args = ap.parse_args()

    store = open_store(args.backend, args.database)
    print("=" * 72)
    print("AgentCoord Graph -- multi-agent coordination through a shared graph")
    print(f"Backend: {store.name}")
    print("=" * 72)

    seed(store)
    c = store.counts()
    print(f"\nSeeded release v2.4 scenario: {c['nodes']} nodes, "
          f"{c['relationships']} relationships "
          f"(Agent / Task / Skill / Blocker; OWNS, DEPENDS_ON, HAS_SKILL, "
          f"REQUIRES_SKILL, BLOCKED_BY)")
    show_tasks(store, "Initial board:")

    # (a) Who can unblock a blocked task? --------------------------------
    print("\n--- (a) Who can unblock a blocked task? ---")
    for b in store.blocked_tasks():
        print(f"Blocked: {b['id']} '{b['title']}' -- blocker: {b['blocker']}")
        print("  Cypher: MATCH (t:Task)-[:BLOCKED_BY]->(b:Blocker)"
              "-[:REQUIRES_SKILL]->(s:Skill)<-[:HAS_SKILL]-(a:Agent) RETURN a, s")
        for hit in store.who_can_unblock(b["id"]):
            print(f"  -> {hit['agent']} can unblock it: holds skill "
                  f"'{hit['skill']}', which the blocker requires.")
        print("  A flat list would only say 'blocked'. The graph names the person.")

    # (b) Dependency-aware assignment ------------------------------------
    print("\n--- (b) Dependency-aware task assignment ---")
    print("Ready = status 'todo' AND every DEPENDS_ON dependency is 'done'.")
    for a in assign_ready_tasks(store):
        if a["agent"]:
            print(f"  ASSIGN {a['id']} '{a['title']}' -> {a['agent']} ({a['reason']})")
        else:
            print(f"  UNASSIGNED {a['id']} '{a['title']}' ({a['reason']})")
    not_ready = [t for t in store.all_tasks() if t["status"] == "todo"]
    for t in not_ready:
        waiting = [d["id"] for d in store.task_dependencies(t["id"]) if d["status"] != "done"]
        print(f"  NOT READY {t['id']}: still waiting on {', '.join(waiting)}")

    # (c) Status changes propagate through the graph ---------------------
    print("\n--- (c) Status changes propagate through the graph ---")

    print("\nStep 1: Priya (identified in (a)) resolves the credentials blocker.")
    store.resolve_blocker("stripe-creds")
    store.set_task_status("payments", "todo")
    print(f"  Blocked tasks now: {store.blocked_tasks() or 'none'}")
    print(f"  payments is now ready? "
          f"{any(t['id'] == 'payments' for t in store.ready_tasks())} "
          f"(its only dependency, auth-service, is done)")
    for a in assign_ready_tasks(store):
        print(f"  ASSIGN {a['id']} '{a['title']}' -> {a['agent']} ({a['reason']})")

    print("\nStep 2: Leo finishes the dashboard UI; Ana's db-migration finishes.")
    for done_id in ["dashboard-ui", "db-migration"]:
        newly = complete_task(store, done_id)
        print(f"  {done_id} -> done. Newly ready downstream: "
              f"{[t['id'] for t in newly] or 'none'}")

    print("\nStep 3: Payments integration finishes.")
    newly = complete_task(store, "payments")
    print(f"  payments -> done. Newly ready downstream: {[t['id'] for t in newly]}")
    for a in assign_ready_tasks(store):
        print(f"  ASSIGN {a['id']} '{a['title']}' -> {a['agent']} ({a['reason']})")

    print("\nStep 4: Sam finishes the end-to-end tests.")
    newly = complete_task(store, "e2e-tests")
    print(f"  e2e-tests -> done. Newly ready downstream: {[t['id'] for t in newly]}")
    for a in assign_ready_tasks(store):
        print(f"  ASSIGN {a['id']} '{a['title']}' -> {a['agent']} ({a['reason']})")

    print("\nStep 5: Priya runs the deploy.")
    complete_task(store, "release-deploy")
    show_tasks(store, "Final board:")
    done = [t["id"] for t in store.all_tasks() if t["status"] == "done"]
    print(f"\nRelease v2.4: {len(done)}/{len(store.all_tasks())} tasks done: {', '.join(done)}")
    print("Every assignment and unblock above came from traversing relationships")
    print("in the shared graph -- no agent needed the whole picture in its prompt,")
    print("and no coordinator kept a separate, stale copy of the plan.")
    store.close()


if __name__ == "__main__":
    main()
