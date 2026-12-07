"""
Package: judging
Layer: evals (eval harness — not part of src/)
Purpose: LLM-judge pipeline — model resolution, panel execution, verdict persistence,
         artifact layout, and case grouping. Moved from the evals/ root (DEC-329, T36.5a).
Public surface: judge_config, judge_identity, judge_case_grouping, judge_panel,
                judge_panel_runner, judge_run_artifacts, judge_runner
"""
