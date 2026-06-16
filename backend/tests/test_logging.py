"""Logging setup + the agent-execution wrapper."""
import logging

from app.core.logging import log_agent, setup_logging


def test_setup_logging_idempotent():
    setup_logging("DEBUG")
    setup_logging("INFO")  # second call must be a no-op, not an error
    assert logging.getLogger().handlers  # a handler is configured


def test_log_agent_passes_through_result(caplog):
    @log_agent("unit_node")
    def node(state):
        return {"value": 42}

    with caplog.at_level(logging.INFO):
        out = node({"in": 1})

    assert out == {"value": 42}
    messages = [r.getMessage() for r in caplog.records]
    assert any("agent 'unit_node' start" in m for m in messages)
    assert any("agent 'unit_node' ok" in m for m in messages)


def test_log_agent_warns_on_reported_errors(caplog):
    @log_agent("err_node")
    def node(state):
        return {"errors": ["boom"]}

    with caplog.at_level(logging.WARNING):
        node({})

    assert any("completed with errors" in r.getMessage() for r in caplog.records)


def test_log_agent_reraises_and_logs_crash(caplog):
    @log_agent("crash_node")
    def node(state):
        raise RuntimeError("kaboom")

    with caplog.at_level(logging.ERROR):
        try:
            node({})
        except RuntimeError:
            pass

    assert any("crash_node' crashed" in r.getMessage() for r in caplog.records)
