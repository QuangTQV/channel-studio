"""LLM gateway: thử lần lượt các provider trong LLM_CHAIN; hết thì trả None để dùng mẫu offline.
SDK của nhà cung cấp chỉ được import trong file này."""

import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import httpx

from . import config

log = logging.getLogger("studio.llm")


def _anthropic(system: str, user: str) -> str | None:
    if not config.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic

    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=config.get("ANTHROPIC_MODEL", "claude-opus-5-6"),
        max_tokens=16000,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        return None
    return "".join(b.text for b in response.content if b.type == "text")


def _local(system: str, user: str) -> str | None:
    base, model = config.get("LOCAL_BASE_URL"), config.get("LOCAL_MODEL")
    if not base or not model:
        return None
    key = config.get("LOCAL_API_KEY")
    response = httpx.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=120,
    )
    response.raise_for_status()
    text = response.json()["choices"][0]["message"]["content"]
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S)


BUNDLED = {"claude": "anthropic.claude-code-*/resources/native-binary/claude*",
           "codex": "openai.chatgpt-*/bin/*/codex*"}


def _find(name: str) -> str | None:
    """CODEX_BIN / CLAUDE_BIN, rồi PATH, rồi bản đi kèm extension VS Code (mới nhất)."""
    found = config.get(f"{name.upper()}_BIN") or shutil.which(name)
    if found:
        return found
    pattern = BUNDLED.get(name)
    if not pattern:
        return None
    matches = [p for p in (Path.home() / ".vscode" / "extensions").glob(pattern) if p.stem == name]
    return str(max(matches, key=lambda p: p.stat().st_mtime)) if matches else None


def _run_cli(name: str, args: list[str], prompt: str, output: str = "") -> str | None:
    """Gọi CLI chính thức đã đăng nhập bằng tài khoản. Chạy trong thư mục trống, lời nhắc đi qua stdin."""
    program = _find(name)
    if not program:
        log.warning("Chưa cài %s", name)
        return None
    with tempfile.TemporaryDirectory() as scratch:
        done = subprocess.run([program, *args], input=prompt, cwd=scratch, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=300)
        if done.returncode:
            log.warning("%s thoát mã %s (chưa đăng nhập hoặc hết hạn mức?)", name, done.returncode)
            return None
        return (Path(scratch) / output).read_text(encoding="utf-8") if output else done.stdout


def _codex(system: str, user: str) -> str | None:
    return _run_cli("codex", ["exec", "--skip-git-repo-check", "--sandbox", "read-only",
                              "--output-last-message", "reply.txt", "-"], f"{system}\n\n{user}", "reply.txt")


def _claude_cli(system: str, user: str) -> str | None:
    return _run_cli("claude", ["-p"], f"{system}\n\n{user}")


PROVIDERS = {"anthropic": _anthropic, "local": _local, "codex": _codex, "claude_cli": _claude_cli}


def complete(system: str, user: str) -> tuple[str, str] | None:
    """Trả (nội dung, tên provider) hoặc None."""
    for name in config.get("LLM_CHAIN", "anthropic,local").split(","):
        provider = PROVIDERS.get(name.strip())
        if not provider:
            continue
        try:
            text = provider(system, user)
        except Exception as error:  # lỗi một provider không được làm hỏng quy trình tự động
            log.warning("LLM %s lỗi: %s", name, type(error).__name__)
            continue
        if text and text.strip():
            return text.strip(), name.strip()
    return None
