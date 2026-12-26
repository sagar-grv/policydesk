# Text for the application form

The GoAified form asks for three things in the "What interests you" box: the repo, the Loom, and a
few lines on the hardest part and what you would improve. This is the third part, ready to paste.
It is short on purpose; the repo carries the detail.

---

Hardest part: making the agent refuse correctly without becoming useless. Retrieval wanted to
answer everything - embeddings put "what is the sabbatical policy?" next to the health insurance
section, because both are policy prose. I added a second, lexical signal (does the passage actually
contain the question's content words) and used it as a gate before answering, not just as a ranking
tweak. That is the difference between an agent that guesses and one that says it cannot find the
policy and offers to escalate. The second hard part was mixed questions: "can I take five days off
in March" needs a record and a policy, and routing it as one intent gave half-right answers until
the plan became explicit tool calls plus a retrieval.

What I would improve: a cross-encoder reranker over the top candidates (the synonym table is a
patch), real SSO instead of the demo's employee picker, and an optional hosted model behind the
composer for better wording - the extractive answers are honest but terse. The voice path should
also move server-side so it works in browsers without speech recognition.
