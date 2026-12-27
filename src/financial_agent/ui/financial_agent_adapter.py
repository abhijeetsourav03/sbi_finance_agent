"""Bridge AutoGen TextMessage objects to FinancialAgentService."""

import json
from typing import Any, Callable

from autogen_agentchat.messages import TextMessage

from ..service import FinancialAgentService


class FinancialAgentAdapter:
    """Translate between AutoGen messages and the financial-agent service."""

    def __init__(self, service: FinancialAgentService) -> None:
        """
        Initialize the adapter with an existing service instance.

        The adapter does not create or close the service. The caller owns
        the service lifecycle.
        """
        if service is None:
            raise ValueError("A FinancialAgentService instance is required.")

        self.service = service

    async def handle_message(
        self,
        message: TextMessage,
        approval_callback: Callable[[dict[str, Any]], Any] | None = None,
    ) -> TextMessage:
        """
        Process an AutoGen TextMessage and return an AutoGen TextMessage.

        Flow:
            TextMessage
                -> extract question
                -> FinancialAgentService.process_question()
                -> format structured response
                -> TextMessage
        """
        if not isinstance(message, TextMessage):
            raise TypeError("message must be an AutoGen TextMessage.")

        if not isinstance(message.content, str):
            raise TypeError("TextMessage content must be a string.")

        question = message.content.strip()

        if not question:
            raise ValueError("Message content cannot be empty.")

        result = await self.service.process_question(
            question,
            approval_callback=approval_callback,
        )

        if not isinstance(result, dict):
            raise TypeError(
                "FinancialAgentService must return a dictionary."
            )

        response_text = json.dumps(
            result,
            indent=2,
            ensure_ascii=False,
            default=str,
        )

        return TextMessage(
            content=response_text,
            source="financial_agent",
        )
