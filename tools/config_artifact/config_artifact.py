"""Build and independently verify immutable local configuration artifacts.

Only explicit pinned Git blobs are input. No cloud operations are performed.
"""

import argparse
import base64
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from jsonschema import Draft202012Validator, validators

from schema_export import DEFINITION, SCHEMA_PATH, export_schema


MAX_ARTIFACT_BYTES = 1_048_576
MAX_CONFIGURATION_BYTES = 524_288
MAX_NUMBER_CHARACTERS = 1_000
MAX_CONTAINER_DEPTH = 500
MAX_NAME_UTF16_UNITS = 50_000
COMMIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
DIGEST = re.compile(r"[0-9a-f]{64}\Z")
EXACT_VALIDATOR = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine(
        "integer", lambda checker, value: (isinstance(value, int) and not isinstance(value, bool))
        or (isinstance(value, Decimal) and value.is_finite() and value == value.to_integral_value()),
    ),
)


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("utf-8")


def parse_json(raw):
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value or len(key.encode("utf-16-le")) // 2 > MAX_NAME_UTF16_UNITS:
                raise ValueError("Duplicate or oversized JSON property")
            value[key] = item
        return value

    def reject_constant(value):
        raise ValueError("Non-finite JSON number")

    def number(token, convert):
        # Conservative lexical cap, including sign, '.', and exponent syntax;
        # Jackson's digit-count constraint can accept slightly longer literals.
        if len(token) > MAX_NUMBER_CHARACTERS:
            raise ValueError("Oversized JSON number")
        return convert(token)

    value = json.loads(raw.decode("utf-8"), parse_float=lambda token: number(token, Decimal),
                       parse_int=lambda token: number(token, int), parse_constant=reject_constant,
                       object_pairs_hook=unique_object)
    pending = [(value, 0)]
    while pending:
        item, parent_depth = pending.pop()
        if isinstance(item, (dict, list)):
            depth = parent_depth + 1
            if depth > MAX_CONTAINER_DEPTH:
                raise ValueError("Unsupported JSON container depth")
            pending.extend((child, depth) for child in (item.values() if isinstance(item, dict) else item))
        elif isinstance(item, str):
            item.encode("utf-8")  # Reject escaped lone surrogates, not Unicode scalar values.
    return value


def git_blob(repo, commit, path):
    if not COMMIT.fullmatch(commit):
        raise ValueError("A full Git commit is required")
    if not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9._/-]+", path) or any(
        segment in ("", ".", "..") for segment in path.split("/")
    ):
        raise ValueError("A portable Git blob path is required")
    git = ["git", "--no-replace-objects", "-C", str(repo)]
    actual = subprocess.check_output([*git, "rev-parse", "--verify", f"{commit}^{{commit}}"], stderr=subprocess.PIPE).decode().strip()
    if actual != commit:
        raise ValueError("The supplied object is not the exact commit")
    entry = subprocess.check_output([*git, "ls-tree", "-z", "--full-tree", commit, "--", path], stderr=subprocess.PIPE)
    records = entry.rstrip(b"\0").split(b"\0")
    if len(records) != 1 or not records[0]:
        raise ValueError("A single regular Git blob is required")
    metadata, selected_path = records[0].split(b"\t", 1)
    mode, kind, object_id = metadata.split()
    if mode not in (b"100644", b"100755") or kind != b"blob" or selected_path.decode("ascii") != path:
        raise ValueError("A regular Git blob is required")
    blob_id = object_id.decode("ascii")
    size = int(subprocess.check_output([*git, "cat-file", "-s", blob_id], stderr=subprocess.PIPE))
    if size > MAX_ARTIFACT_BYTES:
        raise ValueError("Git input exceeds the supported source size")
    return subprocess.check_output([*git, "cat-file", "blob", blob_id], stderr=subprocess.PIPE)


def require_envelope(envelope):
    def exact_object(value, fields):
        if not isinstance(value, dict) or set(value) != set(fields):
            raise ValueError("Unsupported artifact fields")

    exact_object(envelope, ("formatVersion", "source", "schema", "configurationBase64"))
    version = envelope["formatVersion"]
    if isinstance(version, bool) or not isinstance(version, (int, Decimal)) or version != 1:
        raise ValueError("Unsupported artifact format")
    exact_object(envelope["source"], ("commit", "path", "sha256"))
    exact_object(envelope["schema"], ("commit", "path", "definition", "sha256"))
    for provenance in (envelope["source"], envelope["schema"]):
        if not isinstance(provenance["commit"], str) or not COMMIT.fullmatch(provenance["commit"]):
            raise ValueError("Unsupported Git provenance")
        if not isinstance(provenance["sha256"], str) or not DIGEST.fullmatch(provenance["sha256"]):
            raise ValueError("Unsupported source digest")
    if not isinstance(envelope["configurationBase64"], str):
        raise ValueError("Unsupported configuration encoding")


