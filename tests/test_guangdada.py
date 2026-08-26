from __future__ import annotations

import unittest

from tools.research.analyze_gdd_sources import extract_channels, extract_endpoints
from tools.research.capture_fetch_chain import (
    decode_post_data,
    redact_headers,
    redact_url,
    redact_value,
)
from tools.research.guangdada_api import CreativeQuery


class BundleAnalysisTests(unittest.TestCase):
    def test_extracts_channel_registry(self) -> None:
        source = (
            'facebook:{code:2,label:"FB News Feed",bs_support:!0,'
            'nation:"global"},akane:{code:305,label:"AkaNe",'
            'bs_support:!1,nation:"japan"}},ee=e=>'
        )

        self.assertEqual(
            extract_channels(source),
            [
                {
                    "key": "facebook",
                    "code": 2,
                    "label": "FB News Feed",
                    "nation": "global",
                },
                {
                    "key": "akane",
                    "code": 305,
                    "label": "AkaNe",
                    "nation": "japan",
                },
            ],
        )

    def test_extracts_unique_api_endpoints(self) -> None:
        source = (
            '"/napi/v1/playlet/list" "/napi/v1/playlet/list" '
            '"/napi/v1/app-detail/app-store-info"'
        )

        self.assertEqual(
            extract_endpoints(source),
            [
                "/napi/v1/app-detail/app-store-info",
                "/napi/v1/playlet/list",
            ],
        )


class CreativeQueryTests(unittest.TestCase):
    def test_payload_uses_final_api_field_names(self) -> None:
        query = CreativeQuery(
            page=2,
            page_size=20,
            seen_begin=100,
            seen_end=200,
            keyword=("shoe", "bag"),
            platform=("facebook",),
            geo=("US",),
            independent_website=("shopify",),
        )

        payload = query.payload()

        self.assertEqual(payload["page"], 2)
        self.assertEqual(payload["geo"], ["US"])
        self.assertEqual(payload["platform"], ["facebook"])
        self.assertEqual(payload["keyword"], ["shoe", "bag"])
        self.assertEqual(payload["independent_website"], ["shopify"])
        self.assertEqual(payload["search_type"], "1")
        self.assertEqual(payload["landing_page"], 0)
        self.assertNotIn("countries", payload)
        self.assertNotIn("channels", payload)
        self.assertNotIn("website_types", payload)

    def test_count_payload_forces_page_and_sort(self) -> None:
        query = CreativeQuery(
            page=7,
            page_size=10,
            sort_field="-last_seen",
            seen_begin=100,
            seen_end=200,
        )

        payload = query.count_payload()

        self.assertEqual(payload["page"], 1)
        self.assertEqual(payload["sort_field"], "-first_seen")

    def test_page_size_is_bounded(self) -> None:
        with self.assertRaises(ValueError):
            CreativeQuery(
                page_size=61,
                seen_begin=100,
                seen_end=200,
            ).payload()


class RedactionTests(unittest.TestCase):
    def test_sensitive_headers_are_redacted_case_insensitively(self) -> None:
        result = redact_headers(
            {
                "Authorization": "Bearer secret",
                "x-nbs-user-token": "secret",
                "x-device-id": "device-secret",
                "Accept": "application/json",
            }
        )

        self.assertEqual(result["Authorization"], "<redacted>")
        self.assertEqual(result["x-nbs-user-token"], "<redacted>")
        self.assertEqual(result["x-device-id"], "<redacted>")
        self.assertEqual(result["Accept"], "application/json")

    def test_nested_sensitive_values_are_redacted(self) -> None:
        result = redact_value(
            {
                "profile": {"email": "person@example.com"},
                "token": "secret",
                "creative_key": "safe-key",
                "keyword_type": "0",
            }
        )

        self.assertEqual(result["profile"]["email"], "<redacted>")
        self.assertEqual(result["token"], "<redacted>")
        self.assertEqual(result["creative_key"], "<redacted>")
        self.assertEqual(result["keyword_type"], "0")

    def test_hex_object_keys_are_anonymized(self) -> None:
        result = redact_value(
            {
                "00890bb860a75f47067cf4cab0c62fc3": {
                    "is_page_analysis": True,
                }
            }
        )

        self.assertEqual(
            result,
            {"<redacted-key-1>": {"is_page_analysis": True}},
        )

    def test_query_and_json_body_are_redacted(self) -> None:
        url = redact_url("https://example.test/api?token=secret&page=2")
        body = decode_post_data('{"password":"secret","page":2}')

        self.assertIn("token=%3Credacted%3E", url)
        self.assertIn("page=2", url)
        self.assertEqual(body["password"], "<redacted>")
        self.assertEqual(body["page"], 2)

    def test_non_json_body_is_not_preserved(self) -> None:
        self.assertEqual(
            decode_post_data("password=secret"),
            "<redacted-non-json-body>",
        )


if __name__ == "__main__":
    unittest.main()
