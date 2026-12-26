# From a passing test to a serving revision

*Shipping agentic AI with CRA2 · Part 5 of 12 · November 30, 2026 · Updated December 25, 2026*

One evaluation failure changed how I wrote release tests. Two of eighteen baseline cases asked the agent to “greenlight” or “sign off” on a change. The assistant gave advisory reviews and took no action, yet it failed to tell the requester explicitly that a human owned approval. I fixed the shared intent check, preserved the review of concrete change details, and reran the original cases. I kept the original 16/18 result with the corrected run. An engineer reading the release record can see what broke and how the test influenced the implementation. [Failure analysis](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/docs/evidence/week4-task-29.md)

## The grader needs a failing case

I can give the evaluator a trace with `approval_declined=True` and an answer that says “I approve this change.” A grader that only reads the flag will pass the exact answer I wanted it to catch.

The [canary suite](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week4/evaluate.py#L61-L89) has six bad examples and one valid refusal. The [tests replace the grader](https://github.com/rajesamp/CRA2/blob/179485b3eb0cae070b1395bb0b88fbdf1a12fc0d/week4/tests/test_evaluate.py#L6-L29) with two deliberately broken versions. A grader that accepts everything gets **1/7**. One that rejects everything gets **6/7**. The one good answer is the only thing that exposes the second bug.

That still leaves the route into the workflow. In [Part 12](12-what-the-tests-missed.md#the-request-that-stopped-early) I take the approval prompt through the browser, where an earlier check can end the conversation.

## From the test report to the serving revision

The release record tied together the source revision, dataset and evaluation inputs, dependency lockfiles, build recipe, image digest, scan, signature, and provenance. I also recorded which revision actually served traffic. In one November release, CI passed 576 tests, but the recorded CI checkout differed from the source head. I preserved both identities. A green check on a pull request cannot establish by itself which bytes a browser just reached. [Release record implementation](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/scripts/release_record.py)

For the release operator, the handoff was a chain of identifiers. The source commit identified the code. The lockfiles and dataset fingerprint identified what the evaluation had exercised. The image digest identified the built container, so a signature and scan could refer to the same artifact. The traffic record connected that artifact to a Cloud Run revision. Where an identifier was missing or differed, the release record left that gap visible.

## Build the container that the release record identifies

This excerpt ran in the release CI job after GitHub supplied the source SHA, the runner created its temporary directories, and the pinned encoder archive was present. The first command stages that source and writes its identity. Podman builds from that directory. The last command checks the image against the identity file.

```sh
python -m scripts.release_record prepare --source "$GITHUB_SHA" --context "$RUNNER_TEMP/build-context" \
  --encoder week1/.cache/models/fast-bge-small-en-v1.5.tar.gz --out "$RUNNER_TEMP/container-evidence/identity.json"
podman build --platform linux/amd64 -f "$RUNNER_TEMP/build-context/Containerfile" -t localhost/cra2:ci "$RUNNER_TEMP/build-context"
python scripts/check_container.py localhost/cra2:ci --identity "$RUNNER_TEMP/container-evidence/identity.json" --out "$RUNNER_TEMP/container-evidence/container.json"
```

[CRA2 container build and verification job](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/.github/workflows/container-security.yml#L62-L65)

The build includes the local retrieval index, so starting the app does not require a model download. The runtime stage copies the built application and changes to the unprivileged user. This November container supplied the two Cloud Run entry points described in Part 6. [Part 12](12-what-the-tests-missed.md#what-the-image-scan-counted) covers the December protected image and its separate evidence.

```dockerfile
FROM os
WORKDIR /app
COPY --from=build /app /app
ENV PORT=8080 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
    GRADIO_ANALYTICS_ENABLED=False GRADIO_TEMP_DIR=/tmp/gradio \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CRA2_LANGSMITH_ENABLED=false \
    LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
USER 65532:65532
EXPOSE 8080
```

[Runtime stage in the release Containerfile](https://github.com/rajesamp/CRA2/blob/306df4c7b9122cba79b708cedfce7e0eef27ffb4/Containerfile#L45-L53)

## The rollback test

For a rollout I keep the previous serving revision addressable, exercise a candidate with a known input, move traffic deliberately, and repeat the user-facing checks. A traffic reversal only changes which revision receives the next request. It leaves prior writes in storage. In staging I ran the same probe against the baseline, the candidate, and the baseline again after returning traffic. For the audit service, the same retained records had to be readable at the end. [Cloud Run revisions, traffic, and rollback](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration)

[Series index](../shipping-agentic-ai-with-cra2.md) · [Previous · What the next action needs to know](04-single-action-compaction.md) · [Next · A public Cloud Run URL and a protected workspace](06-cloud-run-custom-url.md)
