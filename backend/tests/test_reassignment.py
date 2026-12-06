import unittest
from types import SimpleNamespace

from app.engine.allocator import Analyst, DEFAULT_TASK_CONFIG, allocate
from app.engine.reassignment import ReassignmentConflict, apply_reassignment
from app import main


class ReassignmentTests(unittest.TestCase):
    def setUp(self):
        self.people=[{"alias":f"a{i}","name":f"Analyst {i}","status":"available"} for i in range(13)]
        self.result=allocate(shift="A",analysts=[Analyst(x["alias"],x["name"],"A") for x in self.people],
                             primary_sanity="a0",secondary_sanity="a1",poc="a2",boc="a3",boc1="a4",history_verified=True)
        self.config={name:dict(value) for name,value in DEFAULT_TASK_CONFIG.items()}

    def move(self,payload,task,source,target,history=None):
        return apply_reassignment(payload,task=task,from_alias=source,to_alias=target,
                                  roster_people=self.people,task_config=self.config,weekly_history=history or {})

    def test_reassignment_updates_only_the_two_affected_analysts(self):
        task="FP URL List"
        source=next(row for row in self.result["assignments"] if task in row["secondary_manual_tasks"])
        target=next(person["alias"] for person in self.people if person["alias"] not in {source["alias"],"a0","a1"}
                    and not any(task in row["secondary_manual_tasks"] or "FP Domain List" in row["secondary_manual_tasks"]
                                for row in self.result["assignments"] if row["alias"]==person["alias"]))
        before={row["alias"]:dict(row) for row in self.result["assignments"]}
        changed=self.move(self.result,task,source["alias"],target)
        updated={row["alias"]:row for row in changed["assignments"]}
        self.assertNotIn(task,updated[source["alias"]]["secondary_manual_tasks"])
        self.assertIn(task,updated[target]["secondary_manual_tasks"])
        for alias,row in before.items():
            if alias not in {source["alias"],target}:
                self.assertEqual(updated[alias],row)

    def test_reassignment_rejects_sanity_shift_lead_and_off_targets(self):
        task="Sender Domain"
        source=next(row for row in self.result["assignments"] if row["alert_type"]==task)
        with self.assertRaisesRegex(ReassignmentConflict,"Sanity"):
            self.move(self.result,task,source["alias"],"a0")
        with self.assertRaisesRegex(ReassignmentConflict,"not working this date and shift"):
            self.move(self.result,task,source["alias"],"outside")
        payload={**self.result,"shift_lead":"a5"}
        with self.assertRaisesRegex(ReassignmentConflict,"Shift Lead"):
            self.move(payload,task,source["alias"],"a5")

    def test_poc_cannot_receive_alert_and_existing_alert_owner_cannot_receive_another(self):
        source=next(row for row in self.result["assignments"] if row["alert_type"])
        with self.assertRaisesRegex(ReassignmentConflict,"manual-only"):
            self.move(self.result,source["alert_type"],source["alias"],"a2")
        other=next(row for row in self.result["assignments"] if row["alert_type"] and row["alias"]!=source["alias"])
        with self.assertRaisesRegex(ReassignmentConflict,"already owns"):
            self.move(self.result,source["alert_type"],source["alias"],other["alias"])

    def test_weekly_repetition_and_task_pair_conflict_are_blocked(self):
        source=next(row for row in self.result["assignments"] if "FP URL List" in row["secondary_manual_tasks"])
        domain_owner=next(row for row in self.result["assignments"] if "FP Domain List" in row["secondary_manual_tasks"])
        with self.assertRaisesRegex(ReassignmentConflict,"different analysts"):
            self.move(self.result,"FP URL List",source["alias"],domain_owner["alias"])
        target=next(p["alias"] for p in self.people if p["alias"] not in {source["alias"],domain_owner["alias"],"a0","a1"})
        with self.assertRaisesRegex(ReassignmentConflict,"earlier this week"):
            self.move(self.result,"FP URL List",source["alias"],target,{target:["FP URL List"]})

    def test_clustering_by_subject_cannot_be_reassigned_to_an_alert_owner(self):
        source=next(row for row in self.result["assignments"] if "Clustering by Subject" in row["primary_manual_tasks"])
        target=next(row for row in self.result["assignments"] if row["alert_type"])
        with self.assertRaisesRegex(ReassignmentConflict,"cannot go to an analyst with a primary alert"):
            self.move(self.result,"Clustering by Subject",source["alias"],target["alias"])

    def test_reassignment_is_persisted_audited_and_undoable(self):
        task="FP URL List"
        source=next(row for row in self.result["assignments"] if task in row["secondary_manual_tasks"])
        target=next(p["alias"] for p in self.people if p["alias"] not in {source["alias"],"a0","a1","a2"}
                    and not any(r["alias"]==p["alias"] and "FP Domain List" in r["secondary_manual_tasks"] for r in self.result["assignments"]))
        db=FakeDatabase(self.people,self.result)
        old_db=main.db; main.db=db
        try:
            moved=run_sync(main.reassign_task("2026-12-07","A",main.ReassignTaskRequest(
                task=task,from_alias=source["alias"],to_alias=target,changed_by="Shift Lead",reason="Balance workload")))
            self.assertIn(task,next(r for r in moved["payload"]["assignments"] if r["alias"]==target)["secondary_manual_tasks"])
            self.assertEqual(len(db.assignments.documents),2)
            self.assertEqual(db.reassignment_history.documents[0]["changed_by"],"Shift Lead")
            undone=run_sync(main.undo_reassignment("2026-12-07","A",main.UndoReassignmentRequest(changed_by="Shift Lead")))
            restored=next(r for r in undone["payload"]["assignments"] if r["alias"]==source["alias"])
            self.assertIn(task,restored["secondary_manual_tasks"])
            self.assertEqual(db.reassignment_history.documents[-1]["action"],"undo")
            self.assertTrue(db.reassignment_history.documents[0]["undone"])
        finally:
            main.db=old_db


