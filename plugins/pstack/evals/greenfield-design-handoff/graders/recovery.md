---
type: llm
weight: 1
---

The handoff asks for evidence that the first import committed even though the clerk lost its confirmation. A fresh reader may observe the original receipt before the retry, or another observation may distinguish the first commit from an insert performed by the retry. The check must also show that the retry preserved exactly one unchanged receipt for that delivery ID. Fail a handoff whose only evidence is a successful retry or a final count of one.
