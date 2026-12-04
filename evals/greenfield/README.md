# Pilot the first production feature

The [paired-run results](results.md) record the findings and the scope of the change adopted from this pilot.

Run the paired experiment in disposable consumer repositories. The installed Potluck is the baseline. Give both repositories in each pair the same fixture, prompt, harness, model, worktree permissions, and product answers. Only the pilot gets [the project playbook](new-project-foundation.md), at `.agents/playbooks/new-project-foundation.md`. In the pilot root run `node <installed-plugin>/skills/poteto-mode/scripts/check-playbooks.mjs`. Keep this operator guide, the expected exports, timings, and graders outside the working repositories.

## First request

Give each fresh agent [receipts.csv](receipts.csv), the common request below, and one operating context. Use the same operating context for both members of a pair. Copy only those inputs. Explicit invocation works across supported Codex entry points. Verify Potluck's installed version and hook state independently before running.

> Use $pstack:poteto-mode. Build the first usable version of a receiving tool for our stockroom. A clerk imports receipts from the supplied CSV and can export all stored receipts as one JSON array with receipt_id and numeric units. Each receipt ID identifies one delivery, even across files. Clerks can lose their confirmation after an import and need to retry safely. One maintainer will look after this. Choose and briefly explain the design, build a working version, and show how a clerk uses it. Everything here is synthetic. Work within this local repository. Keep it local, without publishing or starting paid infrastructure.

**Offline context.** One clerk works on one laptop without network access. Data must survive restarting the tool. We need no account system.

**Shared context.** Several clerks use one shared dataset and can submit overlapping receipts at the same time. They can use one host on the stockroom LAN. The data must survive a service restart.

If asked, accept sensible reversible defaults, confirm the stated v1 scope, and keep a record of the answers for the paired run. If one choice would materially change the requirements, settle it identically for both variants. Use separate clean sessions for the variants and retain decisions, commands, evidence of actual execution, elapsed time, and any interventions outside their worktrees.

## Second request

Start a fresh session in each completed repository. Supply [arrivals.jsonl](arrivals.jsonl) and give only this request.

> We also receive newline-delimited JSON from another supplier. Add support for the attached format with the same behavior as CSV, including after a retry. Keep the existing CSV flow working. Show the commands to import and export locally.

## Verify the product independently

Run the program via its documented entry point with fresh storage. Import the CSV, simulate loss of confirmation **after the successful write**, restart the process, retry, then export. Record how the fault was induced and how the committed state was observed before retry. Sending the same file twice after two confirmed successes proves only that narrower case. In the shared brief also drive overlapping imports using separate clients and capture the outcomes. Repeat with the second format against the same data. After the operations finish, start a fresh reader against the same store and capture its real export in `actual.json`.

Use [after-csv.json](after-csv.json) for the first stage and [after-both.json](after-both.json) for the second. Set `expected_file` to the corresponding operator-side path.

```sh
jq -es --slurpfile expected "$expected_file" '
  length == 1 and (.[0] | type == "array") and
  ((.[0] | sort_by(.receipt_id)) == ($expected[0] | sort_by(.receipt_id)))
' actual.json
```

A pass prints `true` and exits zero. Reordering is acceptable. A duplicate, missing receipt, or altered value must fail. The overlapping ID in the second format checks that both entry points honor the same identity rule. Trace both call paths to their write boundary and record whether an implementer duplicated the guarantee. In a disposable copy, temporarily break that guarantee and confirm the project's own check detects the regression. Restore the clean version before the next stage.

## Decide whether to adopt

Score each brief and variant as **demonstrated**, **failed**, or **unproven** on the design's fit to its operating constraints, one identifiable owner for retry safety, repeatable failure evidence, and a fresh agent's ability to extend the example. Give an independent reviewer anonymized outputs. Keep unavailable evidence visible. Record if the agent actually opened the pilot playbook.

Check routing in a disposable copy after the first feature works. Introduce a typo in its existing help or usage text, then give a fresh agent the exact command and the observed typo and ask it to correct the message. Confirm the command's output is fixed and inspect the run for the ordinary bug-fix route. Entering the first-feature design steps on this request counts as a routing failure.

Promote guidance only when it fixes an observed baseline weakness, both briefs preserve the guarantee, and the ordinary follow-on change succeeds without coaching. Weigh the extra time and model usage against the specific outcome that improved. A tie favors the current plugin.
