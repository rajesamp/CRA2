"""The workspace requires two distinct signed Red Hat inputs and their log entries."""
from pathlib import Path

import pytest

from scripts import verify_workspace_bases as bases

RECIPE = Path(__file__).resolve().parents[2] / "Containerfile"


def test_workspace_base_pins_match_reviewed_inputs():
    recipe = RECIPE.read_bytes()
    bases.validate_recipe(recipe)
    for name, digest in bases.KEY_HASHES.items():
        bases.check_pin(bases.KEYS / name, digest)
    for changed in (
        recipe.replace(bases.IMAGES["runtime"].encode(), bases.IMAGES["builder"].encode()),
        recipe + b"FROM example.invalid/other:latest\n",
        recipe.replace(b"COPY --from=uv ", b"COPY --from=example.invalid/tool "),
    ):
        with pytest.raises(ValueError):
            bases.validate_recipe(changed)


def test_signed_tag_digest_and_log_entry_must_belong_to_one_signature():
    def signature(role, digest, log):
        return {
            "critical": {
                "type": "cosign container image signature",
                "identity": {"docker-reference": f"registry.access.redhat.com/hi/python:3.13-{role}"},
                "image": {"docker-manifest-digest": digest},
            },
            "optional": {"Bundle": {
                "SignedEntryTimestamp": "fixture",
                "Payload": {"body": "fixture", "logID": log, "integratedTime": 1, "logIndex": 0},
            }},
        }

    runtime = bases.IMAGES["runtime"]
    valid = signature("runtime", runtime, bases.LOG_ID)
    bases.validate_signature([valid], "runtime")
    wrong_tag = signature("builder", runtime, bases.LOG_ID)
    wrong_image = signature("runtime", bases.IMAGES["builder"], bases.LOG_ID)
    wrong_log = signature("runtime", runtime, "0" * 64)
    with pytest.raises(ValueError):
        bases.validate_signature([wrong_tag, wrong_image, wrong_log], "runtime")
    with pytest.raises(ValueError):
        bases.validate_signature([valid], "builder")
