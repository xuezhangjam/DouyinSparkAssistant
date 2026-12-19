#!/usr/bin/env bash
set -euo pipefail
umask 077
# Resolve relative to /usr/bin so the same launcher works in an extracted test package.
prefix="$(dirname "$(dirname "$(readlink -f "$0")")")"
APP_DIR="$prefix/share/sparkassistant"
PYTHON=/usr/bin/python3

USER_DATA_DIR="$HOME/.local/share/SparkAssistant"
VENV_DIR="$USER_DATA_DIR/venv"
mkdir -p "$USER_DATA_DIR"
cd "$USER_DATA_DIR"
exec 200>.launcher.lock
if ! flock -n 200; then
    echo "初始化正在进行，请稍后重试。" >&2
    exit 1
fi

setup() {
    if [[ ! -x "$VENV_DIR/bin/python" ]]; then
        if "$PYTHON" -c 'import ensurepip' 2>/dev/null; then
            "$PYTHON" -m venv --system-site-packages "$VENV_DIR"
        elif command -v uv >/dev/null; then
            uv venv --seed --python "$PYTHON" --system-site-packages "$VENV_DIR"
        else
            echo "请先安装 python3-venv。"
            return 1
        fi
    fi
    local python="$VENV_DIR/bin/python"
    local stamp="$VENV_DIR/.spark-requirements"
    if ! cmp -s "$APP_DIR/requirements.txt" "$stamp" || ! "$python" -c 'import playwright, fastapi, uvicorn, PIL, gi'; then
        "$python" -m pip install --disable-pip-version-check -r "$APP_DIR/requirements.txt"
        cp "$APP_DIR/requirements.txt" "$stamp"
    fi

    if [[ -z ${SPARK_CHROMIUM_PATH:-} ]]; then
        for browser in chromium chromium-browser google-chrome-stable google-chrome microsoft-edge; do
            if command -v "$browser" >/dev/null; then
                SPARK_CHROMIUM_PATH="$(command -v "$browser")"
                export SPARK_CHROMIUM_PATH
                break
            fi
        done
    fi
    if [[ -z ${SPARK_CHROMIUM_PATH:-} ]]; then
        "$python" -m playwright install chromium
    elif [[ ! -x $SPARK_CHROMIUM_PATH ]]; then
        echo "浏览器程序不可执行，请检查 SPARK_CHROMIUM_PATH。"
        return 1
    fi
}

report_error() {
    local message="初始化失败。请在终端运行 sparkassistant 查看详情。日志保存在 $USER_DATA_DIR/setup.log"
    echo "$message" >&2
    if command -v zenity >/dev/null; then
        zenity --error --text="$message" || true
    fi
    exit 1
}
trap report_error ERR
set -E
setup > >(tee setup.log) 2>&1
trap - ERR
flock -u 200
exec 200>&-
exec "$VENV_DIR/bin/python" "$APP_DIR/gui_gtk.py"
