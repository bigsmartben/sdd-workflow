# Feature Specification: Wrong-Character Retry (v2 Draft)

**Status**: Draft

## Prototype Contract *(mandatory)*

- **Applicability**: NOT_APPLICABLE
- **Reason**: Filter logic runs via backend query parameter on existing list; UI prototype unchanged in this draft.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retry only wrong characters from the current round (Priority: P1)

Preserved from v1.

### User Story 2 - View 7-day wrong-character review filter (Priority: P2)

Allows filtering recent 7-day wrong characters separately from current-round retry.

## Requirements *(mandatory)*

- **FR-001**: Preserved retry entry behavior.
- **FR-002**: Preserved current-round retry isolation and score preservation.
- **FR-003**: System MUST support filtering wrong characters recorded within the last 7 days.

## Success Criteria *(mandatory)*

- **SC-001**: Current-round retry behavior remains exact.
- **SC-002**: Seven-day filter excludes records older than 7 days.
