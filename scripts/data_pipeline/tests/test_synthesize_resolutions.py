import json
import tempfile
import unittest
from pathlib import Path

import synthesize_resolutions as synth
from adapters.base import TicketCandidate
from common.resolutions import SYNTHETIC_STATUS, apply_reviewed_resolutions


def comment(comment_id, text, role="assignee:ag1"):
    return {
        "external_id": f"comment:{comment_id}",
        "entry_at": "2022-01-01T00:00:00Z",
        "author": role,
        "entry_type": "comment",
        "content": text,
    }


def ticket(ticket_id="1", history=None, description="Cannot log in"):
    return {
        "external_id": ticket_id,
        "description": description,
        "history": history
        if history is not None
        else [comment(10, "Reset the profile, works now")],
        "resolutions": [],
    }


def fake_complete(answer):
    calls = []

    def complete(messages, allowed_ids):
        calls.append((messages, list(allowed_ids)))
        return answer, {"prompt_tokens": 100, "completion_tokens": 20}

    complete.calls = calls
    return complete


GOOD = {
    "has_resolution": True,
    "solution": "Reset the user profile.",
    "diagnosis": "",
    "source_comment_ids": ["comment:10"],
}


class EvidenceTests(unittest.TestCase):
    def test_only_public_comments_are_sent_and_system_changes_are_ignored(self):
        history = [
            {
                "external_id": "change:1",
                "entry_type": None,
                "content": '[SYSTEM] Status changed to "closed"',
            },
            comment(10, "Reset the profile"),
        ]
        text, ids = synth.build_evidence(ticket(history=history))
        self.assertEqual(ids, ["comment:10"])
        self.assertNotIn("SYSTEM", text)

    def test_author_ids_are_not_sent_only_roles(self):
        text, _ = synth.build_evidence(ticket(history=[comment(10, "ok", "assignee:zz9top")]))
        self.assertIn("(assignee)", text)
        self.assertNotIn("zz9top", text)

    def test_no_followup_comments_means_no_evidence(self):
        self.assertIsNone(synth.build_evidence(ticket(history=[])))

    def test_secrets_and_emails_are_redacted_before_sending(self):
        text, _ = synth.build_evidence(
            ticket(history=[comment(10, "use password: Hunter2 or mail bob@example.com")])
        )
        self.assertNotIn("Hunter2", text)
        self.assertNotIn("bob@example.com", text)


class ValidationTests(unittest.TestCase):
    def test_schema_restricts_citable_ids_to_the_ticket_comments(self):
        schema = synth.response_schema(["comment:10", "comment:11"])
        items = schema["properties"]["source_comment_ids"]["items"]
        self.assertEqual(items["enum"], ["comment:10", "comment:11"])
        self.assertNotIn("enum", synth.RESPONSE_SCHEMA["properties"]["source_comment_ids"]["items"])

    def test_valid_output_is_accepted(self):
        result = synth.validate_output(GOOD, ["comment:10", "comment:11"])
        self.assertEqual(result["source_comment_ids"], ["comment:10"])
        self.assertIsNone(result["diagnosis"])

    def test_output_is_rejected_when_not_supported(self):
        for bad in (
            GOOD | {"has_resolution": False},
            GOOD | {"solution": "  "},
            GOOD | {"source_comment_ids": []},
            GOOD | {"source_comment_ids": ["comment:99"]},
        ):
            self.assertIsNone(synth.validate_output(bad, ["comment:10"]))


class ProcessingTests(unittest.TestCase):
    def test_tickets_without_followup_do_not_call_the_model(self):
        complete = fake_complete(GOOD)
        outcome = synth.process_ticket(ticket(history=[]), complete)
        self.assertEqual(outcome, {"status": "none", "reason": "no_followup_comments"})
        self.assertEqual(complete.calls, [])

    def test_model_declining_leaves_the_ticket_without_resolution(self):
        outcome = synth.process_ticket(ticket(), fake_complete(GOOD | {"has_resolution": False}))
        self.assertEqual((outcome["status"], outcome["reason"]), ("none", "model_no_resolution"))

    def test_progress_allows_resuming_without_repeating_calls(self):
        complete = fake_complete(GOOD)
        with tempfile.TemporaryDirectory() as tmp:
            progress = Path(tmp) / "p.jsonl"
            synth.synthesize([ticket("1"), ticket("2")], complete, progress, workers=1)
            self.assertEqual(len(complete.calls), 2)
            outcomes, _ = synth.synthesize(
                [ticket("1"), ticket("2")], complete, progress, workers=1
            )
            self.assertEqual(len(complete.calls), 2)
            self.assertEqual(set(outcomes), {"1", "2"})

    def test_api_errors_are_counted_and_not_cached(self):
        def failing(messages, allowed_ids):
            raise synth.ApiError("HTTP 500")

        with tempfile.TemporaryDirectory() as tmp:
            progress = Path(tmp) / "p.jsonl"
            outcomes, errors = synth.synthesize([ticket("1")], failing, progress, workers=1)
            self.assertEqual((outcomes, dict(errors)), ({}, {"HTTP 500": 1}))
            self.assertEqual(progress.read_text(encoding="utf-8"), "")


