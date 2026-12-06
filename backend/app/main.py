import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field

from .engine.allocator import AllocationConflict, Analyst, allocate
from .engine.allocator import ALERT_NAMES, PRIMARY_ALERTS, SECONDARY_ALERTS, PRIMARY_MANUAL, SECONDARY_MANUAL, DEFAULT_TASK_CONFIG
from .engine.reassignment import apply_reassignment, ReassignmentConflict
from .engine.schedules import MANUAL_TASKS, SCHEDULES, SHIFTS, schedule_for_shift
from .models import GenerateRequest
from .roster import preview_workbook

mongo = None
db = None
local_assignments = {}
local_analysts = {}
local_task_config = {}


def default_task_records():
    from copy import deepcopy
    records=[]
    schedule_by_task={item.name:item for item in SCHEDULES}
    for task, classification in DEFAULT_TASK_CONFIG.items():
        item={"task":task,**deepcopy(classification)}
        scheduled=schedule_by_task.get(task)
        if scheduled:
            item["executionSchedule"]={code:list(times) for code,times in scheduled.times_by_shift.items()}
            item["frequency"]="per occurrence"
        records.append(item)
    return records


@asynccontextmanager
async def lifespan(app):
    global mongo, db
    url = os.getenv("MONGODB_URL")
    if url:
        mongo = AsyncIOMotorClient(url, serverSelectionTimeoutMS=5000)
        db = mongo[os.getenv("MONGODB_DATABASE", "shiftpilot")]
        await mongo.admin.command("ping")
        await db.assignments.create_index([("date", 1), ("shift", 1), ("version", -1)])
        await db.analysts.create_index("alias", unique=True)
        await db.assignments.create_index([("week_start", 1), ("published", 1)])
        await db.task_config.create_index("task", unique=True)
        await db.reassignment_history.create_index([("date",1),("shift",1),("created_at",-1)])
        for item in default_task_records():
            await db.task_config.update_one({"task":item["task"]},{"$setOnInsert":item},upsert=True)
            if item["workloadWeight"]>5:
                await db.task_config.update_one({"task":item["task"],"workloadWeight":5},
                                                {"$set":{"workloadWeight":item["workloadWeight"]}})
        cluster_config=DEFAULT_TASK_CONFIG["Clustering by Subject"]
        await db.task_config.update_one({"task":"Clustering by Subject"},{"$set":{
            "taskCategory":cluster_config["taskCategory"],"priorityLevel":"Primary","isAlert":False,
            "isPrimary":True,"isSecondary":False,"eligibleRoles":cluster_config["eligibleRoles"]}})
        await db.task_config.update_one({"task":"Clustering by Subject","workloadWeight":2},
                                        {"$set":{"workloadWeight":cluster_config["workloadWeight"]}})
    yield
    if mongo:
        mongo.close()


app = FastAPI(title="ShiftPilot API", version="0.1.0", lifespan=lifespan)
origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if x.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "shiftpilot-api", "persistence": "mongodb" if db is not None else "local_memory"}


def clean(doc):
    if not doc:
        return doc
    doc["id"] = str(doc.pop("_id", doc.get("id", "")))
    return doc


class SaveAssignment(BaseModel):
    date: str
    shift: str
    payload: dict
    published: bool = False


class AnalystRecord(BaseModel):
    alias: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    active: bool = True
    designation: str | None = None
    notes: str | None = None


class ShiftNote(BaseModel):
    date: str
    shift: str
    owner: str
    notes: str


class RosterImport(BaseModel):
    filename: str
    selected_sheet: str
    analysts: list[dict]
    mapping: dict


class TaskConfiguration(BaseModel):
    task: str = Field(min_length=1)
    taskCategory: str
    priorityLevel: str
    isAlert: bool
    isPrimary: bool
    isSecondary: bool
    eligibleRoles: list[str] = Field(default_factory=list)
    workloadWeight: float = Field(gt=0, le=20)
    frequency: str
    executionSchedule: dict[str, list[str]] = Field(default_factory=dict)


class ReassignTaskRequest(BaseModel):
    task: str = Field(min_length=1)
    from_alias: str = Field(min_length=1)
    to_alias: str = Field(min_length=1)
    changed_by: str = Field(min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=500)


class UndoReassignmentRequest(BaseModel):
    changed_by: str = Field(min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=500)


