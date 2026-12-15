#!/usr/bin/env python3
"""Repo face assets: a wide SVG banner and a paste-ready README section."""
from __future__ import annotations

import html
import re
from datetime import datetime
from pathlib import Path

START = "<!-- showcase-wall:start -->"
END = "<!-- showcase-wall:end -->"

LIGHT = "#f8f1e7"
MUTED = "#cbc5c0"


def esc(value: object) -> str:
    return html.escape(str(value or ""), quote=True)


def _units(text: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in text)


def _wrap(text: str, max_units: int, max_lines: int = 2) -> list[str]:
    """Word-aware wrapping: Latin words stay whole, CJK characters can break."""
    text = re.sub(r"\s+", " ", str(text or "").strip())
    if not text:
        return []
    tokens = re.findall(r"[A-Za-z0-9_\-./+#@:]+|\s+|.", text)
    lines: list[str] = []
    current = ""
    for token in tokens:
        if token.isspace():
            if current and not current.endswith(" "):
                current += " "
            continue
        candidate = current + token
        if current.strip() and _units(candidate.rstrip()) > max_units:
            lines.append(current.rstrip())
            current = token
            if len(lines) >= max_lines:
                break
        else:
            current = candidate
    if len(lines) < max_lines and current.strip():
        lines.append(current.rstrip())
    elif current.strip() and lines:
        lines[-1] = lines[-1].rstrip(" .,;:，。；：") + "…"
    return lines[:max_lines]


def _date_only(value: str) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except Exception:
        return value[:10] if len(value) >= 10 else value


