"""Export the exact private identity logical schema as a strict JSON bundle.

This is source-schema tooling, not a data exporter/importer or authority factory.
The bundle has four explicitly selected document roots, never a default root.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import stat
import sys
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

FORMAT = "PRIVATE_IDENTITY_CATALOGUE_SCHEMA_BUNDLE"
VERSION = "1"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
BUNDLE_NAME = "identity-catalogue.schema-bundle.json"
RECEIPT_NAME = "identity-catalogue.schema-export.receipt.json"
MAX_SOURCE_BYTES = 262144
MAX_BUNDLE_BYTES = 524288
MAX_SOURCE_DEPTH = 64
DEPENDENCIES = {"PyYAML": "6.0.4", "jsonschema": "4.26.0"}
DOCUMENT_ROOTS = {
    "manifest": "CatalogueManifest",
    "identityReservations": "IdentityReservationFile",
    "aliasOwnership": "AliasOwnershipFile",
    "proofReferences": "ProofReferenceFile",
}
PARSER_LIMITS = {
    "maxFileBytes": 8388608,
    "maxTotalDetachedBytes": 16777216,
    "maxJsonDepth": 32,
    "maxUtf8BytesPerString": 16384,
    "maxDirectoryFiles": 128,
    "maxIdentityRecordsPerFile": 5000,
    "maxAliasGroupsPerFile": 5000,
    "maxProofReferencesPerFile": 5000,
}
MODELS = (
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
)
ENVELOPE_KEYS = {
    "format", "version", "sourceSha256", "schemaDialect", "parserLimits",
    "documentRoots", "definitions", "semanticRules",
}
SOURCE_KEYS = {
    "openapi", "info", "paths", "x-handling", "x-strict-parser-limits",
    "x-semantic-rules", "components",
}
ANNOTATIONS = {"description", "x-semantic-rules"}
TYPE_KEYWORDS = {
    "object": {"type", "additionalProperties", "required", "properties"},
    "array": {"type", "minItems", "maxItems", "items", "uniqueItems"},
    "string": {"type", "minLength", "maxLength", "pattern", "enum"},
    "boolean": {"type"},
    "integer": {"type", "format", "minimum", "maximum"},
}
REF_PREFIX = "#/components/schemas/"
SHA256_PATTERN = re.compile(r"[a-f0-9]{64}")
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*")


class StrictLoader(yaml.SafeLoader):
    """Reject duplicate/merged mappings, YAML aliases and excessive nesting."""

    def __init__(self, stream):
        self._source_depth = 0
        super().__init__(stream)

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are not admitted")
        self._source_depth += 1
        try:
            if self._source_depth > MAX_SOURCE_DEPTH:
                raise ValueError("Source YAML depth limit exceeded")
            return super().compose_node(parent, index)
        finally:
            self._source_depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise ValueError("YAML merge is not admitted")
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise ValueError("Duplicate or non-string YAML property")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def sha256(value):
    return hashlib.sha256(value).hexdigest()


def canonical_bytes(value):
    """Project canonical encoding: compact sorted ASCII JSON plus one LF.

    This is not a claim to implement RFC 8785/JCS.
    """
    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def dependency_versions():
    try:
        actual = {name: importlib.metadata.version(name) for name in DEPENDENCIES}
    except importlib.metadata.PackageNotFoundError as error:
        raise ValueError("Use the existing pinned PyYAML/jsonschema tool environment") from error
    if actual != DEPENDENCIES:
        raise ValueError("Use the existing pinned PyYAML/jsonschema tool environment")
    return actual


def require_sha256(value, label):
    if not isinstance(value, str) or SHA256_PATTERN.fullmatch(value) is None:
        raise ValueError(label + " must be exactly 64 lowercase hexadecimal characters")


def reject_duplicate_json_keys(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON property")
        value[key] = item
    return value


def reject_constant(value):
    raise ValueError("Non-finite JSON number is not admitted: " + value)


def require_plain_json(value, depth=0):
    if depth > MAX_SOURCE_DEPTH:
        raise ValueError("Schema graph depth limit exceeded")
    if isinstance(value, str):
        value.encode("utf-8", "strict")
    elif type(value) in (int, bool) or value is None:
        return
    elif isinstance(value, list):
        for item in value:
            require_plain_json(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("Schema graph keys must be strings")
            require_plain_json(key, depth + 1)
            require_plain_json(item, depth + 1)
    else:
        raise ValueError("Unsupported/non-exact schema scalar")


def checked_rules(rules):
    if not isinstance(rules, list) or not rules:
        raise ValueError("Explicit semantic rules are required")
    codes = set()
    for rule in rules:
        if not isinstance(rule, str) or len(rule) > 4096:
            raise ValueError("Invalid semantic rule")
        code, separator, _ = rule.partition(":")
        if not separator or re.fullmatch(r"[A-Z]+-[0-9]{2}", code) is None or code in codes:
            raise ValueError("Duplicate or invalid semantic rule code")
        codes.add(code)
    return codes


def integer_bound(value, path):
    if type(value) is not int or value < 0 or value > 9007199254740991:
        raise ValueError("Unsupported exact integer bound at " + path)


def check_schema_node(node, path, definitions, rule_codes, references):
    if not isinstance(node, dict):
        raise TypeError("Only object schema nodes are admitted at " + path)
    if "$ref" in node:
        if set(node) != {"$ref"}:
            raise ValueError("Reference siblings are not admitted at " + path)
        reference = node["$ref"]
        if not isinstance(reference, str) or not reference.startswith(REF_PREFIX):
            raise ValueError("Only exact local source references are admitted at " + path)
        name = reference[len(REF_PREFIX):]
        if NAME_PATTERN.fullmatch(name) is None or name not in definitions:
            raise ValueError("Unresolved local schema reference at " + path)
        references.add(name)
        return
    kind = node.get("type")
    if not isinstance(kind, str) or kind not in TYPE_KEYWORDS:
        raise ValueError("Unsupported schema type/dialect construct at " + path)
    if set(node) - TYPE_KEYWORDS[kind] - ANNOTATIONS:
        raise ValueError("Unsupported schema keyword at " + path)
    if "description" in node and not isinstance(node["description"], str):
        raise ValueError("Invalid description annotation at " + path)
    if "x-semantic-rules" in node:
        codes = node["x-semantic-rules"]
        if (not isinstance(codes, list) or not all(isinstance(code, str) for code in codes)
                or len(codes) != len(set(codes)) or any(code not in rule_codes for code in codes)):
            raise ValueError("Unsupported semantic-rule annotation at " + path)
    if kind == "object":
        if node.get("additionalProperties") is not False:
            raise ValueError("Every object must be closed at " + path)
        properties = node.get("properties")
        required = node.get("required")
        if not isinstance(properties, dict) or not isinstance(required, list):
            raise ValueError("Explicit object properties/required are mandatory at " + path)
        if (not all(isinstance(key, str) for key in required)
                or len(required) != len(set(required)) or set(required) - set(properties)):
            raise ValueError("Invalid required-property set at " + path)
        for name, child in properties.items():
            if not isinstance(name, str) or NAME_PATTERN.fullmatch(name) is None:
                raise ValueError("Unsupported property name at " + path)
            check_schema_node(child, path + "/properties/" + name,
                              definitions, rule_codes, references)
    elif kind == "array":
        if not {"items", "minItems", "maxItems"} <= set(node):
            raise ValueError("Explicit bounded array/items are mandatory at " + path)
        integer_bound(node["minItems"], path)
        integer_bound(node["maxItems"], path)
        if node["minItems"] > node["maxItems"]:
            raise ValueError("Reversed array bounds at " + path)
        if "uniqueItems" in node and type(node["uniqueItems"]) is not bool:
            raise ValueError("uniqueItems must be boolean at " + path)
        check_schema_node(node["items"], path + "/items", definitions, rule_codes, references)
    elif kind == "string":
        if "enum" in node:
            values = node["enum"]
            if (not isinstance(values, list) or not values
                    or not all(isinstance(value, str) for value in values)
                    or len(values) != len(set(values))):
                raise ValueError("Unsupported string enum at " + path)
        elif "pattern" not in node and not {"minLength", "maxLength"} <= set(node):
            raise ValueError("Explicit string bounds, pattern or enum are mandatory at " + path)
        for key in ("minLength", "maxLength"):
            if key in node:
                integer_bound(node[key], path + "/" + key)
        if node.get("minLength", 0) > node.get("maxLength", 9007199254740991):
            raise ValueError("Reversed string bounds at " + path)
        if "pattern" in node:
            if not isinstance(node["pattern"], str):
                raise ValueError("Schema pattern must be a string at " + path)
            try:
                re.compile(node["pattern"])
            except re.error as error:
                raise ValueError("Invalid schema pattern at " + path) from error
    elif kind == "integer":
        if node.get("format") != "int64" or not {"minimum", "maximum"} <= set(node):
            raise ValueError("Only explicitly bounded format:int64 is admitted at " + path)
        integer_bound(node["minimum"], path)
        integer_bound(node["maximum"], path)
        if node["minimum"] > node["maximum"]:
            raise ValueError("Reversed integer bounds at " + path)


def check_definitions(definitions, semantic_rules):
    if not isinstance(definitions, dict) or set(definitions) != set(MODELS):
        raise ValueError("The exact private 31-model definition set is required")
    codes = checked_rules(semantic_rules)
    graph = {}
    for name, node in definitions.items():
        references = set()
        check_schema_node(node, name, definitions, codes, references)
        Draft202012Validator.check_schema(node)
        graph[name] = references
    visited = set()

    def visit(name, ancestry):
        if name in ancestry:
            raise ValueError("Recursive schema references are not admitted")
        if name not in visited:
            for target in graph[name]:
                visit(target, ancestry | {name})
            visited.add(name)

    for name in graph:
        visit(name, set())


def check_limits(limits):
    if (not isinstance(limits, dict) or set(limits) != set(PARSER_LIMITS)
            or any(type(value) is not int for value in limits.values())
            or limits != PARSER_LIMITS):
        raise ValueError("Parser limits differ from the explicitly reviewed source profile")


def check_bundle(bundle, expected_source_sha256):
    require_sha256(expected_source_sha256, "Expected source SHA256")
    require_plain_json(bundle)
    if not isinstance(bundle, dict) or set(bundle) != ENVELOPE_KEYS:
        raise ValueError("The exact strict SCHEMA_BUNDLE envelope is required")
    if bundle["format"] != FORMAT or bundle["version"] != VERSION:
        raise ValueError("Unsupported bundle format/version")
    if bundle["sourceSha256"] != expected_source_sha256:
        raise ValueError("Bundle source hash differs from the expected source")
    if bundle["schemaDialect"] != DIALECT:
        raise ValueError("Unsupported schema dialect")
    if bundle["documentRoots"] != DOCUMENT_ROOTS:
        raise ValueError("Exactly four fixed document roots and no default are required")
    check_limits(bundle["parserLimits"])
    check_definitions(bundle["definitions"], bundle["semanticRules"])


def export_bundle(source_bytes, expected_source_sha256):
    dependency_versions()
    require_sha256(expected_source_sha256, "Expected source SHA256")
    if not isinstance(source_bytes, bytes) or len(source_bytes) > MAX_SOURCE_BYTES:
        raise ValueError("Source byte limit exceeded")
    if sha256(source_bytes) != expected_source_sha256:
        raise ValueError("Actual source hash differs from the expected source")
    text = source_bytes.decode("utf-8", "strict")
    if text.startswith("\ufeff"):
        raise ValueError("A source UTF-8 BOM is not admitted")
    source = yaml.load(text, Loader=StrictLoader)
    require_plain_json(source)
    if not isinstance(source, dict) or set(source) != SOURCE_KEYS:
        raise ValueError("Unsupported private OpenAPI source envelope")
    if source["openapi"] != "3.1.0" or source["paths"] != {}:
        raise ValueError("Only endpoint-free private OpenAPI 3.1.0 is admitted")
    if (not isinstance(source["components"], dict)
            or set(source["components"]) != {"schemas"}):
        raise ValueError("Only the private schema components graph is admitted")
    bundle = {
        "format": FORMAT,
        "version": VERSION,
        "sourceSha256": expected_source_sha256,
        "schemaDialect": DIALECT,
        "parserLimits": copy.deepcopy(source["x-strict-parser-limits"]),
        "documentRoots": dict(DOCUMENT_ROOTS),
        "definitions": copy.deepcopy(source["components"]["schemas"]),
        "semanticRules": copy.deepcopy(source["x-semantic-rules"]),
    }
    check_bundle(bundle, expected_source_sha256)
    encoded = canonical_bytes(bundle)
    if len(encoded) > MAX_BUNDLE_BYTES:
        raise ValueError("Bundle byte limit exceeded")
    return encoded


def verify_bundle_bytes(bundle_bytes, expected_source_sha256, expected_bundle_sha256):
    require_sha256(expected_bundle_sha256, "Expected bundle SHA256")
    if not isinstance(bundle_bytes, bytes) or len(bundle_bytes) > MAX_BUNDLE_BYTES:
        raise ValueError("Bundle byte limit exceeded")
    if sha256(bundle_bytes) != expected_bundle_sha256:
        raise ValueError("Actual bundle hash differs from its pinned expected hash")
    bundle = json.loads(bundle_bytes.decode("utf-8", "strict"),
                        object_pairs_hook=reject_duplicate_json_keys,
                        parse_constant=reject_constant)
    check_bundle(bundle, expected_source_sha256)
    if canonical_bytes(bundle) != bundle_bytes:
        raise ValueError("Bundle encoding is not canonical")
    return bundle


def reject_reparse_ancestors(path):
    # Inspect ancestors first, so lstat never traverses an unchecked reparse parent.
    # lstat is the no-follow metadata operation; the one fresh leaf may be absent.
    for item in reversed((path, *path.parents)):
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            if item == path:
                return
            raise ValueError("Input/output ancestor must exist") from None
        attributes = getattr(metadata, "st_file_attributes", 0)
        if (stat.S_ISLNK(metadata.st_mode)
                or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Symlink/reparse input or output ancestor is not admitted")


def prepare_output_root(path):
    if not path.is_absolute():
        raise ValueError("Output directory must be absolute")
    reject_reparse_ancestors(path)
    if path.exists():
        raise ValueError("Output directory must be absent, even if empty or previously owned")
    if not path.parent.is_dir():
        raise ValueError("The explicit output parent must already exist")
    if any((parent / ".git").exists() for parent in (path, *path.parents)):
        raise ValueError("Output must be outside every Git checkout/worktree")
    path.mkdir()


def exclusive_write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def run_export(source_path, output_directory, expected_source_sha256):
    if not source_path.is_absolute():
        raise ValueError("Source path must be absolute")
    reject_reparse_ancestors(source_path)
    if not source_path.is_file():
        raise ValueError("The explicit source file does not exist")
    source_bytes = source_path.read_bytes()
    exporter_path = Path(__file__).resolve()
    exporter_hash = sha256(exporter_path.read_bytes())
    versions = dependency_versions()
    bundle_bytes = export_bundle(source_bytes, expected_source_sha256)
    bundle_hash = sha256(bundle_bytes)
    prepare_output_root(output_directory)
    bundle_path = output_directory / BUNDLE_NAME
    exclusive_write(bundle_path, bundle_bytes)
    actual_bundle = bundle_path.read_bytes()
    bundle = verify_bundle_bytes(actual_bundle, expected_source_sha256, bundle_hash)
    if (source_path.read_bytes() != source_bytes
            or sha256(exporter_path.read_bytes()) != exporter_hash):
        raise ValueError("Source/exporter bytes changed; retained output is unqualified")
    receipt = {
        "format": "PRIVATE_IDENTITY_CATALOGUE_SCHEMA_EXPORT_RECEIPT",
        "version": VERSION,
        "status": "EXPORTED_NOT_AUTHORITY",
        "sourceSha256": expected_source_sha256,
        "exporterSha256": exporter_hash,
        "pythonVersion": platform.python_version(),
        "dependencies": versions,
        "schemaDialect": DIALECT,
        "modelCount": len(bundle["definitions"]),
        "documentRoots": bundle["documentRoots"],
        "parserLimits": bundle["parserLimits"],
        "bundle": {"relativePath": BUNDLE_NAME, "bytes": len(actual_bundle),
                   "sha256": sha256(actual_bundle)},
    }
    exclusive_write(output_directory / RECEIPT_NAME, canonical_bytes(receipt))
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--expected-source-sha256", required=True)
    parser.add_argument("--output-directory", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        receipt = run_export(args.source, args.output_directory, args.expected_source_sha256)
    except (TypeError, ValueError, OSError, UnicodeError, yaml.YAMLError) as error:
        print("Identity schema export refused: " + str(error), file=sys.stderr)
        return 1
    print(json.dumps({"status": receipt["status"], "modelCount": receipt["modelCount"],
                      "sourceSha256": receipt["sourceSha256"], "bundle": receipt["bundle"]},
                     sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