def validate_assignment_payload(payload: dict, shift: str, eligible_aliases: set[str] | None = None,
                                weekly_history: dict[str, list[str]] | None = None):
    assignments = payload.get("assignments")
    if not isinstance(assignments, list): return ["Assignment payload has no analyst allocation list."]
    conflicts=[]; aliases=[a.get("alias") for a in assignments]
    if len(aliases)!=len(set(aliases)): conflicts.append("An analyst appears more than once in the assignment.")
    if eligible_aliases is not None:
        outside=set(aliases)-eligible_aliases
        if outside: conflicts.append("These analysts are not rostered on the selected date and shift: " + ", ".join(sorted(outside)))
    primary_alert_owners={}; secondary_alert_owners={}; primary_manual_owners={}; secondary_manual_owners={}
    role_owners={}; operational_role_owners={}; primary_count=0; secondary_count=0
    for row in assignments:
        alias=row.get("alias"); alert=row.get("alert_type"); alert_tasks=row.get("alert_tasks",[])
        secondary_alerts=row.get("secondary_alert_tasks",[]); primary_manuals=row.get("primary_manual_tasks",[])
        secondary_manuals=row.get("secondary_manual_tasks",[]); manuals=row.get("manual_tasks",[])
        roles=set(row.get("roles",[]))
        for task_a,task_b in (("ML Model FP","FP by From Sender"),("FP URL List","FP Domain List")):
            if {task_a,task_b}.issubset(set(secondary_manuals)):
                conflicts.append(f"{alias} cannot receive both {task_a} and {task_b} in the same shift.")
        if set(manuals)!=(set(primary_manuals)|set(secondary_manuals)):
            conflicts.append(f"{alias} task categories do not match the complete manual task list.")
        for role in roles:
            if role=="Primary Sanity": primary_count+=1
            if role=="Secondary Sanity": secondary_count+=1
            if role in role_owners and role_owners[role]!=alias: conflicts.append(f"{role} is assigned more than once.")
            role_owners[role]=alias
            if role in {"Primary Sanity","Secondary Sanity","POC","BOC","BOC-1"}:
                if alias in operational_role_owners and operational_role_owners[alias]!=role:
                    conflicts.append(f"{alias} cannot hold multiple operational roles.")
                operational_role_owners[alias]=role
        if alert:
            if alert not in PRIMARY_ALERTS: conflicts.append(f"{alias} has an unknown or non-primary alert type.")
            if alert in primary_alert_owners: conflicts.append(f"{alert} is assigned to more than one analyst.")
            primary_alert_owners[alert]=alias
            configured=next((item["times"] for item in schedule_for_shift(shift) if item["task"]==alert and item["status"]=="configured"),None)
            actual=[item.get("time") for item in alert_tasks if item.get("task")==alert]
            if configured is not None and (len(actual)!=len(configured) or set(actual)!=set(configured)):
                conflicts.append(f"{alias} must own every scheduled {alert} occurrence for this shift.")
        if alert and "Clustering by Subject" in primary_manuals:
            conflicts.append(f"{alias} cannot own Clustering by Subject while assigned a primary alert.")
        if not alert and alert_tasks:
            conflicts.append(f"{alias} has primary alert occurrences but no dedicated alert type.")
        if secondary_alerts:
            for item in secondary_alerts:
                task=item.get("task")
                if task not in SECONDARY_ALERTS: conflicts.append(f"{alias} has an unknown secondary alert.")
                if task in secondary_alert_owners: conflicts.append(f"{task} is assigned to more than one analyst.")
                secondary_alert_owners[task]=alias
                configured=next((item["times"] for item in schedule_for_shift(shift) if item["task"]==task and item["status"]=="configured"),None)
                actual=[x.get("time") for x in secondary_alerts if x.get("task")==task]
                if configured is not None and (len(actual)!=len(configured) or set(actual)!=set(configured)):
                    conflicts.append(f"{alias} must own every scheduled {task} occurrence for this shift.")
        for task,owners,valid in ((primary_manuals,primary_manual_owners,set(PRIMARY_MANUAL)),
                                  (secondary_manuals,secondary_manual_owners,set(SECONDARY_MANUAL))):
            for name in task:
                if name not in valid: conflicts.append(f"{alias} has a task in the wrong priority category: {name}.")
                if name in owners and owners[name]!=alias: conflicts.append(f"{name} is assigned to more than one analyst.")
                owners[name]=alias
        if roles.intersection({"Primary Sanity","Secondary Sanity"}) and (alert or alert_tasks or secondary_alerts or manuals or roles.intersection({"POC","BOC","BOC-1"})):
            conflicts.append(f"Sanity analyst {alias} has a conflicting operational assignment.")
        if "POC" in roles and (alert or alert_tasks or secondary_alerts): conflicts.append(f"POC {alias} cannot receive alert work.")
        if "POC" in roles and not manuals: conflicts.append(f"POC {alias} must receive manual work when an eligible task exists.")
        prior=set((weekly_history or {}).get(alias,[]))
        assigned=([alert] if alert else [])+[x.get("task") for x in secondary_alerts]+manuals
        repeated=prior.intersection(assigned)
        if repeated: conflicts.append(f"{alias} repeats weekly task(s): " + ", ".join(sorted(repeated)))
    if primary_count!=1: conflicts.append("Exactly one Primary Sanity analyst is required.")
    if secondary_count>1: conflicts.append("Only one Secondary Sanity analyst may be assigned.")
    expected_primary_alerts={x["task"] for x in schedule_for_shift(shift) if x["task"] in PRIMARY_ALERTS and x["status"]=="configured" and x["times"]}
    missing=expected_primary_alerts-set(primary_alert_owners)
    if missing: conflicts.append("Primary alert coverage is missing: " + ", ".join(sorted(missing)))
    expected_primary_manuals=set(PRIMARY_MANUAL)
    missing=expected_primary_manuals-set(primary_manual_owners)
    if missing: conflicts.append("Primary manual task coverage is missing: " + ", ".join(sorted(missing)))
    expected_secondary_alerts={x["task"] for x in schedule_for_shift(shift) if x["task"] in SECONDARY_ALERTS and x["status"]=="configured" and x["times"]}
    if expected_secondary_alerts-set(secondary_alert_owners):
        conflicts.append("Secondary alert coverage is missing: " + ", ".join(sorted(expected_secondary_alerts-set(secondary_alert_owners))))
    lead=payload.get("shift_lead")
    if payload.get("lead_works_sanity") and not lead: conflicts.append("Select the Shift Lead before enabling Shift Lead works as Sanity.")
    if lead:
        lead_row=next((a for a in assignments if a.get("alias")==lead),None)
        if payload.get("lead_works_sanity"):
            if not lead_row or not set(lead_row.get("roles",[])).intersection({"Primary Sanity","Secondary Sanity"}) or lead_row.get("alert_type") or lead_row.get("secondary_alert_tasks") or lead_row.get("manual_tasks"):
                conflicts.append("Shift Lead may only appear as Sanity when that option is enabled.")
        elif lead_row: conflicts.append("Shift Lead who is not on Sanity must not appear in task assignments.")
    owner=payload.get("notes_owner")
    eligible_notes={a.get("alias") for a in assignments if a.get("alert_type") or a.get("secondary_alert_tasks") or a.get("manual_tasks")}
    if not owner or owner not in eligible_notes: conflicts.append("Shift Notes owner must be an analyst with eligible operational work.")
    return conflicts

