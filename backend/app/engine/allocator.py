from dataclasses import dataclass

from .schedules import MANUAL_TASKS, SHIFTS, SCHEDULES, schedule_for_shift

PRIMARY_ALERTS = (
    "Sender Domain", "OLC Google Spam", "Abused TLD", "FN Outlier",
    "FN Outlier Sender Prevalence", "Clustering by TDNA",
)
SECONDARY_ALERTS = ("Aggressive FP",)
PRIMARY_MANUAL = ("Manual FN VA 60", "SEWR TDNA Outbound", "Clustering by Subject")
SECONDARY_MANUAL = (
    "ML Model FP", "FP Domain List", "FP URL List", "Simple Subject", "DKIM Reply",
    "Consumer WG FP", "Spam from Amazon", "FP by From Sender",
)
ALERT_NAMES = PRIMARY_ALERTS + SECONDARY_ALERTS
HEAVY_MANUAL = PRIMARY_MANUAL
LIGHT_MANUAL = SECONDARY_MANUAL

DEFAULT_TASK_CONFIG = {
    **{name: {"taskCategory": "Alert", "priorityLevel": "Primary", "isAlert": True,
             "isPrimary": True, "isSecondary": False, "eligibleRoles": ["Analyst", "BOC", "BOC-1"],
             "workloadWeight": 9 if name in {"FN Outlier", "FN Outlier Sender Prevalence"} else 6,
             "frequency": "scheduled", "executionSchedule": []}
       for name in PRIMARY_ALERTS},
    "Aggressive FP": {"taskCategory": "Alert", "priorityLevel": "Secondary", "isAlert": True,
                       "isPrimary": False, "isSecondary": True, "eligibleRoles": ["Analyst", "BOC", "BOC-1"],
                       "workloadWeight": 1, "frequency": "scheduled", "executionSchedule": []},
    **{name: {"taskCategory": "Manual", "priorityLevel": "Primary", "isAlert": False,
             "isPrimary": True, "isSecondary": False, "eligibleRoles": ["Analyst", "POC", "BOC", "BOC-1"],
             "workloadWeight": 6, "frequency": "per shift", "executionSchedule": []}
       for name in PRIMARY_MANUAL},
    **{name: {"taskCategory": "Manual", "priorityLevel": "Secondary", "isAlert": False,
             "isPrimary": False, "isSecondary": True, "eligibleRoles": ["Analyst", "POC", "BOC", "BOC-1"],
             "workloadWeight": 2, "frequency": "per shift", "executionSchedule": []}
       for name in SECONDARY_MANUAL},
}


@dataclass(frozen=True)
class Analyst:
    alias: str
    name: str
    status: str = "available"


class AllocationConflict(ValueError):
    def __init__(self, conflicts: list[dict]):
        self.conflicts = conflicts
        super().__init__("Assignment needs attention")