def validate_configuration(raw, schema):
    if len(raw) > MAX_CONFIGURATION_BYTES:
        raise ValueError("Configuration is too large")
    configuration = parse_json(raw)
    if not isinstance(configuration, dict):
        raise ValueError("Configuration must be an object")
    version = configuration.get("schemaVersion")
    if isinstance(version, bool) or not isinstance(version, (int, Decimal)) or version != 1:
        raise ValueError("Unsupported runtime schema version")
    revision = configuration.get("revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", revision):
        # JSON Schema's terminal '$' also permits a position before a final LF;
        # the existing JVM compatibility guard requires a whole-string match.
        raise ValueError("Unsupported runtime revision")
    public = dict(configuration)
    cadence = public.pop("pollAfterSeconds", 300)
    if isinstance(cadence, bool) or not isinstance(cadence, (int, Decimal)) or not 30 <= cadence <= 300 or int(cadence) != cadence:
        raise ValueError("Unsupported polling interval")
    document = json.loads(schema)
    Draft202012Validator.check_schema(document)
    EXACT_VALIDATOR(document).validate(public)


def build(args):
    raw = git_blob(args.config_repo, args.config_commit, args.config_path)
    schema = export_schema(lambda path: git_blob(args.schema_repo, args.schema_commit, path))
    validate_configuration(raw, schema)
    envelope = {
        "formatVersion": 1,
        "source": {"commit": args.config_commit, "path": args.config_path, "sha256": sha256(raw)},
        "schema": {"commit": args.schema_commit, "path": SCHEMA_PATH, "definition": DEFINITION, "sha256": sha256(schema)},
        "configurationBase64": base64.b64encode(raw).decode("ascii"),
    }
    encoded = encode(envelope)
    if len(encoded) > MAX_ARTIFACT_BYTES:
        raise ValueError("Artifact is too large")
    target = Path(args.output_dir).resolve() / (sha256(encoded) + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target.open("xb") as output:
            output.write(encoded)
    except FileExistsError:
        if target.read_bytes() != encoded:
            raise ValueError("Immutable target already exists with different bytes") from None
    return result(target, encoded, envelope)


def result(path, encoded, envelope):
    return {"artifact": str(Path(path).resolve()), "sha256": sha256(encoded), "schemaSha256": envelope["schema"]["sha256"],
            "source": envelope["source"], "schema": envelope["schema"]}


def verify(args):
    if not DIGEST.fullmatch(args.expected_sha256) or not DIGEST.fullmatch(args.expected_schema_sha256):
        raise ValueError("External SHA-256 expectations are required")
    with Path(args.artifact).open("rb") as source:
        encoded = source.read(MAX_ARTIFACT_BYTES + 1)
    if len(encoded) > MAX_ARTIFACT_BYTES or sha256(encoded) != args.expected_sha256:
        raise ValueError("Artifact digest mismatch or unsupported size")
    envelope = parse_json(encoded)
    require_envelope(envelope)
    raw = base64.b64decode(envelope["configurationBase64"], validate=True)
    if base64.b64encode(raw).decode("ascii") != envelope["configurationBase64"]:
        raise ValueError("Noncanonical configuration encoding")
    provenance = envelope["source"]
    if sha256(raw) != provenance["sha256"] or raw != git_blob(args.config_repo, provenance["commit"], provenance["path"]):
        raise ValueError("Configuration provenance mismatch")
    binding = envelope["schema"]
    if binding["path"] != SCHEMA_PATH or binding["definition"] != DEFINITION:
        raise ValueError("Unsupported schema identity")
    schema = export_schema(lambda path: git_blob(args.schema_repo, binding["commit"], path))
    if sha256(schema) != binding["sha256"] or sha256(schema) != args.expected_schema_sha256:
        raise ValueError("Schema digest mismatch")
    validate_configuration(raw, schema)
    return result(args.artifact, encoded, envelope)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    builder = commands.add_parser("build", help="Build from pinned configuration and contract Git blobs")
    for name in ("config-repo", "config-commit", "config-path", "schema-repo", "schema-commit", "output-dir"):
        builder.add_argument("--" + name, required=True)
    verifier = commands.add_parser("verify", help="Verify exact bytes, Git provenance and formal schema")
    for name in ("artifact", "expected-sha256", "expected-schema-sha256", "config-repo", "schema-repo"):
        verifier.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        value = build(args) if args.command == "build" else verify(args)
    except Exception:
        # Avoid publishing raw policy, paths, Git diagnostics or validation values.
        print(json.dumps({"error": "CONFIGURATION_ARTIFACT_REJECTED"}))
        return 1
    print(json.dumps(value, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
