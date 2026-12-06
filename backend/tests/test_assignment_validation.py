import unittest

from app.engine.allocator import Analyst, allocate
from app.main import roster_date_matches, validate_assignment_payload


class AssignmentValidationTests(unittest.TestCase):
    def make_valid_result(self):
        analysts = [Analyst(f"a{i}", f"Analyst {i}", "A") for i in range(13)]
        result = allocate(shift="A", analysts=analysts, primary_sanity="a0", secondary_sanity="a1",
                          poc="a2", boc="a3", boc1="a4", history_verified=True)
        return result, {a.alias for a in analysts}

    def test_publish_validation_accepts_engine_result_and_expected_occurrences(self):
        result, eligible = self.make_valid_result()
        self.assertEqual(validate_assignment_payload(result, "A", eligible, {}), [])

    def test_publish_validation_rejects_a_missing_occurrence(self):
        result, eligible = self.make_valid_result()
        owner = next(a for a in result["assignments"] if a["alert_type"] == "OLC Google Spam")
        owner["alert_tasks"].pop()
        self.assertTrue(any("every scheduled OLC Google Spam occurrence" in x
                            for x in validate_assignment_payload(result, "A", eligible, {})))

    def test_publish_validation_rejects_out_of_roster_and_weekly_repeat(self):
        result, eligible = self.make_valid_result()
        row = next(a for a in result["assignments"] if a["alert_type"])
        eligible.remove(row["alias"])
        weekly = {row["alias"]: [row["alert_type"]]}
        issues = validate_assignment_payload(result, "A", eligible, weekly)
        self.assertTrue(any("not rostered" in x for x in issues))
        self.assertTrue(any("repeats weekly task" in x for x in issues))

    def test_publish_validation_rejects_the_incompatible_manual_task_pair(self):
        result, eligible = self.make_valid_result()
        row = next(a for a in result["assignments"] if "ML Model FP" in a["secondary_manual_tasks"])
        row["secondary_manual_tasks"].append("FP by From Sender")
        row["manual_tasks"].append("FP by From Sender")
        issues = validate_assignment_payload(result, "A", eligible, {})
        self.assertTrue(any("cannot receive both ML Model FP and FP by From Sender" in x for x in issues))

    def test_publish_validation_rejects_clustering_by_subject_on_an_alert_owner(self):
        result, eligible = self.make_valid_result()
        row = next(a for a in result["assignments"] if a["alert_type"])
        row["primary_manual_tasks"].append("Clustering by Subject")
        row["manual_tasks"].append("Clustering by Subject")
        issues = validate_assignment_payload(result, "A", eligible, {})
        self.assertTrue(any("cannot own Clustering by Subject" in x for x in issues))

    def test_poc_is_manual_only_and_notes_owner_is_an_alert_analyst(self):
        result, _ = self.make_valid_result()
        poc = next(a for a in result["assignments"] if "POC" in a["roles"])
        alert_analysts = {a["alias"] for a in result["assignments"] if a["alert_type"]}
        self.assertFalse(poc["alert_type"])
        self.assertEqual(len(poc["manual_tasks"]), 1)
        self.assertIn(result["notes_owner"], set(result["notes_eligible"]))
        self.assertTrue(alert_analysts.issubset(set(result["notes_eligible"])))

    def test_roster_date_matching_supports_matrix_date_headers(self):
        self.assertTrue(roster_date_matches("23-Nov", "2026-11-23"))
        self.assertTrue(roster_date_matches("23-Nov-2026", "2026-11-23"))
        self.assertFalse(roster_date_matches("24-Nov", "2026-11-23"))


if __name__ == "__main__":
    unittest.main()
