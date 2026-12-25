# SWE-bench Verified integration

This optional external benchmark generates standard SWE-bench predictions and
can invoke the official local grader. P0-E0 and subsequent algorithm phases use
the representative Mana-Agent suite for baseline acceptance. The optional
Verified panel uses the test split at revision
`c104f840cc67f8b6eec6f759ebc8b2693d585d4a`. See the [evaluation policy,
historical register and reporting commands](evals/p0-e0.md).

## Prerequisites and format smoke

Install Mana-Agent and the pinned grading dependencies in a trusted host
environment. Docker is needed for the live agent sandbox and local grading.

```sh
python -m pip install -e . datasets 'swebench==5.0.2'
python -m scripts.swe_bench.runner \
  --dataset-revision c104f840cc67f8b6eec6f759ebc8b2693d585d4a \
  --instance-ids astropy__astropy-12907 --skip-agent \
  --work-dir /tmp/mana-swe-format --output /tmp/mana-swe-format/predictions.jsonl
```

The format smoke prepares and validates the Git snapshot and writes an empty
prediction. It has no provider cost and no measured resolution rate. The runner
requires a new predictions file and keeps each run under a unique experiment ID.

## Prepare the offline image

Use a clean committed source tree for an official result. Set `MANA_EVAL_PYTHON_IMAGE`
to a reviewed Linux Python image digest. The image includes Python, Git, and
ripgrep. Use the same built image digest for matched trials.

```sh
git archive HEAD | docker build -f scripts/swe_bench/Dockerfile \
  --build-arg "PYTHON_IMAGE=$MANA_EVAL_PYTHON_IMAGE" \
  --build-arg "MANA_BUILD_COMMIT=$(git rev-parse HEAD)" \
  --tag mana-agent-p0-e0:local -
```

Set `MANA_SWE_BENCH_API_KEY` to a dedicated provider credential with an authorized
spend cap. Set `MANA_EVAL_PROVIDER` and `MANA_EVAL_MODEL` to the exact approved
provider and model. The relay supports OpenAI, OpenRouter, and NVIDIA compatible
inference and permits local function tools. Placeholders used in the guest carry
no provider authority. Use a concrete OpenRouter model and disable hosted
retrieval and account-default plugins in the dedicated provider profile.

## Run the panel

```sh
for trial in 1 2 3; do
  python -m scripts.swe_bench.runner \
    --dataset-revision c104f840cc67f8b6eec6f759ebc8b2693d585d4a \
    --panel-size 12 --trial "$trial" --timeout 600 \
    --provider "$MANA_EVAL_PROVIDER" --model "$MANA_EVAL_MODEL" \
    --docker-image mana-agent-p0-e0:local --grade \
    --work-dir /tmp/mana-swe-baseline --output "/tmp/mana-swe-baseline/predictions-$trial.jsonl"
done
mana-agent eval report /tmp/mana-swe-baseline/experiments --output /tmp/mana-swe-baseline/reports
```

Use `--instance-ids` or `--instance-ids-file` for a fixed alternative selection.
With no selection or panel option, the runner selects the entire split.
`--list-instance-ids` shows selection inputs without starting an agent. The
default wall time is 600 seconds. `--timeout 0` leaves the runner's wall timeout
unlimited. Use a new work root for a different cohort.

Replay a recorded live trial with a new output file.

```sh
python -m scripts.swe_bench.runner --replay-manifest /path/to/manifest.json \
  --work-dir /tmp/mana-swe-replay --output /tmp/mana-swe-replay/predictions.jsonl
```

The runner renders the issue from an allowlisted projection and drops benchmark
hints and grading fields. The agent sees a standalone Git checkout at the exact
base SHA. The offline container has a fresh runtime home, no mounted mirror or
grader directory, and no outbound network. The host relay pins provider and
model, excludes hosted retrieval and previous response IDs, and retains the
credential. The benchmark tool scope narrows existing registrations. Default
transactional approvals still apply.

The trusted harness receives the pinned dataset and the candidate patch after
the agent container exits. Predictions, logs and sanitized measurements are
tracked with relative artifact digests. The grader's original output is
retained under the experiment's `grader/` directory. Only the trusted host
needs those files. Review ambiguous and infrastructure errors before making a
score claim. Public datasets can have been seen during model training. This
setup measures runtime exposure and cannot establish training provenance.
