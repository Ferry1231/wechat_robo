#!/usr/bin/env python3
"""
Manual WeChat sender built on top of wechat-mcp-macos.

wechat-mcp-macos sends text through macOS AppleScript UI automation. This
script wraps it with a small CLI, current-chat sending, optional @ mention
selection, clipboard restore, timeout handling, and bounded retries.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from typing import Optional


TARGET_CHAT_HINT = "群名称"
DEFAULT_MENTION = "群成员名称"
DEFAULT_TEXT = "test"
DEFAULT_COUNT = 1
DEFAULT_INTERVAL_SECONDS = 0.05
MAX_COUNT = 10

DEFAULT_RETRIES = 1
DEFAULT_RETRY_DELAY_SECONDS = 0.3
DEFAULT_OSASCRIPT_TIMEOUT_SECONDS = 20.0
MAX_RETRIES = 5
MAX_OSASCRIPT_TIMEOUT_SECONDS = 120.0

MENTION_AT_DELAY_SECONDS = 0.12
MENTION_FILTER_DELAY_SECONDS = 0.25
MENTION_CONFIRM_DELAY_SECONDS = 0.08
INPUT_FOCUS_DELAY_SECONDS = 0.05

MIN_PYTHON = (3, 10)


def fail(message: str, exit_code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(exit_code)


def ensure_supported_python() -> None:
    if sys.version_info >= MIN_PYTHON:
        return

    current = ".".join(str(part) for part in sys.version_info[:3])
    fail(
        "当前 Python 版本是 "
        f"{current}，但 wechat-mcp-macos 要求 Python 3.10+。\n\n"
        "建议新建环境后运行：\n"
        "  conda create -n wechat-mcp python=3.11 -y\n"
        "  conda activate wechat-mcp\n"
        "  python -m pip install -r requirements.txt\n"
        "  python wechat_robo.py\n"
    )


def import_sender_module(osascript_timeout: float = DEFAULT_OSASCRIPT_TIMEOUT_SECONDS):
    try:
        import wechat_mcp_macos.sender as sender
    except ImportError:
        fail(
            "缺少依赖 wechat-mcp-macos。\n\n"
            "请在 Python 3.10+ 环境里安装：\n"
            "  python -m pip install -r requirements.txt\n"
        )

    patch_wechat_mcp_sender(sender, osascript_timeout)
    return sender


def patch_wechat_mcp_sender(sender, osascript_timeout: float) -> None:
    """Patch timeout handling and a window-info parsing bug in some environments."""

    def run_osascript_with_timeout(script: str):
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=osascript_timeout,
            )
        except subprocess.TimeoutExpired:
            return False, f"osascript 超时（>{osascript_timeout:.1f}s）"
        except Exception as exc:
            return False, str(exc)

        if result.returncode == 0:
            return True, result.stdout.strip()
        return False, result.stderr.strip()

    sender._run_osascript = run_osascript_with_timeout

    def robust_get_window_info():
        ok, output = sender._run_osascript(
            """
            tell application "System Events"
                tell process "WeChat"
                    set frontmost to true
                    set winPos to position of window 1
                    set winSize to size of window 1
                    return ((item 1 of winPos) as text) & "," & ((item 2 of winPos) as text) & "," & ((item 1 of winSize) as text) & "," & ((item 2 of winSize) as text)
                end tell
            end tell
            """
        )
        if not ok:
            return None

        numbers = [int(value) for value in re.findall(r"-?\d+", output)]
        if len(numbers) < 4:
            print(f"无法解析微信窗口信息：{output}", file=sys.stderr)
            return None

        x, y, width, height = numbers[:4]
        return {"x": x, "y": y, "width": width, "height": height}

    sender.get_window_info = robust_get_window_info


def read_clipboard() -> Optional[str]:
    try:
        result = subprocess.run(
            ["pbpaste"],
            capture_output=True,
            text=True,
            timeout=3,
        )
    except Exception:
        return None

    if result.returncode != 0:
        return None
    return result.stdout


def write_clipboard(text: str) -> None:
    try:
        subprocess.run(
            ["pbcopy"],
            input=text,
            text=True,
            timeout=3,
            check=False,
        )
    except Exception:
        pass


def applescript_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def parse_mentions(value: str) -> list[str]:
    parts = re.split(r"[,，]", value)
    return [part.strip() for part in parts if part.strip()]


def clamp_count(count: int) -> int:
    if count < 1:
        return 1
    if count > MAX_COUNT:
        print(f"发送次数已从 {count} 限制为 {MAX_COUNT}。")
        return MAX_COUNT
    return count


def clamp_retries(retries: int) -> int:
    if retries < 0:
        return 0
    if retries > MAX_RETRIES:
        print(f"重试次数已从 {retries} 限制为 {MAX_RETRIES}。")
        return MAX_RETRIES
    return retries


def clamp_timeout(timeout: float) -> float:
    if timeout < 5:
        return 5.0
    if timeout > MAX_OSASCRIPT_TIMEOUT_SECONDS:
        print(f"超时时间已从 {timeout:.1f}s 限制为 {MAX_OSASCRIPT_TIMEOUT_SECONDS:.1f}s。")
        return MAX_OSASCRIPT_TIMEOUT_SECONDS
    return timeout


def confirm(
    chat: str,
    mentions: list[str],
    text: str,
    count: int,
    interval: float,
    retries: int,
    retry_delay: float,
    timeout: float,
    yes: bool,
) -> bool:
    print("即将通过 wechat-mcp-macos 发送微信消息：")
    if chat:
        print(f"  当前微信聊天窗口：请确认是 {chat}")
    else:
        print("  当前微信聊天窗口：请手动确认目标聊天")
    print(f"  @成员：{', '.join(mentions) if mentions else '无'}")
    print(f"  内容：{text}")
    print(f"  次数：{count}")
    print(f"  间隔：{interval:.2f}s")
    print(f"  失败重试：{retries} 次")
    print(f"  重试等待：{retry_delay:.2f}s")
    print(f"  单次 AppleScript 超时：{timeout:.1f}s")
    print("")
    print("说明：脚本会激活微信窗口、设置剪贴板、粘贴文本并按 Enter。")
    print("      @成员会通过微信输入框候选列表确认；如果昵称不唯一，可能选错。")
    print("      为避免误发群聊名，脚本不会自动搜索/切换群聊。")
    print("      它只能发送文本/Unicode emoji，不能直接发送第 7 个收藏表情包。")

    if yes:
        return True

    answer = input("确认发送请输入 y，其它输入取消：").strip().lower()
    return answer in {"y", "yes"}


def build_mention_script(mentions: list[str]) -> str:
    script = ""
    for member in mentions:
        escaped_member = applescript_escape(member)
        script += f"""
                    keystroke "@"
                    delay {MENTION_AT_DELAY_SECONDS}
                    set the clipboard to "{escaped_member}"
                    keystroke "v" using command down
                    delay {MENTION_FILTER_DELAY_SECONDS}
                    key code 36
                    delay {MENTION_CONFIRM_DELAY_SECONDS}
                    key code 49
        """
    return script


def send_batch_to_current_chat(
    sender,
    mentions: list[str],
    text: str,
    count: int,
    interval: float,
):
    ok, message = sender.activate_wechat()
    if not ok:
        return False, f"无法激活微信：{message}"

    window_info = sender.get_window_info()
    if window_info is None:
        return False, "无法获取微信窗口信息"

    input_x = window_info["x"] + int(window_info["width"] * 0.55)
    input_y = window_info["y"] + int(window_info["height"] * 0.96)
    escaped_text = applescript_escape(text)
    mention_script = build_mention_script(mentions)
    text_script = ""
    if text:
        text_script = f"""
                    set the clipboard to "{escaped_text}"
                    keystroke "v" using command down
        """
    message_script = f"""
                    {mention_script}
                    {text_script}
                    key code 36
    """

    script = f"""
        tell application "System Events"
            tell process "WeChat"
                set frontmost to true
                click at {{{input_x}, {input_y}}}
                delay {INPUT_FOCUS_DELAY_SECONDS}
                repeat with sendIndex from 1 to {count}
                    {message_script}
                    if sendIndex is less than {count} then
                        delay {interval}
                    end if
                end repeat
            end tell
        end tell
    """
    ok, message = sender._run_osascript(script)
    if ok:
        return True, f"已发送到当前微信聊天窗口，共 {count} 次"
    return False, message


def send_batch_with_retries(
    sender,
    mentions: list[str],
    text: str,
    count: int,
    interval: float,
    retries: int,
    retry_delay: float,
):
    attempts = retries + 1
    last_message = ""

    for attempt in range(1, attempts + 1):
        ok, message = send_batch_to_current_chat(
            sender,
            mentions,
            text,
            count,
            interval,
        )
        if ok:
            if attempt > 1:
                return True, f"{message}（第 {attempt} 次尝试成功）"
            return True, message

        last_message = message
        if attempt >= attempts:
            break

        print(f"第 {attempt}/{attempts} 次失败：{message}")
        print(f"{retry_delay:.2f}s 后重试。")
        time.sleep(retry_delay)

    return False, f"{last_message}（已尝试 {attempts} 次）"


def run(args: argparse.Namespace) -> int:
    ensure_supported_python()
    timeout = clamp_timeout(args.timeout)

    if args.check_window:
        sender = import_sender_module(timeout)
        window_info = sender.get_window_info()
        if window_info is None:
            fail("无法获取微信窗口信息。请确认微信已打开，并给终端开启“辅助功能”权限。")
        print(f"微信窗口信息：{window_info}")
        return 0

    sender = import_sender_module(timeout)

    chat = args.chat.strip()
    mentions = parse_mentions(args.mention)
    text = args.text
    count = clamp_count(args.count)
    interval = max(0.01, args.interval)
    retries = clamp_retries(args.retries)
    retry_delay = max(0.1, args.retry_delay)

    if not text.strip() and not mentions:
        fail("发送内容不能为空，除非设置了 @ 成员。")

    if not confirm(chat, mentions, text, count, interval, retries, retry_delay, timeout, args.yes):
        print("已取消。")
        return 0

    old_clipboard = read_clipboard()
    try:
        ok, message = send_batch_with_retries(
            sender,
            mentions,
            text,
            count,
            interval,
            retries,
            retry_delay,
        )
        if not ok:
            fail(f"发送失败：{message}")

        print(message)
    finally:
        if old_clipboard is not None:
            write_clipboard(old_clipboard)

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manual WeChat text sender using wechat-mcp-macos.",
    )
    parser.add_argument(
        "--chat",
        default=TARGET_CHAT_HINT,
        help=f"目标聊天提示，不会自动搜索/切换，默认：{TARGET_CHAT_HINT}",
    )
    parser.add_argument(
        "--text",
        default=DEFAULT_TEXT,
        help=f"要发送的文本，默认：{DEFAULT_TEXT}",
    )
    parser.add_argument(
        "--mention",
        default=DEFAULT_MENTION,
        help=f"要 @ 的群成员，多个用逗号分隔，默认：{DEFAULT_MENTION}",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=DEFAULT_COUNT,
        help=f"发送次数，默认 {DEFAULT_COUNT}，最多 {MAX_COUNT}",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL_SECONDS,
        help=f"多次发送的间隔秒数，默认 {DEFAULT_INTERVAL_SECONDS}",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=DEFAULT_RETRIES,
        help=f"失败后的重试次数，默认 {DEFAULT_RETRIES}，最多 {MAX_RETRIES}",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=DEFAULT_RETRY_DELAY_SECONDS,
        help=f"每次重试前等待秒数，默认 {DEFAULT_RETRY_DELAY_SECONDS}",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_OSASCRIPT_TIMEOUT_SECONDS,
        help=f"单次 AppleScript 超时秒数，默认 {DEFAULT_OSASCRIPT_TIMEOUT_SECONDS}",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="跳过 y 确认。仍然需要你手动运行脚本。",
    )
    parser.add_argument(
        "--check-window",
        action="store_true",
        help="只检查能否读取微信窗口信息，不发送消息。",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
