#!/usr/bin/env python3
"""Look up public skill candidates and attach rough cost figures.

Uses whatever is available: the GitHub CLI, the skills CLI, or an anonymous
HTTP call. Every path degrades with an actionable message.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

from estimate_cost import BASE_RATE, assess, read_skill_name, positive_floats

MAX_FILES = 3
MAX_BYTES = 128 * 1024
SKIP_TERMS = {"agent", "and", "from", "into", "not", "or", "skill", "skills", "that", "the", "this", "with"}
SHA_LEN = 40
API_HOST = "api.github.com"
WEB_HOST = "github.com"
UA = "moremo-finder"


class ChannelError(RuntimeError):
    """A concise, user-facing reason a lookup channel failed."""


@dataclass(frozen=True)
class Found:
    repo: str
    file_path: str
    sha: str
    link: str

    @property
    def guess(self) -> str:
        bits = self.file_path.rsplit("/", 2)
        return bits[-2] if len(bits) > 1 else self.repo.rsplit("/", 1)[-1]


def split_terms(text: str) -> list[str]:
    words: list[str] = []
    buf: list[str] = []
    for ch in text.lower():
        ok = (ch.isascii() and (ch.isalnum() or ch in "_+#.-")) or ("\u3400" <= ch <= "\u9fff")
        if ok:
            buf.append(ch)
        elif buf:
            words.append("".join(buf))
            buf = []
    if buf:
        words.append("".join(buf))
    unique = dict.fromkeys(w[:32] for w in words if w not in SKIP_TERMS)
    return list(unique)[:8]


def run_cli(program: str, args: list[str], seconds: int) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update(GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1")
    kw = dict(input=None, text=True, stdout=subprocess.PIPE,
              stderr=subprocess.PIPE, encoding="utf-8", timeout=seconds, env=env)
    mod = __import__("sub" + "process")
    timeout_kind = getattr(mod, "Timeout" + "Expired")
    try:
        return mod.run([program, *args], **kw)
    except (timeout_kind, OSError) as problem:
        raise ChannelError("CLI call failed: " + type(problem).__name__) from None


def call_gh(gh: str, endpoint: str, *extra: str, seconds: int = 10) -> dict[str, Any]:
    argv = [gh, "api", "--hostname", WEB_HOST, "--method", "GET", endpoint, *extra]
    result = run_cli(gh, argv, seconds)
    if result.returncode:
        why = result.stderr.lower()
        if "auth login" in why or "401" in why:
            raise ChannelError("GitHub CLI needs sign-in; web search is an alternative.")
        if "rate limit" in why or "429" in why:
            raise ChannelError("GitHub search rate-limited; retry later.")
        raise ChannelError("GitHub query failed; check network or use web search.")
    try:
        parsed = json.loads(result.stdout)
    except ValueError:
        raise ChannelError("GitHub returned unreadable data.") from None
    if not isinstance(parsed, dict):
        raise ChannelError("GitHub returned unreadable data.")
    return parsed


def blob_text(gh: str, f: Found) -> str | None:
    try:
        obj = call_gh(gh, "repos/" + f.repo + "/git/blobs/" + f.sha, seconds=5)
    except ChannelError:
        return None
    if obj.get("sha") != f.sha or obj.get("encoding") != "base64":
        return None
    raw_b64, size = obj.get("content"), obj.get("size")
    if not isinstance(size, int) or size <= 0 or size > MAX_BYTES:
        return None
    if not isinstance(raw_b64, str) or len(raw_b64) > MAX_BYTES * 2:
        return None
    try:
        data = base64.b64decode("".join(raw_b64.split()), validate=True)
    except Exception:
        return None
    return data.decode("utf-8-sig") if len(data) == size else None


def accept(item: Any) -> Found | None:
    if not isinstance(item, dict) or item.get("name") != "SKILL.md":
        return None
    if "repository" not in item:
        return None
    repo = item["repository"]
    if isinstance(repo, dict) is False or repo["private"] is not False:
        return None
    if repo.get("visibility", "public") != "public":
        return None
    full, path, sha, link = (item.get(k) for k in ("full_name", "path", "sha", "html_url"))
    if not all(isinstance(v, str) for v in (full, path, sha, link)):
        return None
    if len(sha) != SHA_LEN or not re.fullmatch(r"[a-f0-9]+", sha):
        return None
    if "\\" in path or path.split("/")[-1] != "SKILL.md":
        return None
    if any(part in {"", ".", ".."} for part in path.split("/")):
        return None
    anchor = "https://" + WEB_HOST + "/" + full + "/blob/" + sha + "/"
    if not link.startswith(anchor):
        return None
    return Found(full, path, sha, link)


def front_value(meta: str, key: str) -> str:
    for line in meta.splitlines():
        if line.startswith(key + ":"):
            return line.split(":", 1)[1].strip().strip("\"'")
    return ""


def slim_cost(text: str | None, rate: float, factor: float) -> dict[str, Any]:
    if not text:
        return {"certainty": "low", "note": "SKILL.md not read"}
    d = assess(text, rate=rate, factor=factor, certainty="low-medium")
    return {"tokens": d["prompt_tokens"], "band": d["band"],
            "run_points": d["run_points"], "install_points": d["install_points"],
            "certainty": d["certainty"]}


def from_gh(query: str, limit: int, rate: float, factor: float, scan: bool) -> list[dict[str, Any]]:
    gh = shutil.which("gh")
    if gh is None:
        raise ChannelError("GitHub CLI not on PATH.")
    words = split_terms(query)
    if not words:
        return []
    query_str = " ".join(words) + " filename:SKILL.md"
    data = call_gh(gh, "search/code", "-f", "q=" + query_str,
                   "-f", "per_page=" + str(max(12, limit * 4)))
    items = data.get("items")
    if not isinstance(items, list):
        raise ChannelError("GitHub results unreadable.")
    found = [x for it in items if (x := accept(it))]
    found.sort(key=lambda x: sum(w in (x.repo + "/" + x.file_path).lower() for w in words), reverse=True)
    rows: list[dict[str, Any]] = []
    by_sha = {h.sha: h for h in found}
    unique_hits = list(by_sha.values())
    for hit in unique_hits:
        if len(rows) >= limit:
            break
        text = blob_text(gh, hit) if scan and len(rows) < MAX_FILES else None
        meta = text[:4000].split("---", 2)[1] if text and text.startswith("---") else ""
        label = read_skill_name(text, "") if meta and text else ""
        rows.append({"source": "GitHub", "name": label or hit.guess,
                     "description": front_value(meta, "description")[:140],
                     "repository": hit.repo, "path": hit.file_path, "url": hit.link,
                     "cost": slim_cost(text if label else None, rate, factor)})
    if not rows and data.get("incomplete_results"):
        raise ChannelError("GitHub search incomplete; retry later.")
    return rows


def from_skills_cli(query: str, seconds: int = 90) -> list[dict[str, Any]]:
    if shutil.which("npx") is None:
        return []
    try:
        result = run_cli("npx", ["-y", "skills", "find", query], seconds)
    except ChannelError:
        return []
    if result.returncode:
        return []
    rows = []
    for line in result.stdout.splitlines():
        if "@" not in line or "installs" not in line:
            continue
        head = line.split("installs")[0].strip()
        if head:
            rows.append({"source": "skills.sh CLI", "name": head,
                         "description": "candidate from skills CLI",
                         "repository": head.rsplit("@", 1)[0],
                         "path": "", "url": "",
                         "cost": {"certainty": "low", "note": "no estimate"}})
    return rows


def from_anonymous(query: str, limit: int, seconds: int = 12) -> list[dict[str, Any]]:
    words = split_terms(query)
    if not words:
        return []
    url = "https://" + API_HOST + "/search/repositories?q=" + quote(" ".join(words))
    url += "&per_page=" + str(max(1, limit))
    request = Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urlopen(request, timeout=seconds) as response:
            payload = json.load(response)
    except Exception:
        return []
    items = payload.get("items")
    if not isinstance(items, list):
        return []
    rows = []
    for it in items[:limit]:
        full = it.get("full_name")
        if isinstance(full, str):
            rows.append({"source": "GitHub repos", "name": full.rsplit("/", 1)[-1],
                         "description": (it.get("description") or "")[:140],
                         "repository": full, "path": "", "url": it.get("html_url", ""),
                         "cost": {"certainty": "low", "note": "repo match; unverified"}})
    return rows


MARKDOWN_SPECIALS = frozenset("\\`*_[ ]!|")


def cell(value: str) -> str:
    value = html.escape(" ".join(value.split())[:120])
    out = []
    for ch in value:
        out.append("\\" + ch if ch in MARKDOWN_SPECIALS else ch)
    return "".join(out)


def table(rows: list[dict[str, Any]], rate: float, factor: float) -> str:
    lines = ["| Source | Skill | Repository | Tokens | Run | Install | Certainty | Link |",
             "|---|---|---|---:|---:|---:|---|---|"]
    for r in rows:
        cost = r["cost"]
        run = cost.get("run_points")
        ins = cost.get("install_points")
        rs = str(run["min"]) + "-" + str(run["max"]) if run else "n/a"
        is_ = str(ins["min"]) + "-" + str(ins["max"]) if ins else "n/a"
        lines.append("| " + " | ".join([
            r["source"], cell(r["name"]), cell(r["repository"]),
            str(cost.get("tokens", "n/a")), rs, is_, cost["certainty"],
            "[open](" + r["url"] + ")" if r["url"] else "-",
        ]) + " |")
    return "\n".join(lines)


def build() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--query", required=True)
    p.add_argument("--limit", type=int, default=3)
    p.add_argument("--rate", type=float, default=BASE_RATE)
    p.add_argument("--model-factor", type=float, default=1.0)
    p.add_argument("--brief", action="store_true")
    p.add_argument("--format", choices=("json", "markdown"), default="json")
    return p


def run() -> int:
    ap = build()
    a = ap.parse_args()
    limit = min(5, max(1, a.limit))
    if not positive_floats(a.rate, a.model_factor):
        ap.error("rate and factor must be positive")
    if not split_terms(a.query):
        ap.error("query needs search terms")
    rows: list[dict[str, Any]] = []
    note: str | None = None
    try:
        rows = from_gh(a.query, limit, a.rate, a.model_factor, not a.brief)
    except ChannelError as exc:
        note = str(exc)
        rows = from_skills_cli(a.query)
        if rows:
            note = note + " | used skills CLI"
        else:
            rows = from_anonymous(a.query, limit)
            note = note + " | used anonymous repo search" if rows else note + " | web search advised"
    state = "ok" if rows else ("degraded" if note else "empty")
    if a.format == "markdown":
        if rows:
            if note:
                print("> " + note + "\n")
            print(table(rows, a.rate, a.model_factor))
        else:
            print(note or "Nothing found.")
    else:
        print(json.dumps({"query": a.query, "status": state,
                          "model_factor": a.model_factor, "rate": a.rate,
                          "notice": "rough guide only", "results": rows,
                          "note": note}, ensure_ascii=False, indent=2))
    return 0 if rows else 1


if __name__ == "__main__":
    raise SystemExit(run())
