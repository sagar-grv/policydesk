---
title: PolicyDesk - HR/IT helpdesk agent
emoji: "\U0001F5C2"
colorFrom: gray
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# PolicyDesk

A working HR/IT helpdesk agent: policy answers with the section they come from, employee
lookups through Postgres over MCP, prompt-injection and PII guardrails, and a voice interface.

Ask by typing or press the microphone. Answers that come from policy cite the section; answers
that come from the HR database say so.

Demo data is fictional. Sign in as any of the ten seeded employees (E101 to E110) to see how the
authorisation guardrail behaves: you can see your own record, a manager can see a direct report's
leave balance, and anything else is refused.

The repository, architecture notes and the ten test questions with their answers are on GitHub.
