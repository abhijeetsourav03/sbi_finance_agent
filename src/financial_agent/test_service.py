
import json
import sqlite3
from unittest.mock import patch

import pytest

from financial_agent.service import FinancialAgentService


@pytest.fixture
def service(tmp_path):
    agent = FinancialAgentService(
        memory=str(tmp_path / "memory.sqlite"),
        tracking_dir=str(tmp_path / "tracking"),
    )

    yield agent

    agent.close()


def fake_metrics():
    return {
        "prompt_eval_count": 100,
        "eval_count": 20,
        "total_duration": 1000000,
    }


@pytest.mark.asyncio
async def test_process_question_with_approval(service):
    fake_response = (
        'total(df,"credit_paise")',
        fake_metrics(),
    )

    async def approve(prompt, payload):
        return True

    with patch(
        "financial_agent.service.ask_model",
        return_value=fake_response,
    ) as mock_model:

        result = await service.process_question(
            "What are my total credits?",
            approval_callback=approve,
        )

    assert result["status"] == "executed"
    assert result["result"]["amount_paise"] == 5080000
    assert result["skill_approved"] is True
    assert result["reused_skill"] is False

    assert len(service.memory.get("skill")) == 1
    mock_model.assert_called_once()


@pytest.mark.asyncio
async def test_declined_skill_is_not_saved(service):
    fake_response = (
        'total(df,"credit_paise")',
        fake_metrics(),
    )

    async def decline(prompt, payload):
        return False

    with patch(
        "financial_agent.service.ask_model",
        return_value=fake_response,
    ):

        result = await service.process_question(
            "What are my total credits?",
            approval_callback=decline,
        )

    assert result["status"] == "executed"
    assert result["skill_approved"] is False
    assert service.memory.get("skill") == []


@pytest.mark.asyncio
async def test_approved_skill_is_reused(service):
    fake_response = (
        'total(df,"credit_paise")',
        fake_metrics(),
    )

    async def approve(prompt, payload):
        return True

    question = "What are my total credits?"

    with patch(
        "financial_agent.service.ask_model",
        return_value=fake_response,
    ) as mock_model:

        first = await service.process_question(
            question,
            approval_callback=approve,
        )

        second = await service.process_question(question)

    assert first["status"] == "executed"
    assert second["status"] == "executed"

    assert first["reused_skill"] is False
    assert second["reused_skill"] is True

    assert second["result"]["amount_paise"] == 5080000
    mock_model.assert_called_once()


@pytest.mark.asyncio
async def test_approved_rule_is_saved(service):
    rule = {
        "contains": "SALARY",
        "direction": "credit",
        "category": "Salary",
        "treatment": "income",
    }

    fake_response = (json.dumps(rule), fake_metrics())

    async def approve(prompt, payload):
        assert payload == rule
        return True

    with patch(
        "financial_agent.service.ask_model",
        return_value=fake_response,
    ):

        result = await service.process_question(
            "/rule classify SALARY as salary income",
            approval_callback=approve,
        )

    assert result["status"] == "rule_approved"
    assert result["approved"] is True
    assert service.get_rules() == [rule]


@pytest.mark.asyncio
async def test_rule_declined_is_not_saved(service):
    rule = {
        "contains": "SALARY",
        "direction": "credit",
        "category": "Salary",
        "treatment": "income",
    }

    fake_response = (json.dumps(rule), fake_metrics())

    async def decline(prompt, payload):
        return False

    with patch(
        "financial_agent.service.ask_model",
        return_value=fake_response,
    ):

        result = await service.process_question(
            "/rule classify SALARY as salary income",
            approval_callback=decline,
        )

    assert result["status"] == "rule_declined"
    assert result["approved"] is False
    assert service.get_rules() == []


@pytest.mark.asyncio
async def test_invalid_expression_gets_repaired(service):
    invalid_response = ('df.to_csv("x")', fake_metrics())
    corrected_response = (
        'total(df,"credit_paise")',
        fake_metrics(),
    )

    async def approve(prompt, payload):
        return True

    with patch(
        "financial_agent.service.ask_model",
        side_effect=[invalid_response, corrected_response],
    ) as mock_model:

        result = await service.process_question(
            "What are my total credits?",
            approval_callback=approve,
        )

    assert result["status"] == "executed"
    assert result["result"]["amount_paise"] == 5080000
    assert result["expression"] == 'total(df,"credit_paise")'
    assert mock_model.call_count == 2

    second_prompt = mock_model.call_args_list[1].args[0]

    assert "Previous expression:" in second_prompt
    assert 'df.to_csv("x")' in second_prompt
    assert "Correct expression only." in second_prompt


@pytest.mark.asyncio
async def test_model_failure_is_recorded(service):
    with patch(
        "financial_agent.service.ask_model",
        side_effect=RuntimeError("Simulated Ollama failure"),
    ):

        result = await service.process_question(
            "What are my total credits?"
        )

    assert result["status"] == "error"
    assert "Simulated Ollama failure" in result["error"]

    executions = service.memory.get("execution")

    assert len(executions) == 1
    assert executions[0]["status"] == "error"

    events = service.tracker.db.execute(
        "SELECT kind, payload FROM events ORDER BY seq"
    ).fetchall()

    kinds = [row[0] for row in events]

    assert "model" in kinds
    assert "error" in kinds
    assert "finish" in kinds

    finish_event = json.loads(
        next(row[1] for row in events if row[0] == "finish")
    )

    assert finish_event["status"] == "error"


@pytest.mark.asyncio
async def test_unsupported_request_is_rejected(service):
    with patch(
        "financial_agent.service.ask_model",
        return_value=("UNSUPPORTED", fake_metrics()),
    ) as mock_model:

        result = await service.process_question(
            "Predict my exact bank balance five years from now."
        )

    assert result["status"] == "error"
    assert "outside prototype capability" in result["error"]
    mock_model.assert_called_once()

    executions = service.memory.get("execution")

    assert len(executions) == 1
    assert executions[0]["status"] == "error"

    assert executions[0]["code"] == "UNSUPPORTED"
