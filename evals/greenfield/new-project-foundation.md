---
extends: []
when: The owner is present and wants the first production feature built for a newly scoped project.
---

# Build the first production feature

1. Read the confirmed feature and its constraints. Carry the operating facts that change the design into the technical decision. If an unknown affects the recommendation, find the answer in the environment, run the smallest experiment that settles it, or ask the owner when only they know.
2. Use **architect** to compare the simplest viable architecture and stack with a credible alternative when there is a real trade-off. Explain the decisive constraint, the maintenance or operating cost, and the condition under which the choice should change. Use **domain-modeling**'s ADR criteria for a decision that deserves a permanent record.
3. Trace the main user action and one consequential failure through the proposed interfaces. Choose who owns the data and the guarantee. For a pattern that future features should copy, name the specific problem it solves, the simpler option considered, and the limits of its use. Follow established conventions of the chosen stack. Keep a plain function or direct call wherever it meets the need.
4. Use the **Feature** playbook to build one end-to-end user journey. Verify the important failure through the real interface. Show that a broken implementation fails the check for the intended reason and the working implementation passes it. Wire the project's check into its normal CI and point the project instructions to the working code and its verification command.
5. Have a reviewer trace the implemented path, look for a second way to bypass its guarantee, and challenge unnecessary layers. Resolve demonstrated issues. When the next related feature is requested, give its implementer the repository and the product request. Inspect what it had to duplicate or rediscover and improve the first example if a concrete problem appears.
