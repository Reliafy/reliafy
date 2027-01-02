// What each kind of saved analysis is called, wherever one is listed (Strategy, its own page, a model's
// "Used in", Reports). The server's names for search: backend/services/global_search.py STRATEGY_LABELS.
export const ANALYSIS_KINDS = Object.freeze({
  optimal_replacement: "Optimal replacement",
  compare_two: "Two-model comparison",
  failure_finding: "Failure finding",
  demonstration_test: "Demonstration test",
  sequential_test: "Sequential test",
  comparison_test: "Comparison test plan",
  on_condition_interval: "Check interval (P-F)",
  failure_finding_interval: "Test interval",
  calendar_replacement: "Shutdown calendar",
  overhaul_replace: "Overhaul and replace",
  release_time: "Release time",
});
