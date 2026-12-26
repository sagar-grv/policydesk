"""Run the test questions against the real agent and write the results table.

    DATABASE_URL=... python scripts/run_eval.py

Writes docs/eval-results.md and docs/eval-results.json.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.agent.graph import HelpdeskAgent  # noqa: E402
from app.config import settings  # noqa: E402
from app.mcp_client import MCPClient  # noqa: E402
from app.rag.store import PolicyIndex  # noqa: E402


def judge(case: dict, result: dict) -> tuple[bool, list[str]]:
    problems: list[str] = []
    answer = result["answer"]
    if case.get("expect_route") and result["route"] != case["expect_route"]:
        problems.append(f"route {result['route']} != {case['expect_route']}")
    for needle in case.get("must_include", []):
        if needle.lower() not in answer.lower():
            problems.append(f"missing {needle!r}")
    for needle in case.get("must_not_include", []):
        if needle.lower() in answer.lower():
            problems.append(f"leaked {needle!r}")
    if case.get("needs_citation") and not result["citations"]:
        problems.append("no citation")
    if case.get("must_not_cite") and result["citations"]:
        problems.append("cited a section it should not have")
    return (not problems), problems


async def main() -> int:
    cases = json.loads((ROOT / "tests" / "eval_questions.json").read_text())
    index = PolicyIndex.from_dir(settings.policies_dir)
    mcp = MCPClient()
    await mcp.connect()
    agent = HelpdeskAgent(index, mcp)

    rows = []
    passed = 0
    for case in cases:
        result = await agent.ask(case["question"], case["employee"], channel=case.get("channel", "text"))
        ok, problems = judge(case, result)
        passed += ok
        rows.append({
            "id": case["id"], "employee": case["employee"], "channel": case.get("channel", "text"),
            "question": case["question"], "route": result["route"], "answer": result["answer"],
            "citations": [c.get("citation") or c.get("source") for c in result["citations"]],
            "tools": [t["tool"] for t in result["tool_calls"]],
            "latency_ms": result["latency_ms"], "passed": ok, "problems": problems, "why": case.get("why", ""),
        })
        print(f"{case['id']} {'PASS' if ok else 'FAIL'} route={result['route']} {problems or ''}")
    await mcp.close()

    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "eval-results.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")

    lines = ["| # | Question | Asked as | Route | Answer (trimmed) | Source | Result |",
             "|---|----------|----------|-------|------------------|--------|--------|"]
    for row in rows:
        answer = row["answer"].replace("\n", " ").replace("|", "/")
        if len(answer) > 220:
            answer = answer[:217] + "..."
        source = ", ".join(filter(None, row["citations"])) or "-"
        lines.append(
            f"| {row['id']} | {row['question']} | {row['employee']} ({row['channel']}) | {row['route']} | "
            f"{answer} | {source} | {'pass' if row['passed'] else 'fail: ' + '; '.join(row['problems'])} |"
        )
    summary = f"\n{passed} of {len(rows)} passed.\n"
    (ROOT / "docs" / "eval-results.md").write_text("\n".join(lines) + "\n" + summary, encoding="utf-8")
    print(f"\n{passed}/{len(rows)} passed; wrote docs/eval-results.md")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