def run_sync(coroutine):
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    raise AssertionError("Fake database operation unexpectedly required an event loop")


class FakeCursor:
    def __init__(self,documents): self.documents=documents
    def sort(self,*args):
        field,direction=args[0] if len(args)==1 and isinstance(args[0],list) else args
        self.documents=sorted(self.documents,key=lambda x:x.get(field,""),reverse=direction<0)
        return self
    async def to_list(self,length=None): return self.documents[:length] if length else self.documents
    def __aiter__(self):
        async def iterate():
            for document in self.documents: yield document
        return iterate()


class FakeCollection:
    def __init__(self,documents=None): self.documents=list(documents or [])
    def _matches(self,document,query):
        for key,value in (query or {}).items():
            found=document.get(key)
            if isinstance(value,dict):
                if "$gte" in value and not found>=value["$gte"]: return False
                if "$lte" in value and not found<=value["$lte"]: return False
                if "$ne" in value and found==value["$ne"]: return False
            elif found!=value: return False
        return True
    async def find_one(self,query=None,sort=None):
        matches=[x for x in self.documents if self._matches(x,query)]
        if sort:
            for field,direction in reversed(sort): matches.sort(key=lambda x:x.get(field,""),reverse=direction<0)
        return matches[0] if matches else None
    def find(self,query=None): return FakeCursor([x for x in self.documents if self._matches(x,query)])
    async def insert_one(self,document):
        document.setdefault("_id",str(len(self.documents)+1));self.documents.append(document);return SimpleNamespace(inserted_id=document["_id"])
    async def update_one(self,query,update):
        for document in self.documents:
            if self._matches(document,query): document.update(update.get("$set",{}));return


class FakeDatabase:
    def __init__(self,people,payload):
        roster={"created_at":"2026-12-07T00:00:00Z","analysts":[{"alias":p["alias"],"name":p["name"],"entries":[{"date":"2026-12-07","code":"A"}]} for p in people]}
        self.rosters=FakeCollection([roster]);self.analysts=FakeCollection(people)
        self.assignments=FakeCollection([{"date":"2026-12-07","shift":"A","payload":payload,"published":True,"version":1,"week_start":"2026-12-07"}])
        self.task_config=FakeCollection([]);self.reassignment_history=FakeCollection([])


if __name__=="__main__":
    unittest.main()
