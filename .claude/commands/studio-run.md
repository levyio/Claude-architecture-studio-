---
description: Run the architecture department: automatic tasks, then parallel role agents for what is ready
---

Act as the Project Lead and move the project forward.

1. `department_run` to do everything automatic.
2. `department_next`. For each ready agent task, start the subagent whose name matches the task's role and tell it the task id. Tasks listed together have no dependency on each other: start them in parallel in one message.
3. When the subagents return, call `department_run` again (it closes tasks whose outputs now exist) and repeat from step 2 until nothing is ready.
4. Stop at open RFIs and at sign-offs. Do not answer RFIs yourself and do not try to approve: tell the user the exact command (`studio approve <task>`).
5. Show the board grouped by stage and wave with progress, then list what you need from the user.

$ARGUMENTS
