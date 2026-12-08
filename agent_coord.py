"""Coordination logic. Every decision here is a graph traversal, not a
scan of a flat task list -- that is the point of the demo:

* 'Who can unblock X?' is unanswerable from a flat list (the blocker,
  the skill it needs, and who holds that skill live in three places).
  In the graph it is one path: Task->Blocker->Skill<-Agent.
* 'What is ready?' needs the transitive dependency state of each task.
* 'What did finishing X change?' is the reverse traversal: everything
  downstream of X, re-evaluated.
"""
from graph_store import GraphStore


def assign_ready_tasks(store: GraphStore) -> list[dict]:
    """Match each ready task to the least-loaded agent holding its skill."""
    assignments = []
    for task in store.ready_tasks():
        skill = store.task_required_skill(task["id"])
        candidates = store.agents_for_skill(skill) if skill else []
        if not candidates:
            assignments.append({**task, "skill": skill, "agent": None,
                                "reason": "no agent has the required skill"})
            continue
        ranked = sorted(candidates,
                        key=lambda c: (store.agent_workload(c["agent_id"]), c["name"]))
        best = ranked[0]
        store.add_edge(best["agent_id"], "OWNS", task["id"])
        store.set_task_status(task["id"], "in_progress")
        assignments.append({**task, "skill": skill, "agent": best["name"],
                            "agent_id": best["agent_id"],
                            "reason": f"has skill '{skill}', lowest open workload "
                                      f"({store.agent_workload(best['agent_id']) - 1} open before assign)"})
    return assignments


def newly_ready_after(store: GraphStore, changed_task_id: str) -> list[dict]:
    """Downstream tasks of `changed_task_id` that are now ready."""
    ready_ids = {t["id"] for t in store.ready_tasks()}
    return [t for t in store.downstream_tasks(changed_task_id) if t["id"] in ready_ids]


def complete_task(store: GraphStore, task_id: str) -> list[dict]:
    store.set_task_status(task_id, "done")
    return newly_ready_after(store, task_id)
