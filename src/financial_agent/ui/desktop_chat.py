
"""Simple desktop chat interface for the SBI financial agent."""

import argparse
import asyncio
import json
import queue
import threading
import tkinter as tk

from tkinter import messagebox, scrolledtext, ttk
from typing import Any

from autogen_agentchat.messages import TextMessage

from ..service import FinancialAgentService
from .financial_agent_adapter import FinancialAgentAdapter


class FinancialAgentDesktopUI:
    """Tkinter chat interface backed by FinancialAgentService."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.root = tk.Tk()

        self.root.title("SBI Financial AI Assistant")
        self.root.geometry("850x650")
        self.root.minsize(650, 450)

        self.jobs = queue.Queue()
        self.busy = False
        self.closing = False

        self._build_ui()

        self.worker = threading.Thread(
            target=self._worker,
            daemon=True,
        )
        self.worker.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        """Build the chat window."""

        self.root.configure(bg="#f3f4f6")

        header = tk.Frame(
            self.root,
            bg="#172554",
            height=75,
        )
        header.pack(fill=tk.X)
        header.pack_propagate(False)

        tk.Label(
            header,
            text="SBI Financial AI Assistant",
            font=("Segoe UI", 17, "bold"),
            fg="white",
            bg="#172554",
        ).pack(anchor="w", padx=20, pady=(13, 0))

        self.status_label = tk.Label(
            header,
            text="Connecting to financial agent...",
            font=("Segoe UI", 9),
            fg="#bfdbfe",
            bg="#172554",
        )
        self.status_label.pack(anchor="w", padx=20)

        self.chat = scrolledtext.ScrolledText(
            self.root,
            wrap=tk.WORD,
            font=("Segoe UI", 10),
            bg="white",
            fg="#111827",
            padx=15,
            pady=15,
            state=tk.DISABLED,
            relief=tk.FLAT,
            spacing1=4,
            spacing3=10,
        )
        self.chat.pack(
            fill=tk.BOTH,
            expand=True,
            padx=15,
            pady=(15, 10),
        )

        self.chat.tag_configure(
            "user",
            foreground="#1d4ed8",
            font=("Segoe UI", 10, "bold"),
        )

        self.chat.tag_configure(
            "assistant",
            foreground="#047857",
            font=("Segoe UI", 10, "bold"),
        )

        self.chat.tag_configure(
            "body",
            foreground="#111827",
            font=("Segoe UI", 10),
        )

        self.chat.tag_configure(
            "system",
            foreground="#6b7280",
            font=("Segoe UI", 9, "italic"),
        )

        input_frame = tk.Frame(
            self.root,
            bg="#f3f4f6",
        )
        input_frame.pack(fill=tk.X, padx=15, pady=(0, 15))

        self.input_box = tk.Entry(
            input_frame,
            font=("Segoe UI", 11),
            relief=tk.SOLID,
            bd=1,
        )
        self.input_box.pack(
            side=tk.LEFT,
            fill=tk.X,
            expand=True,
            ipady=10,
        )

        self.input_box.bind(
            "<Return>",
            lambda event: self._send_message(),
        )

        self.send_button = ttk.Button(
            input_frame,
            text="Send",
            command=self._send_message,
            state=tk.DISABLED,
        )
        self.send_button.pack(side=tk.RIGHT, padx=(10, 0), ipady=5)

        self._append_system_message(
            "Welcome! Ask me a question about your finances."
        )

    def _append_message(self, role: str, content: str):
        """Display a chat message."""

        if self.closing:
            return

        self.chat.configure(state=tk.NORMAL)

        if role == "user":
            label = "You"
            tag = "user"
        else:
            label = "Financial Agent"
            tag = "assistant"

        self.chat.insert(tk.END, f"{label}\n", tag)
        self.chat.insert(tk.END, f"{content}\n\n", "body")

        self.chat.configure(state=tk.DISABLED)
        self.chat.see(tk.END)

    def _append_system_message(self, content: str):
        """Display a system notification."""

        self.chat.configure(state=tk.NORMAL)
        self.chat.insert(tk.END, f"{content}\n\n", "system")
        self.chat.configure(state=tk.DISABLED)
        self.chat.see(tk.END)

    def _set_status(self, text: str, ready: bool = False):
        if self.closing:
            return

        self.status_label.configure(text=text)

        if ready:
            self.send_button.configure(state=tk.NORMAL)
            self.input_box.focus_set()

    def _send_message(self):
        """Read a message and submit it to the background worker."""

        if self.busy or self.closing:
            return

        question = self.input_box.get().strip()

        if not question:
            return

        if question.lower() in ("exit", "quit"):
            self._on_close()
            return

        self.input_box.delete(0, tk.END)
        self._append_message("user", question)

        self.busy = True
        self.send_button.configure(state=tk.DISABLED)
        self.status_label.configure(text="Financial agent is thinking...")

        self.jobs.put(question)

    def _format_response(self, response: str) -> str:
        """Format structured service responses for chat display."""

        try:
            data = json.loads(response)
        except (json.JSONDecodeError, TypeError):
            return response

        status = data.get("status")

        if status == "error":
            return (
                f"Unable to process your question.\n\n"
                f"Reason: {data.get('error', 'Unknown error')}"
            )

        if status == "rules":
            rules = data.get("rules", [])

            if not rules:
                return "You have no saved classification rules yet."

            return (
                "Saved classification rules:\n"
                + json.dumps(
                    rules,
                    indent=2,
                    ensure_ascii=False,
                    default=str,
                )
            )

        if status == "executed":
            result = data.get("result", {})
            lines = [
                "Query executed successfully.",
                "",
                f"Question: {data.get('question', '')}",
            ]

            if "amount_paise" in result:
                amount = result["amount_paise"] / 100
                lines.extend([
                    "",
                    f"Calculated amount: ₹{amount:,.2f}",
                    f"Transactions counted: {result.get('count', 0)}",
                    f"Column: {result.get('column', 'N/A')}",
                ])
            else:
                lines.extend([
                    "",
                    "Result:",
                    json.dumps(
                        result,
                        indent=2,
                        ensure_ascii=False,
                        default=str,
                    ),
                ])

            if data.get("reused_skill"):
                lines.extend([
                    "",
                    "This answer used a previously saved skill.",
                ])
            elif data.get("skill_approved"):
                lines.extend([
                    "",
                    "The expression was approved for exact reuse.",
                ])
            else:
                lines.extend([
                    "",
                    "The expression was not saved for reuse.",
                ])

            if data.get("message"):
                lines.extend([
                    "",
                    data["message"],
                ])

            return "\n".join(lines)

        return json.dumps(
            data,
            indent=2,
            ensure_ascii=False,
            default=str,
        )

    async def _approval_callback(self, *request: Any) -> bool:
        """Request approval through a Tkinter pop-up."""

        event = threading.Event()
        decision = {"approved": False}

        self.root.after(
            0,
            self._show_approval_dialog,
            request,
            event,
            decision,
        )

        await asyncio.to_thread(event.wait)

        return decision["approved"]

    def _show_approval_dialog(
        self,
        request: tuple,
        event: threading.Event,
        decision: dict,
    ):
        """Display approval details on the main UI thread."""

        if self.closing:
            event.set()
            return

        details = []

        for item in request:
            if isinstance(item, (dict, list, tuple)):
                details.append(
                    json.dumps(
                        item,
                        indent=2,
                        ensure_ascii=False,
                        default=str,
                    )
                )
            else:
                details.append(str(item))

        message = (
            "The financial agent is requesting approval.\n\n"
            + "\n\n".join(details)
            + "\n\nDo you approve saving this expression?"
        )

        decision["approved"] = messagebox.askyesno(
            "Approval required",
            message,
            parent=self.root,
        )

        event.set()

    def _worker(self):
        """
        Run service operations in one background thread.

        The service and its SQLite connections are created and used
        in this same thread.
        """

        service = None

        try:
            service = FinancialAgentService(
                master=self.args.master,
                model=self.args.model,
                memory=self.args.memory,
                tracking_dir=self.args.tracking_dir,
                capture_raw=self.args.capture_raw,
            )

            adapter = FinancialAgentAdapter(service)

            self.root.after(
                0,
                self._set_status,
                "Connected | Ready for your questions",
                True,
            )

            while True:
                question = self.jobs.get()

                if question is None:
                    break

                try:
                    incoming = TextMessage(
                        content=question,
                        source="user",
                    )

                    response = asyncio.run(
                        adapter.handle_message(
                            incoming,
                            approval_callback=self._approval_callback,
                        )
                    )

                    formatted = self._format_response(
                        response.content
                    )

                    self.root.after(
                        0,
                        self._append_message,
                        "assistant",
                        formatted,
                    )

                except Exception as exc:
                    self.root.after(
                        0,
                        self._append_message,
                        "assistant",
                        f"An error occurred: {exc}",
                    )

                finally:
                    self.root.after(
                        0,
                        self._finish_request,
                    )

        except Exception as exc:
            self.root.after(
                0,
                self._startup_error,
                str(exc),
            )

        finally:
            if service is not None:
                service.close()

    def _finish_request(self):
        if self.closing:
            return

        self.busy = False
        self.send_button.configure(state=tk.NORMAL)
        self.status_label.configure(text="Connected | Ready")
        self.input_box.focus_set()

    def _startup_error(self, error: str):
        if self.closing:
            return

        self.status_label.configure(
            text="Could not connect to financial agent."
        )

        self._append_message(
            "assistant",
            f"Startup error: {error}",
        )

    def _on_close(self):
        """Close the UI without interrupting an active request."""

        if self.busy:
            messagebox.showwarning(
                "Request in progress",
                "Please wait until the current request finishes "
                "before closing the application.",
                parent=self.root,
            )
            return

        self.closing = True
        self.jobs.put(None)
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    parser = argparse.ArgumentParser(
        description="Desktop chat UI for the SBI financial agent."
    )

    parser.add_argument(
        "--master",
        type=str,
        default=None,
        help="Path to the master transactions workbook.",
    )

    parser.add_argument(
        "--model",
        type=str,
        default="qwen2.5-coder:3b",
    )

    parser.add_argument(
        "--memory",
        type=str,
        default=".phase4_desktop.sqlite",
    )

    parser.add_argument(
        "--tracking-dir",
        type=str,
        default="experiment_logs_desktop",
    )

    parser.add_argument(
        "--capture-raw",
        action="store_true",
    )

    args = parser.parse_args()

    app = FinancialAgentDesktopUI(args)
    app.run()


if __name__ == "__main__":
    main()
