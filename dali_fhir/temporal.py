"""Explicit source/output timezone normalization; reject DST gaps and folds."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

def normalize_datetime(value,policy):
    if not isinstance(value,str) or "T" not in value and " " not in value:
        raise ValueError("Expected complete date and time")
    value_dt=datetime.fromisoformat(value)
    target=ZoneInfo(policy["output"])
    if value_dt.tzinfo is None:
        source=ZoneInfo(policy["naive_source"])
        candidates={}
        for fold in (0,1):
            candidate=value_dt.replace(tzinfo=source,fold=fold)
            instant=candidate.astimezone(timezone.utc)
            if instant.astimezone(source).replace(tzinfo=None)==value_dt:
                candidates[instant]=candidate
        if not candidates:
            raise ValueError("Nonexistent local time: "+value)
        if len(candidates)>1:
            raise ValueError("Ambiguous local time: "+value)
        value_dt=next(iter(candidates.values()))
    return value_dt.astimezone(target).isoformat()
