"""Verify the reviewed workspace recipe and Red Hat's two signed amd64 inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import tempfile


UV = "ghcr.io/astral-sh/uv:0.12.16@sha256:6ac5600728c2219355bfd63b3d5e127e42d5ed27b7448b950d8a3573189fa250"
REGISTRY = "registry.access.redhat.com/hi/python"
IMAGES = {
    "builder": "sha256:415adab3a452a43278acad932751c0517c1058a4c082f14611e23913d1a0280b",
    "runtime": "sha256:bcf00c13135dc5703ca3c3ed56b4d832ba77c50d7aed94037d9ccb55bd67244d",
}
# A byte pin covers parser directives, continuations, external COPY and RUN mounts.
# Review the complete recipe before updating this digest.
RECIPE_SHA256 = "10ac1b96f53c42507ae450794a2d8b85b0e5e681b285a5c26fe64e393f1fe442"
KEYS = Path(__file__).resolve().with_name("keys")
KEY_HASHES = {
    "redhat-release3.pub": "2d43fc0ec7f773a75b5d4ae70c1c0b93c6ddc4a8f2ef9fd81b2589076032e80c",
    "redhat-rekor.pem": "f3f6d71a0eab2bf262eaf233decbd0c4abe37a9a976ca63bc2dbed64db0e29c5",
}
LOG_ID = "ca942090268a346a8664aa2963df280e7e01d7e3229aa8d523c8eeebb47a0e3b"
# v3.1.4 amd64 binaries installed by install_supply_chain_tools.py.
COSIGN_SHA256 = {
    "Linux": "424e2c97d0b45fd7a6b608a87f090f35633f4c23ece5f092d48bba11aaf4bbfa",
    "Darwin": "9d1e4abe2b6be279ed0d2ff706fde1ccd738747c834e3e6d44039c238867334f",
}


def validate_recipe(recipe: bytes) -> None:
    expected = [
        f"FROM {UV} AS uv",
        f"FROM {REGISTRY}@{IMAGES['builder']} AS build",
        f"FROM {REGISTRY}@{IMAGES['runtime']} AS runtime",
    ]
    stages = [line for line in recipe.decode().splitlines() if re.match(r"^\s*from\b", line, re.I)]
    if stages != expected or hashlib.sha256(recipe).hexdigest() != RECIPE_SHA256:
        raise ValueError("Containerfile differs from the reviewed three-stage recipe")


def check_pin(path: Path, sha256: str) -> None:
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != sha256:
            raise ValueError(f"SHA-256 mismatch for {path.name}")


def validate_signature(signatures: list, role: str) -> None:
    expected = {
        "type": "cosign container image signature",
        "identity": {"docker-reference": f"{REGISTRY}:3.13-{role}"},
        "image": {"docker-manifest-digest": IMAGES[role]},
    }
    # Each digest is published under several tags. Require the reviewed signed tag
    # and its own verified Red Hat Rekor bundle in the same Cosign result.
    for signature in signatures:
        if signature["critical"] == expected:
            bundle = signature["optional"]["Bundle"]
            payload = bundle["Payload"]
            if (payload["logID"] == LOG_ID and bundle["SignedEntryTimestamp"]
                    and payload["body"] and payload["integratedTime"] > 0 and payload["logIndex"] >= 0):
                return
    raise ValueError(f"Missing signed Red Hat {role} identity, digest or Rekor entry")


def verify(recipe: Path, tools: Path, out: Path) -> dict:
    validate_recipe(recipe.read_bytes())
    for name, sha256 in KEY_HASHES.items():
        check_pin(KEYS / name, sha256)
    cosign = (tools / "cosign").resolve()
    binary_sha256 = COSIGN_SHA256[platform.system()]
    check_pin(cosign, binary_sha256)
    with tempfile.TemporaryDirectory(prefix="cra2-base-check-") as home:
        # Use anonymous registry access and no inherited cosign configuration.
        env = {"HOME": home, "DOCKER_CONFIG": home,
               "SIGSTORE_REKOR_PUBLIC_KEY": str(KEYS / "redhat-rekor.pem")}
        for role, digest in IMAGES.items():
            # Red Hat publishes per-tag signatures with embedded signed entry
            # timestamps. The original bundle format retains Cosign's log checks.
            result = subprocess.run([
                str(cosign), "verify", "--new-bundle-format=false", "--output=json",
                "--key", str(KEYS / "redhat-release3.pub"), f"{REGISTRY}@{digest}",
            ], env=env, cwd=home, stdout=subprocess.PIPE, check=True, timeout=180)
            validate_signature(json.loads(result.stdout), role)
            (out / f"redhat-{role}-signature.json").write_bytes(result.stdout)
    return {
        "status": "passed", "recipe_sha256": RECIPE_SHA256,
        "uv_digest_pin": UV, "cosign_sha256": binary_sha256, "key_sha256": KEY_HASHES,
        "verified_rekor_log_id": LOG_ID,
        "verified_images": {role: f"{REGISTRY}@{digest}" for role, digest in IMAGES.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recipe", type=Path, default=Path("Containerfile"))
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = args.out / "workspace-bases.json"
    report.write_text('{"status":"failed"}\n')
    evidence = verify(args.recipe, args.tools, args.out)
    report.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()
