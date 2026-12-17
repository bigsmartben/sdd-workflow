# User Acceptance Expectations: Wrong-Character Retry (v1)

### UAT-001 - Retry only wrong characters in current round

- **User / Role**: Learner
- **Preconditions**: Completed a 10-character session with 3 mistakes (items 3, 5, 8).
- **User Actions**:
  1. Click the retry entry button.
  2. Complete the retry session.
- **Expected Result**:
  - Only items 3, 5, and 8 appear in the retry list.
  - Original score remains 7/10.
- **Requirement Refs**: US1, FR-001, FR-002, SC-001
- **Prototype Refs**: retry-entry, retry-list, score-keep

### UAT-002 - Hide retry entry when all answers are correct

- **User / Role**: Learner
- **Preconditions**: Completed a 10-character session with 10/10 correct answers.
- **User Actions**:
  1. Inspect the quiz summary screen.
- **Expected Result**:
  - Retry entry is absent/hidden.
- **Requirement Refs**: FR-001
- **Prototype Refs**: retry-entry
