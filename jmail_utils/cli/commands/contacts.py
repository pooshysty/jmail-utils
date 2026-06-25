"""Contact-resolution CLI command handlers.

This module owns ``jmail contacts`` behavior. It consumes participant entity
maps and contact query strings, resolves them to search scopes, and prints the
terms that search would use. It does not mutate entity maps except when the
caller explicitly asks missing maps to be bootstrapped through shared helpers.
"""

from __future__ import annotations

import argparse
import sys

from jmail_utils.search.contacts import resolve_contact_matches
from jmail_utils.cli.commands.common import _entity_tables_dir, _existing_entity_tables_for_query


def _cmd_resolve_contact(args: argparse.Namespace) -> int:
    _existing_entity_tables_for_query(args, required=True)
    matches = resolve_contact_matches(_entity_tables_dir(args), args.contact)
    if not matches:
        print("No participant entity rows matched", file=sys.stderr)
        return 1
    for match in matches:
        scope = match.scope
        print(f"query: {match.query}")
        print(f"  matched_via: {match.matched_via}")
        print(f"  scope_type: {scope.scope_type}")
        print(f"  contact_id: {scope.contact_id}")
        print(f"  contact_name: {scope.contact_canonical_name}")
        if scope.address_id:
            print(f"  address_id: {scope.address_id}")
        if scope.address_canonical_email:
            print(f"  address_email: {scope.address_canonical_email}")
        print(f"  total_occurrences: {scope.total_occurrences}")
        print("  search_terms:")
        for term in scope.search_terms:
            print(f"    - {term}")
        print()
    return 0
