"""Constants for clustering heuristics.

This module owns threshold strings, marker sets, and reusable patterns for merge heuristics. It is consumed by prepare, engine, templates, and recovery code. It does not execute comparisons."""

from __future__ import annotations

_PARTICIPANT_METADATA_KEYS = (
    "all_participants",
    "to_recipients",
    "cc_recipients",
    "bcc_recipients",
    "from_recipients",
    "account_email",
)

_SUSPICIOUS_SOURCE_ACCOUNT_EMAILS = frozenset({
    "jeeproject@yahoo.com",
    "ehbarak1@gmail.com",
    "ehud.barak@hyperion-eb.com",
})

_SUSPICIOUS_SOURCE_EMAIL_DROP_IDS = frozenset({
    "yahoo_2",
    "ehud_ddos_dropsite_1",
})

_LAYOUT_HEAD_TOKENS = frozenset({
    "email",
    "view",
    "html",
    "click",
    "here",
    "browser",
    "web",
    "version",
    "image",
    "images",
    "display",
    "displaying",
    "message",
    "messages",
    "online",
    "open",
    "load",
    "read",
    "newsletter",
    "unsubscribe",
    "privacy",
    "policy",
    "alert",
    "account",
    "mail",
    "nbsp",
    "href",
    "http",
    "https",
    "www",
    "border",
    "width",
    "height",
    "style",
    "font",
    "color",
    "zwnj",
})

_DEGENERATE_HEAD_PHRASES = (
    "email only view html",
    "view this email",
    "view email in browser",
    "trouble viewing this email",
    "click here",
)

_TEMPLATE_AUTOREPLY_SUBJECT_MARKERS = (
    "out of office",
    "out of the office",
    "automatic reply",
    "auto reply",
    "autoreply",
)

_TEMPLATE_AUTOREPLY_BODY_MARKERS = (
    "i will be out of the office",
    "i am out of the office",
    "i return to the office",
    "assistant to jeffrey epstein",
)

_TEMPLATE_DELIVERY_SUBJECT_PREFIXES = (
    "delivery status notification",
    "undelivered mail",
    "returned mail",
)

_TEMPLATE_DELIVERY_BODY_MARKERS = (
    "automatically generated delivery status notification",
    "this is a warning message only",
    "you do not need to resend your message",
    "technical details of temporary failure",
)

_TEMPLATE_SHIPPING_SUBJECT_PREFIXES = (
    "your order is on its way",
)

_TEMPLATE_SHIPPING_BODY_MARKERS = (
    "shipping notification",
    "order number",
    "carrier tracking number",
    "delivery reference number",
    "visit order status",
)

_TEMPLATE_TRAVEL_BODY_MARKERS = (
    "this itinerary is a reservation only",
    "record locator",
    "your trip details",
    "flight confirmation",
)

_NON_DISTINCTIVE_TEMPLATE_EMAILS = frozenset({
    "jeevacation@gmail.com",
    "mailer-daemon@googlemail.com",
    "uppereastsidebusiness@apple.com",
})
