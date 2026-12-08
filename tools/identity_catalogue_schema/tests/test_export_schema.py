"""Actual source/export/file controls, not a JVM/runtime authority validator."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = ROOT / "tools/identity_catalogue_schema/export_schema.py"
SPEC = ROOT / "contracts/private/identity-catalogue.openapi.yaml"
FIXTURES = ROOT / "verification/identity_catalogue/fixtures"
spec = importlib.util.spec_from_file_location("identity_schema_export", MODULE_PATH)
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def source_document():
    return yaml.load(SPEC.read_text(encoding="utf-8"), Loader=exporter.StrictLoader)


def export_modified(change):
    document = source_document()
    change(document)
    raw = yaml.safe_dump(document, sort_keys=False).encode("utf-8")
    return exporter.export_bundle(raw, digest(raw))


def exported():
    raw = SPEC.read_bytes()
    encoded = exporter.export_bundle(raw, digest(raw))
    return raw, encoded, json.loads(encoded)


def verify_changed_bundle(change):
    raw, _, bundle = exported()
    change(bundle)
    encoded = exporter.canonical_bytes(bundle)
    return exporter.verify_bundle_bytes(encoded, digest(raw), digest(encoded))


def validator(bundle, root):
    # This wrapper is for the existing Python verifier only. JVM resolves the
    # exact source pointer against definitions and must never fetch a schema.
    document = {
        "$schema": exporter.DIALECT,
        "components": {"schemas": bundle["definitions"]},
        "$ref": "#/components/schemas/" + bundle["documentRoots"][root],
    }
    return Draft202012Validator(document)


class IdentitySchemaExportTest(unittest.TestCase):
    def test_exact_source_graph_four_roots_limits_and_source_hash_are_preserved(self):
        raw, encoded, bundle = exported()
        source = source_document()
        self.assertEqual(set(bundle), exporter.ENVELOPE_KEYS)
        self.assertEqual(bundle["format"], "PRIVATE_IDENTITY_CATALOGUE_SCHEMA_BUNDLE")
        self.assertEqual(bundle["sourceSha256"], digest(raw))
        self.assertEqual(bundle["schemaDialect"], exporter.DIALECT)
        self.assertEqual(bundle["definitions"], source["components"]["schemas"])
        self.assertEqual(bundle["semanticRules"], source["x-semantic-rules"])
        self.assertEqual(bundle["parserLimits"], source["x-strict-parser-limits"])
        self.assertEqual(set(bundle["documentRoots"]),
                         {"manifest", "identityReservations", "aliasOwnership", "proofReferences"})
        self.assertNotIn("default", bundle["documentRoots"])
        self.assertEqual(exporter.verify_bundle_bytes(encoded, digest(raw), digest(encoded)), bundle)

    def test_canonical_encoding_is_deterministic_actual_bytes(self):
        raw, first, _ = exported()
        second = exporter.export_bundle(raw, digest(raw))
        self.assertEqual(first, second)
        self.assertEqual(first, exporter.canonical_bytes(json.loads(first)))
        self.assertTrue(first.endswith(b"\n"))
        self.assertFalse(first.endswith(b"\n\n"))

    def test_all_detached_fixture_shapes_validate_from_exported_definitions(self):
        _, _, bundle = exported()
        roots = {"manifest.json": "manifest",
                 "identity-reservations.json": "identityReservations",
                 "alias-ownership.json": "aliasOwnership"}
        for scenario in ("reserved", "collision"):
            for filename, root in roots.items():
                with self.subTest(scenario=scenario, root=root):
                    payload = json.loads((FIXTURES / scenario / filename).read_bytes())
                    validator(bundle, root).validate(payload)
        proof = json.loads((FIXTURES / "proof-references.json").read_bytes())
        validator(bundle, "proofReferences").validate(proof)
        self.assertTrue(list(validator(bundle, "manifest").iter_errors(proof)))

    def test_unique_claim_refs_fail_before_any_set_carrier_conversion(self):
        _, _, bundle = exported()
        payload = json.loads((FIXTURES / "reserved/alias-ownership.json").read_bytes())
        refs = payload["aliasOwnerships"][0]["owners"][0]["claimRefs"]
        refs.append(refs[0])
        errors = list(validator(bundle, "aliasOwnership").iter_errors(payload))
        self.assertTrue(any(error.validator == "uniqueItems" for error in errors))

    def test_unsupported_validating_keywords_and_integer_format_are_refused(self):
        changes = [
            lambda doc: doc["components"]["schemas"]["BooleanEvidence"].update(default=False),
            lambda doc: doc["components"]["schemas"]["CountEvidence"]["properties"]["value"].update(
                format="float"),
            lambda doc: doc["components"]["schemas"]["CountEvidence"]["properties"]["value"].update(
                minimum=False),
            lambda doc: doc["components"]["schemas"]["AliasOwner"]["properties"]["claimRefs"].update(
                uniqueItems="true"),
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                export_modified(change)
        with self.assertRaisesRegex(TypeError, "Schema graph keys must be strings"):
            exporter.require_plain_json({1: "not-a-schema-property"})
        with self.assertRaisesRegex(TypeError, "Only object schema nodes"):
            export_modified(lambda doc: doc["components"]["schemas"].update(BooleanEvidence=[]))

    def test_dialect_external_missing_and_recursive_references_are_refused(self):
        changes = [
            lambda b: b.update(schemaDialect="https://json-schema.org/draft-07/schema"),
            lambda b: b["definitions"]["AliasOwner"]["properties"]["provenance"]["items"].update(
                {"$ref": "https://schema.synthetic.invalid/remote"}),
            lambda b: b["definitions"]["AliasOwner"]["properties"]["provenance"]["items"].update(
                {"$ref": "#/components/schemas/Missing"}),
            lambda b: b["definitions"]["AliasOwner"]["properties"]["provenance"]["items"].update(
                {"$ref": "#/components/schemas/AliasOwner"}),
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_changed_bundle(change)

    def test_source_pin_and_actual_bundle_byte_tampering_are_refused(self):
        raw, encoded, _ = exported()
        with self.assertRaisesRegex(ValueError, "Actual source hash"):
            exporter.export_bundle(raw, "0" * 64)
        with self.assertRaisesRegex(ValueError, "Actual bundle hash"):
            exporter.verify_bundle_bytes(encoded + b" ", digest(raw), digest(encoded))
        with self.assertRaisesRegex(ValueError, "Bundle source hash"):
            verify_changed_bundle(lambda b: b.update(sourceSha256="0" * 64))

    def test_limit_closedness_root_and_annotation_tampering_are_refused(self):
        changes = [
            lambda b: b["parserLimits"].update(maxFileBytes=8388609),
            lambda b: b["definitions"]["CatalogueManifest"].update(additionalProperties=True),
            lambda b: b["documentRoots"].update(default="CatalogueManifest"),
            lambda b: b["definitions"]["AliasOwner"].update({"x-unknown-rule": "unsafe"}),
            lambda b: b["definitions"]["AliasOwner"].update({"x-semantic-rules": ["UNKNOWN-99"]}),
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_changed_bundle(change)

    def test_source_yaml_duplicate_alias_merge_and_invalid_utf8_are_refused(self):
        raw = SPEC.read_bytes()
        bad = [
            b'openapi: "3.1.0"\n' + raw,
            b"a: &alias []\nb: *alias\n",
            b"a: {<<: {x: 1}}\n",
            raw + b"\xff",
        ]
        for source in bad:
            with self.subTest(prefix=source[:20]), self.assertRaises((ValueError, yaml.YAMLError)):
                exporter.export_bundle(source, digest(source))

    def test_real_fresh_export_receipt_binds_written_bytes_and_refuses_overwrite(self):
        scratch = Path(os.environ["TMPDIR"])
        self.assertTrue(scratch.is_absolute())
        source_hash = digest(SPEC.read_bytes())
        with tempfile.TemporaryDirectory(prefix="identity-schema-export-", dir=scratch) as temporary:
            parent = Path(temporary)
            first = parent / "first"
            receipt = exporter.run_export(SPEC, first, source_hash)
            actual = (first / exporter.BUNDLE_NAME).read_bytes()
            recorded = json.loads((first / exporter.RECEIPT_NAME).read_bytes())
            self.assertEqual(recorded, receipt)
            self.assertEqual(recorded["sourceSha256"], source_hash)
            self.assertEqual(recorded["exporterSha256"], digest(MODULE_PATH.read_bytes()))
            self.assertEqual(recorded["dependencies"], {"PyYAML": "6.0.4", "jsonschema": "4.26.0"})
            self.assertEqual(recorded["bundle"]["bytes"], len(actual))
            self.assertEqual(recorded["bundle"]["sha256"], digest(actual))
            self.assertEqual(recorded["status"], "EXPORTED_NOT_AUTHORITY")
            second = parent / "second"
            exporter.run_export(SPEC, second, source_hash)
            self.assertEqual(actual, (second / exporter.BUNDLE_NAME).read_bytes())
            self.assertEqual((first / exporter.RECEIPT_NAME).read_bytes(),
                             (second / exporter.RECEIPT_NAME).read_bytes())
            with self.assertRaisesRegex(ValueError, "must be absent"):
                exporter.run_export(SPEC, first, source_hash)
            self.assertEqual(actual, (first / exporter.BUNDLE_NAME).read_bytes())

    def test_output_must_be_absolute_fresh_and_outside_repository_ancestors(self):
        with self.assertRaisesRegex(ValueError, "must be absolute"):
            exporter.prepare_output_root(Path("relative-output"))
        scratch = Path(os.environ["TMPDIR"])
        with tempfile.TemporaryDirectory(prefix="identity-schema-repository-", dir=scratch) as temporary:
            parent = Path(temporary)
            (parent / ".git").mkdir()
            output = parent / "refused"
            with self.assertRaisesRegex(ValueError, "outside every Git"):
                exporter.prepare_output_root(output)
            self.assertFalse(output.exists())
            malformed = source_document()
            malformed["components"]["schemas"]["BooleanEvidence"] = []
            source_bytes = yaml.safe_dump(malformed, sort_keys=False).encode("utf-8")
            bad_source = parent / "malformed-source.yaml"
            bad_source.write_bytes(source_bytes)
            error_output = io.StringIO()
            with contextlib.redirect_stderr(error_output):
                result = exporter.main([
                    "--source", str(bad_source),
                    "--expected-source-sha256", digest(source_bytes),
                    "--output-directory", str(output),
                ])
            self.assertEqual(result, 1)
            self.assertIn("Identity schema export refused: Only object schema nodes",
                          error_output.getvalue())
            self.assertFalse(output.exists())

    def test_duplicate_or_noncanonical_bundle_encoding_is_refused(self):
        raw, encoded, bundle = exported()
        duplicate = b'{"format":"DUPLICATE",' + encoded[1:]
        with self.assertRaisesRegex(ValueError, "Duplicate JSON"):
            exporter.verify_bundle_bytes(duplicate, digest(raw), digest(duplicate))
        noncanonical = (json.dumps(bundle, indent=2) + "\n").encode("utf-8")
        with self.assertRaisesRegex(ValueError, "not canonical"):
            exporter.verify_bundle_bytes(noncanonical, digest(raw), digest(noncanonical))

    def test_windows_reparse_attribute_ancestor_rejects_before_content_or_output_io(self):
        # Explicit OS-metadata model, not an actual cloud mount or reparse creation.
        ancestor = SPEC.parent

        def metadata(path):
            return SimpleNamespace(
                st_mode=stat.S_IFREG if path == SPEC else stat.S_IFDIR,
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT if path == ancestor else 0,
            )

        output = Path(os.environ["TMPDIR"]) / "identity-reparse-metadata-must-not-be-created"
        with (
            patch.object(Path, "is_symlink", return_value=False),
            patch.object(Path, "is_junction", return_value=False),
            patch.object(Path, "lstat", autospec=True, side_effect=metadata),
            patch.object(Path, "read_bytes", side_effect=AssertionError(
                "A reparse ancestor must reject before source-content reads")) as read,
            patch.object(Path, "mkdir", side_effect=AssertionError(
                "A reparse ancestor must reject before output creation")) as mkdir,
            patch.object(exporter, "exclusive_write", side_effect=AssertionError(
                "A reparse ancestor must reject before output writes")) as write,
        ):
            with self.assertRaisesRegex(ValueError, "reparse"):
                exporter.run_export(SPEC, output, "0" * 64)
            read.assert_not_called()
            mkdir.assert_not_called()
            write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