def build_banner_svg(project: dict) -> str:
    """Return a self-contained 1280x360 SVG banner for a repository."""
    accent = project.get("accent") or "#ff7a5c"
    full = project.get("subtitle") or (project.get("github") or {}).get("full_name") or project.get("title") or "repository"
    title = project.get("title") or full
    summary = project.get("summary") or project.get("description") or "A project showcased with Showcase Wall."
    gh = project.get("github") or {}
    stats: list[tuple[str, str]] = []
    if gh.get("language"):
        stats.append(("LANG", str(gh["language"]).upper()[:18]))
    if gh.get("license"):
        stats.append(("LICENSE", str(gh["license"]).upper()[:16]))
    stats.append(("STARS", str(gh.get("stars", 0))))
    stats.append(("FORKS", str(gh.get("forks", 0))))
    updated = _date_only(gh.get("pushed_at") or gh.get("updated_at") or "")
    if updated != "—":
        stats.append(("UPDATED", updated))

    safe_title = esc(title)
    title_units = _units(title)
    title_size = 64 if title_units <= 24 else (54 if title_units <= 32 else 44)
    desc_lines = _wrap(summary, 80, 2)
    desc_svg = "".join(
        f'<text x="62" y="{228 + i * 34}" class="desc">{esc(line)}</text>'
        for i, line in enumerate(desc_lines)
    )
    if not desc_lines:
        desc_svg = '<text x="62" y="228" class="desc">Open-source project showcase.</text>'

    # bottom chips: shrink font/gaps if crowded
    x = 62
    chips = []
    for label, value in stats[:5]:
        value_text = value if len(value) <= 14 else value[:13] + "…"
        width = max(116, 20 + len(label) * 8 + _units(value_text) * 8)
        chips.append((x, width, label, value_text))
        x += width + 14
    if x - 14 > 1218:
        chips = chips[:4]
    chips_svg = ""
    for x, width, label, value in chips:
        chips_svg += (
            f'<rect x="{x}" y="296" width="{width}" height="38" rx="19" fill="#ffffff" fill-opacity="0.07" stroke="#ffffff" stroke-opacity="0.16"/>'
            f'<text x="{x + 17}" y="321" class="chip-label">{esc(label)}</text>'
            f'<text x="{x + 17}" y="321" class="chip-value" dx="{len(label) * 7 + 10}">{esc(value)}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="360" viewBox="0 0 1280 360" role="img" aria-label="{esc(title)} showcase banner">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1280" y2="360" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#10141f"/><stop offset="0.58" stop-color="#151b2b"/><stop offset="1" stop-color="#0e1018"/>
    </linearGradient>
    <radialGradient id="glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(1110 160) rotate(90) scale(230 290)">
      <stop offset="0" stop-color="{esc(accent)}" stop-opacity="0.35"/><stop offset="0.55" stop-color="{esc(accent)}" stop-opacity="0.08"/><stop offset="1" stop-color="{esc(accent)}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="34" height="34" patternUnits="userSpaceOnUse">
      <path d="M34 0H0V34" fill="none" stroke="#ffffff" stroke-opacity="0.04" stroke-width="1"/>
    </pattern>
    <linearGradient id="line" x1="62" y1="0" x2="1218" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="{esc(accent)}" stop-opacity="0.9"/><stop offset="1" stop-color="{esc(accent)}" stop-opacity="0"/>
    </linearGradient>
    <style>
      .eyebrow{{font:600 15px/1 'Cascadia Mono',Consolas,monospace;fill:{esc(accent)};letter-spacing:2.6px}}
      .title{{font:800 {title_size}px/1 'Segoe UI','Microsoft YaHei',Arial,sans-serif;fill:{LIGHT};letter-spacing:-1px}}
      .desc{{font:400 23px/1 'Segoe UI','Microsoft YaHei',Arial,sans-serif;fill:{MUTED}}}
      .chip-label{{font:700 11px/1 Consolas,monospace;fill:#ffffff;fill-opacity:.52;letter-spacing:1px}}
      .chip-value{{font:700 15px/1 Consolas,'Microsoft YaHei',monospace;fill:#ffffff;fill-opacity:.92}}
      .deco-label{{font:600 11px/1 Consolas,monospace;fill:#ffffff;fill-opacity:.45;letter-spacing:1.6px}}
    </style>
  </defs>
  <rect width="1280" height="360" rx="26" fill="url(#bg)"/>
  <rect width="1280" height="360" rx="26" fill="url(#grid)"/>
  <rect width="1280" height="360" rx="26" fill="url(#glow)"/>
  <g opacity="0.95">
    <circle cx="1084" cy="178" r="154" fill="none" stroke="{esc(accent)}" stroke-opacity="0.20" stroke-width="2"/>
    <circle cx="1084" cy="178" r="116" fill="none" stroke="{esc(accent)}" stroke-opacity="0.32" stroke-width="2" stroke-dasharray="3 12"/>
    <circle cx="1084" cy="178" r="76" fill="none" stroke="{esc(accent)}" stroke-opacity="0.55" stroke-width="3"/>
    <circle cx="1084" cy="178" r="46" fill="{esc(accent)}" fill-opacity="0.16" stroke="{esc(accent)}" stroke-opacity="0.9" stroke-width="2"/>
    <circle cx="1156" cy="84" r="8" fill="{esc(accent)}"/><circle cx="955" cy="230" r="5" fill="{esc(accent)}" fill-opacity="0.8"/>
    <text x="1019" y="64" class="deco-label">SHOWCASE WALL</text>
    <text x="1176" y="290" class="deco-label">GITHUB</text>
  </g>
  <text x="62" y="58" class="eyebrow">SHOWCASE WALL / GITHUB REPO</text>
  <text x="62" y="143" class="title">{safe_title}</text>
  <rect x="62" y="166" width="310" height="4" rx="2" fill="url(#line)"/>
  {desc_svg}
  {chips_svg}
  <rect x="0.75" y="0.75" width="1278.5" height="358.5" rx="25.5" fill="none" stroke="#ffffff" stroke-opacity="0.12" stroke-width="1.5"/>
</svg>
'''


def build_readme_section(project: dict, asset_path: str = "docs/showcase/banner.svg") -> str:
    gh = project.get("github") or {}
    full = gh.get("full_name") or project.get("subtitle") or project.get("title") or ""
    url = gh.get("html_url") or (project.get("links") or [{}])[0].get("href") or f"https://github.com/{full}"
    title = esc(project.get("title") or full)
    summary = esc(project.get("summary") or project.get("description") or "")
    lang = esc(gh.get("language") or "—")
    license_ = esc(gh.get("license") or "—")
    stars = int(gh.get("stars") or 0)
    forks = int(gh.get("forks") or 0)
    updated = esc(_date_only(gh.get("pushed_at") or gh.get("updated_at") or ""))
    topics = project.get("tags") or gh.get("topics") or []
    # Only use topic-like tags for the README row; keep it short.
    chips = " ".join(f"<code>{esc(t)}</code>" for t in topics[:5])
    clone_url = f"{url.rstrip('/')}.git" if url.startswith("http") else f"https://github.com/{full}.git"
    return f'''{START}
<div align="center">
  <img src="{esc(asset_path)}" alt="{title} banner" width="100%">
</div>

<p align="center"><strong>{summary}</strong></p>

<p align="center">
  <a href="{esc(url)}"><img src="https://img.shields.io/badge/GitHub-{esc(full.replace('/', '%2F'))}-181717?style=for-the-badge&logo=github" alt="GitHub"></a>
  <img src="https://img.shields.io/github/stars/{esc(full)}?style=for-the-badge&logo=github" alt="Stars: {stars}">
  <img src="https://img.shields.io/github/forks/{esc(full)}?style=for-the-badge&logo=github" alt="Forks: {forks}">
  <img src="https://img.shields.io/github/license/{esc(full)}?style=for-the-badge" alt="License">
  <img src="https://img.shields.io/github/last-commit/{esc(full)}?style=for-the-badge" alt="Last commit">
</p>

<table>
  <tr>
    <td><b>Language</b><br>{lang}</td>
    <td><b>License</b><br>{license_}</td>
    <td><b>Stars</b><br>{stars}</td>
    <td><b>Forks</b><br>{forks}</td>
    <td><b>Updated</b><br>{updated}</td>
  </tr>
</table>

<p align="center">{chips}</p>
<p align="center"><code>git clone {esc(clone_url)}</code></p>
{END}'''


def write_repo_assets(project: dict, out_dir: Path, asset_path: str = "docs/showcase/banner.svg"):
    out_dir.mkdir(parents=True, exist_ok=True)
    banner = build_banner_svg(project)
    section = build_readme_section(project, asset_path)
    (out_dir / "banner.svg").write_text(banner, encoding="utf-8")
    (out_dir / "README_SECTION.md").write_text(section + "\n", encoding="utf-8")
    return out_dir / "banner.svg", out_dir / "README_SECTION.md"


def inject_readme(readme_path: Path, section: str):
    """Put the section at the top of README (or replace an existing block), keeping a .bak.

    The README's BOM and newline style (LF / CRLF) are preserved. If the README
    somehow contains more than one showcase block, only the first is kept.
    """
    if not readme_path.exists():
        raise FileNotFoundError(readme_path)
    raw = readme_path.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    old = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
    newline = "\r\n" if "\r\n" in old else "\n"
    bak = readme_path.with_name(readme_path.name + ".bak")
    if not bak.exists():
        bak.write_bytes(raw)
    body = old.replace("\r\n", "\n")
    section = section.replace("\r\n", "\n")
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if pattern.search(body):
        first = pattern.search(body)
        head = pattern.sub(lambda _: section, body[: first.end()], count=1)
        # drop any further duplicate blocks (plus the blank lines that follow them)
        tail = re.sub(r"\n*" + re.escape(START) + r".*?" + re.escape(END) + r"\n*", "\n\n", body[first.end():], flags=re.S)
        new = head + tail
    else:
        new = section + "\n\n" + body
    if newline != "\n":
        new = new.replace("\n", newline)
    readme_path.write_bytes((b"\xef\xbb\xbf" if bom else b"") + new.encode("utf-8"))
    return readme_path
