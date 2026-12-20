"""Export only the public landing service, pin its build inputs and verify its files."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import urllib.request

from scripts.release_record import checkout, identity, require, write
from week2.release_info import ROOT, label_fields

ALPINE = "alpine-minirootfs-3.23.8-x86_64.tar.gz"
MIRROR = "https://dl-cdn.alpinelinux.org/alpine/v3.23/releases/x86_64/"
FILES = (
    "week2/__init__.py", "week2/landing.py", "week2/welcome.py",
    "week2/signin/index.html", "week2/signin/screen.css",
    "week2/tour/index.html", "week2/tour/tour.css", "week2/tour/tour.js",
    "week2/tour/build.js", "week2/tour/build.css", "week2/tour/signal.js",
)
RECIPE = "Containerfile.signin"
ENTRYPOINT = ["/app/week2/.venv/bin/python", "-m", "week2.landing"]


def committed(source, name):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", source + ":" + name])


def prepare(source, context, out):
    record = identity(ROOT, source, checkout(ROOT, source))
    require(not context.resolve().is_relative_to(ROOT.resolve()), "use an external build directory")
    context.mkdir(parents=True)
    for name in (*FILES, RECIPE, "week2/pyproject.toml", "week2/uv.lock"):
        path = context / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(committed(source, name))
    write(context / "week2/_release.json", label_fields(source, record["dataset"]))
    # The build checks the archive digest and Alpine release key fingerprint before extraction.
    for name in (ALPINE, ALPINE + ".asc", "ncopa.asc"):
        url = "https://alpinelinux.org/keys/ncopa.asc" if name == "ncopa.asc" else MIRROR + name
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(5_000_001)
        require(0 < len(data) <= 5_000_000, "unexpected build input size")
        (context / name).write_bytes(data)
    write(out, record)


def check_files(command, image, entrypoint, record):
    require(entrypoint == ENTRYPOINT, "public image must start only the sign-in service")
    probe = """from hashlib import sha256
from pathlib import Path
import json
root = Path("week2")
files = {str(p): sha256(p.read_bytes()).hexdigest() for p in root.rglob("*")
         if p.is_file() and ".venv" not in p.parts}
print(json.dumps([json.loads((root / "_release.json").read_text()), files]))
"""
    label, contents = json.loads(command(["run", "--rm", "--network", "none", "--entrypoint",
                                         ENTRYPOINT[0], image, "-c", probe]).stdout)
    source = record["source"]
    require(label == label_fields(source, record["dataset"]), "wrong public release label")
    contents.pop("week2/_release.json")
    expected = {name: sha256(committed(source, name)).hexdigest() for name in FILES}
    require(contents == expected, "public files differ from source or include unexpected files")
    return {"component": "public-signin", "release_label": label, "source_hashes": contents}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.source, args.context, args.out)
