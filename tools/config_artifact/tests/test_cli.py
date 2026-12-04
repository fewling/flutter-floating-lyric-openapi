"""Public CLI integration tests using actual pinned Git objects and files."""

import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "config_artifact.py"
REPO = TOOL.parents[2]
VALID = b'{"schemaVersion":1,"revision":"synthetic-test-v1","featureFlag":{"isAiTranslatorEnabled":false,"aiTranslatorProviders":[]}}\n'


class CliTest(unittest.TestCase):
    def setUp(self):
        scratch = TOOL.parent / ".test-tmp"
        scratch.mkdir(exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="cli-", dir=scratch)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = self.root / "config"
        self.schema = self.root / "schema"
        for repo in (self.config, self.schema):
            repo.mkdir()
            self.git(repo, "init", "--quiet")
            self.git(repo, "config", "user.name", "Synthetic test")
            self.git(repo, "config", "user.email", "synthetic@example.invalid")
        (self.config / "config.json").write_bytes(VALID)
        self.config_commit = self.commit(self.config)
        for name in ("runtime_config", "feature_flag", "force_update_config", "version_gate"):
            path = f"dtos/{name}.yaml"
            blob = subprocess.check_output(["git", "-C", str(REPO), "show", f"HEAD:{path}"])
            target = self.schema / path
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(blob)
        self.schema_commit = self.commit(self.schema)

    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.PIPE).decode().strip()

    def commit(self, repo):
        self.git(repo, "add", ".")
        self.git(repo, "commit", "--quiet", "-m", "Synthetic fixture")
        return self.git(repo, "rev-parse", "HEAD")

    def cli(self, *args, success=True):
        result = subprocess.run([sys.executable, str(TOOL), *map(str, args)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 1, result.stdout + result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual(result.stderr, "")
        return output

    def build(self, success=True, **changes):
        options = {"config-repo": self.config, "config-commit": self.config_commit, "config-path": "config.json",
                   "schema-repo": self.schema, "schema-commit": self.schema_commit, "output-dir": self.root / "out"}
        options.update(changes)
        return self.cli("build", *(part for k, v in options.items() for part in (f"--{k}", v)), success=success)

    def verify(self, built, success=True, **changes):
        options = {"artifact": built["artifact"], "expected-sha256": built["sha256"],
                   "expected-schema-sha256": built["schemaSha256"], "config-repo": self.config, "schema-repo": self.schema}
        options.update(changes)
        return self.cli("verify", *(part for k, v in options.items() for part in (f"--{k}", v)), success=success)

    def source(self, raw):
        (self.config / "config.json").write_bytes(raw)
        self.config_commit = self.commit(self.config)

    def mutated(self, built, mutate):
        envelope = json.loads(Path(built["artifact"]).read_bytes())
        mutate(envelope)
        raw = (json.dumps(envelope, sort_keys=True, separators=(",", ":")) + "\n").encode()
        path = self.root / "altered.json"
        path.write_bytes(raw)
        return dict(built, artifact=str(path), sha256=hashlib.sha256(raw).hexdigest())

    def test_pinned_git_build_is_deterministic_and_independently_verifiable(self):
        built = self.build()
        artifact = Path(built["artifact"])
        original = artifact.read_bytes()
        self.assertEqual(artifact.name, hashlib.sha256(original).hexdigest() + ".json")
        envelope = json.loads(original)
        self.assertEqual(base64.b64decode(envelope["configurationBase64"]), VALID)
        self.assertEqual(envelope["source"]["commit"], self.config_commit)
        (self.config / "config.json").write_text("dirty worktree, not a release", encoding="utf-8")
        rebuilt = self.build()
        self.assertEqual(rebuilt["sha256"], built["sha256"])
        self.assertEqual(artifact.read_bytes(), original)
        self.assertEqual(self.verify(built)["sha256"], built["sha256"])

    def test_exact_numbers_reject_fractions_without_rounding_and_recover(self):
        self.source(VALID.replace(b'{', b'{"pollAfterSeconds":60.0000000000000000000000001,', 1))
        self.build(success=False)
        for equivalent in (b"1.0", b"1e0"):
            self.source(VALID.replace(b'"schemaVersion":1', b'"schemaVersion":' + equivalent))
            self.verify(self.build())
        self.source(VALID.replace(b'"schemaVersion":1', b'"schemaVersion":1.0000000000000000000000001'))
        self.build(success=False)
        self.source(VALID.replace(b'{', b'{"pollAfterSeconds":6e1,', 1))
        self.verify(self.build())

    def test_ambiguous_or_nonfinite_json_is_not_a_release(self):
        for invalid in (
            VALID.replace(b'"schemaVersion":1', b'"schemaVersion":2,"schemaVersion":1'),
            VALID.replace(b'{', b'{"unknown":NaN,', 1),
            VALID.replace(b'{', b'{"unknown":Infinity,', 1),
            VALID.replace(b'{', b'{"unknown":-Infinity,', 1),
            VALID + b'{}',
        ):
            with self.subTest(invalid=invalid):
                self.source(invalid)
                self.build(success=False)
        self.source(VALID)
        self.verify(self.build())

    def test_runtime_revision_must_be_a_full_match_not_a_pattern_prefix(self):
        self.source(VALID.replace(b'synthetic-test-v1', b'synthetic-test-v1\\n'))
        self.build(success=False)
        self.source(VALID)
        self.verify(self.build())

    def test_correct_outer_hash_does_not_bypass_strict_envelope_or_bindings(self):
        built = self.build()
        alterations = (
            lambda value: value.update(unrecognized=True),
            lambda value: value.update(formatVersion=True),
            lambda value: value.update(formatVersion=1.5),
            lambda value: value["source"].update(unrecognized=True),
            lambda value: value["schema"].update(unrecognized=True),
            lambda value: value["source"].update(commit="HEAD"),
            lambda value: value["source"].update(path="../config.json"),
            lambda value: value["schema"].update(definition="OtherDTO"),
            lambda value: value["schema"].update(sha256="0" * 64),
            lambda value: value["source"].update(sha256="0" * 64),
            lambda value: value.update(configurationBase64=base64.b64encode(VALID + b" ").decode()),
        )
        for mutation in alterations:
            with self.subTest(mutation=mutation):
                self.verify(self.mutated(built, mutation), success=False)
        self.verify(built, success=False, **{"expected-sha256": "0" * 64})
        self.verify(built, success=False, **{"expected-schema-sha256": "0" * 64})
        self.verify(built)

    def test_export_preserves_validation_siblings_of_local_refs(self):
        path = self.schema / "dtos/runtime_config.yaml"
        original = path.read_text(encoding="utf-8")
        needle = '      $ref: "./feature_flag.yaml#/FeatureFlag"'
        self.assertIn(needle, original)
        path.write_text(original.replace(needle, needle + "\n      maxProperties: 0"), encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.build(success=False)
        path.write_text(original, encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.verify(self.build())

    def test_ref_annotations_remain_visible_to_unevaluated_properties_and_existing_allof(self):
        path = self.schema / "dtos/runtime_config.yaml"
        original = path.read_text(encoding="utf-8")
        needle = '      $ref: "./feature_flag.yaml#/FeatureFlag"'
        self.assertIn(needle, original)
        siblings = "\n".join((
            needle,
            "      unevaluatedProperties: false",
            "      allOf:",
            "        - properties:",
            "            isAiTranslatorEnabled:",
            "              const: false",
        ))
        path.write_text(original.replace(needle, siblings), encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.verify(self.build())
        self.source(VALID.replace(b'"aiTranslatorProviders":[]', b'"aiTranslatorProviders":[],"unknown":false'))
        self.build(success=False)
        self.source(VALID.replace(b'"isAiTranslatorEnabled":false', b'"isAiTranslatorEnabled":true'))
        self.build(success=False)
        self.source(VALID)
        self.verify(self.build())

    def test_duplicate_yaml_and_incompatible_dialects_are_not_silently_exported(self):
        path = self.schema / "dtos/runtime_config.yaml"
        original = path.read_text(encoding="utf-8")
        needle = "RuntimeConfigResponseDTO:\n  type: object"
        self.assertIn(needle, original)
        for replacement in (
            "RuntimeConfigResponseDTO:\n  type: string\n  type: object",
            'RuntimeConfigResponseDTO:\n  $schema: "http://json-schema.org/draft-07/schema#"\n  type: object',
            'RuntimeConfigResponseDTO:\n  $id: "https://example.invalid/unavailable"\n  type: object',
            "RuntimeConfigResponseDTO:\n  nullable: true\n  type: object",
        ):
            with self.subTest(replacement=replacement):
                path.write_text(original.replace(needle, replacement), encoding="utf-8")
                self.schema_commit = self.commit(self.schema)
                self.build(success=False)
        path.write_text(original, encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.verify(self.build())

    def test_only_regular_git_blobs_at_literal_full_commits_are_inputs(self):
        for commit in ("HEAD", self.config_commit[:12], self.git(self.config, "rev-parse", "HEAD^{tree}")):
            with self.subTest(commit=commit):
                self.build(success=False, **{"config-commit": commit})
        for path in ("../config.json", "/config.json", "config.json/", "./config.json", "missing.json"):
            with self.subTest(path=path):
                self.build(success=False, **{"config-path": path})
        blob = self.git(self.config, "hash-object", "-w", "config.json")
        self.git(self.config, "update-index", "--add", "--cacheinfo", f"120000,{blob},config.json")
        self.git(self.config, "commit", "--quiet", "-m", "Synthetic symbolic-link mode")
        self.config_commit = self.git(self.config, "rev-parse", "HEAD")
        self.build(success=False)
        self.git(self.config, "update-index", "--cacheinfo", f"100644,{blob},config.json")
        self.git(self.config, "commit", "--quiet", "-m", "Restore regular blob")
        self.config_commit = self.git(self.config, "rev-parse", "HEAD")
        self.verify(self.build())

    def test_bad_local_remote_or_recursive_refs_reject_then_valid_schema_recovers(self):
        path = self.schema / "dtos/runtime_config.yaml"
        original = path.read_text(encoding="utf-8")
        needle = './feature_flag.yaml#/FeatureFlag'
        for reference in (
            'https://example.invalid/schema.json#/FeatureFlag',
            '../../outside.yaml#/FeatureFlag',
            './missing.yaml#/FeatureFlag',
            './feature_flag.yaml#/Missing',
            './feature_flag.yaml#FeatureFlag',
            '#/RuntimeConfigResponseDTO',
            './feature_flag.yaml',
        ):
            with self.subTest(reference=reference):
                path.write_text(original.replace(needle, reference), encoding="utf-8")
                self.schema_commit = self.commit(self.schema)
                self.build(success=False)
        path.write_text(original, encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.verify(self.build())

    def test_immutable_output_never_overwrites_and_repair_can_be_reused(self):
        built = self.build()
        target = Path(built["artifact"])
        original = target.read_bytes()
        target.write_bytes(b"previous partial or corrupt publication")
        self.build(success=False)
        self.assertEqual(target.read_bytes(), b"previous partial or corrupt publication")
        self.verify(built, success=False)
        target.write_bytes(original)
        self.assertEqual(self.build()["sha256"], built["sha256"])
        self.verify(built)

    def test_instance_schema_and_metadata_errors_never_publish_success_defaults(self):
        invalids = (
            b'{}', b'null',
            VALID.replace(b'"schemaVersion":1', b'"schemaVersion":2'),
            VALID.replace(b'"schemaVersion":1', b'"schemaVersion":true'),
            VALID.replace(b'"isAiTranslatorEnabled":false', b'"isAiTranslatorEnabled":"false"'),
            VALID.replace(b'{', b'{"forceUpdateConfig":null,', 1),
            VALID.replace(b'{', b'{"pollAfterSeconds":29,', 1),
            VALID.replace(b'{', b'{"pollAfterSeconds":301,', 1),
            VALID.replace(b'{', b'{"pollAfterSeconds":"60",', 1),
            VALID.replace(b'{', b'{"pollAfterSeconds":true,', 1),
            VALID.replace(b'{', b'{"pollAfterSeconds":null,', 1),
        )
        for raw in invalids:
            with self.subTest(raw=raw):
                self.source(raw)
                self.build(success=False)
        self.assertFalse((self.root / "out").exists())
        self.source(VALID.replace(b'{', b'{"futureField":{"allow":false},"pollAfterSeconds":30,', 1))
        self.verify(self.build())

    def test_size_caps_are_checked_before_parsing_and_recovery_is_allowed(self):
        built = self.build()
        oversized = self.root / "oversized.json"
        oversized.write_bytes(b" " * 1_048_577)
        self.verify(dict(built, artifact=str(oversized), sha256=hashlib.sha256(oversized.read_bytes()).hexdigest()), success=False)
        self.source(VALID.rstrip() + b" " * 524_288)
        self.build(success=False)
        self.source(VALID)
        self.verify(self.build())

    def test_formal_future_schema_does_not_silently_upgrade_runtime_version(self):
        path = self.schema / "dtos/runtime_config.yaml"
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace("maximum: 1", "maximum: 2"), encoding="utf-8")
        self.schema_commit = self.commit(self.schema)
        self.source(VALID.replace(b'"schemaVersion":1', b'"schemaVersion":2'))
        self.build(success=False)
        self.source(VALID)
        self.verify(self.build())

    def test_runtime_parser_limits_include_unknown_fields_and_unicode_names(self):
        invalids = (
            VALID.replace(b'"schemaVersion":1', b'"schemaVersion":1.' + b'0' * 1500),
            VALID.replace(b'{', b'{"nested":' + b'[' * 500 + b'0' + b']' * 500 + b',', 1),
            VALID.replace(b'{', ('{"' + '\U0001f642' * 25001 + '":false,').encode("utf-8"), 1),
            VALID.replace(b'{', b'{"unknown":"\\ud800",', 1),
        )
        for raw in invalids:
            with self.subTest(prefix=raw[:80]):
                self.source(raw)
                self.build(success=False)
        # Deliberately conservative token length: include '.', sign and exponent
        # characters, rather than depending on Jackson's internal digit counting.
        self.source(VALID.replace(b'"schemaVersion":1', b'"schemaVersion":1.' + b'0' * 998))
        self.verify(self.build())
        self.source(VALID.replace(b'{', b'{"nested":' + b'[' * 499 + b'0' + b']' * 499 + b',', 1))
        self.verify(self.build())


if __name__ == "__main__":
    unittest.main()
