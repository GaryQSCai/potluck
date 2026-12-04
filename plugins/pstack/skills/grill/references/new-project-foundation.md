# Hand off the first production feature

Give the implementer the confirmed user journey, the operating constraint most likely to shape the design, and one failure the user cares about. Use **architect** to settle the boundary, stack, and practices that affect the decision. Keep a simple implementation when it meets the constraint.

For a consequential choice, compare a viable alternative, identify its practical cost, and say what change in usage or operating conditions would make it worth reconsidering. Apply the same reasoning to a design pattern the next feature is expected to reuse. Name the component that owns the guarantee and the scope where the pattern helps. A few lines in the project's existing README usually suffice. Use an ADR when the criteria in **domain-modeling** apply. Include these instructions even when the deliverable is a handoff for another agent to execute.

Build one representative feature through the real user entry point. Exercise its meaningful failure. Capture the observation that distinguishes successful recovery from a fresh success. For example, when a receipt import loses its confirmation, observe the stored receipt from a separate reader before retrying, then confirm the retry preserves it. A final count of one alone would also pass if the retry performed the first insert.

Once the feature works, point the next contributor to the implementation that owns the guarantee and the command that exercises it. Keep the pointer in the project's existing instructions or README, beside the design rationale or linked to it. The next related change should be able to use that path from another entry point.
