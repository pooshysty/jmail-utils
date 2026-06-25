"""Email body normalization and body-view splitting.

This module owns boilerplate stripping, quote boundary marking, token/shingle generation, and lead-in versus quoted-tail views. It consumes raw body text and returns normalized strings or BodyViews. It does not hydrate corpus documents or decide cluster membership."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import html
import re
from typing import Iterable, Sequence

from rapidfuzz import fuzz

from jmail_utils.corpus.source_artifacts import remove_source_artifact_markers
from jmail_utils.normalize.constants import _QUOTE_SEPARATOR_TOKEN, _REDACTION_TOKEN, _REDaction_PATTERN, _STOPWORDS


_OCR_WROTE_WORD_PATTERN = r"wro\s*=?\s*(?:te|t|e)\s*=?"
_MARKER_INLINE_TAG_PATTERN = r"</?(?:change|u|b|i|em|strong|span|font)[^>]*>"
_OPTIONAL_MARKER_INLINE_TAGS = rf"(?:(?:{_MARKER_INLINE_TAG_PATTERN})\s*)*"

_PRE_QUOTE_BOUNDARY_PATTERNS = [
    re.compile(
        rf"(?im)^\s*{_OPTIONAL_MARKER_INLINE_TAGS}on\s+[^\n]{{0,240}}?\b{_OCR_WROTE_WORD_PATTERN}\s*:\s*$"
    ),
    re.compile(
        rf"(?im)^\s*{_OPTIONAL_MARKER_INLINE_TAGS}on\s+[^\n]{{0,240}}?\n[ \t]*{_OCR_WROTE_WORD_PATTERN}\s*:\s*$"
    ),
    re.compile(
        rf"(?im)^\s*{_OPTIONAL_MARKER_INLINE_TAGS}on\s+[^\n]{{0,240}}?\n[ \t]*.{{0,220}}\b{_OCR_WROTE_WORD_PATTERN}\s*:\s*$"
    ),
    re.compile(
        rf"(?im)^\s*{_OPTIONAL_MARKER_INLINE_TAGS}on\s+[^\n]{{0,240}}?(?:\n[ \t]*){{2,3}}{_OCR_WROTE_WORD_PATTERN}\s*:\s*$"
    ),
    re.compile(
        rf"(?im)^\s*{_OPTIONAL_MARKER_INLINE_TAGS}on\s+[^\n]{{0,240}}?(?:\n[ \t]*){{2,3}}.{{0,220}}\b{_OCR_WROTE_WORD_PATTERN}\s*:\s*$"
    ),
    re.compile(r"(?im)^\s*-+\s*forwarded\s+by\s+.{1,220}?\s+on\s+.{1,80}?\s*-+\s*$"),
    re.compile(r"(?im)^\s*-+\s*(?:forwarded|original)\s+message\s*-+\s*$"),
    re.compile(r"(?im)^\s*begin\s+forwarded\s+message\s*:?[ \t]*$"),
]

_PRE_TRANSPORT_HEADER_PATTERNS = [
    re.compile(r"(?im)^\s*(?:from|to|cc|bcc|subject|sent|date|reply[- ]to)\s*:[ \t]*[^\n]*$"),
]

_ATTACHMENT_FILENAME_EXTENSIONS = (
    r"(?:pdf|htm|html|txt|jpg|jpeg|png|gif|doc|docx|xls|xlsx|ppt|pptx|eml|zip|tif|tiff)"
)
_MARKDOWN_HEADER_WRAPPER = r"(?:[-*]\s*)?(?:\*\*)?"
_MARKDOWN_HEADER_CLOSE = r"(?:\*\*)?"
_ATTACHMENT_HEADER_LABEL = rf"{_MARKDOWN_HEADER_WRAPPER}attachments?{_MARKDOWN_HEADER_CLOSE}"
_INLINE_IMAGES_HEADER_LABEL = rf"{_MARKDOWN_HEADER_WRAPPER}inline[- ]images?{_MARKDOWN_HEADER_CLOSE}"
_ATTACHMENT_HEADER_CONTINUATION_LINE = (
    rf"[ \t]*(?:[-*]\s*)?"
    rf"(?:"
    rf"(?:{_ATTACHMENT_HEADER_LABEL}|{_INLINE_IMAGES_HEADER_LABEL})\s*:.*|"
    rf"\b(?:declarations?|briefs?)\s*:.*|"
    rf".*(?:"
    rf"\buntitled\s+attachment\b|"
    rf"\battachment\s+\d{{2,}}\.(?:txt|htm|html)\b|"
    rf"\.{_ATTACHMENT_FILENAME_EXTENSIONS}\b|"
    rf"\b(?:jpgs|jpegs|pdfs|text\s+files)\b"
    rf").*"
    rf")"
)
_ATTACHMENT_HEADER_BLOCK_PATTERN = re.compile(
    rf"(?im)^[ \t]*(?:{_ATTACHMENT_HEADER_LABEL}|{_INLINE_IMAGES_HEADER_LABEL})[ \t]*:[^\n]*"
    rf"(?:\n{_ATTACHMENT_HEADER_CONTINUATION_LINE})*"
)
_MIME_ATTACHMENT_PLACEHOLDER_PATTERN = re.compile(
    r"(?im)^[ \t]*(?:[-*]|\u2022)?\s*<?\s*mime[- ]attachment\s*>?\s*$"
)
_GENERATED_METADATA_FIELD_LABEL = (
    r"sender|"
    r"recipients?(?:\s*\(s\))?(?:\s*\([^)\n]*\))?|"
    r"cc\s+recipients?|"
    r"date(?:\s+sent)?|"
    r"sent(?:\s+date)?|"
    r"from|to|cc|bcc|subject|importance|carbon\s+copy"
)
_GENERATED_METADATA_BULLET_PATTERN = (
    r"[ \t]*(?:[-*]\s*)?(?:\*\*)?"
    rf"(?:{_GENERATED_METADATA_FIELD_LABEL})"
    r"(?:\*\*)?\s*:\s*[^\n]*"
)
_GENERATED_METADATA_BULLET_BLOCK = (
    rf"(?:\n[ \t]*)*(?:\n{_GENERATED_METADATA_BULLET_PATTERN}){{2,}}"
    r"(?=\n[ \t]*(?:\n|$))"
)
_GENERATED_METADATA_MARKED_LINE = rf"(?:{_GENERATED_METADATA_BULLET_PATTERN}|[ \t]*{_QUOTE_SEPARATOR_TOKEN}[ \t]*)"
_GENERATED_METADATA_MARKED_BLOCK = rf"(?:(?:\n[ \t]*)+{_GENERATED_METADATA_MARKED_LINE}){{2,}}"
_GENERATED_SIGNATURE_FIELD_LABEL = (
    r"name|"
    r"firm|"
    r"title|"
    r"company|"
    r"division|"
    r"slogan|"
    r"address|"
    r"contact\s+(?:details|information)"
)
_GENERATED_SIGNATURE_BULLET_PATTERN = (
    r"[ \t]*(?:[-*]\s*)?(?:\*\*)?"
    rf"(?:{_GENERATED_SIGNATURE_FIELD_LABEL})"
    r"(?:\*\*)?\s*:\s*[^\n]*"
)
_GENERATED_SIGNATURE_BULLET_BLOCK = (
    rf"(?:\n[ \t]*)*(?:\n{_GENERATED_SIGNATURE_BULLET_PATTERN}){{2,}}"
    r"(?=\n[ \t]*(?:\n|$)|[ \t]*\Z)"
)
_GENERATED_SIGNATURE_CONTACT_BULLET_LOOKAHEAD = (
    r"(?=[\s\S]{0,700}\n[ \t]*(?:[-*]\s*)?(?:\*\*)?"
    r"contact\s+(?:details|information)(?:\*\*)?\s*:)"
)
_GENERATED_SIGNATURE_VISUAL_TAIL = (
    r"(?:(?:\n[ \t]*)+(?:asset\s+management|www\.jpmorgan\.com\s*/?\s*am)[ \t]*){0,3}"
)

_RAW_TRANSPORT_HEADER_PATTERN = re.compile(
    r"(?im)^\s*"
    r"(?:"
    r"attachments?|"
    r"inline[- ]images?|"
    r"return-path|"
    r"x-[a-z0-9-]+|"
    r"authentication-results|"
    r"received|"
    r"mime-version|"
    r"content-(?:type|transfer-encoding|length|disposition)|"
    r"references|"
    r"in-reply-to|"
    r"message-id|"
    r"importance|"
    r"dkim-signature|"
    r"domainkey-signature|"
    r"feedback-id|"
    r"list-(?:id|unsubscribe|unsubscribe-post)"
    r")\s*:[^\n]*(?:\n[ \t]+[^\n]*)*"
)
_RAW_TRANSPORT_BOUNDARY_PARAMETER_PATTERN = re.compile(r"(?im)^\s*boundary\s*=\s*[\"']?[-_a-z0-9=:.]+[\"']?\s*$")

_RELAXED_QUOTE_HEADER_PATTERNS = [
    re.compile(rf"(?im)^\s*on\s+.{{0,160}}?\b{_OCR_WROTE_WORD_PATTERN}\s*$"),
    re.compile(
        r"(?im)(?:^|\n|\s)\s*forwarded\s+by\s+"
        r"[a-z0-9_.@ /-]{1,180}?\s+on\s+"
        r"(?:\d|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
        r"[a-z0-9 .:/-]{3,90}?\d{1,2}\s+\d{2}\s*(?:am|pm)(?=\s|$)"
    ),
    re.compile(r"(?im)^\s*(?:forwarded|original)\s+message\s*$"),
    re.compile(r"(?im)^\s*(?:from|to|cc|bcc|subject|sent|date|reply\s+to)[ \t]+[a-z0-9@.,:/ _-]+$"),
]

_BOILERPLATE_WORD_GAP = r"(?:[\s>]|=\s*)+"
_CONFIDENTIALITY_FOOTER_PREFIX = (
    rf"the{_BOILERPLATE_WORD_GAP}information{_BOILERPLATE_WORD_GAP}contained"
    rf"{_BOILERPLATE_WORD_GAP}in{_BOILERPLATE_WORD_GAP}this"
    rf"{_BOILERPLATE_WORD_GAP}communication{_BOILERPLATE_WORD_GAP}is"
    rf"{_BOILERPLATE_WORD_GAP}confidential"
)
_JPMORGAN_EMAIL_DISCLAIMER_PREFIX = (
    rf"this{_BOILERPLATE_WORD_GAP}email{_BOILERPLATE_WORD_GAP}is"
    rf"{_BOILERPLATE_WORD_GAP}confidential{_BOILERPLATE_WORD_GAP}and"
    rf"{_BOILERPLATE_WORD_GAP}subject{_BOILERPLATE_WORD_GAP}to"
    rf"{_BOILERPLATE_WORD_GAP}important{_BOILERPLATE_WORD_GAP}disclaimers"
    rf"{_BOILERPLATE_WORD_GAP}and{_BOILERPLATE_WORD_GAP}conditions"
    rf"{_BOILERPLATE_WORD_GAP}including{_BOILERPLATE_WORD_GAP}on"
    rf"{_BOILERPLATE_WORD_GAP}offers{_BOILERPLATE_WORD_GAP}for"
    rf"{_BOILERPLATE_WORD_GAP}the{_BOILERPLATE_WORD_GAP}purchase"
    rf"{_BOILERPLATE_WORD_GAP}or{_BOILERPLATE_WORD_GAP}sale"
    rf"{_BOILERPLATE_WORD_GAP}of{_BOILERPLATE_WORD_GAP}securities"
)
_DEUTSCHE_BANK_EMAIL_DISCLAIMER_PREFIX = (
    rf"this{_BOILERPLATE_WORD_GAP}communication{_BOILERPLATE_WORD_GAP}may"
    rf"{_BOILERPLATE_WORD_GAP}contain{_BOILERPLATE_WORD_GAP}confidential"
    rf"(?:\s*(?:and\s*/\s*or|and{_BOILERPLATE_WORD_GAP}or|or)"
    rf"{_BOILERPLATE_WORD_GAP}privileged)?"
    rf"{_BOILERPLATE_WORD_GAP}information"
)
_DEUTSCHE_BANK_ALEX_BROWN_EMAIL_DISCLAIMER_PREFIX = (
    rf"this{_BOILERPLATE_WORD_GAP}email{_BOILERPLATE_WORD_GAP}may"
    rf"{_BOILERPLATE_WORD_GAP}contain{_BOILERPLATE_WORD_GAP}confidential"
    rf"(?:\s*(?:and\s*/\s*or|and{_BOILERPLATE_WORD_GAP}or|or)"
    rf"{_BOILERPLATE_WORD_GAP}privileged)?"
    rf"{_BOILERPLATE_WORD_GAP}information"
)
_DEUTSCHE_BANK_ALEX_BROWN_NAME = (
    rf"deutsche{_BOILERPLATE_WORD_GAP}bank{_BOILERPLATE_WORD_GAP}alex\.?"
    rf"{_BOILERPLATE_WORD_GAP}brown"
)
_SOURCE_STAMP_TRAILER_LOOKAHEAD = (
    r"(?=(?:[\s>]|=\s*)*(?:confidential\s+-\s+pursuant|db-sdny|sdny[_-]|efta|\Z))"
)

_BOILERPLATE_PATTERNS = [
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+an?\s+email\s*\.?[ \t]*"
        rf"{_GENERATED_METADATA_MARKED_BLOCK}"
    ),
    re.compile(r"(?im)^[ \t]*this\s+is\s+an?\s+email\s*\.?[ \t]*" rf"{_GENERATED_METADATA_MARKED_BLOCK}"),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+an?\s+email"
        r"(?:\s+(?:excerpt|header|communication|conversation|signature\s+and\s+header))?\s*\.?\s*$"
    ),
    re.compile(r"(?im)^[ \t]*this\s+image\s+is\s+not\s+a\s+chart\s*\.?\s*$"),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+contains\s+contact\s+information\b[^\n]*"
        rf"{_GENERATED_SIGNATURE_BULLET_BLOCK}"
    ),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+not\s+a\s+chart\.\s+"
        r"it\s+is\s+a\s+business\s+signature\s+block\s*\.?[ \t]*"
        rf"(?:\n[ \t]*)*(?:\n[ \t]*(?:\*\*)?key\s+information\s*:?[ \t]*(?:\*\*)?[ \t]*)?"
        rf"{_GENERATED_SIGNATURE_BULLET_BLOCK}"
    ),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+not\s+a\s+chart\.\s+"
        r"it\s+is\s+an\s+email\s+header\s+with\s+the\s+following\s+key\s+information\s*:?[ \t]*"
        rf"{_GENERATED_METADATA_BULLET_BLOCK}"
    ),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+not\s+a\s+chart\.\s+"
        r"(?:it\s+is\s+an?\s+email\s+header|it\s+appears\s+to\s+be\s+a\s+snippet\s+of\s+an?\s+email\s+header)\s*\.?\s*$"
    ),
    re.compile(
        r"(?im)^[ \t]*the\s+[\"']?from,?[\"']?\s*,?\s+[\"']?to,?[\"']?\s*,?\s+and\s+"
        r"[\"']?cc:?[\"']?\s+fields\s+are\s+redacted\s+and\s+contain\s+no\s+visible\s+information\s*\.?\s*$"
    ),
    re.compile(r"(?im)^[ \t]*this\s+is\s+an?\s+email\s*,?\s+not\s+a\s+chart\s*\.?\s*$"),
    re.compile(
        rf"(?im)^[ \t]*(?:\*\*)?key\s+information\s*:?[ \t]*(?:\*\*)?[ \t]*"
        rf"{_GENERATED_METADATA_BULLET_BLOCK}"
    ),
    re.compile(
        rf"(?im)^[ \t]*(?:\*\*)?key\s+information\s*:?[ \t]*(?:\*\*)?[ \t]*"
        rf"{_GENERATED_SIGNATURE_CONTACT_BULLET_LOOKAHEAD}{_GENERATED_SIGNATURE_BULLET_BLOCK}"
        rf"{_GENERATED_SIGNATURE_VISUAL_TAIL}"
    ),
    re.compile(
        r"(?im)^[ \t]*this\s+image\s+is\s+not\s+a\s+chart\.\s+"
        r"it\s+displays\s+contact\s+information\s*,?\s+with\s+labels\s+"
        r"[\"']?phone[\"']?\s+and\s+[\"']?fax[\"']?\s+followed\s+by\s+redacted\s+information\s*\.?\s*$"
    ),
    re.compile(_CONFIDENTIALITY_FOOTER_PREFIX + r".{0,2000}", re.IGNORECASE | re.DOTALL),
    re.compile(
        rf"please{_BOILERPLATE_WORD_GAP}note{_BOILERPLATE_WORD_GAP}{_CONFIDENTIALITY_FOOTER_PREFIX}.{{0,2000}}",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        _JPMORGAN_EMAIL_DISCLAIMER_PREFIX
        + rf".{{0,1000}}?legal{_BOILERPLATE_WORD_GAP}entity{_BOILERPLATE_WORD_GAP}disclaimers"
        + rf".{{0,300}}?disclosures\s*/?\s*email\b(?:\s*\.\s*)?(?:</[^>]+>)?",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"confidential treatment requested by jpmorgan chase", re.IGNORECASE),
    re.compile(
        _DEUTSCHE_BANK_EMAIL_DISCLAIMER_PREFIX
        + rf"(?:\s*\.)?.{{0,500}}?strictly{_BOILERPLATE_WORD_GAP}forbidden(?:\s*\.)?"
        + rf"(?:.{{0,350}}?deutsche{_BOILERPLATE_WORD_GAP}bank"
        + rf"{_BOILERPLATE_WORD_GAP}does{_BOILERPLATE_WORD_GAP}not"
        + rf"{_BOILERPLATE_WORD_GAP}render{_BOILERPLATE_WORD_GAP}legal"
        + rf"{_BOILERPLATE_WORD_GAP}or{_BOILERPLATE_WORD_GAP}tax"
        + rf"{_BOILERPLATE_WORD_GAP}advice.{{0,250}}?regarded"
        + rf"{_BOILERPLATE_WORD_GAP}as{_BOILERPLATE_WORD_GAP}such(?:\s*\.)?)?",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        _DEUTSCHE_BANK_EMAIL_DISCLAIMER_PREFIX
        + rf".{{0,700}}?please{_BOILERPLATE_WORD_GAP}refer"
        + r".{0,120}?https?\s*:?\s*/?\s*/?\s*db\.com\s*/?\s*disclosures"
        + r".{0,180}?disclosures(?:\s*\.)?"
        + _SOURCE_STAMP_TRAILER_LOOKAHEAD,
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        rf"this{_BOILERPLATE_WORD_GAP}communication(?:\s*\.)?"
        + rf".{{0,260}}?any{_BOILERPLATE_WORD_GAP}unauthorized"
        + rf"{_BOILERPLATE_WORD_GAP}copying.{{0,220}}?strictly"
        + rf"{_BOILERPLATE_WORD_GAP}forbidden(?:\s*\.)?",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        _DEUTSCHE_BANK_EMAIL_DISCLAIMER_PREFIX
        + rf".{{0,500}}?please{_BOILERPLATE_WORD_GAP}notify"
        + rf"(?:.{{0,220}}?destroy)?(?:\s*\.)?"
        + _SOURCE_STAMP_TRAILER_LOOKAHEAD,
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        _DEUTSCHE_BANK_EMAIL_DISCLAIMER_PREFIX
        + r"(?:\s*\.)?"
        + _SOURCE_STAMP_TRAILER_LOOKAHEAD,
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        _DEUTSCHE_BANK_ALEX_BROWN_EMAIL_DISCLAIMER_PREFIX
        + rf".{{0,700}}?delete{_BOILERPLATE_WORD_GAP}the"
        + rf"{_BOILERPLATE_WORD_GAP}e\s*-\s*mail"
        + rf"{_BOILERPLATE_WORD_GAP}from{_BOILERPLATE_WORD_GAP}your"
        + rf"{_BOILERPLATE_WORD_GAP}computer(?:\s*\.)?"
        + rf".{{0,1200}}?{_DEUTSCHE_BANK_ALEX_BROWN_NAME}"
        + rf"{_BOILERPLATE_WORD_GAP}does{_BOILERPLATE_WORD_GAP}not"
        + rf"{_BOILERPLATE_WORD_GAP}accept{_BOILERPLATE_WORD_GAP}orders"
        + rf".{{0,1200}}?{_DEUTSCHE_BANK_ALEX_BROWN_NAME}"
        + rf"{_BOILERPLATE_WORD_GAP}does{_BOILERPLATE_WORD_GAP}not"
        + rf"{_BOILERPLATE_WORD_GAP}render{_BOILERPLATE_WORD_GAP}legal"
        + rf"{_BOILERPLATE_WORD_GAP}or{_BOILERPLATE_WORD_GAP}tax"
        + rf"{_BOILERPLATE_WORD_GAP}advice.{{0,260}}?regarded"
        + rf"{_BOILERPLATE_WORD_GAP}as{_BOILERPLATE_WORD_GAP}such(?:\s*\.)?",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        rf"deutsche{_BOILERPLATE_WORD_GAP}bank{_BOILERPLATE_WORD_GAP}does"
        rf"{_BOILERPLATE_WORD_GAP}not{_BOILERPLATE_WORD_GAP}render"
        rf"{_BOILERPLATE_WORD_GAP}legal{_BOILERPLATE_WORD_GAP}or"
        rf"{_BOILERPLATE_WORD_GAP}tax{_BOILERPLATE_WORD_GAP}advice"
        rf"(?:\s*,?\s*and{_BOILERPLATE_WORD_GAP}the{_BOILERPLATE_WORD_GAP}information)?"
        r"(?=\s*(?:confidential\s+-\s+pursuant|confidential\b|db-sdny|sdny[_-]|efta|\Z))",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"the information contained in this communication is confidential.{0,2000}", re.IGNORECASE | re.DOTALL),
    re.compile(r"please note the information contained in this communication is confidential.{0,2000}", re.IGNORECASE | re.DOTALL),
    re.compile(
        r"confidentiality\s+notice\s*:\s*this\s+communication\s+and\s+any\s+attachments\s+contain\s+"
        r"information\s+from\b.{0,1200}?applicable\s+law\.",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(r"confidential\s+-\s+pursuant to fed\. r\. crim\. p\. 6\(e\).{0,300}", re.IGNORECASE | re.DOTALL),
    re.compile(
        r"(?ims)(?:^|\n)\s*(?:_+\s*\n\s*)?"
        r"(?:"
        r"do\s+you\s+yahoo\?|"
        r"tired\s+of\s+spam\?|"
        r"sucker[-\s]+punch\s+spam|"
        r"try\s+the\s+free\s+yahoo!\s+mail\s+beta|"
        r"tv\s+dinner\s+still\s+cooling\?|"
        r"be\s+a\s+ps3\s+game\s+guru|"
        r"cheap\s+talk\?|"
        r"want\s+to\s+start\s+your\s+own\s+business\?|"
        r"now\s+that'?s\s+room\s+service!|"
        r"yahoo!\s+music\s+unlimited|"
        r"check\s+out\s+the\s+new\s+aol"
        r")\b.{0,1000}\s*\Z"
    ),
    re.compile(r"copyright all rights reserved", re.IGNORECASE),
    re.compile(
        r"(?ims)^\s*>?\s*--(?=[a-z0-9=_-]*[a-z0-9=_])[a-z0-9=_-]{12,}\s*$"
        r"(?=.{0,300}^\s*>?\s*content-(?:type|transfer-encoding)\s*:).*"
    ),
    re.compile(r"(?im)^\s*(?:c2\s+)?please\s+note\s*$"),
    re.compile(r"sent from my iphone", re.IGNORECASE),
    re.compile(r"sent from my ipad", re.IGNORECASE),
    re.compile(r"sent from my blackberry[^\n]*", re.IGNORECASE),
    re.compile(r"sent from yahoo mail for (?:iphone|ipad|android)[^\n]*", re.IGNORECASE),
    re.compile(r"envoy de mon smartphone blackberry[^\n]*", re.IGNORECASE),
    re.compile(r"get outlook for ios", re.IGNORECASE),
]

_FOOTER_ANCHORS: tuple[tuple[str, ...], ...] = (
    ("information", "contained", "communication", "confidential"),
    ("attorney", "client", "privileged"),
    ("intended", "only", "for", "the", "use", "of"),
    ("unauthorized", "use", "disclosure", "or", "copying"),
)

_SIGNATURE_CONTACT_PATTERN = re.compile(
    r"(?:\b(?:tel|telephone|phone|fax|cell|mobile|mob|email|mailto|http|https|www)\b|@)"
)

_SIGNATURE_AUX_CONTACT_PATTERN = re.compile(
    r"^(?:com|net|org|click here to apply|contact information\b.*|direct dial\b.*)$"
)
_SIGNATURE_AUX_ORG_PATTERN = re.compile(r"^(?:passion to perform|wm americas)$")
_SIGNATURE_VISUAL_PLACEHOLDER_PATTERN = re.compile(r"^(?:x|mail attachment\.gif|embedded image moved to file pic\d+\.gif)$")
_SIGNATURE_PHONE_PATTERN = re.compile(r"\b(?:tel|telephone|phone|fax|cell|mobile|mob)\b")
_SIGNATURE_DIRECT_PHONE_PATTERN = re.compile(r"\bdirect\s*:?\s*\d")

_SIGNATURE_ADDRESS_PATTERN = re.compile(
    r"\b(?:avenue|ave|street|st|road|rd|drive|dr|boulevard|blvd|lane|ln|suite|ste|floor|fl|plaza|way|place|pl|court|ct|terrace|ter|hwy|highway|parkway|pkwy|circle|cir|building|bldg|room|apt|apartment|po box)\b"
)

_SIGNATURE_ORG_PATTERN = re.compile(
    r"\b(?:inc|llc|llp|ltd|corp|corporation|company|co|associates|group|partners|holdings|capital|management|strateg(?:y|ies)|consulting|foundation|university|school|institute|office|project|enterprises|ameritrade|mortgage)\b"
)

_SIGNATURE_POSTAL_PATTERN = re.compile(r"\b\d{5}(?:-\d{4})?\b")
_SIGNATURE_SIGNOFF_TOKENS = {"best", "cheers", "regards", "sincerely", "thanks"}
_SIGNATURE_TITLE_PATTERN = re.compile(
    r"\b(?:attorney|consultant|director|manager|partner|president|associate|assistant|advisor|adviser|counsel)\b"
)
_SIGNATURE_IMAGE_CAPTION_PATTERN = re.compile(
    r"^(?:a|an|the)\s+(?:man|woman|person)\s+in\s+(?:a\s+)?(?:suit|tie|shirt|dress|jacket|coat|uniform|portrait|headshot)\b"
)
_SCHEDULING_FOOTER_CONTEXT_RE = re.compile(
    r"(?:please\s+direct\s+all\s+scheduling\s+inquiries|larrysummers?\.com|lawrencesummers\.com)"
)

@dataclass(frozen=True)
class BodyViews:
    full_text: str
    lead_in_text: str
    quoted_text: str
    tokens: tuple[str, ...]
    token_set: frozenset[str]
    shingles: frozenset[str]
    is_low_information: bool
    is_very_short: bool
    lead_in_tokens: tuple[str, ...]
    quoted_tokens: tuple[str, ...]
    lead_in_token_set: frozenset[str]
    quoted_token_set: frozenset[str]
    lead_in_shingles: frozenset[str]
    quoted_shingles: frozenset[str]
    token_count: int

def _mark_quote_boundaries(text: str) -> str:
    marked = text
    for pattern in _PRE_QUOTE_BOUNDARY_PATTERNS:
        marked = pattern.sub(f"\n{_QUOTE_SEPARATOR_TOKEN}\n", marked)
    for pattern in _PRE_TRANSPORT_HEADER_PATTERNS:
        marked = pattern.sub(f"\n{_QUOTE_SEPARATOR_TOKEN}\n", marked)
    return marked

@lru_cache(maxsize=50000)
def _strip_raw_transport_headers(text: str) -> str:
    stripped = _ATTACHMENT_HEADER_BLOCK_PATTERN.sub(" ", text)
    stripped = _MIME_ATTACHMENT_PLACEHOLDER_PATTERN.sub(" ", stripped)
    stripped = _RAW_TRANSPORT_HEADER_PATTERN.sub(" ", stripped)
    return _RAW_TRANSPORT_BOUNDARY_PARAMETER_PATTERN.sub(" ", stripped)

@lru_cache(maxsize=50000)
def strip_boilerplate(text: str) -> str:
    stripped = text
    for pattern in _BOILERPLATE_PATTERNS:
        stripped = pattern.sub(" ", stripped)
    return stripped

@lru_cache(maxsize=50000)
def _strip_relaxed_quote_headers(text: str) -> str:
    stripped = text
    for pattern in _RELAXED_QUOTE_HEADER_PATTERNS:
        stripped = pattern.sub(f"\n{_QUOTE_SEPARATOR_TOKEN}\n", stripped)
    return stripped

@lru_cache(maxsize=50000)
def _collapse_quote_separators(text: str) -> str:
    collapsed = re.sub(
        rf"(?:\s*\b{_QUOTE_SEPARATOR_TOKEN}\b\s*){{2,}}",
        f" {_QUOTE_SEPARATOR_TOKEN} ",
        text,
    )
    collapsed = re.sub(r"\s+", " ", collapsed)
    return collapsed.strip()

def _token_matches_anchor(token: str, target: str) -> bool:
    if token == target:
        return True
    if len(token) >= 4 and len(target) >= 4 and token.startswith(target[:4]):
        return True
    return fuzz.ratio(token, target) >= 80

def _find_anchor_start(tokens: Sequence[str], anchor: Sequence[str], *, max_gap: int = 4) -> int | None:
    tail_start = max(0, len(tokens) - 120)
    tail = tokens[tail_start:]
    if len(tail) < len(anchor):
        return None
    for start_index, token in enumerate(tail):
        if not _token_matches_anchor(token, anchor[0]):
            continue
        position = start_index + 1
        matched = True
        for target in anchor[1:]:
            found = False
            for candidate_index in range(position, min(len(tail), position + max_gap + 1)):
                if _token_matches_anchor(tail[candidate_index], target):
                    position = candidate_index + 1
                    found = True
                    break
            if not found:
                matched = False
                break
        if matched:
            return tail_start + start_index
    return None

def _truncate_footer_by_anchors(text: str) -> str:
    tokens = text.split()
    if len(tokens) < 12:
        return text
    anchor_start: int | None = None
    for anchor in _FOOTER_ANCHORS:
        start = _find_anchor_start(tokens, anchor)
        if start is None:
            continue
        if start > 0 and tokens[start - 1] in {"the", "this"}:
            start -= 1
        anchor_start = start if anchor_start is None else min(anchor_start, start)
    if anchor_start is None:
        return text
    return " ".join(tokens[:anchor_start]).strip()

def _signature_contact_line(line: str) -> bool:
    return bool(
        _SIGNATURE_CONTACT_PATTERN.search(line)
        or _SIGNATURE_DIRECT_PHONE_PATTERN.search(line)
        or _SIGNATURE_AUX_CONTACT_PATTERN.fullmatch(line)
    )

def _signature_phone_line(line: str) -> bool:
    return bool(_SIGNATURE_PHONE_PATTERN.search(line) or _SIGNATURE_DIRECT_PHONE_PATTERN.search(line))

def _signature_address_or_org_line(line: str) -> bool:
    if _SIGNATURE_AUX_ORG_PATTERN.fullmatch(line):
        return True
    if _SIGNATURE_ADDRESS_PATTERN.search(line) or _SIGNATURE_ORG_PATTERN.search(line):
        return True
    if _SIGNATURE_POSTAL_PATTERN.search(line):
        return True
    tokens = line.split()
    if 1 <= len(tokens) <= 8 and any(char.isdigit() for char in line) and sum(token.isalpha() for token in tokens) >= 2:
        return True
    return False

def _signature_name_or_signoff_line(line: str) -> bool:
    tokens = tuple(token for token in line.split() if token != _REDACTION_TOKEN)
    if not tokens or len(tokens) > 4:
        return False
    if any(token.isdigit() for token in tokens):
        return False
    if _signature_contact_line(line) or _signature_address_or_org_line(line):
        return False
    informative = sum(token.isalpha() and token not in _STOPWORDS for token in tokens)
    if len(tokens) == 1:
        return tokens[0] in _SIGNATURE_SIGNOFF_TOKENS
    return informative >= 2

def _signature_title_line(line: str) -> bool:
    tokens = line.split()
    if not 1 <= len(tokens) <= 6:
        return False
    return bool(_SIGNATURE_TITLE_PATTERN.search(line))

def _signature_image_caption_line(line: str) -> bool:
    tokens = line.split()
    if not 5 <= len(tokens) <= 12:
        return False
    return bool(_SIGNATURE_IMAGE_CAPTION_PATTERN.search(line))

def _signature_visual_placeholder_line(line: str) -> bool:
    return bool(_SIGNATURE_VISUAL_PLACEHOLDER_PATTERN.fullmatch(line))

def _signature_image_caption_tail_start(lines: Sequence[str]) -> int | None:
    for index, line in enumerate(lines):
        if not _signature_image_caption_line(line):
            continue
        following = [candidate for candidate in lines[index + 1 :] if candidate]
        if len(following) < 4:
            continue
        contact_count = sum(1 for candidate in following if _signature_contact_line(candidate))
        phone_count = sum(1 for candidate in following if _signature_phone_line(candidate))
        address_or_org_count = sum(1 for candidate in following if _signature_address_or_org_line(candidate))
        has_strong_contact_tail = (
            contact_count >= 2
            or phone_count >= 1
            or (contact_count >= 1 and address_or_org_count >= 2)
        )
        if has_strong_contact_tail and address_or_org_count >= 1:
            return index
    return None

def _truncate_signature_tail_segment(segment: str) -> str:
    if not segment:
        return ""
    lines = [re.sub(r"\s+", " ", line).strip() for line in segment.split("\n")]
    if len(lines) < 4:
        return segment.strip()

    image_tail_start = _signature_image_caption_tail_start(lines)
    if image_tail_start is not None and any(line.strip() for line in lines[:image_tail_start]):
        lines = lines[:image_tail_start]
        while lines and not lines[-1]:
            lines.pop()
        segment = "\n".join(lines).strip()
        if len(lines) < 4:
            return segment

    index = len(lines) - 1
    while index >= 0 and not lines[index]:
        index -= 1
    if index < 0:
        return ""

    tail_start: int | None = None
    contact_count = 0
    phone_count = 0
    address_or_org_count = 0
    name_or_signoff_count = 0
    title_count = 0
    seen_signature_signal = False
    blank_gap = 0

    while index >= 0:
        line = lines[index]
        if not line:
            if seen_signature_signal:
                blank_gap += 1
                if blank_gap > 3:
                    break
            index -= 1
            continue
        blank_gap = 0

        is_contact = _signature_contact_line(line)
        is_phone = _signature_phone_line(line)
        is_address_or_org = _signature_address_or_org_line(line)
        is_title = _signature_title_line(line)
        is_visual_placeholder = _signature_visual_placeholder_line(line)
        if seen_signature_signal and line == "td" and address_or_org_count >= 1:
            is_address_or_org = True
        is_name_or_signoff = _signature_name_or_signoff_line(line)
        if is_name_or_signoff and name_or_signoff_count >= 1:
            break

        if not seen_signature_signal:
            if not (is_contact or is_address_or_org or is_visual_placeholder):
                break
            seen_signature_signal = True
        elif not (is_contact or is_address_or_org or is_name_or_signoff or is_title or is_visual_placeholder):
            break

        tail_start = index
        contact_count += int(is_contact)
        phone_count += int(is_phone)
        address_or_org_count += int(is_address_or_org)
        name_or_signoff_count += int(is_name_or_signoff)
        title_count += int(is_title)
        index -= 1

    if tail_start is None:
        return segment.strip()

    has_signature_block = (
        phone_count >= 2
        or (contact_count >= 2 and address_or_org_count >= 1)
        or (contact_count >= 1 and address_or_org_count >= 2 and name_or_signoff_count >= 1)
        or (contact_count >= 1 and address_or_org_count >= 2 and title_count >= 1)
        or (address_or_org_count >= 2 and name_or_signoff_count >= 1)
    )
    if not has_signature_block:
        return segment.strip()
    if not any(line.strip() for line in lines[:tail_start]):
        return segment.strip()
    if _signature_title_line(lines[tail_start]):
        previous_index = tail_start - 1
        while previous_index >= 0 and not lines[previous_index]:
            previous_index -= 1
        if previous_index >= 0:
            previous_line = lines[previous_index]
            previous_tokens = previous_line.split()
            previous_is_signoff = len(previous_tokens) == 1 and previous_tokens[0] in _SIGNATURE_SIGNOFF_TOKENS
            if _signature_name_or_signoff_line(previous_line) and not previous_is_signoff:
                tail_start = previous_index
    previous_index = tail_start - 1
    while previous_index >= 0 and not lines[previous_index]:
        previous_index -= 1
    if previous_index >= 0 and _signature_visual_placeholder_line(lines[previous_index]):
        tail_start = previous_index
    kept_text = " ".join(line for line in lines[:tail_start] if line)
    tail_text = " ".join(line for line in lines[tail_start:] if line)
    if len(normalized_body_tokens(kept_text)) <= 2 and _SCHEDULING_FOOTER_CONTEXT_RE.search(tail_text):
        return segment.strip()

    kept_lines = lines[:tail_start]
    while kept_lines and not kept_lines[-1]:
        kept_lines.pop()
    return "\n".join(kept_lines).strip()

def _signature_only_segment(segment: str) -> bool:
    if not segment:
        return False
    lines = [re.sub(r"\s+", " ", line).strip() for line in segment.split("\n")]
    non_empty = [line for line in lines if line]
    if len(non_empty) < 2 or len(non_empty) > 14:
        return False
    first_line = non_empty[0]
    if not (
        _signature_name_or_signoff_line(first_line)
        or _signature_title_line(first_line)
        or _signature_contact_line(first_line)
    ):
        return False

    contact_count = 0
    phone_count = 0
    address_or_org_count = 0
    name_or_signoff_count = 0
    for line in non_empty:
        if len(line.split()) > 8:
            return False
        is_contact = _signature_contact_line(line)
        is_phone = _signature_phone_line(line)
        is_address_or_org = _signature_address_or_org_line(line)
        is_name_or_signoff = _signature_name_or_signoff_line(line)
        is_title = _signature_title_line(line)
        if not (is_contact or is_address_or_org or is_name_or_signoff or is_title):
            return False
        contact_count += int(is_contact)
        phone_count += int(is_phone)
        address_or_org_count += int(is_address_or_org)
        name_or_signoff_count += int(is_name_or_signoff)

    return (
        phone_count >= 2
        or (contact_count >= 2 and address_or_org_count >= 1)
        or (contact_count >= 1 and address_or_org_count >= 2 and name_or_signoff_count >= 1)
        or (address_or_org_count >= 2 and name_or_signoff_count >= 1)
    )

def _strip_signature_only_wrapper_segments(text: str) -> str:
    if not text:
        return ""
    separator_pattern = re.compile(rf"(?im)^\s*{_QUOTE_SEPARATOR_TOKEN}\s*$")
    parts = separator_pattern.split(text)
    markers = separator_pattern.findall(text)
    if not markers:
        return text.strip()

    rebuilt: list[str] = []
    for index, part in enumerate(parts):
        keep_part = bool(part.strip())
        if index == 0 and _signature_only_segment(part):
            keep_part = False
        if keep_part:
            rebuilt.append(part.strip())
        if index < len(markers):
            rebuilt.append(_QUOTE_SEPARATOR_TOKEN)
    return "\n".join(rebuilt).strip()

def _truncate_signature_tails(text: str) -> str:
    if not text:
        return ""
    separator_pattern = re.compile(rf"(?im)^\s*{_QUOTE_SEPARATOR_TOKEN}\s*$")
    parts = separator_pattern.split(text)
    markers = separator_pattern.findall(text)
    processed_parts = [_truncate_signature_tail_segment(part) for part in parts]
    rebuilt: list[str] = []
    for index, part in enumerate(processed_parts):
        if part:
            rebuilt.append(part)
        if index < len(markers):
            rebuilt.append(_QUOTE_SEPARATOR_TOKEN)
    return "\n".join(rebuilt).strip()

@lru_cache(maxsize=200000)
def _normalize_body_text(value: str | None, *, keep_quote_markers: bool) -> str:
    if not value:
        return ""
    text = html.unescape(value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = remove_source_artifact_markers(text)
    text = _REDaction_PATTERN.sub(f" {_REDACTION_TOKEN} ", text)
    text = re.sub(r"=([A-Za-z])", r"\1", text)
    text = re.sub(r"=([0-9A-Fa-f]{2})", " ", text)
    text = _mark_quote_boundaries(text)
    text = strip_boilerplate(text)
    text = _strip_raw_transport_headers(text)
    text = text.lower()
    text = text.replace("reply-to", "reply to")
    text = re.sub(r"[^a-z0-9@.\n ]+", " ", text)
    text = re.sub(r"\.{10,}", " ", text)
    text = re.sub(r"[ 	]+", " ", text)
    text = _strip_relaxed_quote_headers(text)
    text = re.sub(r"[ 	]+", " ", text)
    text = _truncate_footer_by_anchors(text)
    text = _truncate_signature_tails(text)
    text = _strip_signature_only_wrapper_segments(text)
    text = re.sub(r"\n+", "\n", text)
    text = text.replace("\n", " ")
    text = _collapse_quote_separators(text)
    if not keep_quote_markers:
        text = re.sub(rf"\b{_QUOTE_SEPARATOR_TOKEN}\b", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
    return text

@lru_cache(maxsize=200000)
def normalize_body_with_quote_markers(value: str | None) -> str:
    return _normalize_body_text(value, keep_quote_markers=True)


@lru_cache(maxsize=200000)
def normalize_body_from_quote_marked_text(text: str | None) -> str:
    text = re.sub(rf"\b{_QUOTE_SEPARATOR_TOKEN}\b", " ", text or "")
    return re.sub(r"\s+", " ", text).strip()


@lru_cache(maxsize=200000)
def normalize_body(value: str | None) -> str:
    """Normalize an email body for fuzzy matching.

    The goal is recall rather than perfect round-tripping: we lowercase, collapse whitespace,
    remove common transport artifacts, strip repeated boilerplate, and keep quoted content when
    it carries useful thread signal.
    """

    return normalize_body_from_quote_marked_text(normalize_body_with_quote_markers(value))

@lru_cache(maxsize=200000)
def normalized_body_tokens(text: str) -> tuple[str, ...]:
    tokens: list[str] = []
    for token in text.split():
        if token == _QUOTE_SEPARATOR_TOKEN:
            continue
        if len(token) <= 1 or token.isdigit() or token in _STOPWORDS:
            continue
        tokens.append(token)
    return tuple(tokens)

@lru_cache(maxsize=200000)
def normalized_body_shingles(text: str, *, n: int = 3) -> frozenset[str]:
    tokens = normalized_body_tokens(text)
    if not tokens:
        return frozenset()
    if len(tokens) <= n:
        return frozenset(tokens)
    return frozenset(" ".join(tokens[index : index + n]) for index in range(len(tokens) - n + 1))

def body_tokens(value: str | None) -> list[str]:
    return list(normalized_body_tokens(normalize_body(value)))

def body_shingles(value: str | None, *, n: int = 3) -> frozenset[str]:
    return normalized_body_shingles(normalize_body(value), n=n)

def split_body_views(
    text: str,
    *,
    short_body_token_limit: int = 5,
    very_short_body_token_limit: int = 2,
) -> BodyViews:
    normalized = re.sub(r"\s+", " ", text or "").strip()
    if not normalized:
        return BodyViews(
            full_text="",
            lead_in_text="",
            quoted_text="",
            tokens=(),
            token_set=frozenset(),
            shingles=frozenset(),
            is_low_information=True,
            is_very_short=True,
            lead_in_tokens=(),
            quoted_tokens=(),
            lead_in_token_set=frozenset(),
            quoted_token_set=frozenset(),
            lead_in_shingles=frozenset(),
            quoted_shingles=frozenset(),
            token_count=0,
        )

    raw_parts = re.split(rf"\b{_QUOTE_SEPARATOR_TOKEN}\b", normalized)
    clean_parts = [re.sub(r"\s+", " ", part).strip() for part in raw_parts]
    full_text = " ".join(part for part in clean_parts if part).strip()
    if len(clean_parts) == 1:
        lead_in_text = full_text
        quoted_text = ""
    else:
        lead_in_text = clean_parts[0]
        quoted_text = " ".join(part for part in clean_parts[1:] if part).strip()

    tokens = normalized_body_tokens(full_text)
    lead_in_tokens = normalized_body_tokens(lead_in_text)
    quoted_tokens = normalized_body_tokens(quoted_text)
    token_set = frozenset(tokens)
    lead_in_token_set = frozenset(lead_in_tokens)
    quoted_token_set = frozenset(quoted_tokens)

    return BodyViews(
        full_text=full_text,
        lead_in_text=lead_in_text,
        quoted_text=quoted_text,
        tokens=tokens,
        token_set=token_set,
        shingles=normalized_body_shingles(full_text),
        is_low_information=len(tokens) <= short_body_token_limit,
        is_very_short=len(tokens) <= very_short_body_token_limit,
        lead_in_tokens=lead_in_tokens,
        quoted_tokens=quoted_tokens,
        lead_in_token_set=lead_in_token_set,
        quoted_token_set=quoted_token_set,
        lead_in_shingles=normalized_body_shingles(lead_in_text),
        quoted_shingles=normalized_body_shingles(quoted_text),
        token_count=len(tokens),
    )

def document_body(doc_bodies: Iterable[str]) -> str:
    normalized_bodies: list[str] = []
    for body in doc_bodies:
        normalized = normalize_body(body)
        if normalized:
            normalized_bodies.append(normalized)
    return "\n".join(normalized_bodies)
