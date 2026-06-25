"""Raw singleton fragment materialization for recovery."""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage, sort_messages

from jmail_utils.repair.cluster.heuristics.engine import merge_cluster
from jmail_utils.repair.cluster.recovery.constants import _FRAGMENT_SUFFIX_RE
from jmail_utils.repair.cluster.recovery.models import AssignmentRecord, RecoveredComponent

def _batched(values: Sequence[str], batch_size: int) -> Iterable[list[str]]:
    batch_size = max(1, int(batch_size))
    for start in range(0, len(values), batch_size):
        yield list(values[start : start + batch_size])


def _copy_message_for_doc(message: EmailMessage, doc_id: str) -> EmailMessage:
    return EmailMessage(
        row_id=message.row_id,
        doc_id=doc_id,
        message_index=message.message_index,
        sent_at=message.sent_at,
        subject=message.subject,
        sender=message.sender,
        body=message.body,
        metadata=dict(message.metadata),
    )



def _normalize_component_mode(mode: str | None) -> str:
    raw_value = str(mode or "split_recluster").strip().lower().replace("-", "_")
    aliases = {
        "split": "split_recluster",
        "split_recluster": "split_recluster",
        "current": "split_recluster",
        "root": "root_doc",
        "root_doc": "root_doc",
    }
    normalized = aliases.get(raw_value)
    if normalized is None:
        raise ValueError(f"unsupported risky-singleton component mode: {mode}")
    return normalized


def _is_raw_singleton_record(record: AssignmentRecord, cluster_sizes: Mapping[str, int]) -> bool:
    return int(cluster_sizes.get(record.cluster_id, 0)) == 1 and not record.source_doc_id

def _fragment_ordinal(doc_id: str, source_doc_id: str) -> int | None:
    if not doc_id.startswith(f"{source_doc_id}::"):
        return None
    match = _FRAGMENT_SUFFIX_RE.search(doc_id)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _materialize_fragment_document(raw_document: EmailDocument, target_doc_id: str) -> EmailDocument | None:
    ordinal = _fragment_ordinal(target_doc_id, raw_document.doc_id)
    if ordinal is None:
        return None
    messages = sort_messages(raw_document.messages)
    if ordinal < 0 or ordinal >= len(messages):
        return None
    message = messages[ordinal]
    return EmailDocument(
        doc_id=target_doc_id,
        messages=(_copy_message_for_doc(message, target_doc_id),),
        metadata={
            **raw_document.metadata,
            "source_doc_id": raw_document.doc_id,
            "recovered_fragment": True,
            "fragment_ordinal": ordinal,
            "source_doc_message_count": len(raw_document.messages),
        },
    )


def _materialize_records_for_raw_document(
    raw_document: EmailDocument,
    records: Sequence[AssignmentRecord],
) -> list[tuple[AssignmentRecord, EmailDocument]]:
    materialized: list[tuple[AssignmentRecord, EmailDocument]] = []
    for record in records:
        if record.doc_id == raw_document.doc_id:
            materialized.append((record, raw_document))
            continue
        fragment = _materialize_fragment_document(raw_document, record.doc_id)
        if fragment is not None:
            materialized.append((record, fragment))
    return materialized


def explode_document_for_recovery(document: EmailDocument) -> list[EmailDocument]:
    exploded: list[EmailDocument] = []
    for index, message in enumerate(sort_messages(document.messages)):
        doc_id = f"{document.doc_id}::recovered:{index:03d}"
        exploded.append(
            EmailDocument(
                doc_id=doc_id,
                messages=(_copy_message_for_doc(message, doc_id),),
                metadata={
                    **document.metadata,
                    "source_doc_id": document.doc_id,
                    "recovered_from_risky_singleton": True,
                    "recovered_message_ordinal": index,
                    "source_doc_message_count": len(document.messages),
                },
            )
        )
    return exploded


def _component_document(source_doc_id: str, component_index: int, cluster) -> EmailDocument:
    merged = merge_cluster(cluster.documents)
    return EmailDocument(
        doc_id=f"{source_doc_id}::component:{component_index:03d}",
        messages=tuple(merged.messages),
        metadata={
            "source_doc_id": source_doc_id,
            "component_index": component_index,
            "component_doc_ids": tuple(sorted(cluster.doc_ids)),
        },
    )


def _whole_document_component(document: EmailDocument) -> RecoveredComponent:
    return RecoveredComponent(
        source_doc_id=document.doc_id,
        component_index=0,
        component_doc_ids=(document.doc_id,),
        document=document,
        message_count=len(document.messages),
    )
