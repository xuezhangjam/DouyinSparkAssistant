"""Per-client friend settings shared by both desktops and the task worker."""
import json
import os
import tempfile
from pathlib import Path


def _names(values):
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise ValueError("好友名单和暂停名单必须是昵称列表。")
    return list(dict.fromkeys(value.strip() for value in values if value.strip()))


def friend_names(client):
    return _names(client.get("friends", []))


def enabled_friends(client):
    """Old records have no exclusions. A customer's master switch is separate."""
    paused = set(_names(client.get("disabled_friends", [])))
    return [name for name in friend_names(client) if name not in paused]


def targets(client):
    return enabled_friends(client) if client.get("status") == "active" else []


def update_friends(client, names):
    names = _names(names)
    paused = set(_names(client.get("disabled_friends", [])))
    return {**client, "friends": names, "disabled_friends": [name for name in names if name in paused]}


def set_friend_enabled(client, name, enabled):
    names = friend_names(client)
    if name not in names:
        raise ValueError("此好友已不在名单中，请刷新后重试。")
    paused = set(_names(client.get("disabled_friends", [])))
    if enabled:
        paused.discard(name)
    else:
        paused.add(name)
    return {**client, "disabled_friends": [friend for friend in names if friend in paused]}


def write_json(path, value):
    """Publish a complete file so a concurrent task never reads a partial list."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_clients(path):
    """Read the desktop database without turning parse errors into an empty list."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig") as stream:
        clients = json.load(stream)
    if not isinstance(clients, dict):
        raise ValueError("客户名单必须是 JSON 对象，原文件已保留。")
    for cid, client in clients.items():
        if not isinstance(client, dict) or not isinstance(client.get("alias", cid), str):
            raise ValueError(f"客户 {cid} 的记录格式错误，原文件已保留。")
        enabled_friends(client)
    return clients


def edit_clients(path, edit, *, expected=None):
    """Serialize Linux desktop, login helper and local web edits to the same file."""
    import fcntl

    path = Path(path)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        clients = read_clients(path)
        if expected is not None and clients != expected:
            raise ValueError("名单已在其他窗口修改，请刷新后重试。")
        edit(clients)
        write_json(path, clients)
        return clients
