"""Source-contract checks for the public recognition-only supporter read."""

from pathlib import Path
import copy
import unittest

from jsonschema import Draft202012Validator, FormatChecker
import yaml


ROOT = Path(__file__).resolve().parents[1]


def schema(name):
    document = yaml.safe_load((ROOT / "index.yaml").read_text(encoding="utf-8"))["components"]["schemas"]

    def expand(value, path=ROOT / "index.yaml"):
        if isinstance(value, list):
            return [expand(item, path) for item in value]
        if not isinstance(value, dict):
            return value
        if "$ref" in value:
            reference = value["$ref"]
            filename, fragment = reference.split("#", 1)
            target_path = (path.parent / filename).resolve() if filename else path
            target = yaml.safe_load(target_path.read_text(encoding="utf-8"))
            for part in fragment.removeprefix("/").split("/"):
                target = target[part]
            return expand(target, target_path)
        return {key: expand(item, path) for key, item in value.items()}

    result = expand(document[name])
    Draft202012Validator.check_schema(result)
    # jsonschema's date-time checker is optional. Fail as a tool prerequisite
    # instead of silently treating format as an unvalidated annotation.
    return Draft202012Validator(result, format_checker=FormatChecker(["date-time"]))


AFDIAN = {"platform": "afdian", "userId": "synthetic-afdian", "tier": "同好の應援",
          "rank": 4, "supporterSince": "2026-01-01T00:00:00.123456Z",
          "lastSupportAt": "2026-02-01T00:00:00+00:00", "active": False,
          "displayName": None, "avatarUrl": None}
KOFI = {"platform": "kofi", "id": "synthetic-kofi", "supportedAt": "2026-01-01T00:00:00Z",
        "displayName": "", "avatarUrl": ""}


