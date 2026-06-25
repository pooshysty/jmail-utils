from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_message
from jmail_utils.repair.cluster.heuristics.templates import (
    template_anchor_values_for_prepared_message,
    template_families_for_prepared_message,
)
from jmail_utils.core.models import EmailMessage


def test_shipping_template_ship_to_anchor_is_canonicalized() -> None:
    message = EmailMessage(
        row_id="row-1",
        doc_id="doc-1",
        message_index=0,
        sent_at=None,
        subject="Your order is on its way",
        sender="Amazon <auto-confirm@amazon.com>",
        body="Ship To: John Doe, 1 Main St\nOrder Number: ABCD1234",
    )
    prepared = prepare_message(message, MergeConfig())
    families = template_families_for_prepared_message(prepared)

    assert "shipping_notification" in families
    assert "transaction_ship_to:john doe" in template_anchor_values_for_prepared_message(prepared, families)
