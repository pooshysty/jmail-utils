"""Constants for risky-singleton recovery.

This module owns regexes and thresholds used by recovery planning and veto checks. It is consumed by recovery engine/key modules. It does not fetch documents or write outputs."""

from __future__ import annotations

import re

_FRAGMENT_SUFFIX_RE = re.compile(r"::[a-z_]+:(\d{3})$")

_CLUSTER_SUFFIX_RE = re.compile(r"(\d+)$")

_MESSAGE_ID_HEADER_RE = re.compile(r"(?im)^\s*message-id\s*:\s*(.+)$")

_IN_REPLY_TO_HEADER_RE = re.compile(r"(?im)^\s*in-reply-to\s*:\s*(.+)$")

_REFERENCES_HEADER_RE = re.compile(r"(?im)^\s*references\s*:\s*(.+)$")

_ANGLE_MESSAGE_ID_RE = re.compile(r"<([^<>\s]+)>")

_SUBSTANTIAL_BODY_MIN_TOKENS = 8

_QUOTED_BLOCK_MIN_TOKENS = 10

_LOW_TRUST_CONTACT_MARKER_RE = re.compile(r"\b(?:tel|telephone|phone|fax|cell|cel|mobile|mob|direct)\b")

_LOW_TRUST_ADDRESS_MARKER_RE = re.compile(
    r"\b(?:avenue|ave|street|st|road|rd|drive|dr|boulevard|blvd|lane|ln|suite|ste|floor|fl|plaza|way|place|pl|court|ct|terrace|ter|building|bldg|room|apt|apartment|parkway|pkwy|po box)\b"
)

_LOW_TRUST_ORG_MARKER_RE = re.compile(
    r"\b(?:inc|llc|llp|ltd|corp|corporation|company|co|associates|group|partners|holdings|capital|management|consulting|foundation|office|enterprises|pllc)\b"
)

_LOW_TRUST_POSTAL_MARKER_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")

_LOW_TRUST_LARRY_SCHEDULING_MARKERS = (
    "please direct all scheduling inquiries to my office",
    "follow me on twitter",
)

_LOW_TRUST_CONFIDENTIALITY_MARKERS = (
    "information contained in this communication is confidential",
    "attorney client privileged",
    "unauthorized use",
)
