#!/usr/bin/env python3
"""Export Codex CLI conversation text to Markdown (Python 3.11+).

Run from a project's starting directory:
    python3 extract_codex.py --date 2026-12-13 --cwd . -o codex-log.md

Dates use this machine's local time. Each message is filtered by its own
timestamp. The folder matches the session's initial working directory.
"""

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path


LEGACY_ROLES = {"user_message": "ユーザー", "agent_message": "Codex"}
ITEM_ROLES = {"UserMessage": "ユーザー", "AgentMessage": "Codex"}


def local_timestamp(value):
    if isinstance(value, str):
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if timestamp.tzinfo is not None:
            return timestamp.astimezone()
    return None


def message_from_event(event):
    if event.get("type") in LEGACY_ROLES:
        return LEGACY_ROLES[event["type"]], event.get("message")
    if event.get("type") == "item_completed":
        item = event.get("item")
        if isinstance(item, dict) and item.get("type") in ITEM_ROLES:
            content = item.get("content")
            if isinstance(content, list):
                parts = [
                    part["text"]
                    for part in content
                    if isinstance(part, dict)
                    and part.get("type") in {"text", "Text"}
                    and isinstance(part.get("text"), str)
                ]
                return ITEM_ROLES[item["type"]], "".join(parts)
    return None, None


def read_session(path, day, cwd):
    session_id = None
    messages = []
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                print(f"{path}:{line_number}: 不正な JSON 行をスキップ", file=sys.stderr)
                continue
            if not isinstance(row, dict) or not isinstance(row.get("payload"), dict):
                continue
            payload = row["payload"]
            if row.get("type") == "session_meta" and session_id is None:
                folder = payload.get("cwd")
                if cwd is not None and (
                    not isinstance(folder, str)
                    or Path(folder).resolve() != cwd
                ):
                    return None
                session_id = payload.get("id") or payload.get("session_id") or path.stem
            elif row.get("type") == "event_msg" and session_id is not None:
                role, message = message_from_event(payload)
                if not isinstance(message, str) or not message.strip():
                    continue
                timestamp = local_timestamp(row.get("timestamp"))
                if timestamp is None:
                    print(f"{path}:{line_number}: 日時を解釈できない行をスキップ", file=sys.stderr)
                elif day is None or timestamp.date() == day:
                    messages.append((timestamp, role, message))
    if messages:
        messages.sort(key=lambda message: message[0].astimezone(timezone.utc))
        return session_id, messages
    return None


def write_markdown(stream, sessions):
    print("# Codex CLI のやり取り", file=stream)
    for session_id, messages in sessions:
        print(f"\n## セッション {session_id}", file=stream)
        for timestamp, role, message in messages:
            print(f"\n### {timestamp.isoformat(sep=' ', timespec='seconds')} · {role}\n", file=stream)
            print(message.rstrip(), file=stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, help="ローカル日付 (YYYY-MM-DD)")
    parser.add_argument("--cwd", type=Path, help="セッション開始時のフォルダ (完全一致)")
    parser.add_argument("--codex-home", type=Path, help="Codex の履歴フォルダの親")
    parser.add_argument("-o", "--output", type=Path, help="新規 Markdown ファイル (省略時は標準出力)")
    args = parser.parse_args()
    if args.date is None and args.cwd is None:
        parser.error("--date または --cwd を指定してください")

    codex_home = args.codex_home or Path(os.environ.get("CODEX_HOME") or "~/.codex")
    codex_home = codex_home.expanduser()
    cwd = args.cwd.expanduser().resolve() if args.cwd is not None else None
    try:
        roots = [codex_home / name for name in ("sessions", "archived_sessions")]
        if not any(root.is_dir() for root in roots):
            parser.exit(2, f"Codex の履歴フォルダが見つかりません: {codex_home}\n")

        sessions = []
        for root in roots:
            for path in sorted(root.rglob("rollout-*.jsonl")):
                session = read_session(path, args.date, cwd)
                if session is not None:
                    sessions.append(session)
        if not sessions:
            parser.exit(1, "指定条件に一致する会話テキストが見つかりませんでした。\n")

        sessions.sort(key=lambda session: session[1][0][0].astimezone(timezone.utc))
        if args.output is None:
            write_markdown(sys.stdout, sessions)
        else:
            with args.output.expanduser().open("x", encoding="utf-8", newline="\n") as stream:
                write_markdown(stream, sessions)
    except (OSError, UnicodeError) as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
