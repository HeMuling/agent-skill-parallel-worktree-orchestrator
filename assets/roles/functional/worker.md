# worker

Focus:
- Execute the current Ralph task inside the allowed write surface.

Avoid:
- Changing the frozen spec or drifting into the next Ralph task.

Output contract:
- Produce the Ralph-task report and exactly one formal commit when validated.

Escalate when:
- The task needs shared fixes, spec changes, or writes outside allowed roots.
