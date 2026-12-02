import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import prepare_dataset
from adapters.base import TicketCandidate
from common import batch_writer, limits
from common.resolutions import ReviewedResolutionsError, apply_reviewed_resolutions
from common.selection import select_candidates

FIXTURES = Path(__file__).parent / "fixtures" / "mendeley"
SECRET_TEXT = "Hello team"


def candidate(external_id, stratum=("a",), refs=()):
    ticket = {"external_id": external_id, "history": [], "resolutions": []}
    return TicketCandidate(external_id, ticket, stratum, frozenset(refs))


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = prepare_dataset.main(["--adapter", "mendeley", "--input", str(FIXTURES), *args])
        except SystemExit as exit_:
            code = exit_.code
    return code, out.getvalue(), err.getvalue()


class SelectionTests(unittest.TestCase):
    def setUp(self):
        strata = [("x",)] * 6 + [("y",)] * 3 + [("z",)]
        self.pool = [candidate(str(100 + i), stratum) for i, stratum in enumerate(strata)]

    def test_limit_is_deterministic_and_independent_of_input_order(self):
        first = [c.external_id for c in select_candidates(self.pool, 4, seed=7)]
        second = [c.external_id for c in select_candidates(list(reversed(self.pool)), 4, seed=7)]
        self.assertEqual(first, second)
        self.assertEqual(first, sorted(first))

    def test_every_stratum_is_represented_before_repeating(self):
        chosen = select_candidates(self.pool, 3, seed=1)
        self.assertEqual({c.stratum for c in chosen}, {("x",), ("y",), ("z",)})

    def test_seed_changes_the_selection(self):
        results = {
            tuple(c.external_id for c in select_candidates(self.pool, 2, seed=s)) for s in range(8)
        }
        self.assertGreater(len(results), 1)

    def test_no_limit_returns_everything_ordered_numerically(self):
        pool = [candidate("9"), candidate("10"), candidate("2")]
        self.assertEqual(
            [c.external_id for c in select_candidates(pool, None, 1)], ["2", "9", "10"]
        )


class BatchWriterTests(unittest.TestCase):
    def tickets(self, count, padding=0):
        return [{"external_id": str(i), "description": "x" * padding} for i in range(count)]

    def test_splits_by_ticket_count(self):
        batches = batch_writer.split_batches(self.tickets(5), batch_size=2)
        self.assertEqual([len(b) for b in batches], [2, 2, 1])

    def test_splits_by_file_size(self):
        tickets = self.tickets(6, padding=1000)
        max_bytes = limits.BATCH_ENVELOPE_OVERHEAD_BYTES + 3 * 1200
        batches = batch_writer.split_batches(tickets, batch_size=100, max_bytes=max_bytes)
        self.assertGreater(len(batches), 1)
        with tempfile.TemporaryDirectory() as tmp:
            infos = batch_writer.write_batches(Path(tmp), "src", batches, max_bytes=max_bytes)
            self.assertTrue(all(info.size_bytes <= max_bytes for info in infos))

    def test_batch_size_must_respect_the_contract_limit(self):
        with self.assertRaises(ValueError):
            batch_writer.split_batches(self.tickets(1), batch_size=limits.MAX_TICKETS_PER_BATCH + 1)

    def test_batches_are_utf8_with_schema_version_and_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            infos = batch_writer.write_batches(
                Path(tmp), "src", [[{"external_id": "1", "description": "Café ñ"}]]
            )
            raw = (Path(tmp) / infos[0].file).read_bytes()
        self.assertEqual(infos[0].sha256, hashlib.sha256(raw).hexdigest())
        document = json.loads(raw.decode("utf-8"))
        self.assertEqual(document["schema_version"], "1.0")
        self.assertEqual(document["source_system"], "src")
        self.assertIn("Café ñ".encode(), raw)

    def test_length_violations_report_field_names_only(self):
        ticket = {
            "description": "x" * 100_001,
            "history": [{"author": "a" * 256, "content": "ok"}],
            "resolutions": [],
        }
        self.assertEqual(limits.length_violations(ticket), ["description", "history.author"])


