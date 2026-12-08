"""Private identity source/shape checks; backend parser/semantics/authority are separate.

These tests are authored controls, not executed evidence. They do not make
generated carriers into validators or synthesize configured-issuer acceptance.
Uses the repository's existing PyYAML/jsonschema verification dependencies.
"""

import copy
import hashlib
import json
import unittest
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "contracts/private/identity-catalogue.openapi.yaml"
FIXTURES = ROOT / "verification/identity_catalogue/fixtures"
EXPECTED_MODELS = {
    "CatalogueManifest",
    "CatalogueSource",
    "CatalogueCustody",
    "AliasPolicyReference",
    "WriterCoverage",
    "CatalogueCoverage",
    "ManifestFile",
    "CohortCount",
    "EntityStateCount",
    "EvidenceProvenance",
    "BooleanEvidence",
    "TextEvidence",
    "TimestampEvidence",
    "CountEvidence",
    "IdentityReservationFile",
    "IdentityReservation",
    "ProviderSetEvidence",
    "ProviderIdentity",
    "AliasSetEvidence",
    "AliasClaim",
    "RecoveryChannelSetEvidence",
    "RecoveryChannel",
    "MigrationEvidence",
    "CohortAssessment",
    "AliasOwnershipFile",
    "AliasOwnership",
    "AliasOwner",
    "ProofReferenceFile",
    "ProofReference",
    "ProofConsumptionEvidence",
    "IssuerTarget",
}
DOCUMENT_SCHEMAS = {
    "manifest.json": "CatalogueManifest",
    "identity-reservations.json": "IdentityReservationFile",
    "alias-ownership.json": "AliasOwnershipFile",
}


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def fixture(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)


def source():
    return yaml.safe_load(SPEC.read_text(encoding="utf-8"))


def expand(value, document):
    if isinstance(value, list):
        return [expand(item, document) for item in value]
    if not isinstance(value, dict):
        return value
    if "$ref" in value:
        reference = value["$ref"]
        if not reference.startswith("#/components/schemas/"):
            raise ValueError("Only local schema references are allowed")
        target = document
        for part in reference[2:].split("/"):
            target = target[part]
        return expand(target, document)
    return {key: expand(item, document) for key, item in value.items()}


def validator(name):
    schema = expand(source()["components"]["schemas"][name], source())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def apply_operations(document, operations):
    result = copy.deepcopy(document)
    for operation in operations:
        parts = [part.replace("~1", "/").replace("~0", "~")
                 for part in operation["path"].removeprefix("/").split("/")]
        parent = result
        for part in parts[:-1]:
            parent = parent[int(part)] if isinstance(parent, list) else parent[part]
        key = int(parts[-1]) if isinstance(parent, list) else parts[-1]
        if operation["op"] == "remove":
            del parent[key]
        elif operation["op"] in {"add", "replace"}:
            parent[key] = copy.deepcopy(operation["value"])
        else:
            raise ValueError("Unsupported authored fixture operation")
    return result


def reconcile_fixture_migration_counts(manifest, identities):
    """Recompute from records; ALL is not a seventh disjoint bucket."""
    buckets = {
        "NOT_MIGRATED": 0,
        "PROOF_VERIFIED_LINK_PENDING": 0,
        "TARGET_CREATED_LINK_PENDING": 0,
        "LINK_ACTIVE": 0,
        "BLOCKED": 0,
        "UNKNOWN": 0,
    }
    for identity in identities:
        migration = identity["migration"]
        state = migration["value"] if migration["status"] == "KNOWN" else "UNKNOWN"
        buckets[state] += 1
    expected = {"ALL": len(identities), **buckets}
    entries = manifest["coverage"]["entityStateCounts"]
    actual = {entry["state"]: entry["count"]["value"] for entry in entries
              if entry["count"]["status"] == "KNOWN"}
    if len(entries) != 7 or len(actual) != 7 or actual != expected:
        raise ValueError("Migration state aggregate mismatch")
    if sum(actual[state] for state in buckets) != actual["ALL"]:
        raise ValueError("Migration state aggregate mismatch")


