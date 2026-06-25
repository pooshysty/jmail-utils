"""Document hydration and document-level metadata aggregation."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Sequence

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.datetime import parse_datetime
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.provenance import classify_source_metadata


class CorpusDocuments:
    """Fetch hydrated document objects from corpus rows."""

    def __init__(self, connection: CorpusConnection) -> None:
        self._connection = connection

    def available_doc_ids(self, doc_ids: Sequence[str]) -> set[str]:
        if not doc_ids:
            return set()
        placeholders = ", ".join("?" for _ in doc_ids)
        query = f"SELECT DISTINCT doc_id FROM {self._connection.relation_sql} WHERE doc_id IN ({placeholders})"
        return {str(row[0]) for row in self._connection.connection.execute(query, list(doc_ids)).fetchall()}

    def fetch_documents(self, doc_ids: Sequence[str]) -> list[EmailDocument]:
        if not doc_ids:
            return []
        placeholders = ", ".join("?" for _ in doc_ids)
        attachments_sql = self._connection.sql_value("attachments") if self._connection.has_column("attachments") else "NULL"
        message_index_sql = "message_index" if self._connection.has_column("message_index") else "NULL"
        account_sql = "account_email" if self._connection.has_column("account_email") else "NULL"
        folder_sql = "folder_path" if self._connection.has_column("folder_path") else "NULL"
        drop_sql = "email_drop_id" if self._connection.has_column("email_drop_id") else "NULL"
        release_sql = "release_batch" if self._connection.has_column("release_batch") else "NULL"
        promo_sql = "is_promotional" if self._connection.has_column("is_promotional") else "NULL"
        epstein_sql = "epstein_is_sender" if self._connection.has_column("epstein_is_sender") else "NULL"
        participants_sql = self._connection.sql_value("all_participants") if self._connection.has_column("all_participants") else "''"
        query = f"""
        SELECT
            cast(id AS VARCHAR) AS id,
            cast(doc_id AS VARCHAR) AS doc_id,
            {message_index_sql} AS message_index,
            sent_at,
            subject,
            sender,
            {self._connection.body_expression()} AS body,
            {self._connection.sql_value('to_recipients')} AS to_recipients,
            {self._connection.sql_value('cc_recipients')} AS cc_recipients,
            {self._connection.sql_value('bcc_recipients')} AS bcc_recipients,
            {participants_sql} AS all_participants,
            {account_sql} AS account_email,
            {folder_sql} AS folder_path,
            {drop_sql} AS email_drop_id,
            {release_sql} AS release_batch,
            {promo_sql} AS is_promotional,
            {epstein_sql} AS epstein_is_sender,
            {attachments_sql} AS attachments
        FROM {self._connection.relation_sql}
        WHERE doc_id IN ({placeholders})
        ORDER BY doc_id, message_index NULLS LAST, {self._connection.sent_ts_expression()} NULLS LAST, id
        """
        rows = self._connection.connection.execute(query, list(doc_ids)).fetchall()

        grouped_rows: dict[str, list[EmailMessage]] = defaultdict(list)
        metadata_sets: dict[str, dict[str, set[Any]]] = defaultdict(
            lambda: {
                "account_email": set(),
                "folder_path": set(),
                "email_drop_id": set(),
                "release_batch": set(),
                "is_promotional": set(),
                "epstein_is_sender": set(),
                "row_source_keys": set(),
            }
        )
        for (
            row_id,
            doc_id,
            message_index,
            sent_at,
            subject,
            sender,
            body,
            to_recipients,
            cc_recipients,
            bcc_recipients,
            all_participants,
            account_email,
            folder_path,
            email_drop_id,
            release_batch,
            is_promotional,
            epstein_is_sender,
            attachments,
        ) in rows:
            grouped_rows[str(doc_id)].append(
                EmailMessage(
                    row_id=str(row_id) if row_id is not None else None,
                    doc_id=str(doc_id),
                    message_index=int(message_index) if message_index not in (None, "") else None,
                    sent_at=parse_datetime(sent_at),
                    subject=subject,
                    sender=sender,
                    body=body or "",
                    metadata={
                        "to_recipients": to_recipients,
                        "cc_recipients": cc_recipients,
                        "bcc_recipients": bcc_recipients,
                        "all_participants": all_participants,
                        "is_promotional": is_promotional,
                        "epstein_is_sender": epstein_is_sender,
                        "attachments": attachments,
                    },
                )
            )
            doc_metadata = metadata_sets[str(doc_id)]
            if account_email not in (None, ""):
                doc_metadata["account_email"].add(account_email)
            if folder_path not in (None, ""):
                doc_metadata["folder_path"].add(folder_path)
            if email_drop_id not in (None, ""):
                doc_metadata["email_drop_id"].add(email_drop_id)
            if release_batch not in (None, ""):
                doc_metadata["release_batch"].add(release_batch)
            if is_promotional not in (None, ""):
                doc_metadata["is_promotional"].add(bool(is_promotional))
            if epstein_is_sender not in (None, ""):
                doc_metadata["epstein_is_sender"].add(bool(epstein_is_sender))
            doc_metadata["row_source_keys"].add(
                classify_source_metadata(
                    doc_id=str(doc_id),
                    account_email=account_email,
                    email_drop_id=email_drop_id,
                    release_batch=release_batch,
                ).source_key
            )

        documents: list[EmailDocument] = []
        for doc_id in doc_ids:
            doc_key = str(doc_id)
            if doc_key not in grouped_rows:
                continue
            doc_metadata = metadata_sets[doc_key]
            row_source_keys = tuple(sorted(doc_metadata["row_source_keys"]))
            document_source_key = (
                row_source_keys[0]
                if len(row_source_keys) == 1
                else "mixed_provenance" if row_source_keys else "unknown"
            )
            account_emails = tuple(sorted(doc_metadata["account_email"]))
            folder_paths = tuple(sorted(doc_metadata["folder_path"]))
            email_drop_ids = tuple(sorted(doc_metadata["email_drop_id"]))
            release_batches = tuple(sorted(doc_metadata["release_batch"]))
            metadata = {
                "account_email": account_emails[0] if len(account_emails) == 1 else None,
                "account_emails": account_emails,
                "folder_path": folder_paths[0] if len(folder_paths) == 1 else None,
                "folder_paths": folder_paths,
                "email_drop_id": email_drop_ids[0] if len(email_drop_ids) == 1 else None,
                "email_drop_ids": email_drop_ids,
                "release_batch": release_batches[0] if len(release_batches) == 1 else None,
                "release_batches": release_batches,
                "is_promotional": any(doc_metadata["is_promotional"]),
                "epstein_is_sender": any(doc_metadata["epstein_is_sender"]),
                "row_source_keys": row_source_keys,
                "document_source_key": document_source_key,
            }
            documents.append(EmailDocument(doc_id=doc_key, messages=tuple(grouped_rows[doc_key]), metadata=metadata))
        return documents

    def get_document(self, doc_id: str) -> EmailDocument | None:
        documents = self.fetch_documents([doc_id])
        return documents[0] if documents else None


__all__ = ["CorpusDocuments"]
