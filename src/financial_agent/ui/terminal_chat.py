
"""Interactive terminal chat for the financial agent."""

import argparse
import asyncio
import json
from typing import Any

from autogen_agentchat.messages import TextMessage

from ..service import FinancialAgentService
from .financial_agent_adapter import FinancialAgentAdapter


async def read_input(prompt: str) -> str:
    """Read terminal input without blocking the asyncio event loop."""
    return await asyncio.to_thread(input, prompt)


async def approval_callback(*request: Any) -> bool:
    """Display approval details and ask the user for confirmation."""

    print("\n" + "=" * 65)
    print("APPROVAL REQUIRED")
    print("=" * 65)

    for index, item in enumerate(request, start=1):
        print(f"\nApproval detail {index}:")

        if isinstance(item, (dict, list, tuple)):
            print(
                json.dumps(
                    item,
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                )
            )
        else:
            print(item)

    while True:
        answer = (
            await read_input("\nApprove? [y/N]: ")
        ).strip().lower()

        if answer in ("y", "yes"):
            return True

        if answer in ("", "n", "no"):
            return False

        print("Please enter y or n.")


async def run_chat(args: argparse.Namespace) -> None:
    """Create the service and run the interactive chat session."""

    service = FinancialAgentService(
        master=args.master,
        model=args.model,
        memory=args.memory,
        tracking_dir=args.tracking_dir,
        capture_raw=args.capture_raw,
    )

    adapter = FinancialAgentAdapter(service)

    print("\n" + "=" * 65)
    print("             SBI FINANCIAL AI ASSISTANT")
    print("=" * 65)

    if args.master:
        print(f"Data source : {args.master}")
    else:
        print("Data source : Synthetic demonstration data")

    print(f"Model       : {args.model}")
    print("\nType your financial question and press Enter.")
    print("Type /rules to inspect saved rules.")
    print("Type exit or quit to end the session.")
    print("=" * 65)

    try:
        while True:
            try:
                question = (
                    await read_input("\nYou> ")
                ).strip()

            except EOFError:
                print("\nInput stream closed.")
                break

            if not question:
                continue

            if question.lower() in ("exit", "quit"):
                print("\nEnding financial assistant session.")
                break

            try:
                incoming_message = TextMessage(
                    content=question,
                    source="user",
                )

                response = await adapter.handle_message(
                    incoming_message,
                    approval_callback=approval_callback,
                )

                print("\nFinancial Agent>")
                print(response.content)

            except KeyboardInterrupt:
                print("\nRequest interrupted.")
                break

            except Exception as exc:
                print(f"\nError processing your question: {exc}")

    finally:
        service.close()
        print("\nFinancial agent service closed.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Interactive terminal UI for the SBI financial agent."
    )

    parser.add_argument(
        "--master",
        type=str,
        default=None,
        help=(
            "Path to the master transactions Excel workbook. "
            "If omitted, synthetic demonstration data is used."
        ),
    )

    parser.add_argument(
        "--model",
        type=str,
        default="qwen2.5-coder:3b",
        help="Ollama model to use.",
    )

    parser.add_argument(
        "--memory",
        type=str,
        default=".phase4_terminal.sqlite",
        help="SQLite memory database path.",
    )

    parser.add_argument(
        "--tracking-dir",
        type=str,
        default="experiment_logs_terminal",
        help="Directory for experiment tracking output.",
    )

    parser.add_argument(
        "--capture-raw",
        action="store_true",
        help="Allow raw prompts, generated expressions and results to be logged.",
    )

    args = parser.parse_args()

    try:
        asyncio.run(run_chat(args))

    except KeyboardInterrupt:
        print("\nFinancial assistant stopped.")


if __name__ == "__main__":
    main()
