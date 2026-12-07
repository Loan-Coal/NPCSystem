"""
Package: stats
Layer: evals (utility)
Purpose: Statistical primitives for the eval harness — chi-square, kappa, MDE,
         paired tests, rate stats, latency stats, and comparability. No eval-domain
         knowledge; callers hand data in and read pure statistics back.
Public surface: chi_square, comparability, kappa_stats, latency_stats, mde,
                paired_arms, paired_stats, rate_stats
"""
