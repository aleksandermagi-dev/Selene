# Selene source update — December 2026

Classroom adds an explicit review workflow for teaching with selected Chat and
Study context. Lesson proposals preserve the source of learner evidence, and
changes to a lesson reopen the relevant review. Conversation improvements help
Selene carry a specific clarification back to its original task and preserve
independent work when another part of a request needs context. Classroom
includes shortcuts to the reply box and lesson notes for long transcripts.

The Library client confines requests to its configured loopback service and
bounds exchange size and error reporting. Tendril also has a Windows NTFS
prototype for creating and verifying text artifacts in owned temporary
directories. It uses exact grants, durable attempt records, and independently
verified effects. Resident Chat integration and undo under concurrent metadata
changes remain open engineering work.

The November source checkpoint passed 2,774 tests. A December Windows reinstall
passed startup and Classroom schema checks using an isolated continuity copy.
The public repository contains source, synthetic tests, and a fictional local
demo. Real learning and transfer are evaluated separately through the review
workflow.

Run `npm run demo:knowledge` to see the synthetic knowledge-review workflow.
[Demo guide](demos/REVIEWED_KNOWLEDGE_DEMO.md)

## Checking a public checkout

Run `npm ci` and `npm run build` for the desktop frontend. The Classroom,
conversation, and Tendril tests use disposable fixtures. A short starting check
is `python -m pytest -q tests/test_classroom.py tests/test_context_language_transfer.py tests/test_tendril_registry.py`.
The owned-file tests require Windows NTFS.

The full historical suite also checks pinned curriculum sources and local
analysis artifacts. Those checks require their corresponding local inputs.
A public checkout contains the code and synthetic fixtures used in the commands
above. Those checks can run without resident state.
