"""One round of a review, measured: a person in Chromium and an agent over MCP play the same rounds on any build.

`make rounds` runs it, and docs/roadmap/README.md keeps the numbers. Each kind of page is a few rounds of a person
saying something and seeing what became of it. Only the waits on Louvre are timed. Each gesture has a
cost assumed for it, typing and the agent's own work are left out, and so the seconds compare one build with another,
and are not how long a person takes. Change a cost, a page, or a step, and no number before it can be compared: add a
kind instead.
"""
