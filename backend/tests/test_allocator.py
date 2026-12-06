import unittest

from app.engine.allocator import (ALERT_NAMES, PRIMARY_ALERTS, PRIMARY_MANUAL, SECONDARY_ALERTS,
                                  SECONDARY_MANUAL, Analyst, allocate)


class StrictAllocationTests(unittest.TestCase):
    def make_roster(self, count):
        return [Analyst(f"a{i}", f"Analyst {i}") for i in range(count)]

    def allocate_for(self, count, **kwargs):
        return allocate(shift="A", analysts=self.make_roster(count), primary_sanity="a0",
                        secondary_sanity="a1", poc="a2", boc="a3", boc1="a4",
                        history_verified=True, **kwargs)

    def test_8_analysts_reports_alert_capacity_without_duplicate_alert_owners(self):
        result = self.allocate_for(8)
        owners = [a["alias"] for a in result["assignments"] if a["alert_type"]]
        types = [a["alert_type"] for a in result["assignments"] if a["alert_type"]]
        self.assertEqual(len(owners), len(set(owners)))
        self.assertEqual(len(types), len(set(types)))
        self.assertFalse(result["compliant"])
        self.assertTrue(any(c["code"] == "primary_alert_unassigned" for c in result["conflicts"]))

    def test_10_analysts_reports_capacity_for_seven_dedicated_alert_types(self):
        result = self.allocate_for(10)
        owners = [a["alias"] for a in result["assignments"] if a["alert_type"]]
        self.assertEqual(len(owners), len(set(owners)))
        self.assertEqual(len(owners), 6)
        self.assertTrue(result["compliant"])

    def test_13_analysts_get_one_dedicated_type_each_and_one_light_manual_task(self):
        result = self.allocate_for(13)
        alert_rows = [a for a in result["assignments"] if a["alert_type"]]
        self.assertEqual({a["alert_type"] for a in alert_rows}, set(PRIMARY_ALERTS))
        self.assertEqual(len({a["alias"] for a in alert_rows}), len(PRIMARY_ALERTS))
        for row in alert_rows:
            self.assertEqual({slot["task"] for slot in row["alert_tasks"]}, {row["alert_type"]})
        assigned_primary_manual={t for row in result["assignments"] for t in row["primary_manual_tasks"]}
        self.assertEqual(assigned_primary_manual,set(PRIMARY_MANUAL))
        aggressive=[row for row in result["assignments"] if row["secondary_alert_tasks"]]
        self.assertEqual(len(aggressive),1)
        self.assertEqual(aggressive[0]["secondary_alert_tasks"][0]["task"],SECONDARY_ALERTS[0])
        self.assertEqual(result["notes_owner"] in set(result["notes_eligible"]),True)

    def test_reassignment_round_rotates_ties_without_changing_role_selections(self):
        first = self.allocate_for(13, allocation_round=0)
        next_round = self.allocate_for(13, allocation_round=1)
        first_roles = {row["alias"]: row["roles"] for row in first["assignments"]}
        next_roles = {row["alias"]: row["roles"] for row in next_round["assignments"]}
        first_alerts = {row["alert_type"]: row["alias"] for row in first["assignments"] if row["alert_type"]}
        next_alerts = {row["alert_type"]: row["alias"] for row in next_round["assignments"] if row["alert_type"]}
        self.assertEqual(first_roles, next_roles)
        self.assertNotEqual(first_alerts, next_alerts)
        self.assertEqual(first["compliant"], next_round["compliant"])

    def test_primary_manual_tasks_are_split_when_staffing_allows(self):
        result=self.allocate_for(13)
        owners=[row["alias"] for row in result["assignments"] if row["primary_manual_tasks"]]
        self.assertEqual(len(owners),3)

    def test_low_staffing_can_combine_primary_manual_tasks_and_poc_is_manual_only(self):
        result=allocate(shift="A",analysts=self.make_roster(2),primary_sanity="a0",poc="a1",history_verified=True)
        poc=next(row for row in result["assignments"] if row["alias"]=="a1")
        self.assertFalse(poc["alert_type"])
        self.assertTrue(poc["manual_tasks"])
        assigned={task for row in result["assignments"] for task in row["primary_manual_tasks"]}
        self.assertEqual(assigned,set(PRIMARY_MANUAL))
        owners={task:row["alias"] for row in result["assignments"] for task in row["primary_manual_tasks"]}
        self.assertEqual(len(set(owners.values())),1)

    def test_boc_and_boc1_remain_in_task_pool(self):
        result=self.allocate_for(13)
        rows={row["alias"]:row for row in result["assignments"]}
        self.assertTrue(rows["a3"]["alert_type"] or rows["a3"]["manual_tasks"])
        self.assertTrue(rows["a4"]["alert_type"] or rows["a4"]["manual_tasks"])

    def test_clustering_by_subject_is_primary_and_consumer_wg_is_secondary(self):
        result=self.allocate_for(13)
        primary_tasks={task for row in result["assignments"] for task in row["primary_manual_tasks"]}
        secondary_tasks={task for row in result["assignments"] for task in row["secondary_manual_tasks"]}
        self.assertIn("Clustering by Subject",primary_tasks)
        self.assertIn("Consumer WG FP",secondary_tasks)
        self.assertIn("Consumer WG FP",set(SECONDARY_MANUAL))
        for row in result["assignments"]:
            if row["alert_type"]:
                self.assertNotIn("Clustering by Subject",row["primary_manual_tasks"])

    def test_hourly_alert_owners_get_fewer_secondary_tasks_when_alternatives_exist(self):
        result=self.allocate_for(13)
        by_alias={row["alias"]:row for row in result["assignments"]}
        hourly=[row for row in result["assignments"] if row["alert_type"] in {"FN Outlier","FN Outlier Sender Prevalence"}]
        alternatives=[row for row in result["assignments"] if row["alias"] not in {x["alias"] for x in hourly}
                      and not set(row["roles"]).intersection({"Primary Sanity","Secondary Sanity"})]
        self.assertTrue(hourly)
        self.assertTrue(alternatives)
        self.assertLessEqual(sum(len(x["secondary_manual_tasks"]) for x in hourly),
                             sum(len(x["secondary_manual_tasks"]) for x in alternatives))
        manual_primary=[row for row in alternatives if row["primary_manual_tasks"]]
        self.assertTrue(manual_primary)

    def test_fp_url_list_and_fp_domain_list_have_different_owners(self):
        result=self.allocate_for(13)
        owners={task:row["alias"] for row in result["assignments"] for task in row["secondary_manual_tasks"]}
        self.assertIn("FP URL List",owners)
        self.assertIn("FP Domain List",owners)
        self.assertNotEqual(owners["FP URL List"],owners["FP Domain List"])

    def test_ml_model_fp_and_fp_by_from_sender_are_never_given_to_one_analyst(self):
        result=allocate(shift="A",analysts=self.make_roster(2),primary_sanity="a0",history_verified=True)
        for row in result["assignments"]:
            self.assertFalse({"ML Model FP","FP by From Sender"}.issubset(set(row["secondary_manual_tasks"])))
        self.assertTrue(any(c["code"]=="incompatible_secondary_tasks" for c in result["conflicts"]))

    def test_off_analysts_are_never_emitted(self):
        roster = self.make_roster(13) + [Analyst("off1", "Off one", "OFF")]
        result = allocate(shift="A", analysts=roster, primary_sanity="a0", history_verified=True)
        self.assertNotIn("off1", {a["alias"] for a in result["assignments"]})

    def test_alert_owner_does_not_repeat_task_across_week(self):
        history = {f"a{i}": list(ALERT_NAMES)+list(PRIMARY_MANUAL)+list(SECONDARY_MANUAL) for i in range(13)}
        result = self.allocate_for(13, weekly_history=history)
        self.assertFalse(result["compliant"])
        self.assertTrue(any(c["code"] == "primary_alert_unassigned" for c in result["conflicts"]))

    def test_shift_lead_is_omitted_unless_selected_as_sanity(self):
        result = allocate(shift="A", analysts=self.make_roster(13), primary_sanity="a0", shift_lead="a12", history_verified=True)
        self.assertNotIn("a12", {a["alias"] for a in result["assignments"]})

    def test_shift_lead_selected_as_sanity_gets_no_other_work(self):
        result=allocate(shift="A",analysts=self.make_roster(13),primary_sanity="a0",secondary_sanity="a12",
                        shift_lead="a12",lead_works_sanity=True,history_verified=True)
        lead=next(a for a in result["assignments"] if a["alias"]=="a12")
        self.assertEqual(lead["roles"],["Secondary Sanity"])
        self.assertFalse(lead["alert_type"])
        self.assertFalse(lead["manual_tasks"])


if __name__ == "__main__":
    unittest.main()
