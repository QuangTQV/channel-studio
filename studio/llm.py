"""LLM gateway: thử lần lượt các provider trong LLM_CHAIN; hết thì trả None để dùng mẫu offline.
SDK của nhà cung cấp chỉ được import trong file này."""

import base64
import logging
import re
import shlex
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


def _openai_compatible(base: str, model: str, key: str, system: str, user: str) -> str:
    response = httpx.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=180,
    )
    response.raise_for_status()
    text = response.json()["choices"][0]["message"]["content"]
    return re.sub(r"<think>.*?</think>", "", text, flags=re.S)


def _local(system: str, user: str) -> str | None:
    base, model = config.get("LOCAL_BASE_URL"), config.get("LOCAL_MODEL")
    if not base or not model:
        return None
    return _openai_compatible(base, model, config.get("LOCAL_API_KEY"), system, user)


# Dịch vụ có API kiểu OpenAI: chỉ cần <TÊN>_API_KEY và <TÊN>_MODEL.
SERVICES = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "mistral": "https://api.mistral.ai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "xai": "https://api.x.ai/v1",
}


def _service(name: str):
    def call(system: str, user: str) -> str | None:
        key, model = config.get(f"{name.upper()}_API_KEY"), config.get(f"{name.upper()}_MODEL")
        if not key or not model:
            return None
        return _openai_compatible(SERVICES[name], model, key, system, user)

    return call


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


def _run_cli(name: str, args: list[str], prompt: str, output: str = "", images: tuple = ()) -> str | None:
    """Gọi CLI chính thức đã đăng nhập bằng tài khoản. Chạy trong thư mục trống, lời nhắc đi qua stdin."""
    program = _find(name)
    if not program:
        log.warning("Chưa cài %s", name)
        return None
    with tempfile.TemporaryDirectory() as scratch:
        for image in images:
            shutil.copy(image, scratch)
        done = subprocess.run([program, *args], input=prompt, cwd=scratch, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=300,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode:
            log.warning("%s thoát mã %s (chưa đăng nhập hoặc hết hạn mức?)", name, done.returncode)
            return None
        return (Path(scratch) / output).read_text(encoding="utf-8") if output else done.stdout


def _codex(system: str, user: str) -> str | None:
    return _run_cli("codex", ["exec", "--skip-git-repo-check", "--sandbox", "read-only",
                              "--output-last-message", "reply.txt", "-"], f"{system}\n\n{user}", "reply.txt")


def _claude_cli(system: str, user: str) -> str | None:
    return _run_cli("claude", ["-p"], f"{system}\n\n{user}")


def _gemini_cli(system: str, user: str) -> str | None:
    return _run_cli("gemini", [], f"{system}\n\n{user}")


def _command(system: str, user: str) -> str | None:
    """CLI bất kỳ đọc lời nhắc từ stdin và in câu trả lời: AI_COMMAND=qwen -p"""
    parts = shlex.split(config.get("AI_COMMAND"), posix=False)
    if not parts:
        return None
    return _run_cli(parts[0].strip('"'), [p.strip('"') for p in parts[1:]], f"{system}\n\n{user}")


def _claude_cli_vision(system: str, user: str, images: list[Path]) -> str | None:
    names = ", ".join(p.name for p in images)
    prompt = f"{system}\n\nDùng công cụ Read xem các ảnh sau trong thư mục hiện tại trước khi trả lời: {names}\n\n{user}"
    # Chỉ cho phép đọc file, vì chữ trong ảnh là dữ liệu lạ.
    return _run_cli("claude", ["-p", "--tools", "Read"], prompt, images=images)


def _codex_vision(system: str, user: str, images: list[Path]) -> str | None:
    attach = [part for p in images for part in ("-i", p.name)]
    return _run_cli("codex", ["exec", "--skip-git-repo-check", "--sandbox", "read-only", *attach,
                              "--output-last-message", "reply.txt", "-"], f"{system}\n\n{user}", "reply.txt", images)


def _anthropic_vision(system: str, user: str, images: list[Path]) -> str | None:
    blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                           "data": base64.standard_b64encode(p.read_bytes()).decode()}} for p in images]
    return _anthropic(system, [*blocks, {"type": "text", "text": user}])


VISION = {"anthropic": _anthropic_vision, "claude_cli": _claude_cli_vision, "codex": _codex_vision}


def see(system: str, user: str, images: list[Path]) -> tuple[str, str] | None:
    """Như `complete` nhưng gửi kèm ảnh .jpg; chỉ thử các nguồn đọc được ảnh."""
    for name in config.get("LLM_CHAIN", "anthropic,local").split(","):
        provider = VISION.get(name.strip())
        if not provider:
            continue
        try:
            text = provider(system, user, images)
        except Exception as error:
            log.warning("LLM %s không đọc được ảnh: %s", name, type(error).__name__)
            continue
        if text and text.strip():
            return text.strip(), name.strip()
    return None


PROVIDERS = {"anthropic": _anthropic, "local": _local, "codex": _codex, "claude_cli": _claude_cli,
             "gemini_cli": _gemini_cli, "command": _command, **{name: _service(name) for name in SERVICES}}


def check() -> list[tuple[str, str]]:
    """Gọi thử từng nguồn AI đã cấu hình hoặc đã cài."""
    results = []
    for name, provider in PROVIDERS.items():
        try:
            text = provider("Bạn trả lời thật ngắn.", "Trả lời đúng một chữ: ok")
            status = "chạy được" if text and text.strip() else "chưa cấu hình hoặc không dùng được"
        except Exception as error:
            status = f"lỗi {type(error).__name__}"
        results.append((name, status))
    return results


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
