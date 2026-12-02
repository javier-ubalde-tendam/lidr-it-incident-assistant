import unittest
from pathlib import Path

from adapters.mendeley import STATUS_MAP, MendeleyAdapter, closed_at_from_changes, map_status
from common.normalize import excerpt, normalize_integer_id, normalize_timestamp

FIXTURES = Path(__file__).parent / "fixtures" / "mendeley"


class NormalizationTests(unittest.TestCase):
    def test_integer_ids_lose_float_suffix_without_precision_loss(self):
        self.assertEqual(normalize_integer_id("11887.0"), "11887")
        self.assertEqual(normalize_integer_id(" 1004298 "), "1004298")
        self.assertEqual(normalize_integer_id("211718014.00"), "211718014")
        self.assertEqual(normalize_integer_id("9007199254740993.0"), "9007199254740993")

    def test_non_integer_ids_are_rejected(self):
        for raw in ("", None, "1.5", "1e6", "abc", "-3"):
            self.assertIsNone(normalize_integer_id(raw))

    def test_timestamps_are_normalized_to_utc(self):
        self.assertEqual(normalize_timestamp("2016-01-06 08:23:43+00:00"), "2016-01-06T08:23:43Z")
        self.assertEqual(normalize_timestamp("2016-01-06 10:23:43+02:00"), "2016-01-06T08:23:43Z")
        self.assertEqual(normalize_timestamp("2016-01-06 08:23:43"), "2016-01-06T08:23:43Z")

    def test_missing_or_invalid_timestamps_are_none(self):
        self.assertIsNone(normalize_timestamp(""))
        self.assertIsNone(normalize_timestamp(None))
        self.assertIsNone(normalize_timestamp("not a date"))

    def test_excerpt_respects_the_limit(self):
        self.assertEqual(excerpt("short  text\n here", 160), "short text here")
        long_text = "word " * 100
        result = excerpt(long_text, 160)
        self.assertLessEqual(len(result), 160)
        self.assertTrue(result.endswith("…"))


class StatusMappingTests(unittest.TestCase):
    def test_every_mapped_value_is_accepted_by_feature_001(self):
        accepted = {"new", "in_progress", "on_hold", "resolved", "closed", "canceled"}
        self.assertLessEqual(set(STATUS_MAP.values()), accepted)

    def test_known_and_unknown_statuses(self):
        self.assertEqual(map_status("closed"), "closed")
        self.assertEqual(map_status("Waiting"), "on_hold")
        self.assertEqual(map_status("cancelled"), "canceled")
        self.assertIsNone(map_status("mystery"))
        self.assertIsNone(map_status(""))


class ClosedAtTests(unittest.TestCase):
    @staticmethod
    def change(change_id, value, created):
        return {"id": change_id, "value": value, "created": created}

    def test_uses_start_of_final_closed_run(self):
        changes = [
            self.change("3.0", "closed", "2022-05-04 08:00:00+00:00"),
            self.change("1.0", "closed", "2022-05-02 08:00:00+00:00"),
            self.change("2.0", "reopened", "2022-05-03 08:00:00+00:00"),
            self.change("4.0", "closed", "2022-05-04 09:00:00+00:00"),
        ]
        self.assertEqual(closed_at_from_changes("closed", changes), "2022-05-04T08:00:00Z")

    def test_none_when_not_justified(self):
        closed = [self.change("1.0", "closed", "2022-05-02 08:00:00+00:00")]
        self.assertIsNone(closed_at_from_changes("done", closed))
        self.assertIsNone(closed_at_from_changes("closed", []))
        resolved = [self.change("1.0", "resolved", "2022-05-02 08:00:00+00:00")]
        self.assertIsNone(closed_at_from_changes("closed", resolved))


class MendeleyExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extraction = MendeleyAdapter().extract(FIXTURES)
        cls.by_id = {c.external_id: c for c in cls.extraction.candidates}

    def test_selects_only_tickets_with_valid_reporter_description(self):
        self.assertEqual(sorted(self.by_id), ["100", "101", "103", "108"])
        self.assertEqual(self.extraction.tickets_read, 10)

    def test_exclusion_reasons_are_reported(self):
        self.assertEqual(
            dict(self.extraction.exclusions),
            {
                "no_conversation_utterances": 1,
                "initial_comment_not_from_reporter": 1,
                "initial_comment_empty": 1,
                "initial_comment_inconsistent": 1,
                "unmapped_status": 1,
                "no_public_comment": 1,
            },
        )

    def test_source_stats_cover_orphans_and_privacy(self):
        stats = self.extraction.source_stats
        self.assertEqual(stats["utterance_tickets_missing_in_issues"], 1)
        self.assertEqual(stats["comments_private"], 3)
        self.assertEqual(stats["utterance_rows"], 20)

    def test_utterances_are_rebuilt_in_order_dropping_empty_fragments(self):
        ticket = self.by_id["100"].ticket
        self.assertEqual(
            ticket["description"],
            "Hello team\nsecond line mentions ph_code and ph_sql",
        )
        self.assertEqual(self.by_id["100"].counters["empty_fragments_dropped"], 1)

    def test_private_comments_never_reach_the_output(self):
        for candidate in self.extraction.candidates:
            rendered = str(candidate.ticket)
            self.assertNotIn("private note", rendered)
            self.assertNotIn("private first comment", rendered)
        self.assertEqual(self.by_id["103"].ticket["description"], "Real first public comment")
        self.assertEqual(self.by_id["100"].counters["comments_private_excluded"], 1)

    def test_canonical_field_mapping(self):
        ticket = self.by_id["100"].ticket
        self.assertEqual(ticket["external_id"], "100")
        self.assertEqual(ticket["status"], "closed")
        self.assertEqual(ticket["category"], "Ticket")
        self.assertEqual(ticket["priority"], "Medium")
        self.assertEqual(ticket["opened_at"], "2022-01-05T08:06:25Z")
        self.assertEqual(ticket["resolved_at"], "2022-01-06T06:47:07Z")
        self.assertEqual(ticket["closed_at"], "2022-01-06T06:47:11Z")
        self.assertIsNone(ticket["summary"])
        self.assertIsNone(ticket["assignment_group"])
        self.assertEqual(ticket["resolutions"], [])

    def test_absent_and_unknown_values_become_null(self):
        ticket = self.by_id["101"].ticket
        self.assertIsNone(ticket["priority"])
        self.assertIsNone(ticket["resolved_at"])
        self.assertIsNone(ticket["closed_at"])
        self.assertEqual(ticket["status"], "resolved")

    def test_source_resolution_values_are_not_used_as_solutions(self):
        for candidate in self.extraction.candidates:
            self.assertEqual(candidate.ticket["resolutions"], [])
            self.assertNotIn("Won't Do", str(candidate.ticket))
            self.assertNotIn("Cannot Reproduce", str(candidate.ticket))

    def test_short_description_is_an_excerpt_of_the_description(self):
        ticket = self.by_id["108"].ticket
        self.assertLessEqual(len(ticket["short_description"]), 160)
        self.assertTrue(ticket["short_description"].startswith("Café ñ: la aplicación"))
        self.assertTrue(ticket["short_description"].endswith("…"))

    def test_history_has_stable_prefixed_ids_and_provenance(self):
        history = self.by_id["100"].ticket["history"]
        ids = [entry["external_id"] for entry in history]
        self.assertEqual(
            ids,
            [
                "change:5001",
                "change:5002",
                "change:5003",
                "comment:9003",
                "comment:9004",
                "change:5004",
            ],
        )
        comment = history[3]
        self.assertEqual(comment["author"], "assignee:agt2")
        self.assertEqual(comment["entry_type"], "comment")
        self.assertEqual(comment["content"], "Please send the logs\nThanks.")

    def test_system_changes_have_no_invented_author(self):
        for entry in self.by_id["100"].ticket["history"]:
            if entry["external_id"].startswith("change:"):
                self.assertIsNone(entry["author"])
                self.assertTrue(entry["content"].startswith("[SYSTEM] "))
        self.assertEqual(self.by_id["100"].counters["system_changes_skipped"], 1)
        self.assertEqual(self.by_id["108"].counters["system_changes_skipped"], 1)

    def test_closed_at_ignores_earlier_close_before_reopening(self):
        self.assertEqual(self.by_id["108"].ticket["closed_at"], "2022-05-04T08:00:00Z")

    def test_source_refs_identify_public_comments_only(self):
        self.assertEqual(
            self.by_id["100"].source_refs,
            frozenset({"comment:9001", "comment:9003", "comment:9004"}),
        )

    def test_transformation_is_reproducible(self):
        again = MendeleyAdapter().extract(FIXTURES)
        self.assertEqual(
            [c.ticket for c in again.candidates], [c.ticket for c in self.extraction.candidates]
        )

    def test_missing_source_columns_fail_without_echoing_data(self):
        import shutil
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            for name in MendeleyAdapter.source_files:
                shutil.copy(FIXTURES / name, tmp)
            Path(tmp, "issues.csv").write_text("id,other\n1.0,x\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "faltan columnas"):
                MendeleyAdapter().extract(Path(tmp))


if __name__ == "__main__":
    unittest.main()
