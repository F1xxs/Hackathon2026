# Known Tutor Issues

These are post-MVP correctness gaps. They are documented for follow-up work rather than current contract requirements.

## Preserve topic IDs when the AI changes a topic name

The classifier receives topic names but not their stable IDs. If the model returns a different name for an existing concept, the worker creates a new topic, which fragments analytics and breaks comparisons over time.

Follow-up: pass topic IDs to the classifier and require it to select an existing ID or explicitly create a new topic.

Related code: [tutor.py](../src/backend/workers/tutor.py)

## Count ungraded first attempts as retry candidates

Retry recovery currently counts only students whose first answer is explicitly `incorrect` or `partially_correct`. A student whose first attempt was ungraded but later answered correctly is excluded, even though that first answer was not fully correct.

Follow-up: include first attempts with no graded result when calculating `students_correct_after_retry`.

Related code: [analytics.py](../src/backend/api/analytics.py)

## Prefer course materials for custom `auto` practice requests

`source_preference=auto` searches teacher materials when no custom practice request is supplied. When the student supplies a request, the current flow goes directly to AI generation and can ignore a relevant material question.

Follow-up: search for a suitable material question using the custom request, then fall back to AI generation. Only `ai_generated` should bypass material extraction.

Related code: [conversations.py](../src/backend/api/conversations.py)