@app.get("/api/analysts")
async def list_analysts():
    if db is not None:
        return [clean(x) async for x in db.analysts.find().sort("name", 1)]
    return sorted(local_analysts.values(), key=lambda x: x["name"].lower())
@app.get("/api/rosters")
async def list_rosters():
    if db is not None:
        return [clean(x) async for x in db.rosters.find().sort("created_at", -1).limit(100)]
    return []


def roster_date_matches(value, target):
    text = str(value or "").strip()
    if not text: return False
    if text == target: return True
    try:
        from datetime import date
        parsed = date.fromisoformat(text)
        return parsed.isoformat() == target
    except ValueError:
        pass
    from datetime import date
    wanted = date.fromisoformat(target)
    try:
        parsed=datetime.strptime(text + " 2000", "%d-%b %Y").date()
        if parsed.month==wanted.month and parsed.day==wanted.day: return True
    except ValueError:
        pass
    for fmt in ("%d-%b-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            parsed = datetime.strptime(text, fmt).date()
            return parsed == wanted
        except ValueError:
            continue
    return False


async def roster_people_for_shift(target_date: str, shift: str):
    if db is None:
        raise HTTPException(503, "MongoDB must be connected to use the imported roster.")
    try:
        datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(422, "Date must use YYYY-MM-DD format.") from exc
    roster = await db.rosters.find_one(sort=[("created_at", -1)])
    if not roster:
        raise HTTPException(409, "Import a roster in Roster Management before generating assignments.")
    names = {x["alias"].strip().lower(): x.get("name", "") for x in await db.analysts.find().to_list(length=None)}
    people = []
    for row in roster.get("analysts", []):
        alias = str(row.get("alias", "")).strip()
        code = next((str(entry.get("code", "")).strip().upper() for entry in row.get("entries", [])
                     if roster_date_matches(entry.get("date"), target_date)), "")
        if code == shift:
            people.append({"alias": alias, "name": row.get("name") or names.get(alias.lower(), ""), "status": shift})
    if not people:
        return []
    missing = [person["alias"] for person in people if not person["name"]]
    if missing:
        raise HTTPException(422, "Add full names for these roster aliases in Analyst Directory: " + ", ".join(missing[:8]))
    return people


@app.get("/api/rosters/working")
async def working_analysts(date: str, shift: str):
    shift = shift.upper()
    if shift not in SHIFTS: raise HTTPException(422, "Shift must be A, B or C.")
    working=await roster_people_for_shift(date,shift)
    return {"date":date,"shift":shift,"analysts":[{**person,"shift_code":shift,"roster_code":shift,"status":"available"} for person in working],"available_count":len(working),"roster_loaded":True}


@app.get("/api/rosters/latest")
async def latest_roster():
    if db is None: raise HTTPException(503, "MongoDB must be connected to load saved rosters.")
    roster=await db.rosters.find_one(sort=[("created_at",-1)])
    if not roster: return {"roster_loaded":False,"analysts":[]}
    aliases={x["alias"].lower():x.get("name","") for x in await db.analysts.find().to_list(length=None)}
    rows=[]
    for row in roster.get("analysts",[]):
        alias=str(row.get("alias","")).strip()
        rows.append({"alias":alias,"name":row.get("name") or aliases.get(alias.lower(),""),"entries":row.get("entries",[])})
    return {"roster_loaded":True,"filename":roster.get("filename"),"selected_sheet":roster.get("selected_sheet"),"created_at":roster.get("created_at"),"analysts":rows}


@app.post("/api/rosters")
async def import_roster(body: RosterImport):
    if not body.analysts:
        raise HTTPException(422, "Roster preview contains no mapped analysts to import.")
    if db is None:
        raise HTTPException(503, "MongoDB is required to persist an imported roster.")
    aliases_without_names = [row.get("alias", "").strip() for row in body.analysts if not row.get("name", "").strip()]
    known = {x["alias"].strip().lower(): x.get("name", "") for x in await db.analysts.find({"alias": {"$in": aliases_without_names}}).to_list(length=None)}
    missing = [a for a in aliases_without_names if not known.get(a.lower())]
    if missing:
        raise HTTPException(422, "These aliases need a name in the Analyst Directory before import: " + ", ".join(missing[:8]))
    resolved_rows = [{**row, "alias": row.get("alias", "").strip(), "name": row.get("name", "").strip() or known[row.get("alias", "").strip().lower()]} for row in body.analysts]
    doc = {**body.model_dump(), "analysts": resolved_rows, "created_at": datetime.now(timezone.utc).isoformat()}
    result = await db.rosters.insert_one(doc)
    doc["_id"] = result.inserted_id
    for row in resolved_rows:
        analyst = {"alias": row["alias"], "name": row["name"], "active": True, "updated_at": doc["created_at"]}
        await db.analysts.update_one({"alias": row["alias"]}, {"$set": analyst, "$setOnInsert": {"created_at": doc["created_at"]}}, upsert=True)
    return clean(doc)


@app.get("/api/notes")
async def get_notes(date: str | None = None, shift: str | None = None):
    query = {}
    if date: query["date"] = date
    if shift: query["shift"] = shift.upper()
    if db is not None:
        return [clean(x) async for x in db.shift_notes.find(query).sort("date", -1).limit(200)]
    return []


@app.post("/api/notes")
async def upsert_notes(body: ShiftNote):
    if body.shift.upper() not in SHIFTS:
        raise HTTPException(422, "Shift must be A, B or C.")
    if db is None:
        raise HTTPException(503, "MongoDB is required to persist shift notes.")
    assignment=await db.assignments.find_one({"date":body.date,"shift":body.shift.upper()},sort=[("version",-1)])
    allowed=(assignment or {}).get("payload",{}).get("notes_eligible",[])
    if body.owner not in allowed:
        raise HTTPException(422,"Shift Notes owner must be an alert-assigned analyst for this shift.")
    doc = {**body.model_dump(), "shift": body.shift.upper(), "updated_at": datetime.now(timezone.utc).isoformat()}
    await db.shift_notes.update_one({"date": body.date, "shift": body.shift.upper()}, {"$set": doc, "$setOnInsert": {"created_at": doc["updated_at"]}}, upsert=True)
    return clean(await db.shift_notes.find_one({"date": body.date, "shift": body.shift.upper()}))


@app.put("/api/analysts/{alias}")
async def upsert_analyst(alias: str, record: AnalystRecord):
    if alias.strip().lower() != record.alias.strip().lower():
        raise HTTPException(422, "Path alias and record alias must match.")
    doc = {**record.model_dump(), "updated_at": datetime.now(timezone.utc).isoformat()}
    if db is not None:
        await db.analysts.update_one({"alias": record.alias}, {"$set": doc, "$setOnInsert": {"created_at": doc["updated_at"]}}, upsert=True)
        return clean(await db.analysts.find_one({"alias": record.alias}))
    local_analysts[record.alias] = doc
    return doc


@app.delete("/api/analysts/{alias}")
async def delete_analyst(alias: str):
    if db is not None:
        result = await db.analysts.delete_one({"alias": alias})
        if result.deleted_count == 0:
            raise HTTPException(404, "Analyst was not found.")
    elif alias not in local_analysts:
        raise HTTPException(404, "Analyst was not found.")
    else:
        del local_analysts[alias]
    return {"deleted": True, "alias": alias}


@app.post("/api/assignments")
async def save_assignment(body: SaveAssignment):
    if body.shift.upper() not in SHIFTS:
        raise HTTPException(422, "Shift must be A, B or C.")
    people=await roster_people_for_shift(body.date,body.shift.upper())
    eligible_aliases={x["alias"] for x in people}
    from datetime import date, timedelta
    selected=date.fromisoformat(body.date); monday=selected-timedelta(days=selected.weekday()); sunday=monday+timedelta(days=6)
    history_query={"date":{"$gte":monday.isoformat(),"$lte":sunday.isoformat()},"published":True}
    previous=await db.assignments.find(history_query).to_list(length=1000)
    previous=[x for x in previous if not (x.get("date")==body.date and x.get("shift")==body.shift.upper())]
    weekly_history={}
    for saved in previous:
        for assignment in saved.get("payload",{}).get("assignments",[]):
            alias=assignment.get("alias")
            if not alias: continue
            tasks=[x.get("task") for x in assignment.get("alert_tasks",[]) if x.get("task")]
            tasks+=assignment.get("manual_tasks",[])+assignment.get("roles",[])
            weekly_history.setdefault(alias,[]).extend(tasks)
    violations=validate_assignment_payload(body.payload,body.shift.upper(),eligible_aliases,weekly_history)
    if body.published and violations: raise HTTPException(422,{"message":"Assignment validation failed.","conflicts":violations})
    if body.published and not body.payload.get("compliant", False):
        raise HTTPException(409, "Resolve all conflicts before publishing this assignment.")
    timestamp = datetime.now(timezone.utc).isoformat()
    if db is not None:
        previous = await db.assignments.find_one({"date": body.date, "shift": body.shift.upper()}, sort=[("version", -1)])
        doc = {"date": body.date, "shift": body.shift.upper(), "payload": body.payload, "validation_conflicts":violations, "published": body.published, "version": (previous or {}).get("version", 0) + 1, "created_at": timestamp, "week_start": monday.isoformat()}
        result = await db.assignments.insert_one(doc)
        doc["_id"] = result.inserted_id
        return clean(doc)
    key = f"{body.date}:{body.shift.upper()}"
    version = len(local_assignments.get(key, [])) + 1
    doc = {"id": str(uuid4()), "date": body.date, "shift": body.shift.upper(), "payload": body.payload, "published": body.published, "version": version, "created_at": timestamp}
    local_assignments.setdefault(key, []).append(doc)
    return doc


async def _weekly_task_history(target_date: str, skip_shift: str):
    from datetime import date, timedelta
    selected=date.fromisoformat(target_date); monday=selected-timedelta(days=selected.weekday()); sunday=monday+timedelta(days=6)
    docs=await db.assignments.find({"date":{"$gte":monday.isoformat(),"$lte":sunday.isoformat()},"published":True}).to_list(length=1000)
    docs=[item for item in docs if not (item.get("date")==target_date and item.get("shift")==skip_shift)]
    history={}
    for saved in docs:
        for row in saved.get("payload",{}).get("assignments",[]):
            alias=row.get("alias")
            if not alias: continue
            tasks=[item.get("task") for item in row.get("alert_tasks",[]) if item.get("task")]
            tasks += [item.get("task") for item in row.get("secondary_alert_tasks",[]) if item.get("task")]
            tasks += row.get("manual_tasks",[])+row.get("roles",[])
            history.setdefault(alias,[]).extend(tasks)
    return monday,history


async def _commit_reassignment(target_date: str, shift: str, *, task: str, from_alias: str, to_alias: str,
                               changed_by: str, reason: str | None, action: str="reassign", reversal_of: str | None=None):
    if db is None: raise HTTPException(503,"MongoDB is required to save task reassignments.")
    people=await roster_people_for_shift(target_date,shift)
    latest=await db.assignments.find_one({"date":target_date,"shift":shift},sort=[("version",-1)])
    if not latest: raise HTTPException(404,"Save the generated assignment as a draft before reassigning a task.")
    monday,weekly_history=await _weekly_task_history(target_date,shift)
    config_records=[x async for x in db.task_config.find()]
    task_config={x["task"]:{k:v for k,v in x.items() if k not in {"_id","task"}} for x in config_records}
    try:
        updated_payload=apply_reassignment(latest["payload"],task=task,from_alias=from_alias,to_alias=to_alias,
                                           roster_people=people,task_config=task_config,weekly_history=weekly_history)
    except ReassignmentConflict as exc:
        raise HTTPException(422,{"message":"Task cannot be reassigned.","reason":str(exc)}) from exc
    violations=validate_assignment_payload(updated_payload,shift,{p["alias"] for p in people},weekly_history)
    if violations:
        raise HTTPException(422,{"message":"Reassignment violates assignment rules.","conflicts":violations})
    if latest.get("published") and not updated_payload.get("compliant"):
        raise HTTPException(409,"This published assignment cannot be changed until all conflicts are resolved.")
    now=datetime.now(timezone.utc).isoformat()
    people_by_alias={p["alias"]:p for p in people}
    event={"event_id":str(uuid4()),"action":action,"task":task,
           "original_analyst":from_alias,"original_analyst_name":people_by_alias[from_alias]["name"],
           "new_analyst":to_alias,"new_analyst_name":people_by_alias[to_alias]["name"],
           "date":target_date,"shift":shift,"created_at":now,"changed_by":changed_by.strip(),
           "reason":(reason or "").strip(),"reversal_of":reversal_of}
    doc={"date":target_date,"shift":shift,"payload":updated_payload,"published":latest.get("published",False),
         "validation_conflicts":[],"version":latest.get("version",0)+1,"created_at":now,"week_start":monday.isoformat(),
         "last_reassignment":event}
    inserted=await db.assignments.insert_one(doc)
    event["assignment_version"]=doc["version"]
    await db.reassignment_history.insert_one(event)
    doc["_id"]=inserted.inserted_id
    return {"assignment":clean(doc),"payload":updated_payload,"event":event}


@app.post("/api/assignments/{target_date}/{shift}/reassign")
async def reassign_task(target_date: str, shift: str, body: ReassignTaskRequest):
    shift=shift.upper()
    if shift not in SHIFTS: raise HTTPException(422,"Shift must be A, B or C.")
    return await _commit_reassignment(target_date,shift,task=body.task,from_alias=body.from_alias,
                                      to_alias=body.to_alias,changed_by=body.changed_by,reason=body.reason)


@app.post("/api/assignments/{target_date}/{shift}/reassign/undo")
async def undo_reassignment(target_date: str, shift: str, body: UndoReassignmentRequest):
    shift=shift.upper()
    if shift not in SHIFTS: raise HTTPException(422,"Shift must be A, B or C.")
    if db is None: raise HTTPException(503,"MongoDB is required to undo task reassignments.")
    previous=await db.reassignment_history.find_one({"date":target_date,"shift":shift,"action":"reassign","undone":{"$ne":True}},sort=[("created_at",-1)])
    if not previous: raise HTTPException(404,"There is no reassignment available to undo.")
    result=await _commit_reassignment(target_date,shift,task=previous["task"],from_alias=previous["new_analyst"],
                                      to_alias=previous["original_analyst"],changed_by=body.changed_by,
                                      reason=body.reason or f"Undo reassignment {previous['event_id']}",action="undo",reversal_of=previous["event_id"])
    await db.reassignment_history.update_one({"event_id":previous["event_id"]},{"$set":{"undone":True,"undo_event_id":result["event"]["event_id"]}})
    return result


@app.get("/api/reassignments")
async def reassignment_history(date: str | None = None, shift: str | None = None):
    if db is None: raise HTTPException(503,"MongoDB is required to load reassignment history.")
    query={}
    if date: query["date"]=date
    if shift: query["shift"]=shift.upper()
    return [clean(x) async for x in db.reassignment_history.find(query).sort("created_at",-1).limit(200)]


@app.get("/api/assignments")
async def assignment_history(date: str | None = None, shift: str | None = None):
    if db is not None:
        query = {}
        if date: query["date"] = date
        if shift: query["shift"] = shift.upper()
        return [clean(x) async for x in db.assignments.find(query).sort([("date", -1), ("version", -1)]).limit(500)]
    docs = [x for batch in local_assignments.values() for x in batch if (not date or x["date"] == date) and (not shift or x["shift"] == shift.upper())]
    return sorted(docs, key=lambda x: (x["date"], x["version"]), reverse=True)


@app.get("/api/history/week/{week_start}")
async def weekly_history(week_start: str):
    from datetime import date, timedelta
    try:
        monday = date.fromisoformat(week_start)
    except ValueError as exc:
        raise HTTPException(422, "Week start must be an ISO date.") from exc
    if monday.weekday() != 0:
        raise HTTPException(422, "Week start must be a Monday.")
    sunday = monday + timedelta(days=6)
    if db is not None:
        docs = [x async for x in db.assignments.find({"date": {"$gte": monday.isoformat(), "$lte": sunday.isoformat()}, "published": True})]
    else:
        docs = [x for batch in local_assignments.values() for x in batch if monday.isoformat() <= x["date"] <= sunday.isoformat() and x["published"]]
    by_analyst = {}
    for doc in docs:
        payload = doc["payload"]
        for a in payload.get("assignments", []):
            entry = by_analyst.setdefault(a["alias"], {"alias": a["alias"], "name": a["name"], "assignments": []})
            tasks = [x["task"] for x in a.get("alert_tasks", [])] + a.get("manual_tasks", []) + a.get("roles", [])
            entry["assignments"].append({"date": doc["date"], "shift": doc["shift"], "tasks": sorted(set(tasks))})
    return {"week_start": monday.isoformat(), "week_end": sunday.isoformat(), "analysts": list(by_analyst.values())}


@app.get("/api/config")
async def config():
    if db is not None:
        tasks=[x async for x in db.task_config.find().sort("task",1)]
    else:
        if not local_task_config:
            local_task_config.update({x["task"]:x for x in default_task_records()})
        tasks=list(local_task_config.values())
    schedule_status={item.name:item.status for item in SCHEDULES}
    public_tasks=[]
    for item in tasks:
        task_name=item.get("task","")
        public_tasks.append({**item,"name":task_name,"category":item.get("taskCategory","Manual"),
                             "status":schedule_status.get(task_name,"configured")})
    return {"timezone":"Asia/Kolkata",
            "shifts":[{"code":s.code,"label":s.label,"start":s.start%24,"end":s.end%24} for s in SHIFTS.values()],
            "tasks":public_tasks}


@app.put("/api/config/tasks/{task_name}")
async def update_task_config(task_name: str, update: TaskConfiguration):
    if task_name.strip().casefold()!=update.task.strip().casefold():
        raise HTTPException(422,"Path task and task configuration name must match.")
    if update.isPrimary==update.isSecondary:
        raise HTTPException(422,"A configured task must be either primary or secondary.")
    if update.taskCategory not in {"Alert","Manual"}:
        raise HTTPException(422,"Task category must be Alert or Manual.")
    if update.isAlert!=(update.taskCategory=="Alert"):
        raise HTTPException(422,"Alert flag and task category must agree.")
    doc=update.model_dump()
    if db is not None:
        await db.task_config.update_one({"task":update.task},{"$set":doc,"$setOnInsert":{"created_at":datetime.now(timezone.utc).isoformat()}},upsert=True)
        return await db.task_config.find_one({"task":update.task},{"_id":0})
    local_task_config[update.task]=doc
    return doc


@app.get("/api/schedules/{shift}")
def schedules(shift: str):
    shift = shift.upper()
    if shift not in SHIFTS:
        raise HTTPException(404, "Shift must be A, B or C")
    return {"shift": shift, "timezone": "Asia/Kolkata", "tasks": schedule_for_shift(shift)}


@app.post("/api/rosters/preview")
async def roster_preview(file: UploadFile = File(...), sheet_name: str | None = Form(None),
                        header_row: int | None = Form(None), alias_column: int | None = Form(None),
                        shift_columns: str | None = Form(None), name_column: int | None = Form(None)):
    columns = [int(x) for x in shift_columns.split(",") if x.strip()] if shift_columns else None
    return await preview_workbook(file, sheet_name, header_row, alias_column, columns, name_column)


@app.post("/api/assignments/generate")
async def generate(request: GenerateRequest):
    try:
        if request.shift.upper() not in SHIFTS:
            raise HTTPException(422, "Shift must be A, B or C.")
        if not request.date:
            raise HTTPException(422, "Select a roster date before generating assignments.")
        roster_people = await roster_people_for_shift(request.date, request.shift.upper())
        resolved_analysts = [Analyst(alias=x["alias"], name=x["name"], status=x["status"]) for x in roster_people]
        from datetime import date, timedelta
        selected=date.fromisoformat(request.date); monday=selected-timedelta(days=selected.weekday()); sunday=monday+timedelta(days=6)
        query={"date":{"$gte":monday.isoformat(),"$lte":sunday.isoformat()},"published":True}
        if db is not None:
            previous=await db.assignments.find(query).to_list(length=1000)
        else:
            previous=[x for batch in local_assignments.values() for x in batch if monday.isoformat()<=x["date"]<=sunday.isoformat() and x.get("published")]
        previous=[x for x in previous if not (x.get("date")==request.date and x.get("shift")==request.shift.upper())]
        weekly_history={}
        notes_history=[]
        for saved in previous:
            saved_payload=saved.get("payload",{})
            notes_owner=saved_payload.get("notes_owner")
            if notes_owner: notes_history.append(notes_owner)
            for assignment in saved_payload.get("assignments",[]):
                alias=assignment.get("alias")
                if not alias: continue
                tasks=[x.get("task") for x in assignment.get("alert_tasks",[]) if x.get("task")]
                tasks += assignment.get("manual_tasks",[])
                tasks += assignment.get("roles",[])
                weekly_history.setdefault(alias,[]).extend(tasks)
        if db is not None:
            config_records=[x async for x in db.task_config.find()]
        else:
            if not local_task_config:
                local_task_config.update({x["task"]:x for x in default_task_records()})
            config_records=list(local_task_config.values())
        task_config={x["task"]:{k:v for k,v in x.items() if k not in {"_id","task"}} for x in config_records}
        return allocate(
            shift=request.shift.upper(),
            analysts=resolved_analysts,
            primary_sanity=request.primary_sanity,
            secondary_sanity=request.secondary_sanity,
            poc=request.poc, boc=request.boc, boc1=request.boc1,
            weekly_history=weekly_history,
            shift_lead=request.shift_lead,
            lead_works_sanity=request.lead_works_sanity,
            history_verified=True,
            allow_weekly_override=False,
            notes_history=notes_history,
            task_config=task_config,
            allocation_round=request.allocation_round,
        )
    except AllocationConflict as exc:
        raise HTTPException(422, {"message": str(exc), "conflicts": exc.conflicts}) from exc
