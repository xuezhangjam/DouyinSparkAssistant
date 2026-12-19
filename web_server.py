"""Local companion to the Linux desktop. Run from the desktop's data directory."""
import os
from pathlib import Path
import re
import subprocess
import sys

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from client_settings import edit_clients, read_clients, set_friend_enabled, targets, update_friends

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
CONFIG_FILE = "clients.json"
LOG_FILE = "douyin_playwright.log"
ROOT = Path(__file__).resolve().parent
job = None


@app.middleware("http")
async def local_requests(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
            return JSONResponse({"detail": "请从本机管理页操作。"}, status_code=403)
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return JSONResponse({"detail": "需要 JSON 请求。"}, status_code=415)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def database(edit=None):
    try:
        if edit is None:
            return read_clients(CONFIG_FILE)
        return edit_clients(CONFIG_FILE, edit)
    except (ValueError, OSError) as error:
        raise HTTPException(409, f"无法更新或读取名单，原文件已保留。{error}") from error


@app.get("/api/clients")
async def get_clients():
    return database()


@app.post("/api/clients")
async def create_client(data: dict):
    cid = data.get("cid")
    if not isinstance(cid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cid):
        raise HTTPException(422, "客户编号只能使用字母、数字、短横线或下划线，最长 64 位。")
    alias = data.get("alias")
    if not isinstance(alias, str) or not alias.strip():
        raise HTTPException(422, "请填写备注名。")

    def add(clients):
        if cid in clients or os.path.lexists(f"user_data_{cid}"):
            raise ValueError("编号已被占用，请更换编号。")
        clients[cid] = update_friends({
            "alias": alias.strip(), "status": "inactive", "user_data_dir": f"user_data_{cid}"
        }, data.get("friends", []))

    database(add)
    return {"status": "ok"}


@app.patch("/api/clients/{cid}")
async def toggle(cid: str, data: dict):
    enabled = data.get("enabled")
    if type(enabled) is not bool:
        raise HTTPException(422, "请指定启用状态。")

    def change(clients):
        if cid not in clients:
            raise HTTPException(404, "客户不存在。")
        if "friend" in data:
            clients[cid] = set_friend_enabled(clients[cid], data["friend"], enabled)
        else:
            clients[cid]["status"] = "active" if enabled else "inactive"

    database(change)
    return {"status": "ok"}


@app.delete("/api/clients/{cid}")
async def remove_client(cid: str):
    def remove(clients):
        if cid not in clients:
            raise HTTPException(404, "客户不存在。")
        clients.pop(cid)

    database(remove)
    return {"status": "ok"}


@app.post("/api/run")
async def run_client(data: dict):
    global job
    if job is not None and job.poll() is None:
        raise HTTPException(409, "上一个网页任务仍在运行。")
    clients = database()
    cid = data.get("cid")
    if "cid" in data:
        if not isinstance(cid, str) or cid not in clients or not targets(clients[cid]):
            raise HTTPException(409, "该客户已暂停或没有启用的好友。")
        command = [sys.executable, str(ROOT / "runner.py"), cid]
    else:
        if not any(targets(c) for c in clients.values()):
            raise HTTPException(409, "没有已启用的好友。")
        command = [sys.executable, str(ROOT / "scheduler.py")]
    env = dict(os.environ, DOUYIN_HEADLESS="true", PYTHONUNBUFFERED="1",
               DOUYIN_TEST_MODE="false" if data.get("test_mode") is False else "true")
    with open(LOG_FILE, "a", encoding="utf-8") as log:
        job = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
    return {"status": "started", "cid": cid}


@app.get("/api/logs")
async def get_logs():
    if not os.path.exists(LOG_FILE):
        return {"logs": ""}
    with open(LOG_FILE, "rb") as stream:
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - 65536))
        return {"logs": b"".join(stream.readlines()[-100:]).decode("utf-8", errors="replace")}


dist_dir = ROOT / "web_ui" / "dist"
if dist_dir.is_dir():
    app.mount("/", StaticFiles(directory=dist_dir, html=True), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
