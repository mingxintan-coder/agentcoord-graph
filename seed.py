"""Seed scenario: shipping release v2.4 of a small SaaS product.

Graph shape
  (:Agent) -[:HAS_SKILL]-> (:Skill)
  (:Agent) -[:OWNS]->      (:Task)
  (:Task)  -[:DEPENDS_ON]-> (:Task)
  (:Task)  -[:REQUIRES_SKILL]-> (:Skill)
  (:Task)  -[:BLOCKED_BY]-> (:Blocker)
  (:Blocker)-[:REQUIRES_SKILL]-> (:Skill)   # who *can* clear it is a traversal
"""
from graph_store import GraphStore

AGENTS = [
    ("maya", "Maya", ["python", "api-design"]),
    ("leo", "Leo", ["typescript", "ui"]),
    ("priya", "Priya", ["devops", "database"]),
    ("sam", "Sam", ["testing", "api-design"]),
    ("ana", "Ana", ["database", "python"]),
]
SKILLS = ["python", "api-design", "typescript", "ui", "devops", "database", "testing"]

# id, title, status, owner, depends_on, required_skill
TASKS = [
    ("api-schema",     "Design API schema",       "done",        "maya",  [],                              "api-design"),
    ("auth-service",   "Build auth service",      "done",        "maya",  ["api-schema"],                  "python"),
    ("db-migration",   "Database migration",      "todo",        None,    ["api-schema"],                  "database"),
    ("payments",       "Integrate payments",      "blocked",     "maya",  ["auth-service"],                "api-design"),
    ("dashboard-ui",   "Build dashboard UI",      "in_progress", "leo",   ["auth-service"],                "ui"),
    ("e2e-tests",      "End-to-end test suite",   "todo",        None,    ["dashboard-ui", "payments"],    "testing"),
    ("release-deploy", "Deploy release v2.4",     "todo",        None,    ["e2e-tests", "db-migration"],   "devops"),
]

BLOCKERS = [
    # id, title, blocks_task, skill_needed_to_resolve
    ("stripe-creds", "Payment provider credentials expired", "payments", "devops"),
]


def seed(store: GraphStore) -> None:
    for skill in SKILLS:
        store.add_node("Skill", skill, name=skill)
    for agent_id, name, skills in AGENTS:
        store.add_node("Agent", agent_id, name=name)
        for s in skills:
            store.add_edge(agent_id, "HAS_SKILL", s)
    for task_id, title, status, owner, deps, skill in TASKS:
        store.add_node("Task", task_id, title=title, status=status)
        if owner:
            store.add_edge(owner, "OWNS", task_id)
        for d in deps:
            store.add_edge(task_id, "DEPENDS_ON", d)
        store.add_edge(task_id, "REQUIRES_SKILL", skill)
    for blocker_id, title, task_id, skill in BLOCKERS:
        store.add_node("Blocker", blocker_id, title=title, resolved=False)
        store.add_edge(task_id, "BLOCKED_BY", blocker_id)
        store.add_edge(blocker_id, "REQUIRES_SKILL", skill)