class OutputTests(unittest.TestCase):
    def outcomes(self):
        return {
            "2": {
                "status": "resolved",
                "resolution": synth.validate_output(GOOD, ["comment:10"]),
                "usage": {"prompt_tokens": 5, "completion_tokens": 1},
            },
            "10": {"status": "none", "reason": "no_followup_comments"},
        }

    def test_entries_are_synthetic_never_confirmed_and_labelled(self):
        document = synth.build_output(self.outcomes(), "m", "manifest.json")
        entry = document["resolutions"][0]
        self.assertEqual(len(document["resolutions"]), 1)
        self.assertEqual(entry["id"], "synth-2")
        self.assertEqual(entry["source_validation_status"], SYNTHETIC_STATUS)
        self.assertNotIn("technician_confirmed", json.dumps(document))
        self.assertTrue(entry["notes"].startswith("SYNTHETIC"))

    def test_report_has_counts_and_no_text(self):
        report = synth.build_report(2, self.outcomes(), synth.Counter(), "m", "abc")
        self.assertEqual(report["resolutions_generated"], 1)
        self.assertEqual(report["without_resolution"], {"no_followup_comments": 1})
        self.assertNotIn("Reset the user profile", json.dumps(report))

    def test_generated_file_is_accepted_by_the_batch_pipeline(self):
        document = synth.build_output(self.outcomes(), "m", "manifest.json")
        candidate = TicketCandidate("2", ticket("2"), (), frozenset({"comment:10"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            apply_reviewed_resolutions([candidate], path)
        resolution = candidate.ticket["resolutions"][0]
        self.assertEqual(resolution["source_validation_status"], SYNTHETIC_STATUS)
        self.assertIsNone(resolution["resolved_by"])

    def test_unknown_validation_status_is_rejected(self):
        document = synth.build_output(self.outcomes(), "m", "manifest.json")
        document["resolutions"][0]["source_validation_status"] = "technician_confirmed"
        candidate = TicketCandidate("2", ticket("2"), (), frozenset({"comment:10"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            with self.assertRaises(ValueError):
                apply_reviewed_resolutions([candidate], path)


class CliTests(unittest.TestCase):
    def test_runs_end_to_end_and_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            import hashlib

            batch = json.dumps({"tickets": [ticket("1"), ticket("2", history=[])]}).encode()
            (tmp / "batch-0001.json").write_bytes(batch)
            manifest = {
                "batches": [
                    {"file": "batch-0001.json", "sha256": hashlib.sha256(batch).hexdigest()}
                ]
            }
            (tmp / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            out = tmp / "res.json"
            args = [
                "--manifest",
                str(tmp / "manifest.json"),
                "--output",
                str(out),
                "--workers",
                "1",
            ]
            self.assertEqual(synth.main(args, complete=fake_complete(GOOD)), 0)
            self.assertEqual(len(json.loads(out.read_text(encoding="utf-8"))["resolutions"]), 1)
            self.assertEqual(synth.main(args, complete=fake_complete(GOOD)), 1)

    def test_tampered_batch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "batch-0001.json").write_bytes(b'{"tickets": []}')
            manifest = {"batches": [{"file": "batch-0001.json", "sha256": "0" * 64}]}
            (tmp / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            args = ["--manifest", str(tmp / "manifest.json"), "--output", str(tmp / "r.json")]
            self.assertEqual(synth.main(args, complete=fake_complete(GOOD)), 1)


if __name__ == "__main__":
    unittest.main()
