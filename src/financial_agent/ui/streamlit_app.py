
"""Streamlit chat interface for the SBI financial agent."""

import asyncio
import json

import streamlit as st

from autogen_agentchat.messages import TextMessage

from financial_agent.service import FinancialAgentService
from financial_agent.ui.financial_agent_adapter import FinancialAgentAdapter


st.set_page_config(
    page_title="SBI Financial AI Assistant",
    page_icon="💰",
    layout="centered",
)


def format_response(response):
    """Format structured agent responses for the chat interface."""

    try:
        data = json.loads(response.content)
    except (json.JSONDecodeError, TypeError):
        return response.content

    status = data.get("status")

    if status == "error":
        return (
            "I couldn't process that request.\n\n"
            f"Reason: {data.get('error', 'Unknown error')}"
        )

    if status == "rules":
        rules = data.get("rules", [])

        if not rules:
            return "You currently have no saved classification rules."

        return (
            "**Saved classification rules**\n\n"
            "```json\n"
            + json.dumps(rules, indent=2, ensure_ascii=False, default=str)
            + "\n```"
        )

    if status == "executed":
        result = data.get("result", {})

        output = [
            "**Query executed successfully**",
            "",
            f"**Question:** {data.get('question', '')}",
        ]

        if "amount_paise" in result:
            amount = result["amount_paise"] / 100

            output.extend([
                "",
                f"**Calculated amount: ₹{amount:,.2f}**",
                f"Transactions counted: {result.get('count', 0)}",
                f"Column: `{result.get('column', 'N/A')}`",
            ])
        else:
            output.extend([
                "",
                "**Result:**",
                "```json",
                json.dumps(
                    result,
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                ),
                "```",
            ])

        if data.get("reused_skill"):
            output.append("\nPreviously saved skill reused.")
        elif data.get("skill_approved"):
            output.append("\nExpression approved for exact reuse.")
        else:
            output.append("\nExpression was not saved for reuse.")

        if data.get("message"):
            output.append(f"\n_{data['message']}_")

        return "\n".join(output)

    return (
        "```json\n"
        + json.dumps(data, indent=2, ensure_ascii=False, default=str)
        + "\n```"
    )


async def approval_callback(*request):
    """Decline saving skills in this initial UI version."""

    st.session_state["last_approval_request"] = request

    return False


def process_question(question):
    """
    Create, use and close the service in the current Streamlit thread.

    SQLite connections are never shared between Streamlit script threads.
    """

    service = FinancialAgentService(
        model="qwen2.5-coder:3b",
        memory=".phase4_streamlit.sqlite",
        tracking_dir="experiment_logs_streamlit",
    )

    try:
        adapter = FinancialAgentAdapter(service)

        message = TextMessage(
            content=question,
            source="user",
        )

        response = asyncio.run(
            adapter.handle_message(
                message,
                approval_callback=approval_callback,
            )
        )

        return response

    finally:
        service.close()


def main():

    st.title("💰 SBI Financial AI Assistant")

    st.caption(
        "Ask questions about your transactions, income and expenditure."
    )

    st.divider()

    if "messages" not in st.session_state:
        st.session_state.messages = []

    st.success("Financial agent interface ready")

    # Display conversation history.
    for message in st.session_state.messages:

        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    # Accept a new question.
    question = st.chat_input(
        "Ask a question about your finances..."
    )

    if question:

        st.session_state.messages.append({
            "role": "user",
            "content": question,
        })

        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):

            with st.spinner("Analyzing your financial data..."):

                try:
                    st.session_state["last_approval_request"] = None

                    response = process_question(question)

                    answer = format_response(response)

                    st.markdown(answer)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                    })

                except Exception as exc:

                    answer = f"An error occurred: {exc}"

                    st.error(answer)

                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": answer,
                    })

        # Show approval details after execution.
        approval_request = st.session_state.get(
            "last_approval_request"
        )

        if approval_request:

            with st.expander(
                "Inspect generated expression and approval details"
            ):

                for index, item in enumerate(
                    approval_request,
                    start=1,
                ):
                    st.markdown(f"**Approval detail {index}**")

                    if isinstance(item, (dict, list, tuple)):
                        st.json(item)
                    else:
                        st.write(item)

                st.info(
                    "Saving was declined automatically. "
                    "The calculation was still executed."
                )


if __name__ == "__main__":
    main()
