# Model comparison

Scenes: 102 prompts captured from engine 65de6bb2.

Replay matches the engine: it sends exactly the captured requests.

**Reply quality is not scored**: no judge is certified yet. This page only covers what code can check.

| Model | Runs x scenes | Usable | Worst-best run | Usable in every run (95% interval) | Cut off | Invalid | Over 3 sentences | Typical / slow reply | Memory | Fits 4 GB |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen2.5:7b | 1 x 102 | 102/102 | 100%-100% | 102/102 (96%-100%) | 0 | 0 | 32 | 3.7 / 5.3 s | 5.4 GB | no |
| qwen3.5:4b | 1 x 102 | 102/102 | 100%-100% | 102/102 (96%-100%) | 0 | 0 | 1 | 5.5 / 6.0 s | 3.5 GB | yes |
| granite4.2:3b | 1 x 102 | 98/102 | 96%-96% | 98/102 (90%-98%) | 4 | 0 | 32 | 3.6 / 4.8 s | 3.3 GB | yes |
| ministral-3:3b | 1 x 102 | 99/102 | 97%-97% | 99/102 (92%-99%) | 3 | 0 | 79 | 3.6 / 4.5 s | 3.7 GB | yes |

- Usable: valid JSON with a reply the engine would accept.
- Slow reply: 95% of replies are at least this fast. Loading the model is left out.
- Memory: measured after the replies, while still loaded, GPU and CPU together; the highest of all runs.
- If the intervals of two models overlap, this page does not show which is better.
- Most repeated wording, qwen2.5:7b: "i cannot say for" in 7 of 14 replies by mira_innkeeper.
- Most repeated wording, qwen3.5:4b: "during the last war" in 7 of 10 replies by old_henryk.
- Most repeated wording, granite4.2:3b: "northern armies have crossed" in 10 of 15 replies by captain_sorn.
- Most repeated wording, ministral-3:3b: "the northern armies have" in 6 of 15 replies by captain_sorn.
