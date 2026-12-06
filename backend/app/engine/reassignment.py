from copy import deepcopy

from .allocator import DEFAULT_TASK_CONFIG, PRIMARY_ALERTS, PRIMARY_MANUAL, SECONDARY_ALERTS, SECONDARY_MANUAL


class ReassignmentConflict(ValueError):
    pass


def _has_work(row):
    return bool(row.get("alert_type") or row.get("alert_tasks") or row.get("secondary_alert_tasks")
                or row.get("manual_tasks") or row.get("roles"))


def _workload(row, config):
    weights = {name:float(item.get("workloadWeight", DEFAULT_TASK_CONFIG.get(name,{}).get("workloadWeight",1)))
               for name,item in config.items()}
    score=0.0
    if row.get("alert_type"):
        score += weights.get(row["alert_type"],6)
    score += sum(weights.get(item.get("task"),1) for item in row.get("secondary_alert_tasks",[]))
    score += sum(weights.get(task,6) for task in row.get("primary_manual_tasks",[]))
    score += sum(weights.get(task,2) for task in row.get("secondary_manual_tasks",[]))
    return score


def apply_reassignment(payload: dict, *, task: str, from_alias: str, to_alias: str,
                       roster_people: list[dict], task_config: dict[str,dict],
                       weekly_history: dict[str,list[str]]):
    if from_alias==to_alias:
        raise ReassignmentConflict("Choose a different analyst for reassignment.")
    roster={x["alias"]:x for x in roster_people}
    if from_alias not in roster:
        raise ReassignmentConflict("The current analyst is no longer on the selected date and shift roster.")
    if to_alias not in roster:
        raise ReassignmentConflict("The selected analyst is not working this date and shift.")

    rows=deepcopy(payload.get("assignments",[]))
    source=next((x for x in rows if x.get("alias")==from_alias),None)
    target=next((x for x in rows if x.get("alias")==to_alias),None)
    if source is None:
        raise ReassignmentConflict("The task’s current assignment could not be found.")
    target=target or {"alias":to_alias,"name":roster[to_alias]["name"],"roles":[],"alert_type":None,
                      "alert_tasks":[],"secondary_alert_tasks":[],"primary_manual_tasks":[],
                      "secondary_manual_tasks":[],"manual_tasks":[]}
    if target.get("alias")==payload.get("shift_lead"):
        raise ReassignmentConflict("Shift Lead cannot receive an operational task.")
    target_roles=set(target.get("roles",[]))
    if target_roles.intersection({"Primary Sanity","Secondary Sanity"}):
        raise ReassignmentConflict("Sanity analysts cannot receive operational tasks.")
    if task=="Clustering by Subject" and target.get("alert_type"):
        raise ReassignmentConflict("Clustering by Subject is a primary manual task and cannot go to an analyst with a primary alert.")

    config={**DEFAULT_TASK_CONFIG,**task_config}
    classification=config.get(task,{})
    roles=[x for x in ("POC","BOC","BOC-1") if x in target_roles]
    target_role=roles[0] if roles else "Analyst"
    if target_role=="POC" and task in PRIMARY_ALERTS+SECONDARY_ALERTS:
        raise ReassignmentConflict("POC is manual-only and cannot receive alert tasks.")
    if classification and target_role not in classification.get("eligibleRoles",["Analyst","POC","BOC","BOC-1"]):
        raise ReassignmentConflict(f"{task} is not eligible for the {target_role} role.")
    task_kind=None
    if source.get("alert_type")==task and task in PRIMARY_ALERTS:
        task_kind="primary_alert"
        if target_role=="POC":
            raise ReassignmentConflict("POC is manual-only and cannot receive alert tasks.")
        if target.get("alert_type") and target.get("alert_type")!=task:
            raise ReassignmentConflict("The selected analyst already owns a different primary alert type.")
        slots=source.get("alert_tasks",[])
        if not slots:
            raise ReassignmentConflict("The primary alert has no scheduled occurrences to move.")
    elif any(item.get("task")==task for item in source.get("secondary_alert_tasks",[])) and task in SECONDARY_ALERTS:
        task_kind="secondary_alert"
        if target_role=="POC":
            raise ReassignmentConflict("POC is manual-only and cannot receive alert tasks.")
        if any(item.get("task")==task for item in target.get("secondary_alert_tasks",[])):
            raise ReassignmentConflict("The selected analyst already owns this secondary alert.")
    elif task in source.get("primary_manual_tasks",[]) and task in PRIMARY_MANUAL:
        task_kind="primary_manual"
    elif task in source.get("secondary_manual_tasks",[]) and task in SECONDARY_MANUAL:
        task_kind="secondary_manual"
    else:
        raise ReassignmentConflict("The selected analyst does not currently own this task.")

    if task in weekly_history.get(to_alias,[]):
        raise ReassignmentConflict(f"{roster[to_alias]['name']} already completed {task} earlier this week.")
    target_manuals=set(target.get("secondary_manual_tasks",[]))
    if task_kind=="secondary_manual":
        paired={"ML Model FP":"FP by From Sender","FP by From Sender":"ML Model FP",
                "FP URL List":"FP Domain List","FP Domain List":"FP URL List"}.get(task)
        if paired and paired in target_manuals:
            raise ReassignmentConflict(f"{task} and {paired} must be assigned to different analysts.")
        if task in target_manuals or task in target.get("primary_manual_tasks",[]):
            raise ReassignmentConflict(f"{roster[to_alias]['name']} already has {task} in this shift.")
    if task_kind=="primary_manual" and (task in target.get("primary_manual_tasks",[]) or task in target.get("secondary_manual_tasks",[])):
        raise ReassignmentConflict(f"{roster[to_alias]['name']} already has {task} in this shift.")

    if task_kind=="primary_alert":
        target["alert_type"]=task
        target["alert_tasks"]=source["alert_tasks"]
        source["alert_type"]=None
        source["alert_tasks"]=[]
    elif task_kind=="secondary_alert":
        moving=[item for item in source["secondary_alert_tasks"] if item.get("task")==task]
        target.setdefault("secondary_alert_tasks",[]).extend(moving)
        source["secondary_alert_tasks"]=[item for item in source["secondary_alert_tasks"] if item.get("task")!=task]
    elif task_kind=="primary_manual":
        target.setdefault("primary_manual_tasks",[]).append(task)
        source["primary_manual_tasks"].remove(task)
    else:
        target.setdefault("secondary_manual_tasks",[]).append(task)
        source["secondary_manual_tasks"].remove(task)
    for row in (source,target):
        row["manual_tasks"]=list(dict.fromkeys(row.get("primary_manual_tasks",[])+row.get("secondary_manual_tasks",[])))
    if target not in rows:
        rows.append(target)
    rows=[row for row in rows if _has_work(row)]
    payload=deepcopy(payload)
    payload["assignments"]=rows
    candidates=[row for row in rows if not set(row.get("roles",[])).intersection({"Primary Sanity","Secondary Sanity"})
                and (row.get("alert_type") or row.get("secondary_alert_tasks") or row.get("manual_tasks"))]
    payload["notes_eligible"]=[row["alias"] for row in candidates]
    if payload.get("notes_owner") not in payload["notes_eligible"]:
        payload["notes_owner"]=min(candidates,key=lambda row:(_workload(row,config),row["alias"]))["alias"] if candidates else None
    return payload
