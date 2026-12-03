"""Export the pinned, local runtime-configuration schema graph."""

import json
import posixpath
from decimal import Decimal
import re

import yaml


SCHEMA_PATH = "dtos/runtime_config.yaml"
DEFINITION = "RuntimeConfigResponseDTO"
DIALECT = "https://json-schema.org/draft/2020-12/schema"


class StrictLoader(yaml.SafeLoader):
    """Do not silently resolve ambiguous YAML mappings or round schema numbers."""

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                raise ValueError("Unsupported YAML merge")
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in result:
                raise ValueError("Duplicate or non-string YAML property")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


StrictLoader.add_constructor("tag:yaml.org,2002:float", lambda loader, node: Decimal(loader.construct_scalar(node)))


def export_schema(read_blob):
    documents = {}

    def document(path):
        if path not in documents:
            documents[path] = yaml.load(read_blob(path), Loader=StrictLoader)
        return documents[path]

    def expand(value, path, ancestry=()):
        if isinstance(value, list):
            return [expand(item, path, ancestry) for item in value]
        if not isinstance(value, dict):
            return value
        if value.get("$schema", DIALECT) != DIALECT or any(
            name in value for name in ("$id", "$anchor", "$dynamicAnchor", "$dynamicRef", "nullable", "discriminator")
        ):
            raise ValueError("Unsupported schema dialect construct")
        if "$ref" in value:
            reference = value["$ref"]
            if not isinstance(reference, str) or reference.count("#") != 1:
                raise ValueError("A local JSON Pointer reference is required")
            filename, fragment = reference.split("#", 1)
            if not fragment.startswith("/") or re.search(r"~(?![01])", fragment) or "%" in fragment:
                raise ValueError("Unsupported schema fragment")
            if filename.startswith("/") or not re.fullmatch(r"[A-Za-z0-9._/-]*", filename):
                raise ValueError("A portable local reference is required")
            target_path = posixpath.normpath(posixpath.join(posixpath.dirname(path), filename)) if filename else path
            identity = (target_path, fragment)
            if identity in ancestry:
                raise ValueError("Unsupported recursive schema")
            target = document(target_path)
            for segment in fragment.removeprefix("/").split("/"):
                target = target[segment.replace("~1", "/").replace("~0", "~")]
            resolved = expand(target, target_path, (*ancestry, identity))
            siblings = {name: expand(item, path, ancestry) for name, item in value.items() if name != "$ref"}
            if not siblings:
                return resolved
            constraints = [resolved]
            if "allOf" in siblings:
                constraints.append({"allOf": siblings.pop("allOf")})
            # Keep unevaluated* beside the applicator so it can observe the
            # referenced schema's annotations, including an existing allOf.
            return {**siblings, "allOf": constraints}
        return {name: expand(item, path, ancestry) for name, item in value.items()}

    exported = expand(document(SCHEMA_PATH)[DEFINITION], SCHEMA_PATH)
    exported["$schema"] = DIALECT
    return (json.dumps(exported, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