class SupportersContractTest(unittest.TestCase):
    def test_public_read_has_explicit_no_auth_and_selected_wire_statuses(self):
        document = yaml.safe_load((ROOT / "index.yaml").read_text(encoding="utf-8"))
        self.assertIn("/v1/supporters", document["paths"])
        operation = document["paths"]["/v1/supporters"]["get"]
        self.assertEqual(operation["operationId"], "getSupporters")
        self.assertEqual(operation["tags"], ["Supporters"])
        self.assertEqual(operation["security"], [])
        self.assertEqual(set(operation["responses"]), {"200", "304", "400", "503"})
        self.assertNotIn("content", operation["responses"]["304"])
        parameters = {item["name"]: item for item in operation["parameters"]}
        self.assertEqual(set(parameters), {"limit", "cursor", "If-None-Match"})
        self.assertEqual(parameters["limit"]["schema"], {
            "type": "integer", "format": "int32", "minimum": 1, "maximum": 100, "default": 50,
        })

    def test_rank_is_a_signed_64_bit_integer_without_coercion(self):
        validator = schema("SupporterDTO")
        for rank in [-(2**63), 2**63 - 1, -1, 0, 4.0]:
            with self.subTest(valid_rank=rank):
                validator.validate(dict(AFDIAN, rank=rank))
        for rank in [-(2**63) - 1, 2**63, 1.25, "4", True, None]:
            with self.subTest(invalid_rank=rank):
                self.assertFalse(validator.is_valid(dict(AFDIAN, rank=rank)))

    def test_only_existing_platform_fields_are_public(self):
        validator = schema("SupporterDTO")
        validator.validate(AFDIAN)
        validator.validate(KOFI)
        for item in [AFDIAN, KOFI]:
            anonymous = {key: value for key, value in item.items() if key not in {"displayName", "avatarUrl"}}
            validator.validate(anonymous)
            for key in ["amount", "currency", "email", "accountUuid", "privateEvent", "history", "secret", "sourcePath"]:
                with self.subTest(platform=item["platform"], private_field=key):
                    self.assertFalse(validator.is_valid(dict(item, **{key: "private"})))
        for invalid in [dict(AFDIAN, id="mixed-key"), dict(KOFI, userId="mixed-key"),
                        dict(AFDIAN, platform="kofi"), dict(KOFI, platform="unknown"),
                        dict(AFDIAN, userId=""), dict(KOFI, id=""), dict(AFDIAN, tier=""),
                        dict(AFDIAN, active="false")]:
            self.assertFalse(validator.is_valid(invalid), invalid)

    def test_dates_require_valid_utc_calendar_and_at_most_microseconds(self):
        validator = schema("SupporterDTO")
        for date in ["2024-02-29T23:59:59Z", "2026-01-01T00:00:00.1+00:00", "2026-01-01T00:00:00.123456Z"]:
            validator.validate(dict(KOFI, supportedAt=date))
        for date in ["2026-02-29T00:00:00Z", "2026-02-30T00:00:00Z", "2026-01-01T24:00:00Z",
                     "2026-01-01T23:59:60Z", "2026-01-01T00:00:00.1234567Z", "2026-01-01T00:00:00+01:00",
                     "2026-01-01T00:00:00-00:00", "2026-01-01", "2026-01-01T00:00:00", 1, None]:
            with self.subTest(invalid_date=date):
                self.assertFalse(validator.is_valid(dict(KOFI, supportedAt=date)))

    def test_page_requires_revision_and_explicit_nullable_continuation(self):
        validator = schema("SupportersResponseDTO")
        page = {"schemaVersion": 1, "revision": "a" * 64, "items": [AFDIAN, KOFI], "nextCursor": None}
        validator.validate(page)
        validator.validate(dict(page, items=[]))
        validator.validate(dict(page, nextCursor="opaque-token"))
        invalids = [dict(page, schemaVersion=2), dict(page, schemaVersion=True),
                    dict(page, revision="A" * 64), dict(page, revision="a" * 63),
                    dict(page, nextCursor=""), dict(page, nextCursor="a" * 4097),
                    dict(page, items=[KOFI] * 101), dict(page, privateSource="not-public")]
        missing = copy.deepcopy(page)
        del missing["nextCursor"]
        invalids.append(missing)
        for invalid in invalids:
            self.assertFalse(validator.is_valid(invalid))

    def test_conditional_headers_and_cursor_are_bounded_and_public(self):
        document = yaml.safe_load((ROOT / "index.yaml").read_text(encoding="utf-8"))
        operation = document["paths"]["/v1/supporters"]["get"]
        headers = document["components"]["headers"]
        self.assertEqual(headers["SupportersRefreshAfter"]["schema"], {
            "type": "integer", "format": "int32", "minimum": 30, "maximum": 300, "default": 300,
        })
        for status in ["200", "304"]:
            self.assertEqual(set(operation["responses"][status]["headers"]), {
                "ETag", "Cache-Control", "Supporters-Refresh-After",
            })
        cursor = next(item for item in operation["parameters"] if item["name"] == "cursor")
        self.assertEqual(cursor["schema"], {"type": "string", "minLength": 1, "maxLength": 4096})

    def test_generator_markers_do_not_weaken_the_discriminated_wire_schema(self):
        document = yaml.safe_load((ROOT / "index.yaml").read_text(encoding="utf-8"))
        union = document["components"]["schemas"]["SupporterDTO"]
        self.assertEqual(union["discriminator"], {
            "propertyName": "platform", "mapping": {
                "afdian": "#/components/schemas/AfdianSupporterDTO",
                "kofi": "#/components/schemas/KofiSupporterDTO",
            },
        })
        self.assertEqual(union["oneOf"], [
            {"$ref": "#/components/schemas/AfdianSupporterDTO"},
            {"$ref": "#/components/schemas/KofiSupporterDTO"},
        ])
        for name in ["SupportersResponseDTO", "AfdianSupporterDTO", "KofiSupporterDTO", "SupportersErrorDTO"]:
            self.assertFalse(document["components"]["schemas"][name]["additionalProperties"])


if __name__ == "__main__":
    unittest.main()
