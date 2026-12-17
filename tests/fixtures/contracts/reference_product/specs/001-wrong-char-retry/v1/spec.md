# Feature Specification: Wrong-Character Retry (v1)

**Status**: Approved

## Prototype Contract *(mandatory)*

- **Applicability**: REQUIRED
- **Scope**: Retry entry button, current-round retry list, unchanged original score banner.
- **Prototype**: [prototype.html](./prototype.html)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retry only wrong characters from the current round (Priority: P1)

After finishing a 10-character quiz, the learner can retry only the characters missed in this round while preserving the original score. When all 10 are correct, the retry entry is hidden.

## Requirements *(mandatory)*

- **FR-001**: System MUST display a retry entry after a quiz finishes with one or more wrong characters, and hide the entry when all characters are answered correctly.
- **FR-002**: System MUST run the retry session using only the wrong characters from the current round without mutating the original quiz score.

## Success Criteria *(mandatory)*

- **SC-001**: Given 3 wrong characters out of 10 (items 3, 5, 8), retrying presents only items 3, 5, and 8 and leaves the original 7/10 score unchanged.
