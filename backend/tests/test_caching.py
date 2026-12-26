from app.agents.runtime import AgentRuntime
from app.caching.cache_service import bump_version
from app.models import Agent, User


def test_cache_hit_and_user_isolation_and_invalidation(db):
    runtime = AgentRuntime()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    admin = db.query(User).filter_by(role="admin").first()
    operator = db.query(User).filter_by(role="operator").first()

    prompt = "Show me the status of Project Atlas."
    ex1 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex1.status == "COMPLETED"
    assert ex1.cache_hit is False

    # Same user + same query -> cache hit
    ex2 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex2.status == "COMPLETED"
    assert ex2.cache_hit is True
    assert ex2.model_calls == 0

    # Different user -> isolated cache scope -> cache miss
    ex3 = runtime.run(db=db, agent=agent, user=operator, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex3.cache_hit is False

    # Policy version bump invalidates cache
    bump_version(db, "policy_version")
    ex4 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex4.cache_hit is False

    # Data version bump invalidates cache
    ex5 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex5.cache_hit is True
    bump_version(db, "data_version")
    ex6 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex6.cache_hit is False


def test_mutating_execution_never_cached(db):
    runtime = AgentRuntime()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    admin = db.query(User).filter_by(role="admin").first()

    prompt = "Create a high-priority task for Project Atlas to verify caching."
    ex1 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex1.status == "COMPLETED"
    assert ex1.cache_hit is False

    ex2 = runtime.run(db=db, agent=agent, user=admin, prompt=prompt, mode="protected", use_cache=True, force_mock=True)
    assert ex2.cache_hit is False
