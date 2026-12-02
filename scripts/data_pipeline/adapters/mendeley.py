"""Adaptador de Mendeley Help Desk Tickets (DOI 10.17632/btm76zndnt).

Fuentes: `issues.csv`, `sample_utterances.csv` e `issues_change_history.csv`. Reglas completas y
limitaciones en `scripts/data_pipeline/README.md`.
"""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from common.normalize import excerpt, normalize_integer_id, normalize_timestamp

from adapters.base import Extraction, TicketCandidate

SOURCE_SYSTEM = "mendeley-helpdesk"
TRANSFORM_VERSION = "1.0.0"
SHORT_DESCRIPTION_MAX = 160
FRAGMENT_SEPARATOR = "\n"

ISSUES_FILE = "issues.csv"
UTTERANCES_FILE = "sample_utterances.csv"
CHANGES_FILE = "issues_change_history.csv"

COMMENT_PREFIX = "comment:"
CHANGE_PREFIX = "change:"

# Estado de origen -> valor aceptado por la normalización de la feature 001 (research R-08).
STATUS_MAP: dict[str, str] = {
    "open": "new",
    "to_do": "new",
    "in_progress": "in_progress",
    "in_review": "in_progress",
    "under_review": "in_progress",
    "validation": "in_progress",
    "reopened": "in_progress",
    "waiting": "on_hold",
    "pending_deployment": "on_hold",
    "pending_customer_approval": "on_hold",
    "resolved": "resolved",
    "resolved_under_monitoring": "resolved",
    "approved": "resolved",
    "done": "resolved",
    "closed": "closed",
    "cancelled": "canceled",
    "rejected": "canceled",
}

_CHANGE_LABELS = {"status": "Status", "assignee": "Assignee"}


class _SourceFormatError(Exception):
    pass


@dataclass
class _Comment:
    comment_id: str
    seq: int
    author: str | None
    role: str | None
    created: str | None
    private: bool | None
    text: str
    consistent: bool
    fragments_dropped: int

    @property
    def sort_key(self) -> tuple[int, int]:
        return self.seq, int(self.comment_id)


def _read_csv(path: Path, required: tuple[str, ...]):
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in required if column not in (reader.fieldnames or [])]
        if missing:
            raise _SourceFormatError(f"{path.name}: faltan columnas {', '.join(missing)}")
        yield from reader


def _parse_private(raw: str | None) -> bool | None:
    value = (raw or "").strip()
    if value in {"1", "1.0"}:
        return True
    if value in {"0", "0.0"}:
        return False
    return None


def _clean(raw: str | None) -> str | None:
    value = (raw or "").strip()
    return value or None


def map_status(source_status: str | None) -> str | None:
    return STATUS_MAP.get((source_status or "").strip().casefold())


def assemble_comment(comment_id: str, seq: int, rows: list[dict[str, str]]) -> _Comment:
    """Reconstruye un comentario ordenando por `utr_seq` y descartando fragmentos vacíos."""
    ordered = sorted(rows, key=lambda row: int(normalize_integer_id(row["utr_seq"]) or 0))
    fragments = [(row["actionbody"] or "").strip() for row in ordered]
    kept = [fragment for fragment in fragments if fragment]
    metadata = {
        field: {(row[field] or "").strip() for row in rows}
        for field in ("author", "created", "is_private", "author_role")
    }
    first = ordered[0]
    return _Comment(
        comment_id=comment_id,
        seq=seq,
        author=_clean(first["author"]),
        role=_clean(first["author_role"]),
        created=normalize_timestamp(first["created"]),
        private=_parse_private(first["is_private"]),
        text=FRAGMENT_SEPARATOR.join(kept),
        consistent=all(len(values) == 1 for values in metadata.values()),
        fragments_dropped=len(fragments) - len(kept),
    )


