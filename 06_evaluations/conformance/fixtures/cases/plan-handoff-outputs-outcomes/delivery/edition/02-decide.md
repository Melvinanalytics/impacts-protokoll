---
owner: human
phase: Decide
depends_on: [draft]
outputs: [Signed decision]
outcomes: [ready, needs-input, closed]
check: Record attributed decision on the draft
on_exception: {rejected: draft}
---
# Synthetic edition · decide

Decide whether the draft is ready, needs input or is closed.