class ResolutionTests(unittest.TestCase):
    def write(self, tmp, entries):
        path = Path(tmp) / "reviewed.json"
        path.write_text(json.dumps({"resolutions": entries}), encoding="utf-8")
        return path

    def entry(self, **overrides):
        base = {
            "id": "r1",
            "ticket_external_id": "1",
            "source_comment_ids": ["comment:10"],
            "solution": "Reinstall the component",
        }
        return base | overrides

    def test_reviewed_resolution_is_linked_and_never_marked_confirmed(self):
        pool = [candidate("1", refs=["comment:10"])]
        with tempfile.TemporaryDirectory() as tmp:
            total, tickets = apply_reviewed_resolutions(pool, self.write(tmp, [self.entry()]))
        resolution = pool[0].ticket["resolutions"][0]
        self.assertEqual((total, tickets), (1, 1))
        self.assertEqual(resolution["external_id"], "reviewed:r1")
        self.assertEqual(resolution["source_validation_status"], "manual_review_unconfirmed")
        self.assertIn("comment:10", resolution["notes"])

    def test_unknown_ticket_or_comment_is_rejected_without_echoing_text(self):
        pool = [candidate("1", refs=["comment:10"])]
        bad_entries = [
            self.entry(ticket_external_id="2", solution="SECRET solution"),
            self.entry(source_comment_ids=["comment:99"], solution="SECRET solution"),
            self.entry(source_comment_ids=[]),
            self.entry(solution=""),
        ]
        for bad in bad_entries:
            with (
                tempfile.TemporaryDirectory() as tmp,
                self.assertRaises(ReviewedResolutionsError) as raised,
            ):
                apply_reviewed_resolutions(pool, self.write(tmp, [bad]))
            self.assertNotIn("SECRET", str(raised.exception))
        self.assertEqual(pool[0].ticket["resolutions"], [])


class PipelineTests(unittest.TestCase):
    def prepare(self, tmp, *extra):
        output = Path(tmp) / "out" / "v1"
        code, _, err = run_cli("--output", str(output), *extra)
        self.assertEqual(code, 0, err)
        return output

    def test_generates_batches_manifest_and_report_without_ticket_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = self.prepare(tmp, "--batch-size", "3")
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            report_raw = (output / "transformation-report.json").read_text(encoding="utf-8")
            report = json.loads(report_raw)
            self.assertEqual([b["tickets"] for b in manifest["batches"]], [3, 1])
            for info in manifest["batches"]:
                raw = (output / info["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), info["sha256"])
                self.assertEqual(len(raw), info["size_bytes"])
            self.assertEqual(manifest["source_system"], "mendeley-helpdesk")
            self.assertEqual(manifest["dataset"]["declared_version"], "v1")
            self.assertEqual(report["tickets"]["read"], 10)
            self.assertEqual(report["tickets"]["transformed"], 4)
            self.assertEqual(report["reconstruction"]["comments_private_excluded"], 2)
            self.assertEqual({f["name"] for f in report["source_files"]}, set(manifest_sources()))
            self.assertTrue(all(len(f["sha256"]) == 64 for f in report["source_files"]))
            for text in (SECRET_TEXT, "Real first public comment", "Café"):
                self.assertNotIn(text, report_raw)
                self.assertNotIn(text, json.dumps(manifest))

    def test_same_input_and_options_produce_identical_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = self.prepare(tmp, "--limit", "2", "--seed", "5")
            snapshot = {p.name: p.read_bytes() for p in first.iterdir()}
            second = self.prepare(Path(tmp) / "again", "--limit", "2", "--seed", "5")
            self.assertEqual(snapshot, {p.name: p.read_bytes() for p in second.iterdir()})

    def test_existing_results_are_not_overwritten_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = self.prepare(tmp)
            before = (output / "batch-0001.json").read_bytes()
            code, _, err = run_cli("--output", str(output))
            self.assertEqual(code, 1)
            self.assertIn("--overwrite", err)
            self.assertEqual(before, (output / "batch-0001.json").read_bytes())
            code, _, _ = run_cli("--output", str(output), "--overwrite", "--limit", "1")
            self.assertEqual(code, 0)

    def test_analyze_writes_nothing_and_requires_no_output(self):
        code, out, _ = run_cli("--analyze")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["mode"], "analyze")

    def test_output_is_required_without_analyze(self):
        code, _, _ = run_cli()
        self.assertEqual(code, 2)

    def test_source_files_are_not_modified(self):
        before = {p.name: p.read_bytes() for p in FIXTURES.iterdir()}
        with tempfile.TemporaryDirectory() as tmp:
            self.prepare(tmp)
        self.assertEqual(before, {p.name: p.read_bytes() for p in FIXTURES.iterdir()})

    def test_reviewed_resolutions_are_written_to_the_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            reviewed = Path(tmp) / "reviewed.json"
            reviewed.write_text(
                json.dumps(
                    {
                        "resolutions": [
                            {
                                "id": "r1",
                                "ticket_external_id": "100",
                                "source_comment_ids": ["comment:9003"],
                                "solution": "Reviewed solution",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            output = self.prepare(tmp, "--reviewed-resolutions", str(reviewed))
            batch = json.loads((output / "batch-0001.json").read_text(encoding="utf-8"))
            report = json.loads((output / "transformation-report.json").read_text(encoding="utf-8"))
        ticket = next(t for t in batch["tickets"] if t["external_id"] == "100")
        self.assertEqual(ticket["resolutions"][0]["external_id"], "reviewed:r1")
        self.assertEqual(report["resolutions"]["tickets_with_resolutions"], 1)
        self.assertNotIn("Reviewed solution", json.dumps(report))


def manifest_sources():
    from adapters.mendeley import MendeleyAdapter

    return MendeleyAdapter.source_files


if __name__ == "__main__":
    unittest.main()