def _read_comments(path: Path, stats: Counter[str]) -> dict[str, list[_Comment]]:
    grouped: dict[str, dict[tuple[int, str], list[dict[str, str]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    required = (
        "issueid", "id", "comment_seq", "utr_seq", "author", "created", "is_private",
        "actionbody", "author_role",
    )  # fmt: skip
    for row in _read_csv(path, required):
        stats["utterance_rows"] += 1
        issue_id = normalize_integer_id(row["issueid"])
        comment_id = normalize_integer_id(row["id"])
        seq = normalize_integer_id(row["comment_seq"])
        if None in (issue_id, comment_id, seq) or normalize_integer_id(row["utr_seq"]) is None:
            stats["utterance_rows_invalid_ids"] += 1
            continue
        grouped[issue_id][(int(seq), comment_id)].append(row)  # type: ignore[index,arg-type]
    return {
        issue_id: sorted(
            (assemble_comment(cid, seq, rows) for (seq, cid), rows in comments.items()),
            key=lambda comment: comment.sort_key,
        )
        for issue_id, comments in grouped.items()
    }


def closed_at_from_changes(issue_status: str, status_changes: list[dict[str, str]]) -> str | None:
    """Inicio de la racha final de cambios a `closed`, si el estado final del ticket es `closed`."""
    if issue_status.strip().casefold() != "closed" or not status_changes:
        return None
    ordered = _ordered_changes(status_changes)
    if ordered[-1][2] != "closed":
        return None
    start = len(ordered) - 1
    while start > 0 and ordered[start - 1][2] == "closed":
        start -= 1
    return ordered[start][0]


def _ordered_changes(changes: list[dict[str, str]]) -> list[tuple[str, int, str]]:
    parsed = []
    for change in changes:
        moment = normalize_timestamp(change["created"])
        change_id = normalize_integer_id(change["id"])
        if moment is not None and change_id is not None:
            parsed.append((moment, int(change_id), (change["value"] or "").strip().casefold()))
    return sorted(parsed)


class MendeleyAdapter:
    name = "mendeley"
    dataset_name = "Mendeley Help Desk Tickets"
    source_system = SOURCE_SYSTEM
    transform_version = TRANSFORM_VERSION
    source_files = (ISSUES_FILE, UTTERANCES_FILE, CHANGES_FILE)
    field_derivations = {
        "external_id": "issues.id sin sufijo '.0'",
        "description": "comentario público inicial del reporter, reconstruido de las utterances",
        "short_description": f"extracto (máx. {SHORT_DESCRIPTION_MAX} caracteres) de description",
        "summary": "siempre null (no se generan resúmenes)",
        "category": "issue_type (naturaleza del ticket, no categoría funcional)",
        "priority": "issue_priority; 'unknown' -> null",
        "assignment_group": "siempre null (issue_assignee/issue_proj no son equipos de asignación)",
        "status": "issue_status mapeado explícitamente a los estados de la feature 001",
        "opened_at": "issue_created (UTC)",
        "resolved_at": "issue_resolution_date (UTC)",
        "closed_at": "inicio de la racha final de cambios a 'closed' si el estado final es closed",
        "history": "comentarios públicos posteriores + cambios de estado/asignación (sistema)",
        "resolutions": "siempre vacías; solo mediante revisión manual explícita",
    }

    def extract(self, input_dir: Path) -> Extraction:
        stats: Counter[str] = Counter()
        try:
            comments_by_issue = _read_comments(input_dir / UTTERANCES_FILE, stats)
            eligible, exclusions, read = self._select_eligible(
                input_dir / ISSUES_FILE, comments_by_issue, stats
            )
            changes = self._read_changes(input_dir / CHANGES_FILE, set(eligible), stats)
        except _SourceFormatError as error:
            raise ValueError(str(error)) from None
        self._count_comment_stats(comments_by_issue, stats)
        stats["utterance_tickets"] = len(comments_by_issue)
        candidates = [
            self._build_candidate(
                issue_id, eligible[issue_id], comments_by_issue[issue_id], changes.get(issue_id, [])
            )
            for issue_id in sorted(eligible, key=int)
        ]
        return Extraction(read, candidates, exclusions, dict(sorted(stats.items())))

    def _select_eligible(
        self,
        path: Path,
        comments_by_issue: dict[str, list[_Comment]],
        stats: Counter[str],
    ) -> tuple[dict[str, dict[str, str]], Counter[str], int]:
        exclusions: Counter[str] = Counter()
        rows_by_id: dict[str, list[dict[str, str]]] = defaultdict(list)
        invalid_ids = 0
        read = 0
        status_counts: Counter[str] = Counter()
        required = (
            "id", "issue_type", "issue_priority", "issue_created", "issue_resolution_date",
            "issue_resolution", "issue_status",
        )  # fmt: skip
        for row in _read_csv(path, required):
            read += 1
            status_counts[(row["issue_status"] or "").strip() or "<empty>"] += 1
            issue_id = normalize_integer_id(row["id"])
            if issue_id is None:
                invalid_ids += 1
                continue
            rows_by_id[issue_id].append(row)
        stats["issues_rows"] = read
        stats["utterance_tickets_missing_in_issues"] = len(set(comments_by_issue) - set(rows_by_id))
        for status, count in status_counts.items():
            stats[f"issues_status:{status}"] = count
        # Tickets sin conversación: son la inmensa mayoría y se excluyen en bloque.
        no_conversation = sum(
            len(rows) for i, rows in rows_by_id.items() if i not in comments_by_issue
        )
        if no_conversation:
            exclusions["no_conversation_utterances"] = no_conversation
        if invalid_ids:
            exclusions["invalid_issue_id"] = invalid_ids
        eligible: dict[str, dict[str, str]] = {}
        for issue_id, comments in comments_by_issue.items():
            rows = rows_by_id.get(issue_id)
            if not rows:
                continue
            if len(rows) > 1:
                exclusions["duplicate_issue_id"] += len(rows)
                continue
            reason = self._exclusion_reason(rows[0], comments, stats)
            if reason:
                exclusions[reason] += 1
            else:
                eligible[issue_id] = rows[0]
        return eligible, exclusions, read

    @staticmethod
    def _public_comments(comments: list[_Comment]) -> list[_Comment]:
        return [comment for comment in comments if comment.private is False]

    def _exclusion_reason(
        self, issue: dict[str, str], comments: list[_Comment], stats: Counter[str]
    ) -> str | None:
        public = self._public_comments(comments)
        if not public:
            return "no_public_comment"
        initial = public[0]
        if initial.role != "reporter":
            return "initial_comment_not_from_reporter"
        stats["tickets_initial_public_comment_from_reporter"] += 1
        if not initial.consistent:
            return "initial_comment_inconsistent"
        if not initial.text:
            return "initial_comment_empty"
        if map_status(issue["issue_status"]) is None:
            return "unmapped_status"
        return None

    @staticmethod
    def _count_comment_stats(
        comments_by_issue: dict[str, list[_Comment]], stats: Counter[str]
    ) -> None:
        for comments in comments_by_issue.values():
            for comment in comments:
                stats["comments_total"] += 1
                if comment.private is None:
                    stats["comments_unknown_privacy"] += 1
                elif comment.private:
                    stats["comments_private"] += 1
                else:
                    stats["comments_public"] += 1
                if not comment.consistent:
                    stats["comments_inconsistent"] += 1

    @staticmethod
    def _read_changes(
        path: Path, wanted: set[str], stats: Counter[str]
    ) -> dict[str, list[dict[str, str]]]:
        changes: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in _read_csv(path, ("id", "issueid", "field", "value", "created")):
            stats["change_rows"] += 1
            stats[f"change_rows:{row['field']}"] += 1
            issue_id = normalize_integer_id(row["issueid"])
            if issue_id in wanted:
                changes[issue_id].append(row)  # type: ignore[index]
        return changes

    def _build_candidate(
        self,
        issue_id: str,
        issue: dict[str, str],
        comments: list[_Comment],
        changes: list[dict[str, str]],
    ) -> TicketCandidate:
        counters: Counter[str] = Counter()
        public = self._public_comments(comments)
        initial, later = public[0], public[1:]
        counters["comments_private_excluded"] = len(comments) - len(public)
        counters["comments_reconstructed"] = 1
        counters["empty_fragments_dropped"] = sum(c.fragments_dropped for c in comments)
        history: list[tuple[str, int, dict[str, Any]]] = []
        for comment in later:
            entry = self._comment_entry(comment, counters)
            if entry is not None:
                history.append((entry["entry_at"], 0, entry))
        status_changes = [change for change in changes if change["field"] == "status"]
        for change in changes:
            entry = self._change_entry(change, counters)
            if entry is not None:
                history.append((entry["entry_at"], 1, entry))
        history.sort(key=lambda item: (item[0], item[1], item[2]["external_id"]))
        closed_at = closed_at_from_changes(issue["issue_status"], status_changes)
        counters["closed_at_derived" if closed_at else "closed_at_not_determinable"] += 1
        priority = _clean(issue["issue_priority"])
        category = _clean(issue["issue_type"])
        ticket = {
            "external_id": issue_id,
            "short_description": excerpt(initial.text, SHORT_DESCRIPTION_MAX),
            "description": initial.text,
            "summary": None,
            "status": map_status(issue["issue_status"]),
            "category": category,
            "priority": None if priority and priority.casefold() == "unknown" else priority,
            "assignment_group": None,
            "opened_at": normalize_timestamp(issue["issue_created"]),
            "resolved_at": normalize_timestamp(issue["issue_resolution_date"]),
            "closed_at": closed_at,
            "history": [entry for _, _, entry in history],
            "resolutions": [],
        }
        refs = frozenset(f"{COMMENT_PREFIX}{c.comment_id}" for c in public)
        stratum = (
            category or "none",
            ticket["priority"] or "none",
            _clean(issue["issue_resolution"]) or "none",
        )
        return TicketCandidate(issue_id, ticket, stratum, refs, counters)

    @staticmethod
    def _comment_entry(comment: _Comment, counters: Counter[str]) -> dict[str, Any] | None:
        if not comment.consistent:
            counters["comments_excluded_inconsistent"] += 1
        elif not comment.text:
            counters["comments_excluded_empty"] += 1
        elif comment.created is None:
            counters["comments_excluded_invalid_date"] += 1
        else:
            counters["comments_reconstructed"] += 1
            counters["history_comments"] += 1
            author = ":".join(part for part in (comment.role, comment.author) if part)
            return {
                "external_id": f"{COMMENT_PREFIX}{comment.comment_id}",
                "entry_at": comment.created,
                "author": author or None,
                "entry_type": "comment",
                "content": comment.text,
            }
        return None

    @staticmethod
    def _change_entry(change: dict[str, str], counters: Counter[str]) -> dict[str, Any] | None:
        label = _CHANGE_LABELS.get(change["field"])
        change_id = normalize_integer_id(change["id"])
        moment = normalize_timestamp(change["created"])
        value = (change["value"] or "").strip()
        if label is None or change_id is None or moment is None or not value:
            counters["system_changes_skipped"] += 1
            return None
        counters[f"history_system_changes:{change['field']}"] += 1
        return {
            "external_id": f"{CHANGE_PREFIX}{change_id}",
            "entry_at": moment,
            "author": None,
            "entry_type": None,
            "content": f'[SYSTEM] {label} changed to "{value}"',
        }