class IdentityCatalogueContractTest(unittest.TestCase):
    def test_private_model_set_is_closed_and_has_no_public_path_or_physical_fields(self):
        document = source()
        self.assertEqual(document["openapi"], "3.1.0")
        self.assertEqual(document["paths"], {})
        self.assertEqual(set(document["components"]["schemas"]), EXPECTED_MODELS)
        forbidden = {"password", "passwordHash", "passwordSalt", "accessToken",
                     "refreshToken", "appUuid", "uuid", "pk", "sk", "gsi", "ttl",
                     "ready", "allow", "allowMigration"}

        def inspect(value):
            if isinstance(value, list):
                for item in value:
                    inspect(item)
            elif isinstance(value, dict):
                self.assertFalse(set(value) & {"oneOf", "anyOf", "allOf"})
                if value.get("type") == "object":
                    self.assertIs(value.get("additionalProperties"), False)
                    self.assertFalse(set(value.get("properties", {})) & forbidden)
                if "$ref" in value:
                    self.assertTrue(value["$ref"].startswith("#/components/schemas/"))
                    self.assertIn(value["$ref"].rsplit("/", 1)[1], EXPECTED_MODELS)
                for item in value.values():
                    inspect(item)

        inspect(document["components"]["schemas"])
        self.assertNotIn("identity-catalogue", (ROOT / "index.yaml").read_text(encoding="utf-8"))
        for name in EXPECTED_MODELS:
            Draft202012Validator.check_schema(expand(document["components"]["schemas"][name], document))

    def test_native_profile_is_private_and_strict_without_new_supporting_helpers(self):
        config = fixture(ROOT / "private-identity-catalogue-generator-config.json")
        self.assertEqual(config["library"], "native")
        self.assertEqual(config["serializationLibrary"], "jackson")
        self.assertTrue(config["useJackson3"])
        self.assertTrue(config["failOnUnknownProperties"])
        self.assertTrue(config["disallowAdditionalPropertiesIfNotPresent"])
        self.assertFalse(config["useBeanValidation"])
        self.assertFalse(config["openApiNullable"])
        self.assertEqual(config["sourceFolder"], "java")
        self.assertEqual(config["modelPackage"], "com.floating.lyrics.identity.catalogue.generated")
        pin = fixture(ROOT / "openapitools.json")
        self.assertEqual(pin["generator-cli"]["version"], "7.23.0")

    def test_actual_detached_fixtures_have_bound_hashes_lengths_and_shape(self):
        for scenario in ("reserved", "collision"):
            folder = FIXTURES / scenario
            identities = []
            manifest = fixture(folder / "manifest.json")
            validator("CatalogueManifest").validate(manifest)
            self.assertEqual(manifest["handlingLabel"], "SYNTHETIC_DRY_RUN")
            self.assertEqual({entry["role"] for entry in manifest["files"]},
                             {"IDENTITY_RESERVATIONS", "ALIAS_OWNERSHIP"})
            self.assertEqual({item.name for item in folder.iterdir()},
                             {"manifest.json", "identity-reservations.json", "alias-ownership.json"})
            for entry in manifest["files"]:
                raw = (folder / entry["relativePath"]).read_bytes()
                self.assertEqual(entry["byteLength"], len(raw))
                self.assertEqual(entry["sha256"], hashlib.sha256(raw).hexdigest())
                payload = fixture(folder / entry["relativePath"])
                validator(DOCUMENT_SCHEMAS[entry["relativePath"]]).validate(payload)
                self.assertEqual(payload["handlingLabel"], "SYNTHETIC_DRY_RUN")
                self.assertEqual(payload["catalogueRevision"], manifest["catalogueRevision"])
                collection = "identities" if entry["role"] == "IDENTITY_RESERVATIONS" else "aliasOwnerships"
                self.assertEqual(entry["recordCount"], len(payload[collection]))
                if collection == "identities":
                    identities.extend(payload[collection])
            reconcile_fixture_migration_counts(manifest, identities)
            inconsistent = copy.deepcopy(manifest)
            next(entry for entry in inconsistent["coverage"]["entityStateCounts"]
                 if entry["state"] == "NOT_MIGRATED")["count"]["value"] = 0
            with self.assertRaisesRegex(ValueError, "Migration state aggregate mismatch"):
                reconcile_fixture_migration_counts(inconsistent, identities)

    def test_collision_fixture_retains_both_exact_differently_cased_uids(self):
        directory = fixture(FIXTURES / "collision/identity-reservations.json")
        aliases = fixture(FIXTURES / "collision/alias-ownership.json")
        uids = {record["legacyUid"] for record in directory["identities"]}
        self.assertEqual(uids, {"Synthetic-Legacy-Owner", "synthetic-legacy-owner"})
        group = aliases["aliasOwnerships"][0]
        self.assertEqual({owner["legacyUid"] for owner in group["owners"]}, uids)
        self.assertTrue(group["collision"]["value"])
        self.assertNotIn("winner", group)

    def test_proof_references_are_a_distinct_non_authorizing_shape(self):
        proof = fixture(FIXTURES / "proof-references.json")
        validator("ProofReferenceFile").validate(proof)
        self.assertEqual(proof["handlingLabel"], "SYNTHETIC_DRY_RUN")
        for name in ("CatalogueManifest", "IdentityReservationFile", "AliasOwnershipFile"):
            self.assertTrue(list(validator(name).iter_errors(proof)))
        roles = source()["components"]["schemas"]["ManifestFile"]["properties"]["role"]["enum"]
        self.assertNotIn("PROOF_REFERENCE", roles)

    def test_authored_shape_negatives_fail_without_claiming_semantic_execution(self):
        cases = fixture(FIXTURES / "negative-cases.json")
        shape_count = 0
        for case in cases["cases"]:
            if case["layer"] != "SHAPE":
                continue
            shape_count += 1
            baseline = fixture(FIXTURES / "reserved" / case["document"])
            changed = apply_operations(baseline, case["operations"])
            with self.subTest(case=case["name"]):
                self.assertTrue(list(validator(DOCUMENT_SCHEMAS[case["document"]]).iter_errors(changed)))
        self.assertGreater(shape_count, 0)


if __name__ == "__main__":
    unittest.main()
