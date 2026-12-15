#!/usr/bin/env python3
"""Build the static 作品墙.

One command:
    python build.py [--offline] [--open] [--proxy URL]

What it does:
  * reads showcase.json
  * refreshes public repo facts from the GitHub REST API (cached on failure)
  * scans local git repos for new material and reads local package versions
  * writes dist/index.html + dist/data.json + dist/assets/*
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

from repoface import inject_readme, write_repo_assets

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "showcase.json"
TEMPLATE_PATH = ROOT / "template.html"
TEMPLATE_MARK = "__SHOWCASE_DATA__"

PALETTE = ["#ff7a45", "#3ecfb2", "#4a7cff", "#8b7dff", "#f6bd4e", "#ff9e7a", "#ff6f9f", "#d2a354"]
SKIP_DIRS = {"node_modules", ".git", "dist", "dist-old", "build", ".next", "__pycache__", "cache", ".cache", "temp", "tmp"}


def load_config() -> dict:
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def normalize_repo(value: str | None) -> str | None:
    if not value:
        return None
    s = value.strip().lower()
    for prefix in ("https://github.com/", "http://github.com/", "git+https://github.com/", "github:"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    if s.endswith(".git"):
        s = s[:-4]
    return s.strip("/") if "/" in s else None


def http_json(url: str, proxy: str | None, timeout: float = 15.0) -> object:
    headers = {
        "User-Agent": "dsh-showcase-wall-builder/1.0",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    curl = shutil.which("curl") or shutil.which("curl.exe")
    if curl:
        cmd = [curl, "-sS", "-L", "--max-time", str(int(timeout)),
               "-H", "User-Agent: dsh-showcase-wall-builder/1.0",
               "-H", "Accept: application/vnd.github+json",
               "-H", "X-GitHub-Api-Version: 2022-11-28"]
        if token:
            cmd += ["-H", f"Authorization: Bearer {token}"]
        if proxy:
            cmd += ["-x", proxy]
        else:
            cmd += ["--noproxy", "*"]
        cmd.append(url)
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 6, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"curl timed out after {timeout}s") from exc
        if out.returncode != 0:
            raise RuntimeError((out.stderr or out.stdout or f"curl exit {out.returncode}").strip()[:300])
        if not out.stdout.strip():
            raise RuntimeError("empty response from GitHub")
        return json.loads(out.stdout)
    req = urllib.request.Request(url, headers=headers)
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})]
    opener = urllib.request.build_opener(*handlers)
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class GitHubNotFound(RuntimeError):
    """GitHub answered 404: the user or repository does not exist (or is not public)."""


def http_status(url: str, proxy: str | None, timeout: float = 12.0) -> int | None:
    """Return the HTTP status code for url, or None if it could not be determined."""
    curl = shutil.which("curl") or shutil.which("curl.exe")
    if curl:
        cmd = [curl, "-sS", "-L", "-o", os.devnull, "-w", "%{http_code}", "--max-time", str(int(timeout)),
               "-H", "User-Agent: dsh-showcase-wall-builder/1.0"]
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            cmd += ["-H", f"Authorization: Bearer {token}"]
        cmd += ["-x", proxy] if proxy else ["--noproxy", "*"]
        cmd.append(url)
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 6, encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            return None
        code = (out.stdout or "").strip()
        return int(code) if out.returncode == 0 and code.isdigit() and code != "000" else None
    req = urllib.request.Request(url, headers={"User-Agent": "dsh-showcase-wall-builder/1.0"}, method="HEAD")
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy} if proxy else {})]
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception:  # noqa: BLE001
        return None


def safe_href(value: object) -> str:
    """Return the link if it is an absolute http(s) URL, otherwise '' (drops javascript:, data:, etc.)."""
    s = str(value or "").strip()
    if not s:
        return ""
    probe = re.sub(r"[\x00-\x20\x7f]+", "", s).lower()
    if not (probe.startswith("http://") or probe.startswith("https://")):
        return ""
    try:
        parts = urllib.parse.urlsplit(s)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return ""
    return s


def compact_github_repo(item: dict) -> dict:
    lic = item.get("license") or {}
    return {
        "full_name": item.get("full_name"),
        "name": item.get("name"),
        "html_url": item.get("html_url"),
        "description": item.get("description") or "",
        "homepage": item.get("homepage") or "",
        "language": item.get("language") or "",
        "stars": int(item.get("stargazers_count") or 0),
        "forks": int(item.get("forks_count") or 0),
        "topics": item.get("topics") or [],
        "default_branch": item.get("default_branch") or "main",
        "license": lic.get("spdx_id") or "",
        "pushed_at": item.get("pushed_at") or "",
        "updated_at": item.get("updated_at") or "",
        "created_at": item.get("created_at") or "",
        "archived": bool(item.get("archived")),
        "fork": bool(item.get("fork")),
        "open_issues": int(item.get("open_issues_count") or 0),
    }


def compact_github_profile(item: dict) -> dict:
    return {
        "login": item.get("login") or "",
        "name": item.get("name") or "",
        "html_url": item.get("html_url") or "",
        "avatar_url": item.get("avatar_url") or "",
        "bio": item.get("bio") or "",
        "public_repos": int(item.get("public_repos") or 0),
    }


def fetch_github_profile(user: str, proxy: str | None) -> dict:
    errors: list[str] = []
    attempts = [proxy, None] if proxy else [None]
    for p in attempts:
        try:
            raw = http_json(f"https://api.github.com/users/{user}", p, timeout=12.0)
            if isinstance(raw, dict):
                return compact_github_profile(raw)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{'proxy ' + p if p else 'direct'}: {exc}")
    if errors:
        print("[github] profile metadata unavailable: " + " | ".join(errors), file=sys.stderr)
    return {}


def load_or_fetch_github(user: str, cache_path: Path, proxy: str | None, online: bool) -> tuple[dict[str, dict], str, str, dict]:
    """Return (repos-by-normalized-name, fetched_at, source, profile)."""
    cache: dict = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    if cache.get("user") and str(cache.get("user")).lower() != user.lower():
        cache = {}
    cached_repos = cache.get("repos") or {}
    cached_at = cache.get("fetched_at") or ""
    cached_profile = cache.get("profile") or {}
    if not online:
        return cached_repos, cached_at, "cache (offline)", cached_profile
    url = f"https://api.github.com/users/{user}/repos?per_page=100&sort=updated&type=owner"
    errors: list[str] = []
    attempts = [proxy, None] if proxy else [None]
    for p in attempts:
        try:
            raw = http_json(url, p, timeout=12.0)
            if isinstance(raw, dict) and str(raw.get("message", "")).lower() == "not found":
                raise GitHubNotFound(f"GitHub user not found: {user}")
            if not isinstance(raw, list):
                raise RuntimeError("GitHub response was not a list")
            repos = {}
            for item in raw:
                if not isinstance(item, dict) or not item.get("full_name"):
                    continue
                c = compact_github_repo(item)
                repos[c["full_name"].lower()] = c
            profile = fetch_github_profile(user, p) or cached_profile
            fetched_at = time.strftime("%Y-%m-%d %H:%M")
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"user": user, "fetched_at": fetched_at, "profile": profile, "repos": repos}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return repos, fetched_at, "online", profile
        except GitHubNotFound:
            raise
        except Exception as exc:  # noqa: BLE001 - fall back to cached data, print reason
            errors.append(f"{'proxy ' + p if p else 'direct'}: {exc}")
    if cached_repos:
        print("[github] refused/failed; using cache: " + " | ".join(errors), file=sys.stderr)
        return cached_repos, cached_at, "cache (error)", cached_profile
    print("[github] no network and no cache; continuing without repo metadata: " + " | ".join(errors), file=sys.stderr)
    return {}, "", "none", cached_profile


def load_or_fetch_single_repo(full_name: str, cache_path: Path, proxy: str | None, online: bool) -> tuple[dict | None, str, str]:
    """Return (compact repo metadata, fetched_at, source) for one repository."""
    fn = normalize_repo(full_name)
    if not fn:
        raise SystemExit("--repo needs OWNER/NAME")
    cache: dict = {}
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    if str(cache.get("full_name", "")).lower() == fn:
        cached = cache.get("repo")
        cached_at = cache.get("fetched_at") or ""
    else:
        cached, cached_at = None, ""
    if not online:
        return cached, cached_at, "cache (offline)" if cached else "none"
    errors: list[str] = []
    attempts = [proxy, None] if proxy else [None]
    for p in attempts:
        try:
            raw = http_json(f"https://api.github.com/repos/{fn}", p, timeout=12.0)
            if isinstance(raw, dict) and not raw.get("full_name") and str(raw.get("message", "")).lower() == "not found":
                raise GitHubNotFound(f"GitHub repository not found: {fn}")
            if not isinstance(raw, dict) or not raw.get("full_name"):
                raise RuntimeError("GitHub response is not a repository")
            repo = compact_github_repo(raw)
            fetched_at = time.strftime("%Y-%m-%d %H:%M")
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({"full_name": repo["full_name"], "fetched_at": fetched_at, "repo": repo}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return repo, fetched_at, "online"
        except GitHubNotFound:
            raise
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{'proxy ' + p if p else 'direct'}: {exc}")
    if cached:
        print("[github] refused/failed; using cache: " + " | ".join(errors), file=sys.stderr)
        return cached, cached_at, "cache (error)"
    raise SystemExit("[github] cannot load repository " + fn + ": " + " | ".join(errors))


def fetch_github_package_version(full_name: str, branch: str, cache_path: Path, proxy: str | None, online: bool) -> str:
    """Version from the repo's package.json on GitHub (default branch).

    Successful lookups are remembered in cache_path. If GitHub cannot be read
    (offline, network error, rate limit), the last remembered version is used.
    Returns '' if no version is known.
    """
    key = full_name.lower()
    cache: dict = read_json(cache_path) or {}
    versions = cache.get("versions") if isinstance(cache.get("versions"), dict) else {}
    remembered = str(versions.get(key) or "")
    if not online:
        return remembered
    branch = branch or "main"
    url = f"https://raw.githubusercontent.com/{full_name}/{urllib.parse.quote(branch, safe='')}/package.json"
    attempts = [proxy, None] if proxy else [None]
    for p in attempts:
        pkg = None
        try:
            pkg = http_json(url, p, timeout=12.0)
        except Exception:  # noqa: BLE001
            pkg = None
        if isinstance(pkg, dict):
            version = str(pkg.get("version") or "").strip()
            if version:
                versions[key] = version
                cache["versions"] = versions
                try:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
                except OSError:
                    pass
                return version
            return remembered
        status = http_status(url, p)
        if status == 404:
            # No package.json (or no such branch) on GitHub: nothing to read there.
            return remembered
    return remembered


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def read_text(path: Path, limit: int = 4000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except Exception:
        return ""


def git(*args: str, cwd: Path | None = None) -> str:
    exe = shutil.which("git")
    if not exe:
        candidate = Path(r"C:\Program Files\Git\cmd\git.exe")
        exe = str(candidate) if candidate.exists() else "git"
    try:
        out = subprocess.run([exe, *args], cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=6, encoding="utf-8", errors="replace")
        return out.stdout.strip() if out.returncode == 0 else ""
    except Exception:
        return ""


def local_repo_summary(path: Path) -> dict:
    summary: dict = {"path": path}
    pkg = read_json(path / "package.json") or {}
    if isinstance(pkg, dict):
        summary["name"] = pkg.get("name") or path.name
        summary["version"] = pkg.get("version") or ""
        summary["description"] = pkg.get("description") or ""
        summary["keywords"] = pkg.get("keywords") if isinstance(pkg.get("keywords"), list) else []
    readme_files = sorted([p for p in path.iterdir() if p.is_file() and p.name.lower().startswith("readme")] or [])
    if readme_files and not summary.get("description"):
        text = read_text(readme_files[0], 3000)
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("#")), "")
        summary["readme_title"] = title
        paragraphs = [ln for ln in lines if not ln.startswith(("#", "```", "!", "[", "-", "*", "|", ">"))]
        summary["description"] = paragraphs[0][:220] if paragraphs else title
        first_fence = text.find("```")
        summary["readme_excerpt"] = text[:first_fence if first_fence > 0 else 1000].strip()
    summary["last_commit"] = git("-C", str(path), "log", "-1", "--format=%h%x1f%cs%x1f%s")
    return summary


def scan_local_repos(roots: list[str], depth: int) -> list[Path]:
    found: list[Path] = []
    seen: set[Path] = set()
    for raw_root in roots:
        root = (ROOT / raw_root).resolve() if not Path(raw_root).is_absolute() else Path(raw_root).resolve()
        if not root.exists() or not root.is_dir():
            continue
        stack: list[tuple[Path, int]] = [(root, 0)]
        while stack:
            cur, level = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            try:
                if (cur / ".git").exists():
                    found.append(cur)
                    continue
                if level >= depth:
                    continue
                for child in sorted(cur.iterdir(), key=lambda p: p.name.lower(), reverse=True):
                    if not child.is_dir() or child.is_symlink():
                        continue
                    if child.name in SKIP_DIRS or child.name.startswith("."):
                        continue
                    stack.append((child, level + 1))
            except OSError:
                continue
    return sorted(set(found), key=lambda p: str(p).lower())


def auto_project_from_local(summary: dict) -> dict:
    name = summary.get("name") or summary["path"].name
    title = summary.get("readme_title") or name
    desc = summary.get("description") or "本地仓库。"
    digest = hashlib.sha1(str(name).encode("utf-8")).hexdigest()
    accent = PALETTE[int(digest[:8], 16) % len(PALETTE)]
    commit = summary.get("last_commit", "")
    meta = commit.split("\x1f") if commit else []
    stats = []
    if summary.get("version"):
        stats.append([summary["version"], "版本"])
    if meta:
        stats.append([meta[1] if len(meta) > 1 else meta[0], "最近提交"])
    return {
        "id": f"auto-{digest[:8]}",
        "title": title,
        "subtitle": f"{name} · 本地仓库",
        "category": "工程",
        "accent": accent,
        "cover": "repo",
        "status": "本地仓库",
        "tags": [str(k) for k in (summary.get("keywords") or [])[:3]],
        "summary": desc,
        "description": summary.get("readme_excerpt") or desc,
        "highlights": [desc, f"最近提交：{meta[2] if len(meta) > 2 else '未记录'}"],
        "stats": stats,
        "version": summary.get("version", ""),
    }


def project_from_github_repo(key: str, repo: dict) -> dict:
    """Turn a compact GitHub repo record into a public showcase project."""
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
    name = repo.get("name") or key.split("/")[-1]
    desc = (repo.get("description") or "").strip() or "一个公开 GitHub 仓库。"
    url = safe_href(repo.get("html_url")) or f"https://github.com/{key}"
    lang = str(repo.get("language") or "").strip()
    lic = str(repo.get("license") or "").strip()
    if lic == "NOASSERTION":
        lic = ""
    topics = [str(t).strip() for t in (repo.get("topics") or []) if str(t).strip()]
    tags: list[str] = []
    for tag in topics[:4] + ([lang] if lang else []) + ([lic] if lic else []):
        if tag and tag not in tags:
            tags.append(tag)
    highlights: list[str] = []
    if repo.get("default_branch"):
        highlights.append(f"默认分支：{repo['default_branch']}")
    pushed = str(repo.get("pushed_at") or repo.get("updated_at") or "")[:10]
    if pushed:
        highlights.append(f"最近推送：{pushed}")
    if lic:
        highlights.append(f"许可证：{lic}")
    stars = int(repo.get("stars") or 0)
    forks = int(repo.get("forks") or 0)
    stats: list[list[str]] = []
    if stars:
        stats.append([str(stars), "stars"])
    if forks:
        stats.append([str(forks), "forks"])
    if lang:
        stats.append([lang, "主要语言"])
    if not stats:
        stats.append([pushed or "repo", "最近更新"])
    accent = PALETTE[int(digest[:8], 16) % len(PALETTE)]
    links = [{"label": "GitHub 仓库", "href": url}]
    homepage = safe_href(repo.get("homepage"))
    if homepage and homepage.rstrip("/") != url.rstrip("/"):
        links.append({"label": "项目主页", "href": homepage})
    gh = {
        "full_name": repo.get("full_name") or key,
        "html_url": url,
        "language": lang,
        "stars": stars,
        "forks": forks,
        "license": lic,
        "topics": topics,
        "default_branch": repo.get("default_branch", "main"),
        "pushed_at": repo.get("pushed_at", ""),
        "updated_at": repo.get("updated_at", ""),
        "open_issues": int(repo.get("open_issues") or 0),
    }
    return {
        "id": f"gh-{digest[:8]}",
        "title": name,
        "subtitle": key,
        "category": "开源",
        "accent": accent,
        "cover": "repo",
        "status": "已归档" if repo.get("archived") else "已发布",
        "featured": bool(stars or topics),
        "tags": tags,
        "summary": desc,
        "description": desc,
        "highlights": highlights,
        "stats": stats,
        "repo": key,
        "repo_url": url,
        "github": gh,
        "links": links,
        "command": {"label": "克隆仓库", "text": f"git clone {url.rstrip('/')}.git"},
        "auto_discovered": True,
    }


def public_local_name(path: Path, roots: list[str]) -> str:
    """Name of a scanned local repo for published output: never an absolute path."""
    for raw_root in roots:
        root = ((ROOT / raw_root) if not Path(raw_root).is_absolute() else Path(raw_root)).resolve()
        try:
            rel = path.resolve().relative_to(root)
        except ValueError:
            continue
        label = Path(raw_root).name or "local"
        return label if str(rel) == "." else f"{label}/{rel.as_posix()}"
    return path.name


def public_projects_from(projects: list[dict]) -> list[dict]:
    public_projects: list[dict] = []
    for p in projects:
        item = {k: p[k] for k in (
            "id", "title", "subtitle", "category", "accent", "cover", "status", "tags", "summary", "description",
            "highlights", "stats", "command", "links", "gallery", "github", "version", "repo_url", "auto_discovered",
        ) if k in p}
        item["id"] = str(item.get("id") or hashlib.sha1(item.get("title", "").encode()).hexdigest()[:8])
        item["accent"] = item.get("accent") or PALETTE[0]
        item["tags"] = item.get("tags") or []
        item["highlights"] = item.get("highlights") or []
        item["stats"] = item.get("stats") or []
        if "links" in item:
            clean_links = []
            for link in item.get("links") or []:
                if not isinstance(link, dict):
                    continue
                href = safe_href(link.get("href"))
                if href:
                    clean_links.append({**link, "href": href})
            item["links"] = clean_links
        if "repo_url" in item and not safe_href(item.get("repo_url")):
            item.pop("repo_url")
        if isinstance(item.get("github"), dict) and item["github"].get("html_url") and not safe_href(item["github"].get("html_url")):
            item["github"] = {**item["github"], "html_url": ""}
        public_projects.append(item)
    return public_projects


def emit_site(out_dir: Path, site: dict, public_projects: list[dict], github_at: str, github_source: str, local_repos_scanned: list[str]) -> dict:
    categories = []
    for p in public_projects:
        c = p.get("category") or "其他"
        if c not in categories:
            categories.append(c)
    order = ["开源", "应用", "工程", "页面", "展示"]
    categories.sort(key=lambda c: (order.index(c) if c in order else 99, c))
    counts = {c: sum(1 for p in public_projects if p.get("category") == c) for c in categories}
    generated_at = time.strftime("%Y-%m-%d %H:%M")
    payload = {
        "site": site,
        "projects": public_projects,
        "categories": categories,
        "counts": counts,
        "generated_at": generated_at,
        "github_fetched_at": github_at,
        "github_source": github_source,
        "local_repos_scanned": local_repos_scanned,
    }

    data_json = json.dumps(payload, ensure_ascii=False, indent=2)
    safe_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "data.json").write_text(data_json + "\n", encoding="utf-8")
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    if TEMPLATE_MARK not in template:
        raise RuntimeError(f"template missing {TEMPLATE_MARK}")
    html = template.replace(TEMPLATE_MARK, safe_json)
    (out_dir / "index.html").write_text(html, encoding="utf-8")

    needs_assets = any(
        str(p.get("cover", "")).startswith("assets/")
        or any(str(g).startswith("assets/") for g in (p.get("gallery") or []))
        for p in public_projects
    )
    assets_src = ROOT / "assets"
    if needs_assets and assets_src.exists():
        assets_dst = out_dir / "assets"
        assets_dst.mkdir(parents=True, exist_ok=True)
        for src in assets_src.iterdir():
            if src.is_file() and src.suffix.lower() in {".webp", ".png", ".jpg", ".jpeg", ".svg"}:
                shutil.copy2(src, assets_dst / src.name)
    return payload


def auto_site(base_site: dict, user: str, profile: dict, repo_count: int) -> dict:
    display = str((profile or {}).get("name") or user).strip()
    bio = str((profile or {}).get("bio") or "").strip()
    intro = (bio + " · " if bio else "") + f"GitHub 公开仓库作品墙，由 Showcase Wall 自动生成，随仓库更新。"
    return {
        "name": "作品墙",
        "eyebrow": f"GITHUB · {repo_count} PUBLIC REPOS",
        "heading": "把公开仓库，摆出来",
        "intro": intro,
        "owner": display,
        "github_user": user,
        "repo": base_site.get("repo") if user.lower() == str(base_site.get("github_user", "")).lower() else "",
    }


def single_site(project: dict) -> dict:
    full = project.get("subtitle") or (project.get("github") or {}).get("full_name") or project.get("title")
    owner = full.split("/")[0] if "/" in full else ""
    return {
        "name": project.get("title") or full,
        "eyebrow": "REPO SHOWCASE · GITHUB",
        "heading": "一个仓库，摆明白",
        "intro": project.get("summary") or "由 Showcase Wall 根据 GitHub 仓库信息生成。",
        "owner": owner,
        "github_user": owner,
        "repo": full,
    }


def build_single(args: argparse.Namespace) -> int:
    cfg = load_config()
    build_cfg = cfg.get("build", {})
    proxy = args.proxy if args.proxy is not None else build_cfg.get("proxy")
    full_name = normalize_repo(args.repo)
    if not full_name:
        print("[repo] --repo needs OWNER/NAME", file=sys.stderr)
        return 2
    safe_name = full_name.replace("/", "--")
    cache_dir = (ROOT / build_cfg.get("cache", "cache/github.json")).resolve().parent
    cache_path = cache_dir / f"repo-{safe_name}.json"
    try:
        repo, fetched_at, source = load_or_fetch_single_repo(full_name, cache_path, proxy, not args.offline)
    except GitHubNotFound:
        print(f"[repo] GitHub repository not found: {full_name} (check OWNER/NAME; nothing was written)", file=sys.stderr)
        return 1
    if not repo:
        print(f"[repo] no cached data for {full_name}; run online once first", file=sys.stderr)
        return 1
    key = str(repo.get("full_name") or full_name).lower()
    project = project_from_github_repo(key, repo)
    site = single_site(project)
    out_dir = Path(args.out).resolve() if args.out else ROOT / "repo-showcase" / str(repo.get("name") or full_name.split("/")[-1])
    public = public_projects_from([project])
    payload = emit_site(out_dir, site, public, fetched_at, source, [])
    asset_path = args.asset_path or "docs/showcase/banner.svg"
    banner, section_path = write_repo_assets(project, out_dir, asset_path)
    if args.apply_readme:
        readme_path = Path(args.apply_readme).resolve()
        inject_readme(readme_path, section_path.read_text(encoding="utf-8"))
        print(f"README updated: {readme_path} (backup: {readme_path.name}.bak)")
    print(f"[repo] built {key} -> {out_dir}")
    print(f"[repo]   site: {out_dir / 'index.html'}")
    print(f"[repo]   banner: {banner}")
    print(f"[repo]   readme block: {section_path}")
    print(f"[repo] github: {source}" + (f" (cached at {fetched_at})" if fetched_at else ""))
    if args.open:
        webbrowser.open((out_dir / "index.html").as_uri())
    return 0


def build(args: argparse.Namespace) -> int:
    cfg = load_config()
    site = dict(cfg.get("site", {}))
    build_cfg = cfg.get("build", {})
    out_dir = Path(args.out).resolve() if args.out else (ROOT / build_cfg.get("out", "dist")).resolve()
    base_cache_path = (ROOT / build_cfg.get("cache", "cache/github.json")).resolve()
    proxy = args.proxy if args.proxy is not None else build_cfg.get("proxy")
    include_forks = bool(build_cfg.get("include_forks", False))
    include_archived = bool(build_cfg.get("include_archived", False))
    auto_mode = bool(args.user)
    local_repos_scanned: list[str] = []
    github_repos: dict[str, dict] = {}
    github_at = ""
    github_source = "offline"
    profile: dict = {}
    projects: list[dict] = []

    if auto_mode:
        github_user = str(args.user or "").strip()
        cache_path = base_cache_path if github_user.lower() == str(site.get("github_user", "")).lower() else base_cache_path.parent / f"github-{github_user.lower()}.json"
        try:
            github_repos, github_at, github_source, profile = load_or_fetch_github(github_user, cache_path, proxy, not args.offline)
        except GitHubNotFound:
            print(f"[user] GitHub user not found: {github_user} (nothing was written)", file=sys.stderr)
            return 1
        for key, repo in github_repos.items():
            if repo.get("fork") and not include_forks:
                continue
            if repo.get("archived") and not include_archived:
                continue
            projects.append(project_from_github_repo(key, repo))
        projects.sort(key=lambda p: (p.get("github") or {}).get("pushed_at") or "", reverse=True)
        site = auto_site(site, github_user, profile, len(projects))
    else:
        github_user = site.get("github_user") or site.get("repo", "").split("/")[0]
        if github_user and not args.offline:
            github_repos, github_at, github_source, profile = load_or_fetch_github(github_user, base_cache_path, proxy, online=True)
        elif base_cache_path.exists():
            try:
                c = json.loads(base_cache_path.read_text(encoding="utf-8"))
                github_repos = c.get("repos") or {}
                github_at = c.get("fetched_at") or ""
                github_source = "cache (offline)"
                profile = c.get("profile") or {}
            except Exception:
                pass

        projects = [dict(p) for p in cfg.get("projects", [])]
        config_versions = {id(p): str(p.get("version") or "").strip() for p in projects}
        manual_local: dict[Path, dict] = {}
        for p in projects:
            lp = p.get("local_path")
            if not lp:
                continue
            path = ((ROOT / lp) if not Path(lp).is_absolute() else Path(lp)).resolve()
            if not path.exists():
                print(f"[local] missing path for {p.get('id')}: {path}", file=sys.stderr)
                continue
            manual_local[path] = p
            pkg = read_json(path / "package.json") or {}
            if isinstance(pkg, dict):
                if pkg.get("version"):
                    p["version"] = pkg["version"]
                if not p.get("subtitle"):
                    p["subtitle"] = pkg.get("name") or p.get("subtitle", "")
                if not p.get("description"):
                    p["description"] = pkg.get("description") or ""
            repo_url = (pkg.get("repository") or {}).get("url") if isinstance(pkg.get("repository"), dict) else None
            if not p.get("repo") and repo_url:
                p["repo"] = normalize_repo(repo_url)

        found_local: list[Path] = []
        if not args.no_local:
            scan_roots = build_cfg.get("scan_roots") or []
            found_local = scan_local_repos(scan_roots, int(build_cfg.get("scan_depth", 4)))
            local_repos_scanned = [public_local_name(p, scan_roots) for p in found_local]
            for path in found_local:
                if path in manual_local:
                    continue
                try:
                    summary = local_repo_summary(path)
                    if not summary.get("name") and not summary.get("readme_title"):
                        continue
                    projects.append(auto_project_from_local(summary))
                except Exception as exc:
                    print(f"[local] skipped {path}: {exc}", file=sys.stderr)

        # Versions: GitHub package.json first, then an explicit "version" in showcase.json,
        # then the last version remembered from GitHub, then the version in the previous
        # build output, then the local package.json.
        versions_cache = base_cache_path.parent / "versions.json"
        previous_versions: dict[str, str] = {}
        prev = read_json(out_dir / "data.json") if (out_dir / "data.json").exists() else None
        for item in ((prev or {}).get("projects") or []) if isinstance(prev, dict) else []:
            if isinstance(item, dict) and item.get("id") and item.get("version"):
                previous_versions[str(item["id"])] = str(item["version"])
        for p in projects:
            rn = normalize_repo(p.get("repo"))
            explicit = config_versions.get(id(p), "")
            if not rn:
                continue
            meta = github_repos.get(rn) or {}
            local_version = str(p.get("version") or "").strip()  # read from the local package.json above, if any
            if local_version == explicit:
                local_version = ""
            gh_version = fetch_github_package_version(
                str(meta.get("full_name") or p.get("repo") or rn),
                str(meta.get("default_branch") or "main"),
                versions_cache, proxy, online=not args.offline,
            )
            chosen = gh_version or explicit or previous_versions.get(str(p.get("id") or ""), "") or local_version
            if chosen:
                p["version"] = chosen
            elif "version" in p and not p["version"]:
                p.pop("version")

        known_repos = {normalize_repo(p.get("repo")) for p in projects if p.get("repo")}
        if site.get("repo"):
            known_repos.add(normalize_repo(site["repo"]))
        if build_cfg.get("include_all_github", True):
            for key, repo in sorted(github_repos.items()):
                if key in known_repos or (repo.get("fork") and not include_forks) or (repo.get("archived") and not include_archived):
                    continue
                projects.append(project_from_github_repo(key, repo))

        for p in projects:
            rn = normalize_repo(p.get("repo"))
            meta = github_repos.get(rn) if rn else None
            if not meta:
                continue
            p["github"] = {
                "full_name": meta.get("full_name"),
                "html_url": meta.get("html_url"),
                "language": meta.get("language", ""),
                "stars": meta.get("stars", 0),
                "forks": meta.get("forks", 0),
                "license": meta.get("license", ""),
                "topics": meta.get("topics") or [],
                "default_branch": meta.get("default_branch", "main"),
                "pushed_at": meta.get("pushed_at", ""),
                "updated_at": meta.get("updated_at", ""),
                "open_issues": meta.get("open_issues", 0),
            }
            if not p.get("summary") and meta.get("description"):
                p["summary"] = meta["description"]
            if not p.get("description") and meta.get("description"):
                p["description"] = meta["description"]
            if not p.get("links"):
                p["links"] = [{"label": "GitHub 仓库", "href": meta.get("html_url")}]
            else:
                links = list(p["links"])
                if not any((l.get("href") or "").rstrip("/") == (meta.get("html_url") or "").rstrip("/") for l in links):
                    links.insert(0, {"label": "GitHub 仓库", "href": meta.get("html_url")})
                p["links"] = links
            if not p.get("repo_url"):
                p["repo_url"] = meta.get("html_url")

    public_projects = public_projects_from(projects)
    payload = emit_site(out_dir, site, public_projects, github_at, github_source, local_repos_scanned)
    counts = payload["counts"]
    print(f"built {len(public_projects)} projects -> {out_dir / 'index.html'} ({out_dir.joinpath('index.html').stat().st_size} bytes)")
    print(f"github: {github_source}, {len(github_repos)} remote repos" + (f" (cached at {github_at})" if github_at else ""))
    print(f"local: {len(local_repos_scanned)} git repo(s)" + (f" under {build_cfg.get('scan_roots') or []}" if not auto_mode else ""))
    if counts:
        print("  " + " · ".join(f"{c} {counts[c]}" for c in payload["categories"]))
    if args.open:
        webbrowser.open((out_dir / "index.html").as_uri())
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Showcase Wall — build a polished wall for GitHub repositories")
    ap.add_argument("--offline", action="store_true", help="do not call GitHub; use cache")
    ap.add_argument("--open", action="store_true", help="open the generated HTML in the default browser")
    ap.add_argument("--proxy", default=None, help="HTTP(S) proxy for GitHub (default: build.proxy or direct)")
    ap.add_argument("--user", default=None, help="build an automatic wall from all public repos of this GitHub login")
    ap.add_argument("--repo", default=None, help="build a single-repo showcase: OWNER/NAME (also emits banner.svg + README_SECTION.md)")
    ap.add_argument("--out", default=None, help="output directory (relative to current directory unless absolute)")
    ap.add_argument("--no-local", action="store_true", help="skip scanning local git repositories (curated mode)")
    ap.add_argument("--asset-path", default=None, help="banner path used inside README_SECTION.md (default: docs/showcase/banner.svg)")
    ap.add_argument("--apply-readme", default=None, help="insert/replace the showcase block in this README.md (keeps .bak)")
    args = ap.parse_args()
    if args.user and args.repo:
        ap.error("--user and --repo cannot be used together")
    if args.apply_readme and not args.repo:
        ap.error("--apply-readme only works together with --repo OWNER/NAME")
    if args.repo:
        return build_single(args)
    return build(args)


if __name__ == "__main__":
    raise SystemExit(main())
