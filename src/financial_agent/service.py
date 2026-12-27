
"""Reusable financial-agent service.

Separates financial processing from the CLI and AutoGen UI.
Supports one active session.
"""

import asyncio
import hashlib
import inspect
import json
import time

import pandas as pd

from .agent import (
    Memory,
    PROMPT,
    Runtime,
    ask_model,
    classify,
    load,
    synthetic,
)
from .experiment_tracker import Tracker


class FinancialAgentService:
    """Process financial questions independently of the user interface."""

    def __init__(
        self,
        master=None,
        model="qwen2.5-coder:3b",
        memory=".phase4_demo.sqlite",
        tracking_dir="experiment_logs",
        capture_raw=False,
    ):
        if master and memory == ".phase4_demo.sqlite":
            raise ValueError(
                "Use a separate --memory path when loading real data."
            )

        self.model = model
        self.mode = "master" if master else "synthetic"

        self.tracker = Tracker(
            tracking_dir,
            raw=capture_raw and not master,
        )

        self.data = load(master) if master else synthetic()
        self.memory = Memory(memory)
        self.closed = False

    def get_rules(self):
        return self.memory.get("rule")

    async def _model_call(self, run, prompt):
        started = time.monotonic()

        try:
            response, metrics = await asyncio.to_thread(
                ask_model, prompt, self.model
            )

            self.tracker.detail(
                run,
                "model",
                **metrics,
                seconds=time.monotonic() - started,
                prompt=prompt,
                code=response,
            )

            return response, metrics

        except Exception as exc:
            self.tracker.detail(
                run,
                "model",
                seconds=time.monotonic() - started,
                error=str(exc),
                failed=True,
            )
            raise

    async def _request_approval(self, callback, prompt, payload):
        if callback is None:
            return False

        decision = callback(prompt, payload)

        if inspect.isawaitable(decision):
            decision = await decision

        return decision is True

    async def process_question(
        self,
        question,
        approval_callback=None,
    ):
        if self.closed:
            raise RuntimeError("FinancialAgentService is closed.")

        question = question.strip()

        if not question:
            return {
                "status": "ignored",
                "message": "Empty question.",
            }

        if question == "/rules":
            return {
                "status": "rules",
                "rules": self.get_rules(),
            }

        started = time.monotonic()
        code = ""
        metrics = []
        skill = None
        approved = False
        status = "interrupted"

        run = self.tracker.start(
            question,
            self.model,
            self.mode,
        )

        try:
            # Rule creation.
            if question.startswith("/rule "):
                prompt = (
                    "Return JSON only with contains (nonempty literal "
                    "substring), direction (credit/debit), category "
                    "(user supplied), treatment "
                    "(income/expense/transfer/loan/investment/"
                    "reimbursement/other), optional start/end ISO dates "
                    "(end exclusive). Do not invent details. If ambiguous "
                    "return {}. Instruction: "
                    + question[6:]
                )

                raw, _ = await self._model_call(run, prompt)
                rule = json.loads(raw)

                valid_treatments = {
                    "income",
                    "expense",
                    "transfer",
                    "loan",
                    "investment",
                    "reimbursement",
                    "other",
                }

                if (
                    not isinstance(rule, dict)
                    or not isinstance(rule.get("contains"), str)
                    or not rule["contains"].strip()
                    or rule.get("direction") not in {"credit", "debit"}
                    or not isinstance(rule.get("category"), str)
                    or not rule["category"].strip()
                    or rule.get("treatment") not in valid_treatments
                ):
                    raise ValueError("Ambiguous or invalid rule.")

                for key in ("start", "end"):
                    if rule.get(key):
                        pd.Timestamp(rule[key])

                if (
                    rule.get("start")
                    and rule.get("end")
                    and pd.Timestamp(rule["start"])
                    >= pd.Timestamp(rule["end"])
                ):
                    raise ValueError("Invalid rule dates.")

                approved = await self._request_approval(
                    approval_callback,
                    (
                        "Review this proposed rule. Later approved rules "
                        "override earlier matches. Reimbursement links "
                        "are not implemented. Approve?"
                    ),
                    rule,
                )

                if approved:
                    self.memory.add("rule", rule)

                self.tracker.detail(
                    run,
                    "rule",
                    rule=rule,
                    approved=approved,
                )

                status = (
                    "rule_approved" if approved else "rule_declined"
                )

                return {
                    "status": status,
                    "rule": rule,
                    "approved": approved,
                    "message": (
                        "Rule approved and saved."
                        if approved
                        else "Rule was not saved."
                    ),
                }

            # Apply approved rules.
            rules = self.memory.get("rule")

            fingerprint = hashlib.sha256(
                json.dumps(rules, sort_keys=True).encode()
            ).hexdigest()

            runtime = Runtime(classify(self.data, rules))
            key = " ".join(question.lower().split())

            # Exact question + exact rule-set matching.
            skill = next(
                (
                    item
                    for item in reversed(self.memory.get("skill"))
                    if item["question"] == key
                    and item["rules"] == fingerprint
                ),
                None,
            )

            if skill:
                code = skill["code"]
                output = runtime.run(code)

            else:
                # Use the original prompt without changing its instructions.
                prompt = (
                    PROMPT
                    + "\nApproved categories/treatments: "
                    + json.dumps(
                        sorted(
                            set(
                                (r["category"], r["treatment"])
                                for r in rules
                            )
                        )
                    )
                    + "\nQuestion: "
                    + question
                )

                for attempt in range(2):
                    code, model_metrics = await self._model_call(
                        run, prompt
                    )
                    metrics.append(model_metrics)

                    if code == "UNSUPPORTED":
                        raise ValueError(
                            "Request outside prototype capability."
                        )

                    try:
                        output = runtime.run(code)
                        break

                    except Exception as exc:
                        self.tracker.detail(
                            run,
                            "repair_error",
                            code=code,
                            error=str(exc),
                            attempt=attempt + 1,
                        )

                        if attempt:
                            raise

                        # Preserve the original repair prompt.
                        prompt = (
                            PROMPT
                            + "\nQuestion: "
                            + question
                            + "\nPrevious expression: "
                            + code
                            + "\nError: "
                            + str(exc)
                            + "\nCorrect expression only."
                        )

                approved = await self._request_approval(
                    approval_callback,
                    (
                        "Does this expression correctly answer your "
                        "question? Approve saving it for exact reuse?"
                    ),
                    {
                        "question": question,
                        "expression": code,
                        "result": output,
                    },
                )

                if approved:
                    self.memory.add(
                        "skill",
                        {
                            "question": key,
                            "rules": fingerprint,
                            "code": code,
                        },
                    )

            self.tracker.detail(
                run,
                "execution",
                code=code,
                result=output,
                skill_approved=bool(approved),
                rules_hash=fingerprint,
            )

            status = "executed"

            self.memory.add(
                "execution",
                {
                    "question": question,
                    "code": code,
                    "status": "executed",
                    "seconds": time.monotonic() - started,
                    "model_metrics": metrics,
                    "reused": bool(skill),
                },
            )

            return {
                "status": status,
                "question": question,
                "expression": code,
                "result": output,
                "reused_skill": bool(skill),
                "skill_approved": bool(approved),
                "message": (
                    "Provisional result. Monetary amounts are integer "
                    "paise. Unclassified rows are not assumed to be "
                    "income or expense."
                ),
            }

        except Exception as exc:
            status = "error"

            self.tracker.detail(
                run,
                "error",
                error=str(exc),
                code=code,
            )

            self.memory.add(
                "execution",
                {
                    "question": question,
                    "code": code,
                    "status": "error",
                    "error": str(exc),
                    "seconds": time.monotonic() - started,
                    "model_metrics": metrics,
                },
            )

            return {
                "status": "error",
                "question": question,
                "expression": code,
                "error": str(exc),
            }

        finally:
            self.tracker.event(
                run,
                "finish",
                status=status,
                seconds=round(time.monotonic() - started, 3),
                reused=bool(skill),
            )
            self.tracker.report()

    def close(self):
        if self.closed:
            return

        self.memory.db.close()
        self.tracker.db.close()
        self.closed = True