def allocate(*, shift: str, analysts: list[Analyst], primary_sanity: str,
             secondary_sanity: str | None = None, poc: str | None = None,
             boc: str | None = None, boc1: str | None = None,
             weekly_history: dict[str, list[str]] | None = None,
             shift_lead: str | None = None, lead_works_sanity: bool = False,
             history_verified: bool = False, allow_weekly_override: bool = False,
             notes_history: list[str] | None = None,
             task_config: dict[str, dict] | None = None,
             allocation_round: int = 0) -> dict:
    if shift not in SHIFTS:
        raise AllocationConflict([{"code": "invalid_shift", "message": "Choose shift A, B or C."}])
    aliases = [a.alias.strip() for a in analysts]
    if len(aliases) != len(set(aliases)):
        raise AllocationConflict([{"code": "duplicate_alias", "message": "The roster contains a duplicate analyst alias."}])
    active = {a.alias.strip(): a for a in analysts if a.status.upper() in {"A", "B", "C", "AVAILABLE", "WORKING"}}
    roles = {k: v for k, v in {"Primary Sanity": primary_sanity, "Secondary Sanity": secondary_sanity,
                              "POC": poc, "BOC": boc, "BOC-1": boc1}.items() if v}
    conflicts = []
    if not primary_sanity:
        conflicts.append({"code": "missing_primary_sanity", "message": "Select a Primary Sanity analyst."})
    for role, alias in roles.items():
        if alias not in active:
            conflicts.append({"code": "ineligible_role", "role": role, "alias": alias,
                              "message": f"{alias} is not working this shift."})
    if len(set(roles.values())) != len(roles):
        conflicts.append({"code": "duplicate_role", "message": "Sanity, POC, BOC and BOC-1 must be assigned to different people."})
    if shift_lead and shift_lead not in active:
        conflicts.append({"code": "ineligible_shift_lead", "message": "Shift Lead is not in this date and shift roster."})
    if shift_lead and not lead_works_sanity and shift_lead in set(roles.values()):
        conflicts.append({"code": "shift_lead_restricted", "message": "A Shift Lead who is not working as Sanity cannot hold another operational role."})
    if lead_works_sanity and (not shift_lead or shift_lead not in {primary_sanity, secondary_sanity}):
        conflicts.append({"code": "shift_lead_sanity_required", "message": "Select the Shift Lead as Primary or Secondary Sanity when enabled."})
    if conflicts:
        raise AllocationConflict(conflicts)

    config = {**DEFAULT_TASK_CONFIG, **(task_config or {})}
    primary_alerts=tuple(task for task in PRIMARY_ALERTS if config.get(task,{}).get("isAlert") and config.get(task,{}).get("isPrimary"))
    secondary_alerts=tuple(task for task in SECONDARY_ALERTS if config.get(task,{}).get("isAlert") and config.get(task,{}).get("isSecondary"))
    primary_manual=tuple(task for task in PRIMARY_MANUAL if not config.get(task,{}).get("isAlert") and config.get(task,{}).get("isPrimary"))
    secondary_manual=tuple(task for task in SECONDARY_MANUAL if not config.get(task,{}).get("isAlert") and config.get(task,{}).get("isSecondary"))
    history = weekly_history or {}
    history_conflicts = []
    if not history_verified:
        history_conflicts.append({"code": "weekly_history_unavailable", "message": "Weekly history has not been loaded; repetition cannot be confirmed."})
    result = {alias: {"roles": [], "alert_type": None, "alert_tasks": [], "secondary_alert_tasks": [],
                      "primary_manual_tasks": [], "secondary_manual_tasks": [], "manual_tasks": []}
              for alias in sorted(active)}
    for role, alias in roles.items():
        result[alias]["roles"].append(role)

    sanity = {primary_sanity} | ({secondary_sanity} if secondary_sanity else set())
    non_operational_lead = {shift_lead} if shift_lead and not lead_works_sanity else set()
    blocked = sanity | non_operational_lead
    if lead_works_sanity:
        blocked |= {shift_lead}
    operational = [alias for alias in sorted(active) if alias not in blocked]
    rotation = allocation_round % len(operational) if operational else 0
    rotated_operational = operational[rotation:] + operational[:rotation]
    tie_rank = {alias: index for index, alias in enumerate(rotated_operational)}
    notes = history
    conflicts_out = []
    overrides = []
    schedules = {item["task"]: item for item in schedule_for_shift(shift)}
    weights = {name: max(0.1, float(data.get("workloadWeight", DEFAULT_TASK_CONFIG[name]["workloadWeight"])))
               for name, data in config.items() if name in DEFAULT_TASK_CONFIG}
    workload = {alias: 0.0 for alias in active}
    secondary_count = {alias: 0 for alias in active}
    primary_count = {alias: 0 for alias in active}
    total_task_count = {alias: 0 for alias in active}
    hourly_alert_owners = set()

    def add_work(alias: str, task: str, primary: bool = False):
        workload[alias] += weights.get(task, 1.0)
        total_task_count[alias] += 1
        if primary:
            primary_count[alias] += 1

    def eligible(alias: str, task: str):
        permitted = config.get(task, {}).get("eligibleRoles", ["Analyst", "POC", "BOC", "BOC-1"])
        role = next((r for r in result[alias]["roles"] if r in {"POC", "BOC", "BOC-1"}), "Analyst")
        return role in permitted or (role == "BOC-1" and "BOC" in permitted)

    # Phase 3: primary alert coverage; one distinct owner for each type.
    alert_owners = {}
    alert_pool = [alias for alias in operational if "POC" not in result[alias]["roles"]]
    for task in primary_alerts:
        schedule = schedules.get(task)
        if not schedule or schedule["status"] != "configured":
            conflicts_out.append({"code": "schedule_unconfirmed", "task": task, "message": f"Primary alert schedule for {task} is not configured."})
            continue
        if not schedule["times"]:
            continue
        candidates = [a for a in alert_pool if eligible(a, task) and task not in notes.get(a, [])]
        repeated = [a for a in alert_pool if eligible(a, task) and task in notes.get(a, [])]
        if not candidates and allow_weekly_override and repeated:
            candidates = repeated
            overrides.append({"code": "weekly_override", "task": task, "message": f"Weekly repetition override used for {task}."})
        if not candidates:
            cause = "weekly uniqueness" if repeated else "insufficient eligible analysts"
            conflicts_out.append({"code": "primary_alert_unassigned", "task": task,
                                  "message": f"{task} could not be assigned because of {cause}; one dedicated analyst is required."})
            continue
        chosen = min(candidates, key=lambda a: (primary_count[a], workload[a], tie_rank[a]))
        alert_pool.remove(chosen)
        alert_owners[task] = chosen
        result[chosen]["alert_type"] = task
        result[chosen]["alert_tasks"] = [{"task": task, "time": t} for t in schedule["times"]]
        if task in {"FN Outlier", "FN Outlier Sender Prevalence"}:
            hourly_alert_owners.add(chosen)
        add_work(chosen, task, primary=True)

    # Phase 4: both primary manual tasks are mandatory where eligible staffing/history permit.
    primary_manual_owners = set()
    for task in primary_manual:
        available = [a for a in operational if eligible(a, task) and task not in notes.get(a, [])
                     and not (task=="Clustering by Subject" and result[a]["alert_type"])]
        distinct = [a for a in available if a not in primary_manual_owners]
        without_alert = [a for a in distinct if a not in alert_owners.values()]
        candidates = without_alert or distinct or available
        if not candidates:
            repeated = [a for a in operational if eligible(a, task) and task in notes.get(a, [])
                        and not (task=="Clustering by Subject" and result[a]["alert_type"])]
            reason = "weekly uniqueness" if repeated else ("Clustering by Subject requires an analyst without a primary alert" if task=="Clustering by Subject" else "insufficient eligible staffing")
            conflicts_out.append({"code": "primary_manual_unassigned", "task": task,
                                  "message": f"{task} could not be assigned because of {reason}. No eligible analyst was silently substituted."})
            continue
        chosen = min(candidates, key=lambda a: (primary_count[a], workload[a], secondary_count[a], tie_rank[a]))
        result[chosen]["primary_manual_tasks"].append(task)
        result[chosen]["manual_tasks"].append(task)
        primary_manual_owners.add(chosen)
        add_work(chosen, task, primary=True)

    # Phase 5: Aggressive FP is secondary alert work, paired with primary work where possible.
    for task in secondary_alerts:
        schedule = schedules.get(task)
        if not schedule or schedule["status"] != "configured":
            conflicts_out.append({"code": "schedule_unconfirmed", "task": task, "message": f"{task} schedule is not configured."})
        elif schedule["times"]:
            candidates = [a for a in operational if "POC" not in result[a]["roles"] and task not in notes.get(a, []) and eligible(a, task)]
            if not candidates:
                repeated = [a for a in operational if "POC" not in result[a]["roles"] and task in notes.get(a, [])]
                reason = "weekly uniqueness" if repeated else "insufficient eligible analysts"
                conflicts_out.append({"code": "secondary_alert_unassigned", "task": task,
                                      "message": f"{task} could not be assigned because of {reason}."})
            else:
                chosen = min(candidates, key=lambda a: (primary_count[a], total_task_count[a], a in hourly_alert_owners,
                                                         workload[a], secondary_count[a], tie_rank[a]))
                result[chosen]["secondary_alert_tasks"].extend({"task": task, "time": t} for t in schedule["times"])
                add_work(chosen, task)
                secondary_count[chosen] += 1

    # Phase 6: distribute secondary manual tasks by configurable weighted load.
    max_secondary_tasks = 3
    for task in secondary_manual:
        paired_task={"ML Model FP":"FP by From Sender","FP by From Sender":"ML Model FP",
                     "FP URL List":"FP Domain List","FP Domain List":"FP URL List"}.get(task)
        candidates = [a for a in operational if eligible(a, task) and task not in notes.get(a, [])
                      and secondary_count[a] < max_secondary_tasks
                      and not (paired_task and paired_task in result[a]["secondary_manual_tasks"])]
        if not candidates:
            repeated = [a for a in operational if eligible(a, task) and task in notes.get(a, [])]
            pair_blocked = [a for a in operational if eligible(a, task) and paired_task and paired_task in result[a]["secondary_manual_tasks"]]
            if pair_blocked:
                conflicts_out.append({"code":"incompatible_secondary_tasks","task":task,
                                      "message":f"{task} was left unassigned because it must be given to a different analyst than {paired_task}, and no other eligible analyst is available."})
            else:
                reason = "weekly uniqueness" if repeated else "workload cap or no eligible analyst"
                conflicts_out.append({"code": "secondary_manual_unassigned", "task": task,
                                      "message": f"Secondary task {task} was not assigned because of {reason}."})
            continue
        chosen = min(candidates, key=lambda a: (primary_count[a], total_task_count[a], a in hourly_alert_owners,
                                                 workload[a], secondary_count[a], tie_rank[a]))
        result[chosen]["secondary_manual_tasks"].append(task)
        result[chosen]["manual_tasks"].append(task)
        add_work(chosen, task)
        secondary_count[chosen] += 1

    # Shift Notes rotates among people doing actual operational work and favors lighter workload.
    notes_candidates = [a for a in operational if result[a]["alert_type"] or result[a]["secondary_alert_tasks"] or result[a]["manual_tasks"]]
    notes_owner = min(notes_candidates, key=lambda a: (a in (notes_history or []), workload[a], a)) if notes_candidates else None
    if not notes_owner:
        conflicts_out.append({"code": "notes_owner_capacity", "message": "No eligible operational analyst is available to own Shift Notes."})

    rows = []
    for alias in sorted(active):
        if alias in blocked:
            if result[alias]["roles"]:
                rows.append({"alias": alias, "name": active[alias].name, **result[alias]})
            continue
        entry = result[alias]
        if entry["roles"] or entry["alert_type"] or entry["secondary_alert_tasks"] or entry["manual_tasks"]:
            rows.append({"alias": alias, "name": active[alias].name, **entry})

    all_conflicts = conflicts_out + overrides + history_conflicts
    return {"shift": shift, "shift_label": SHIFTS[shift].label, "shift_lead": shift_lead,
            "lead_works_sanity": lead_works_sanity, "assignments": rows, "schedule": schedule_for_shift(shift),
            "conflicts": all_conflicts, "compliant": not all_conflicts, "notes_owner": notes_owner,
            "notes_eligible": notes_candidates,
            "task_classification": {name: {**config.get(name, DEFAULT_TASK_CONFIG[name]), "task": name} for name in DEFAULT_TASK_CONFIG},
            "validation": {"one_primary_alert_per_analyst": True, "weekly_history_verified": history_verified}}
