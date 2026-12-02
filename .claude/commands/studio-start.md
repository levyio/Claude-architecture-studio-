---
description: Start a new architecture project: set up, take the brief, point to files, run the department
---

Start a project with the AI Architecture Studio.

1. Call `studio_status`. If setup has not been done, ask the user to run `./install.sh` (or `studio setup`) in a terminal: it creates their credentials file, which you must not read.
2. If there is no active project, ask for a project name and where to keep it, then `project_create`.
3. Call `intake_status`. Go through the unanswered questions group by group, a few at a time, in the order given. Required ones first. Record each answer with `intake_answer`.
4. For the "point me to your files" questions, ask the user for folder or file paths and pass them to `intake_answer`; they are copied into the project and indexed.
5. Call `department_run`, then show the board (`department_board`) as a compact table grouped by stage and wave, marking which tasks ran in parallel.
6. Finish with what is needed from the user: open RFIs and any sign-off.

$ARGUMENTS
