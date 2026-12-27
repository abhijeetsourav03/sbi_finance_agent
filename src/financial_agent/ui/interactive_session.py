"""AutoGen UI integration and input-synchronization reproduction."""

import argparse
import asyncio

from autogen_agentchat.agents import UserProxyAgent
from autogen_agentchat.messages import TextMessage
from financial_agent.ui import Console, UserInputManager
from autogen_core import CancellationToken


async def run_reproduction(timeout: float) -> None:
    """Run the original AutoGen user-input flow."""

    async def input_callback(prompt: str, cancellation_token: CancellationToken) -> str:
        print(f"\nInput callback reached: {prompt}")
        return "This is a test response."

    manager = UserInputManager(callback=input_callback)

    agent = UserProxyAgent(
        name="financial_user",
        description="User interface for the financial assistant.",
        input_func=manager.get_wrapped_callback(),
    )

    task = [
        TextMessage(
            content="Please provide your input to continue.",
            source="financial_assistant",
        )
    ]

    print("\nStarting AutoGen UI synchronization experiment...")
    print("Using original AutoGen Console and UserInputManager.")
    print(f"Timeout: {timeout} seconds\n")

    try:
        result = await asyncio.wait_for(
            Console(
                agent.on_messages_stream(
                    task,
                    cancellation_token=CancellationToken(),
                ),
                user_input_manager=manager,
            ),
            timeout=timeout,
        )

        print("\nUI SESSION COMPLETED")
        print("Result:", result)

    except asyncio.TimeoutError:
        print("\nUI SESSION TIMED OUT")
        print("The input synchronization did not complete.")
        print("Pending request IDs:", list(manager.input_events.keys()))

    finally:
        print("\nUI experiment finished.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reproduce AutoGen UI input synchronization behavior."
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="Maximum seconds to wait for the UI interaction.",
    )

    args = parser.parse_args()

    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")

    asyncio.run(run_reproduction(args.timeout))


if __name__ == "__main__":
    main()
