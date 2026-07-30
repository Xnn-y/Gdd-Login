"""Extract data-source clues from a public Guangdada/SocialPeta frontend bundle.

This is a static, read-only analyzer. It does not log in, call private APIs, or
attempt to bypass access controls. Its output is evidence for manual review,
not proof of how the private collection backend is implemented.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any


CHANNEL_PATTERN = re.compile(
    r'(?P<key>[a-z0-9_]+):\{code:(?P<code>\d+),'
    r'label:"(?P<label>(?:\\.|[^"])*)".*?nation:"(?P<nation>[^"]+)"\}'
)
ENDPOINT_PATTERN = re.compile(r'["\'](/napi/v1/[^"\']+)["\']')

RELEVANT_ENDPOINT_MARKERS = (
    "/playlet/",
    "/drama/",
    "/app-detail/",
    "/app-analysis/",
    "/store-event/",
    "/landing-page/",
    "/page_analysis/",
    "/material-analysis/",
    "/creative/",
    "/sdk/",
)

EVIDENCE_TERMS = (
    "first_seen",
    "last_seen",
    "days_count",
    "impression",
    "all_exposure_value",
    "image_ahash_md5",
    "text_md5",
    "has_source_url",
    "has_store_url",
    "has_page_id",
    "is_page_analysis",
    "manual-review",
    "imdb_info",
    "same_playlet",
    "novel-association",
    "voice-recognition",
    "video-slice",
)


def decode_js_string(value: str) -> str:
    """Decode a JavaScript double-quoted string body."""
    return json.loads(f'"{value}"')


def extract_channels(source: str) -> list[dict[str, Any]]:
    """Extract the channel registry embedded in the bundle."""
    start = source.find("facebook:{code")
    if start < 0:
        return []
    end = source.find("},ee=e=>", start)
    block = source[start:] if end < 0 else source[start:end]
    channels = []
    for match in CHANNEL_PATTERN.finditer(block):
        channels.append(
            {
                "key": match.group("key"),
                "code": int(match.group("code")),
                "label": decode_js_string(match.group("label")),
                "nation": match.group("nation"),
            }
        )
    return channels


def extract_endpoints(source: str) -> list[str]:
    """Return unique API paths found as string literals."""
    return sorted(set(ENDPOINT_PATTERN.findall(source)))


def analyze_bundle(path: Path) -> dict[str, Any]:
    source = path.read_text(encoding="utf-8")
    endpoints = extract_endpoints(source)
    relevant = [
        endpoint
        for endpoint in endpoints
        if any(marker in endpoint for marker in RELEVANT_ENDPOINT_MARKERS)
    ]
    return {
        "bundle": str(path.resolve()),
        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "channel_count": len(extract_channels(source)),
        "channels": extract_channels(source),
        "endpoint_count": len(endpoints),
        "relevant_endpoints": relevant,
        "evidence_term_counts": {
            term: source.count(term) for term in EVIDENCE_TERMS if term in source
        },
        "interpretation_limits": [
            "Frontend strings prove product capabilities and API contracts, not collector internals.",
            "Channel presence proves coverage/filter support, not a direct official API partnership.",
            "SDK-related product endpoints may describe SDK intelligence and must not be treated as proof that the creative corpus comes from an SDK.",
        ],
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Path to a downloaded main.*.js bundle")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Optional JSON output path; stdout is used when omitted",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    result = analyze_bundle(args.bundle)
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
