# EXP-001: Browser Offline Mandarin Speech Feasibility

- **Hypothesis**: Browser WebSpeech/WASM can recognize single-syllable Mandarin tones offline under 300ms.
- **Conclusion**: Falsified (`INFEASIBLE`) for current target browser constraint; offline WASM model exceeds memory budget.
- **Isolation**: Self-contained experiment; not imported by `src/` and excluded from routine CI.
