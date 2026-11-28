# Teacher questions first

Implement the user's priority before learning briefs: search subject-scoped teacher passages for relevant, complete exercises before inventing practice questions, in chat and explicit practice requests.

- [x] Add regression coverage for uploaded exercise retrieval, source validation, fallback, subject isolation, and chat selection.
- [x] Share question persistence/selection; extract only questions verifiable in retrieved passages, retain source metadata, and keep grading data private.
- [x] Feed teacher candidates to normal/project chat and prefer them when presenting practice; preserve explicit AI-only requests and strict material-only requests.
- [x] Run backend tests and static checks; document behavior and limits.

Retrieval is bounded to relevant passages; no claim of exhaustively searching every worksheet. Empty results allow generation; provider failures remain retryable errors. Previously presented questions are excluded in the same chat. No schema migration or frontend changes required for this priority.

Review: fixed cache suppression of additional exercises and passage relevance. Added repeat protection across seeded/extracted identities. Existing working changes to plural tutor questions were preserved; stale test expectations were aligned. Live-model extraction quality is not covered by mocked-provider tests.
