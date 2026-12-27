import json

import pytest

from autogen_agentchat.messages import TextMessage

from financial_agent.ui.financial_agent_adapter import (
    FinancialAgentAdapter,
)


class FakeFinancialAgentService:
    """A fake service for testing the adapter independently."""

    def __init__(self):
        self.received_question = None
        self.received_approval_callback = None

    async def process_question(
        self,
        question,
        approval_callback=None,
    ):
        self.received_question = question
        self.received_approval_callback = approval_callback

        return {
            "status": "success",
            "message": "Query processed successfully.",
            "result": 15000,
        }


@pytest.mark.asyncio
async def test_adapter_processes_text_message():
    service = FakeFinancialAgentService()
    adapter = FinancialAgentAdapter(service)

    incoming = TextMessage(
        content="What is my total expenditure?",
        source="user",
    )

    response = await adapter.handle_message(incoming)

    assert isinstance(response, TextMessage)
    assert response.source == "financial_agent"

    assert service.received_question == (
        "What is my total expenditure?"
    )

    response_data = json.loads(response.content)

    assert response_data["status"] == "success"
    assert response_data["result"] == 15000


@pytest.mark.asyncio
async def test_adapter_passes_approval_callback():
    service = FakeFinancialAgentService()
    adapter = FinancialAgentAdapter(service)

    async def approval_callback(request):
        return True

    incoming = TextMessage(
        content="What is my monthly income?",
        source="user",
    )

    await adapter.handle_message(
        incoming,
        approval_callback=approval_callback,
    )

    assert service.received_approval_callback is approval_callback


@pytest.mark.asyncio
async def test_adapter_rejects_non_text_message():
    service = FakeFinancialAgentService()
    adapter = FinancialAgentAdapter(service)

    with pytest.raises(TypeError):
        await adapter.handle_message("What is my balance?")


@pytest.mark.asyncio
async def test_adapter_rejects_empty_message():
    service = FakeFinancialAgentService()
    adapter = FinancialAgentAdapter(service)

    incoming = TextMessage(
        content="   ",
        source="user",
    )

    with pytest.raises(ValueError):
        await adapter.handle_message(incoming)


def test_adapter_requires_service():
    with pytest.raises(ValueError):
        FinancialAgentAdapter(None)
