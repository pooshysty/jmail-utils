from __future__ import annotations

from datetime import datetime, timezone

from jmail_utils.repair.cluster.heuristics.engine import compare_documents
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.core.models import EmailDocument, EmailMessage



def _message(
    *,
    row_id: str,
    doc_id: str,
    sent_at: str,
    subject: str | None,
    sender: str | None,
    body: str,
    message_index: int = 0,
) -> EmailMessage:
    return EmailMessage(
        row_id=row_id,
        doc_id=doc_id,
        message_index=message_index,
        sent_at=datetime.fromisoformat(sent_at.replace("Z", "+00:00")).astimezone(timezone.utc),
        subject=subject,
        sender=sender,
        body=body,
    )



def _document(doc_id: str, message: EmailMessage) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=(message,))


_COMMON_SHIPMENT_TEMPLATE = """
Your order is on its way.
Items in this shipment:
Widget Deluxe
You can track your package and view the latest delivery updates in Your Orders.
Thanks for shopping with Amazon.
""".strip()



def test_conflicting_order_identifiers_block_transactional_template_false_positive() -> None:
    left = _document(
        "ship-1",
        _message(
            row_id="ship-1-0",
            doc_id="ship-1",
            sent_at="2024-01-03T10:00:00Z",
            subject="Your order is on its way",
            sender="Amazon.com <ship-confirm@amazon.com>",
            body=f"{_COMMON_SHIPMENT_TEMPLATE}\n\nOrder #111-7056131-1901806\n",
        ),
    )
    right = _document(
        "ship-2",
        _message(
            row_id="ship-2-0",
            doc_id="ship-2",
            sent_at="2024-01-03T10:12:00Z",
            subject="Your order is on its way",
            sender="Amazon.com <ship-confirm@amazon.com>",
            body=f"{_COMMON_SHIPMENT_TEMPLATE}\n\nOrder #111-9318056-5766647\n",
        ),
    )

    comparison = compare_documents(left, right, MergeConfig())

    assert comparison.conflicting_strong_identifiers is True
    assert comparison.is_related is False
    assert comparison.reasons == ()



def test_matching_order_identifiers_still_allow_true_duplicate_link() -> None:
    left = _document(
        "ship-1",
        _message(
            row_id="ship-1-0",
            doc_id="ship-1",
            sent_at="2024-01-03T10:00:00Z",
            subject="Your order is on its way",
            sender="Amazon.com <ship-confirm@amazon.com>",
            body=f"{_COMMON_SHIPMENT_TEMPLATE}\n\nOrder #111-7056131-1901806\n",
        ),
    )
    right = _document(
        "ship-1-dup",
        _message(
            row_id="ship-1-dup-0",
            doc_id="ship-1-dup",
            sent_at="2024-01-03T10:04:00Z",
            subject="Re: Your order is on its way",
            sender="Amazon.com <ship-confirm@amazon.com>",
            body=f"{_COMMON_SHIPMENT_TEMPLATE}\n\nOrder number 111-7056131-1901806\n",
        ),
    )

    comparison = compare_documents(left, right, MergeConfig())

    assert comparison.conflicting_strong_identifiers is False
    assert comparison.is_related is True
    assert "strong_body_overlap" in comparison.reasons or "body_overlap_plus_metadata" in comparison.reasons
