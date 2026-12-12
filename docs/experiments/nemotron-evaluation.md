# Nemotron evaluation experiment

## Status and safety

This is an isolated evaluation harness. It does not change runtime code, production settings, schedules, secrets, or application permissions. It never submits applications. No vacancy data is downloaded automatically.

The benchmark deliberately evaluates only cases where `hard_gates_passed=true`. Geography, work authorization, work format, salary, role scope, seniority and other deterministic constraints must remain outside the model and cannot be overridden by its answer.

## Why this experiment

The current project already has deterministic ranking and ATS-style heuristics. The experiment asks a narrower question: after deterministic eligibility gates pass, can Nemotron improve the evidence-based assessment of profile-to-vacancy fit, especially on ambiguous cases, without increasing false positives?

## Dataset requirements

Prepare an anonymized JSONL file outside the repository. One JSON object per line:

```json
{
  "id": "case-001",
  "hard_gates_passed": true,
  "baseline_eligible": false,
  "gold_eligible": true,
  "resume_profile": {
    "target_level": "junior frontend",
    "verified_skills": ["React", "JavaScript", "TypeScript", "HTML", "CSS"],
    "verified_projects": ["React task manager with REST API and responsive layout"],
    "commercial_experience": "none"
  },
  "vacancy": {
    "title": "Junior React Developer",
    "description": "Build UI components in React and TypeScript...",
    "requirements": ["React", "JavaScript", "TypeScript"],
    "work_format": "remote"
  }
}
```

- `gold_eligible` must be labelled by a human before running the model.
- Include both positives and negatives, including borderline cases and examples rejected by the current ranker.
- Keep hard-gate failures in the dataset with `hard_gates_passed=false`; they are counted but never sent to the model.
- Do not include names, email addresses, phone numbers, addresses, account identifiers, private messages, or the full unredacted resume.
- Use only facts verified from the candidate's actual profile and project evidence.
- Do not use synthetic cases to claim real-world accuracy. Label synthetic fixtures as synthetic and report them separately.

A useful first batch is 50–100 manually labelled cases, with at least 20 positive and 20 negative examples. If the historical sample is smaller, report the sample size and avoid broad conclusions.

## Run

Dataset validation only (no network calls):

```bash
python experiments/nemotron_benchmark.py --input /path/to/anonymized.jsonl --dry-run
```

Live benchmark requires the user to provision a key locally; never commit it or put it in a dataset:

```bash
export NVIDIA_API_KEY="..."
python experiments/nemotron_benchmark.py --input /path/to/anonymized.jsonl
```

Optional overrides: `NVIDIA_BASE_URL` and `NVIDIA_MODEL`. Default endpoint is NVIDIA's OpenAI-compatible hosted API and default model is `nvidia/nemotron-3.5-lightning-30b-a3b`.

## Read the report

Compare baseline and Nemotron precision, recall, F1, false positives and false negatives. The harness treats `review` as not automatically eligible; review cases remain a separate manual queue. It also records latency and token usage when returned by the provider.

Do not deploy based on aggregate F1 alone. Inspect every false positive and false negative. Suggested acceptance gate for a trial:
- zero model overrides of deterministic hard gates (enforced by the harness);
- no increase in false positives versus baseline;
- recall improves on the labelled borderline subset;
- every accepted case has traceable matched evidence;
- acceptable latency and measured token cost.

## API notes

NVIDIA documents an OpenAI-compatible endpoint at `https://integrate.api.nvidia.com/v1/chat/completions`, using `NVIDIA_API_KEY` and model ID `nvidia/nemotron-3.5-lightning-30b-a3b`. Availability, quotas and commercial pricing must be checked in the account before repeated use. This experiment makes no assumptions about a permanently free production tier.

References:
- https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/apireference
- https://build.nvidia.com/nvidia/nemotron-3.5-lightning-30b-a3b/build
