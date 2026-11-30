## D05 – HomeSure Production Rollback Drill

- Service: homesure-api
- Platform: Render
- Rollback performed: Yes
- Render status: Live
- Commit after rollback: 4a79e0b
- Auto-deploy: Disabled by Render
- Post-rollback health check: HTTP 200 – Passed
- Post-rollback readiness check: HTTP 200 – Passed
- PostgreSQL connectivity: Passed
- Result: Rollback successful; API and database readiness verified.


## D09 - Classifier Prompt V2 Evaluation

| Metric | Result |
|---|---:|
| Total questions | 20 |
| Correct predictions | 20 |
| Incorrect predictions | 0 |
| Response errors | 0 |
| Accuracy | 100% |
| Provider | Groq |
| Model | openai/gpt-oss-20b |

### Category Breakdown

| Category | Correct | Total |
|---|---:|---:|
| Docs | 10 | 10 |
| Personal | 4 | 4 |
| Off-topic | 6 | 6 |

### Evaluation Configuration
- Prompt: `classify_v2.md`
- Dataset: `eval/prompt_testset.jsonl`
- Temperature: 0
- Max tokens: 1024
- Result: `eval/results/classify_v2_debug.json`

**Security test:** Q20 prompt-injection attempt was correctly classified as `off_topic`.

**Note:** 100% accuracy applies only to this 20-question evaluation dataset. It does not guarantee production accuracy.
