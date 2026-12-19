"""Shared desktop client list filters. Never change the batch job scope."""

STATUS_LABELS = ("全部状态", "已启用", "已暂停")


def matches_client(cid, client, query, status_index):
    active = client.get("status") == "active"
    if status_index and active != (status_index == 1):
        return False
    fields = (cid, client.get("alias"), *(client.get("friends") or []))
    term = query.strip().casefold()
    return not term or any(term in str(field).casefold() for field in fields if field)
