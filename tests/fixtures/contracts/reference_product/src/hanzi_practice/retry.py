def select_wrong_items(results: list[tuple[int, bool]]) -> list[int]:
    """Return missed item indices from the current round without mutating scores."""
    return [index for index, ok in results if not ok]
