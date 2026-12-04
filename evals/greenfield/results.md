# Greenfield pilot results, 4 December 2026

**Decision.** Add two practices to grill's attended new-project handoff. Preserve the reason for a consequential design choice where a future contributor can find it. When verifying recovery, observe the state that distinguishes recovery from success on the second attempt. Keep the full pilot playbook available for experiments.

## Observations

We ran Potluck 0.9.154 at `2d69839` through Codex CLI 0.174.0, using ChatGPT and medium reasoning effort. Each of two briefs ran once with the installed plugin and once with an additional project playbook. Both agents with the playbook read it. Four fresh sessions then implemented the JSONL supplier extension using only their consumer repository, the fixture, and the follow-on request. The product scope and reversible defaults had been confirmed up front.

| Observed outcome | Current plugin | With the project playbook |
| --- | --- | --- |
| Offline design | CLI and host-local SQLite | Same design. The README explained the crash-safe writes and uniqueness checks a flat file would require, and named shared live data as a reason to reconsider. |
| Shared design | HTTP service and host-local SQLite | Same design. The README identified the cost of a separate database service and conditions for reconsideration, including multiple application hosts or persistent writer timeouts. |
| Recovery check in the shared project's suite | The disconnect check accepted two rows divided in any proportion between inserted and already stored. The retry could have performed the first successful write. | The check observed committed rows from a separate reader before retry, then required zero inserts on retry. |
| Handoff to a fresh implementer | Both extensions sent CSV and JSONL through one write path. | Both did the same. Both first versions also left agent instructions pointing to the implementation and its test command. |
| Elapsed seconds, first feature + extension | Offline 76 + 82. Shared 212 + 77. | Offline 104 + 73. Shared 223 + 91. |

The eight application suites passed 41 tests in total. A fresh reviewer inspected anonymized artifacts, compared the extension diffs, and reran the suites. The reviewer used the same configured model family. These are paired observations on two synthetic briefs, with one run per condition.

## Independent verification

- For the CLI, we closed the read end of its confirmation pipe, imported the file, and queried the committed rows from a separate process before retrying. For HTTP, another client observed the committed rows while the submitting client still had an unread response. We discarded the response, restarted the service, and retried.
- Both variants of both projects exported two receipts after CSV and three after adding the overlapping JSONL fixture. Two simultaneous clients submitting shared and distinct IDs also preserved the expected records in both HTTP services on loopback.
- In separate first-version copies, we changed the identical-retry branch to increment the stored quantity. Each project's own suite passed before this mutation and failed an assertion afterwards. The application copies supplied to the follow-on agents had the original behavior.
- In a disposable pilot repository, a help-text typo reproduced before a small fix and disappeared after it. The session read the bug-fix playbook and skipped the first-feature guidance. The existing small-rename prompt also returned the direct edit.
- The first four build requests had fully specified scope and used the feature route. To exercise the changed grill handoff itself, two fresh Codex sessions received the same [handoff request](../../plugins/pstack/evals/greenfield-design-handoff/prompt.md) and read the checkout's grill instructions before and after the change. The earlier reply chose SQLite and identified a shared write boundary. The later reply also compared a flat file, named a concrete reason to revisit the decision, and told the implementer to leave the rationale, owning code path, and recovery command in the project.

The pilot produced stronger reasoning in the repository and a more discriminating shared-service test. All four follow-on changes worked. These runs give no evidence of higher feature completion rates or faster implementation. [Pilot inputs and reproduction procedure](README.md)
