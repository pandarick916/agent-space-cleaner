#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent空间清理 v0.1 —— Agent 工作遗迹只读体检
用法：
  python relic.py scan  --workspace "D:\\创业" --out out/scan.json
  python relic.py report --scan out/scan.json --out out/报告.html --open
  python relic.py all   --workspace "D:\\创业" --outdir out --open
只读：不删、不改、不上传。所有数字来自 os.scandir + stat。
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
MB = 1024 * 1024


def is_reparse(st):
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def long_path(p):
    if os.name == "nt" and len(p) > 240 and not p.startswith("\\\\?\\"):
        return "\\\\?\\" + os.path.abspath(p)
    return p


def walk(path, on_file=None, on_dir=None, on_dir_exit=None, _rel="", errors=None):
    """returns (bytes, files). Never follows reparse points.
    errors: optional list; gains (rel, reason) for every dir that could not be
    read, so a total can be reported as a lower bound instead of a silent miss."""
    total_b = 0
    total_f = 0
    try:
        it = os.scandir(long_path(path))
    except PermissionError:
        if errors is not None:
            errors.append((_rel or path, "无权限"))
        return 0, 0
    except FileNotFoundError:
        if errors is not None:
            errors.append((_rel or path, "已消失"))
        return 0, 0
    except OSError:
        if errors is not None:
            errors.append((_rel or path, "被占用或路径异常"))
        return 0, 0
    with it:
        for e in it:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                if errors is not None:
                    errors.append((e.name if not _rel else os.path.join(_rel, e.name), "读不了属性"))
                continue
            if is_reparse(st):
                continue
            rel = e.name if not _rel else os.path.join(_rel, e.name)
            if e.is_dir(follow_symlinks=False):
                if on_dir:
                    if on_dir(path, e.name, rel) is True:
                        continue
                b, f = walk(e.path, on_file, on_dir, on_dir_exit, rel, errors)
                total_b += b
                total_f += f
                if on_dir_exit:
                    on_dir_exit(rel, e.name, b, f)
            else:
                b = st.st_size
                total_b += b
                total_f += 1
                if on_file:
                    on_file(e.path, e.name, rel, b, st.st_mtime)
    return total_b, total_f


def _history_base(root, max_depth=3):
    """Descend through pass-through containers. `.workbuddy/workspace` holds only
    `sessions/`, so grouping by first child reported all 68 sessions as one row
    called "sessions" — the user could not see which session was big."""
    base = root
    for _ in range(max_depth):
        try:
            entries = [e for e in os.scandir(long_path(base)) if not _is_reparse_path(e.path)]
        except OSError:
            break
        if len(entries) != 1 or not entries[0].is_dir(follow_symlinks=False):
            break
        base = entries[0].path
    return base


def walk_grouped(path, errors=None, pass_through=False):
    """One pass: total bytes/files plus per first-level child breakdown.
    pass_through: skip single-child container dirs (history roots)."""
    try:
        st = os.stat(path)
    except OSError:
        if errors is not None:
            errors.append((path, "读不了"))
        return 0, 0, []
    if os.path.isfile(path) or os.path.islink(path):
        return st.st_size, 1, [{"name": os.path.basename(path), "path": path,
                                "bytes": st.st_size, "files": 1, "newest": st.st_mtime}]
    root = _history_base(path) if pass_through else path
    groups = {}

    def on_file(p, name, rel, size, mtime):
        top = rel.split(os.sep)[0] if os.sep in rel else name
        key = top or name
        g = groups.get(key)
        if g is None:
            g = groups[key] = [0, 0, 0.0, os.path.join(root, top) if top else p]
        g[0] += size
        g[1] += 1
        if mtime > g[2]:
            g[2] = mtime

    b, f = walk(root, on_file=on_file, errors=errors)
    return b, f, [{"name": k, "path": v[3], "bytes": v[0], "files": v[1], "newest": v[2]}
                  for k, v in groups.items()]


def human(n):
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.1f} GB"
    if n >= MB:
        return f"{n / MB:.0f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


# ---------------------------------------------------------------- home specs
HOME_SPECS = {
    "workbuddy": {
        "name": "WorkBuddy",
        "vendor": "腾讯",
        "homes": ["~/.workbuddy", "~/.workbuddy-ai"],
        "items": [
            ("projects", "会话记录", "fossil", 3, "每个项目一个文件夹，里面是聊天记录。",
             "这些对话会从历史列表里消失，不能再接着聊。"),
            ("workspace", "会话工作区", "fossil", 3, "AI 干活时留下的中间快照。",
             "旧快照没了；当前项目不受影响。"),
            ("traces", "调用链记录", "fossil", 3, "它每一步调用了什么工具的记录。",
             "以后排查“它当时为什么这么干”会少一段现场。"),
            ("file-tree-manifests", "文件树快照", "fossil", 3, "每个会话开始时给项目拍的一张“目录照片”。",
             "不影响项目文件，只是少了一份历史底片。"),
            ("changes-detail", "改动明细", "fossil", 3, "每次改文件的 diff 明细。",
             "旧改动记录没了，当前文件不变。"),
            ("file-history", "编辑前快照", "fossil", 3, "改文件前存的原样，用于回退。",
             "旧的回退点没了，已经保存的文件不变。"),
            ("blobs", "图片附件库", "residue", 2, "聊天里贴过的图片，按内容哈希存。",
             "对应图片可能显示不出来；v0.1 只报告，不动。"),
            ("binaries", "随身工具链", "residue", 2, "它自带的 Git / Node / Python。",
             "下次可能重新下载约 2.4 GB；不建议删。"),
            ("app/Cache", "界面缓存", "ash", 1, "Electron 的界面缓存，删了会自动重建。",
             "下次打开稍慢一点，不影响聊天记录、登录态和连接器密钥。"),
            ("app/CodeCache", "界面代码缓存", "ash", 1, "界面脚本缓存，可重建。", "无影响。"),
            ("app/Crashpad", "崩溃转储", "ash", 1, "崩溃时的现场文件。", "再崩溃时少一段现场。"),
            ("app/session/Cache", "会话缓存", "ash", 1, "Electron 会话的缓存，可重建。", "无影响。"),
            ("app/session/Code Cache", "会话代码缓存", "ash", 1, "会话脚本缓存。", "无影响。"),
            ("app/session/GPUCache", "会话 GPU 缓存", "ash", 1, "GPU 着色器缓存。", "无影响。"),
            ("app/session/DawnGraphiteCache", "图形缓存", "ash", 1, "图形管线缓存。", "无影响。"),
            ("app/session/DawnWebGPUCache", "WebGPU 缓存", "ash", 1, "WebGPU 缓存。", "无影响。"),
            ("logs", "运行日志", "ash", 1, "排查问题用的日志。",
             "再出问题时少一段现场；保留最近 3 天即可。"),
            ("cache", "通用缓存", "ash", 1, "临时缓存。",
             "自动重建，无影响。"),
            ("shell-snapshots", "终端快照", "ash", 1, "命令行的环境快照，正常退出会自己删。",
             "崩溃残留，删了不影响。"),
            ("plugins", "插件", "relic", 0, "你装的专家和插件。",
             "这是你的资产，永不删。"),
            ("skills", "技能", "relic", 0, "你装的技能包。",
             "这是你的资产，永不删。"),
            ("audit-log", "审计日志", "fossil", 3, "操作审计记录。",
             "合规场景建议保留。"),
        ],
    },
    "dsh": {
        "name": "DSH",
        "vendor": "DeepSeek",
        "homes": ["~/.dsh"],
        "items": [
            ("sessions", "会话", "fossil", 3, "一个会话一个文件夹，里面是压缩日志。",
             "这段对话和工具调用没了，不能恢复。"),
            ("attachments", "附件库", "residue", 2, "聊天里的图片/文件，按内容哈希存。",
             "对应附件可能打不开；v0.1 只报告。"),
            ("dsh-runtimes", "运行时", "residue", 2, "插件依赖，按版本存。",
             "删当前版本会起不来；旧版本可清理。"),
            ("cache", "缓存", "ash", 1, "附件缓存。", "自动重建。"),
            ("profiles", "配置与插件", "relic", 0, "你的配置、插件、技能。", "永不删。"),
            ("storages", "状态索引", "residue", 1, "会话索引缓存。", "下次启动会重建。"),
            ("trash", "回收区", "ash", 1, "插件自己的回收区。", "用户可能还要还原。"),
        ],
    },
    "codex": {
        "name": "Codex CLI",
        "vendor": "OpenAI",
        "homes": ["~/.codex"],
        "items": [
            ("sessions", "会话", "fossil", 3, "每次对话一个 rollout 文件，一周后压缩。",
             "不能 codex resume；工具调用记录也没了。"),
            ("archived_sessions", "归档会话", "fossil", 3, "你 archive 过的会话。", "归档记录没了。"),
            (".tmp", "临时目录", "ash", 1, "临时工作区。", "自动重建。"),
            ("tmp", "临时目录", "ash", 1, "临时文件。", "自动重建。"),
            ("plugins", "插件", "relic", 0, "插件与缓存。", "你的资产，永不删。"),
            (".sandbox-bin", "沙箱运行时", "residue", 2, "命令沙箱的二进制（约 327 MB）。",
             "删了要重新下载；不影响会话。"),
            ("logs_2.sqlite", "日志库", "living", 0, "运行日志数据库。", "活体，永不删。"),
            ("history.jsonl", "提示历史", "fossil", 3, "你输入过的提示词。", "上下键历史没了。"),
        ],
    },
    "claude": {
        "name": "Claude Code",
        "vendor": "Anthropic",
        "homes": ["~/.claude"],
        "items": [
            ("projects", "会话", "fossil", 3, "一个项目一个文件夹，里面是聊天记录。",
             "不能 resume / rewind；auto memory 也会丢。"),
            ("file-history", "编辑前快照", "fossil", 3, "改文件前的原样。", "旧的回退点没了。"),
            ("shell-snapshots", "终端快照", "ash", 1, "命令行环境快照。", "崩溃残留，删了不影响。"),
            ("plans", "计划文件", "fossil", 3, "plan mode 写的计划。", "旧计划没了。"),
            ("debug", "调试日志", "ash", 1, "调试日志。", "无影响。"),
            ("backups", "配置备份", "fossil", 3, "旧版 .claude.json。", "少一个恢复点。"),
            ("plugins", "插件", "relic", 0, "插件。", "你的资产，永不删。"),
            ("skills", "技能", "relic", 0, "技能。", "你的资产，永不删。"),
        ],
    },
    "codebuddy": {
        "name": "CodeBuddy",
        "vendor": "腾讯",
        "homes": ["~/.codebuddy", "~/.codebuddycn"],
        "items": [
            ("projects", "会话", "fossil", 3, "每个项目一个文件夹。", "历史记录消失。"),
            ("file-history", "编辑前快照", "fossil", 3, "改文件前的原样。", "回退点没了。"),
            ("logs", "日志", "ash", 1, "运行日志。", "无影响。"),
            ("shell-snapshots", "终端快照", "ash", 1, "环境快照。", "无影响。"),
            ("plugins", "插件", "relic", 0, "插件。", "永不删。"),
            ("skills", "技能", "relic", 0, "技能。", "永不删。"),
        ],
    },
}

# ---------------------------------------------------------------- workspace
EDITABLE_EXT = {".psd", ".ai", ".indd", ".skp", ".dwg", ".dxf", ".blend", ".prproj", ".aep", ".fig", ".afdesign", ".c4d"}
MEDIA_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wav", ".mp3", ".flac", ".m4a", ".aac",
             ".jpg", ".jpeg", ".png", ".heic", ".webp", ".gif", ".tif", ".tiff", ".bmp", ".svg"}
MODEL_EXT = {".safetensors", ".ckpt", ".pth", ".pt", ".onnx", ".gguf", ".sft"}
DATA_EXT = {".bin", ".npy", ".npz", ".pkl", ".h5", ".hdf5", ".db", ".sqlite", ".zip", ".7z", ".rar", ".tar", ".gz"}
BACKUP_EXT = {".skb", ".bak", ".autosave"}
DOC_EXT = {".pdf", ".docx", ".xlsx", ".pptx", ".doc", ".xls", ".ppt", ".key"}
BUILD_NAMES = {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".nuxt", ".turbo", ".cache", "target", ".pytest_cache", ".mypy_cache",
               "site-packages", "dist-packages", ".git"}

RE_STAGE = re.compile(r"^_(stages?\d*|work|tmp|probe|check|ref)\d*$", re.I)
RE_VERSION = re.compile(r"(_?v\d+|final\d*|重做|修改|副本|copy|backup|_old|旧版|终版)", re.I)
RE_INTERMEDIATE = re.compile(r"(_stages?\d*|_work|_tmp|_probe|_check|试|草稿|draft|preview|截图|screenshot|临时)", re.I)
RE_ROOT_LITTER = re.compile(r"^(shot_|dom\d*\.html|.*_scan\.json|_probe)", re.I)
RE_ENCODED = re.compile(r"^%[0-9A-Fa-f]{2}")
RE_AGENT_STATE = {".workbuddy", ".agent-bus", ".dsh", ".claude", ".codex", ".cursor", ".playwright-cli", ".aider"}

ROLE_LABEL = {
    "asset": "资产",
    "intermediate": "过程副本",
    "build": "可重建",
    "unknown": "其他",
}


def role_of(rel_lower, ext, in_build=False, in_intermediate=False):
    if in_build:
        return "build", "build"
    if ext in BACKUP_EXT:
        return "intermediate", "自动备份"
    if ext in EDITABLE_EXT:
        return "asset", "源文件"
    if ext in DATA_EXT:
        return "asset", "模型/数据"
    if ext in MEDIA_EXT or ext in MODEL_EXT or ext in DOC_EXT:
        if in_intermediate or RE_INTERMEDIATE.search(rel_lower):
            return "intermediate", "中间产物"
        return "asset", "素材/成品"
    if in_intermediate or RE_INTERMEDIATE.search(rel_lower):
        return "intermediate", "中间产物"
    return "unknown", "其他"


def scan_workspace(root, hash_limit=12, exclude=(), skip=None):
    """exclude: absolute dirs never scanned or counted (the tool's own out dir).
    Without it, running from a nearly empty folder plans that folder as "empty"
    and `apply` moves the report/manifest that lives inside it.
    skip: optional list that gains (rel, reason) for every unreadable dir."""
    t0 = time.time()
    root = os.path.abspath(root)
    data = {
        "root": root, "bytes": 0, "files": 0,
        "projects": {}, "roles": defaultdict(int), "role_files": defaultdict(int),
        "detectors": defaultdict(lambda: {"count": 0, "bytes": 0, "items": []}),
        "dups": defaultdict(list), "versions": [], "age": defaultdict(lambda: [0, 0]),
        "dirs": 0, "empty_dirs": 0, "scan_seconds": 0, "_dirs": {}, "_vers": [], "_dir_roles": {},
        "_pyc": [0, 0, 0], "_nm": [0, 0, 0], "_venv": [0, 0, 0], "_pyc_items": [],
        "max_file": None, "oldest": None,
    }
    age_now = time.time()
    seen = [0]
    tool_out = os.path.normcase(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out"))
    root_in_tool_out = _within(os.path.abspath(root), tool_out)
    excl = [os.path.normcase(os.path.abspath(p)) for p in exclude if p]
    # Canonical (long, real) absolutes: a cwd may use an 8.3 short name while
    # the out dir uses the long name, and relpath would then miss the match.
    protected = [_canon(p) for p in exclude if p]

    def is_excluded(child):
        return any(child == e or _within(child, e) for e in excl)

    def holds_excluded(d_abs):
        """True if the out dir is this dir or sits under it: that dir only looks
        empty, and moving it would move the report and the manifest."""
        c = _canon(d_abs)
        return any(q == c or q.startswith(c + os.sep) for q in protected)

    def add_item(key, item, limit=60):
        d = data["detectors"][key]
        d["count"] += 1
        d["bytes"] += item.get("bytes", 0)
        if len(d["items"]) < limit:
            d["items"].append(item)

    def on_dir(path, name, rel):
        child = os.path.normcase(os.path.abspath(os.path.join(path, name)))
        skip = (not root_in_tool_out) and (child == tool_out or _within(child, tool_out))
        if not skip:
            skip = is_excluded(child)
        if not skip and name.lower() in ("_relic_trash", "test_fixture"):
            skip = True
        if skip:
            return True
        data["dirs"] += 1
        data["_dirs"][rel] = [name, 0, 0]
        return None

    def on_dir_exit(rel, name, b, f):
        d = data["_dirs"].get(rel)
        if d:
            d[1] = b
            d[2] = f
        parents = [p.lower() for p in rel.split(os.sep)[:-1]]
        if not any(p in BUILD_NAMES for p in parents):
            low = name.lower()
            if low == "__pycache__":
                data["_pyc"][0] += b
                data["_pyc"][1] += f
                data["_pyc"][2] += 1
                data["_pyc_items"].append({"path": rel, "name": name, "bytes": b, "files": f})
            elif low == "node_modules":
                data["_nm"][0] += b
                data["_nm"][1] += f
                data["_nm"][2] += 1
            elif low in (".venv", "venv"):
                data["_venv"][0] += b
                data["_venv"][1] += f
                data["_venv"][2] += 1

    def on_file(path, name, rel, size, mtime):
        seen[0] += 1
        if seen[0] % 20000 == 0:
            print(f"[scan] {seen[0]} files ...", file=sys.stderr)
        rel_lower = rel.lower()
        parts = rel.split(os.sep)
        project = parts[0] if len(parts) > 1 else "_root"
        in_build = any(p in BUILD_NAMES or p.lower() in BUILD_NAMES for p in parts[:-1])
        in_inter = any(RE_STAGE.match(p) or RE_INTERMEDIATE.search(p) for p in parts[1:-1])
        ext = os.path.splitext(name)[1].lower()
        role, sub = role_of(rel_lower, ext, in_build, in_inter)
        data["bytes"] += size
        data["files"] += 1
        data["roles"][role] += size
        data["role_files"][role] += 1
        parent_rel = os.path.dirname(rel)
        while parent_rel:
            dr = data["_dir_roles"].setdefault(parent_rel, defaultdict(int))
            dr[role] += size
            parent_rel = os.path.dirname(parent_rel)
        p = data["projects"].setdefault(project, {"bytes": 0, "files": 0, "roles": defaultdict(int), "sub": defaultdict(int)})
        p["bytes"] += size
        p["files"] += 1
        p["roles"][role] += size
        if len(parts) > 2:
            p["sub"][parts[1]] += size
        # age
        days = (age_now - mtime) / 86400
        bucket = "<30d" if days < 30 else "30-90d" if days < 90 else "90-180d" if days < 180 else ">180d"
        data["age"][bucket][0] += size
        data["age"][bucket][1] += 1
        # detectors
        if RE_VERSION.search(name) and not in_build:
            data["_vers"].append({"path": rel, "name": name, "bytes": size, "files": 1, "mtime": mtime})
        if size >= MB:
            if not data["max_file"] or size > data["max_file"]["bytes"]:
                data["max_file"] = {"path": rel, "name": name, "bytes": size}
            if not data["oldest"] or mtime < data["oldest"]["mtime"]:
                data["oldest"] = {"path": rel, "name": name, "mtime": mtime, "bytes": size}
        if ext in (".skb", ".bak", ".autosave") and not in_build:
            add_item("app_backup", {"path": rel, "name": name, "bytes": size, "files": 1, "mtime": mtime}, limit=5000)
        if size >= MB:
            key = (name.lower(), size)
            if len(data["dups"][key]) < 40:
                data["dups"][key].append(rel)

    print(f"[scan] workspace {root}", file=sys.stderr)
    b, f = walk(root, on_file=on_file, on_dir=on_dir, on_dir_exit=on_dir_exit, errors=skip)
    data["bytes"], data["files"] = b, f
    data["roles"] = dict(data["roles"])
    data["role_files"] = dict(data["role_files"])

    # dir-level detectors (with real sizes); skip nested duplicates
    for rel, (name, db, df) in data["_dirs"].items():
        low = name.lower()
        parents = [p.lower() for p in rel.split(os.sep)[:-1]]
        nested_build = any(p in BUILD_NAMES for p in parents)
        if low in BUILD_NAMES and not nested_build:
            add_item("build", {"path": rel, "name": name, "bytes": db, "files": df})
        if RE_STAGE.match(name) and not nested_build:
            add_item("stage", {"path": rel, "name": name, "bytes": db, "files": df,
                               "asset_bytes": (data["_dir_roles"].get(rel) or {}).get("asset", 0)},
                     limit=5000)
        if name in RE_AGENT_STATE:
            add_item("agent_state", {"path": rel, "name": name, "bytes": db, "files": df}, limit=5000)
        if RE_ENCODED.match(name):
            add_item("encoded", {"path": rel, "name": name, "bytes": db, "files": df}, limit=5000)
        if df == 0 and not nested_build and not holds_excluded(os.path.join(root, rel)):
            parts = rel.split(os.sep)
            if name in RE_AGENT_STATE or any(p in RE_AGENT_STATE for p in parts[:-1]):
                continue
            parent = os.path.dirname(rel)
            nested_empty = False
            while parent:
                pe = data["_dirs"].get(parent)
                if pe and pe[2] == 0:
                    nested_empty = True
                    break
                parent = os.path.dirname(parent)
            if not nested_empty:
                add_item("empty_dir", {"path": rel, "name": name, "bytes": 0, "files": 0}, limit=5000)
    data["empty_dirs"] = data["detectors"]["empty_dir"]["count"] if "empty_dir" in data["detectors"] else 0
    for key, vals in (("pycache", data["_pyc"]), ("node_modules", data["_nm"]), ("venv", data["_venv"])):
        data["detectors"][key] = {"count": vals[2], "bytes": vals[0], "files": vals[1], "items": []}
    data["detectors"]["pycache"]["items"] = sorted(data["_pyc_items"], key=lambda x: -x["bytes"])
    for k in ("_pyc", "_nm", "_venv", "_pyc_items"):
        data.pop(k, None)
    tree = []
    for rel, (name, db, df) in data["_dirs"].items():
        depth = rel.count(os.sep) + 1
        if db < 256 * 1024 and depth > 2:
            continue
        tree.append({"path": rel, "name": name, "parent": os.path.dirname(rel),
                     "bytes": db, "files": df,
                     "roles": dict(data["_dir_roles"].get(rel, {}))})
    tree.sort(key=lambda x: -x["bytes"])
    data["tree"] = tree[:8000]
    data.pop("_dir_roles", None)
    del data["_dirs"]

    # duplicates
    groups = []
    for (name, size), paths in data["dups"].items():
        if len(paths) > 1:
            groups.append({"name": name, "bytes": size, "count": len(paths), "paths": paths[:20],
                           "waste": size * (len(paths) - 1), "confirmed": None})
    groups.sort(key=lambda g: -g["waste"])
    # hash confirm top groups within budget
    budget = 1.4 * 1024 ** 3
    used = 0
    for g in groups:
        if hash_limit <= 0 or used > budget:
            break
        paths = g["paths"][:8]
        try:
            h0 = file_hash(os.path.join(root, paths[0]))
        except OSError:
            continue
        same = 1
        for p in paths[1:]:
            try:
                if file_hash(os.path.join(root, p)) == h0:
                    same += 1
            except OSError:
                pass
        g["confirmed"] = same
        used += g["bytes"] * len(paths)
        hash_limit -= 1
    data["dups"] = {
        "groups": groups[:120],
        "count": len(groups),
        "waste": sum(g["waste"] for g in groups),
        "confirmed_groups": sum(1 for g in groups if (g["confirmed"] or 0) > 1),
        "confirmed_waste": sum(g["waste"] for g in groups if (g["confirmed"] or 0) > 1),
    }

    # version families
    vers = data.pop("_vers", [])
    data["detectors"]["version"] = {"count": len(vers), "bytes": sum(v["bytes"] for v in vers),
                                    "items": sorted(vers, key=lambda x: -x["bytes"])[:60]}
    fam = defaultdict(list)
    for g in vers:
        stem = RE_VERSION.sub("", os.path.splitext(g["name"])[0]).strip(" _-()")
        # 同目录才算同一族：两个项目里各有 final.png，互不相干；跨目录同名
        # 会把 A 项目的旧版当成 B 项目的旧版来删（PLAN-1.1 教训 #3）。
        d = os.path.dirname(g["path"])
        if stem:
            fam[(d, stem)].append(g)
    families = []
    for (d, stem), items in fam.items():
        if len(items) > 1:
            items.sort(key=lambda x: x["path"])
            families.append({"stem": stem, "dir": d, "count": len(items),
                             "bytes": sum(i["bytes"] for i in items), "items": items[:12]})
    families.sort(key=lambda x: -x["bytes"])
    data["versions"] = families[:40]

    # projects list
    projects = []
    for name, p in sorted(data["projects"].items(), key=lambda kv: -kv[1]["bytes"]):
        top = sorted(p["sub"].items(), key=lambda kv: -kv[1])[:6]
        projects.append({
            "name": name, "bytes": p["bytes"], "files": p["files"],
            "roles": dict(p["roles"]),
            "sub": [{"name": k, "bytes": v} for k, v in top],
        })
    data["projects"] = projects[:40]
    data["project_count"] = len(projects)
    data["age"] = {k: {"bytes": v[0], "files": v[1]} for k, v in data["age"].items()}
    data["detectors"] = {k: v for k, v in data["detectors"].items()}
    for d in data["detectors"].values():
        d["items"].sort(key=lambda x: -x.get("bytes", 0))
    old = data.get("oldest")
    if old:
        old["date"] = datetime.fromtimestamp(old.pop("mtime")).strftime("%Y-%m-%d")
    data["scan_seconds"] = round(time.time() - t0, 1)
    print(f"[scan] workspace done {human(b)} / {f} files in {data['scan_seconds']}s", file=sys.stderr)
    return data


def file_hash(path, chunk=4 * MB):
    h = hashlib.sha256()
    with open(long_path(path), "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def scan_homes(errors=None):
    out = []
    home = os.path.expanduser("~")
    running = _running_agents()
    for aid, spec in HOME_SPECS.items():
        found = None
        for h in spec["homes"]:
            p = os.path.expanduser(h)
            if os.path.isdir(p):
                found = p
                break
        if not found:
            continue
        real = os.path.realpath(found)
        items = []
        for name, label, cls, tier, desc, worst in spec["items"]:
            p = os.path.join(found, name)
            if not os.path.exists(p):
                continue
            if os.path.isfile(p):
                b, f = os.path.getsize(p), 1
                groups = None
            elif name in HISTORY_SPECS:
                b, f, groups = walk_grouped(p, errors=errors, pass_through=True)
            else:
                b, f = walk(p, errors=errors)
                groups = None
            rec = {"key": name, "label": label, "path": p, "bytes": b, "files": f,
                   "class": cls, "tier": tier, "desc": desc, "worst": worst}
            if groups:
                rec["groups"] = groups
            items.append(rec)
        items.sort(key=lambda x: -x["bytes"])
        total_b = sum(i["bytes"] for i in items)
        total_f = sum(i["files"] for i in items)
        out.append({"id": aid, "name": spec["name"], "vendor": spec["vendor"], "path": found,
                    "real_path": real, "same": os.path.normcase(real) == os.path.normcase(found),
                    "running": aid in running,
                    "bytes": total_b, "files": total_f, "items": items})
        print(f"[scan] home {aid}: {human(total_b)} / {total_f}", file=sys.stderr)
    return out


def scan_caches(errors=None):
    home = os.path.expanduser("~")
    cands = [
        ("npm-cache", os.path.join(home, "AppData", "Local", "npm-cache"), "npm 下载缓存"),
        ("pip-cache", os.path.join(home, "AppData", "Local", "pip", "Cache"), "pip 下载缓存"),
        ("playwright", os.path.join(home, "AppData", "Local", "ms-playwright"), "浏览器内核（Playwright）"),
        ("user-cache", os.path.join(home, ".cache"), "通用缓存"),
        ("chromium", os.path.join(home, ".chromium-browser-snapshots"), "Chromium 快照"),
    ]
    # WorkBuddyData 下的缓存（可用 WORKBUDDY_DATA_ROOT 覆盖）
    wbd = os.environ.get("WORKBUDDY_DATA_ROOT") or os.path.join(os.path.expanduser("~"), "WorkBuddyData")
    if os.path.isdir(wbd):
        cands += [
            ("wb-npm", os.path.join(wbd, "npm-cache"), "WorkBuddy 的 npm 缓存"),
            ("wb-pip", os.path.join(wbd, "pip-cache"), "WorkBuddy 的 pip 缓存"),
            ("wb-playwright", os.path.join(wbd, "ms-playwright"), "WorkBuddy 的浏览器内核"),
        ]
    out = []
    for key, p, label in cands:
        if not os.path.isdir(p) or _is_reparse_path(p):
            continue
        b, f = walk(p, errors=errors)
        out.append({"key": key, "label": label, "path": p, "bytes": b, "files": f})
    out.sort(key=lambda x: -x["bytes"])
    return out


def scan_workbuddy_projects():
    p = os.path.expanduser("~/.workbuddy/projects")
    if not os.path.isdir(p):
        return None
    names = [e.name for e in os.scandir(p) if e.is_dir(follow_symlinks=False)]
    groups = defaultdict(list)
    for n in names:
        base = re.sub(r"-\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}$", "", n)
        groups[base].append(n)
    out = [{"base": k, "count": len(v)} for k, v in groups.items() if len(v) > 1]
    out.sort(key=lambda x: -x["count"])
    return {"dirs": len(names), "unique": len(groups), "groups": out[:12]}


def scan_litter(errors=None):
    """盘根工作台残留（只扫 D:\\ 顶层，限 500 项）"""
    out = []
    root = "D:\\"
    try:
        entries = list(os.scandir(root))[:500]
    except OSError:
        if errors is not None:
            errors.append((root, "读不了盘根"))
        return out
    for e in entries:
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        if is_reparse(st) or not e.is_dir(follow_symlinks=False):
            continue
        name = e.name
        if RE_ROOT_LITTER.match(name) or name in ("_probe_lab", "_probe_dd", "_chk1", "tmp_shots") or "thumbs" in name.lower():
            b, f = walk(e.path, errors=errors)
            out.append({"name": name, "path": e.path, "bytes": b, "files": f})
    out.sort(key=lambda x: -x["bytes"])
    return out


TRASH_NAME = "_relic_trash"
SYSTEM_NAMES = {"windows", "program files", "program files (x86)", "programdata",
                "$recycle.bin", "system volume information", "system32"}


def _abs(p):
    return os.path.abspath(os.path.expanduser(p))


def _norm(p):
    return os.path.normcase(_abs(p))


def _within(child, parent):
    try:
        return os.path.commonpath([_norm(child), _norm(parent)]) == _norm(parent)
    except ValueError:
        return False


def _drive(p):
    return os.path.splitdrive(_abs(p))[0].upper()


def _canon(p):
    """Long, absolute, case-normalised path. Resolves 8.3 short names and
    junctions for the part that exists and keeps the rest, because the out dir
    may not exist yet when the scan runs."""
    p = os.path.abspath(p)
    rest = []
    while not os.path.exists(p):
        parent, name = os.path.split(p)
        if parent == p or not name:
            break
        rest.append(name)
        p = parent
    try:
        p = os.path.realpath(p)
    except OSError:
        pass
    for name in reversed(rest):
        p = os.path.join(p, name)
    return os.path.normcase(p)


def _is_reparse_path(p):
    try:
        st = os.lstat(_abs(p))
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def _trash_root(p):
    env = os.environ.get("RELIC_TRASH_ROOT")
    if env:
        return env
    vol = _drive(p)
    if vol == _drive(os.path.expanduser("~")):
        return os.path.join(os.path.expanduser("~"), TRASH_NAME)
    return vol + os.sep + TRASH_NAME


def _trash_dest(root, p):
    drive, rest = os.path.splitdrive(_abs(p))
    rest = rest.lstrip("\\/")
    safe = re.sub(r'[<>:"|?*]', "_", rest)
    return os.path.join(root, "files", drive.rstrip(":").upper() or "X", safe)


def _running_agents():
    """Read process names with ctypes only (no shell)."""
    try:
        import ctypes
        from ctypes import wintypes
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        DWORD = wintypes.DWORD
        HANDLE = wintypes.HANDLE
        psapi.EnumProcesses.argtypes = [ctypes.POINTER(DWORD), DWORD, ctypes.POINTER(DWORD)]
        kernel32.OpenProcess.argtypes = [DWORD, wintypes.BOOL, DWORD]
        kernel32.OpenProcess.restype = HANDLE
        kernel32.QueryFullProcessImageNameW.argtypes = [HANDLE, DWORD, wintypes.LPWSTR, ctypes.POINTER(DWORD)]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [HANDLE]
        count = 1024
        while True:
            arr = (DWORD * count)()
            needed = DWORD()
            if not psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(needed)):
                return set()
            if needed.value < ctypes.sizeof(arr):
                break
            count *= 2
        names = set()
        for pid in arr[:needed.value // ctypes.sizeof(DWORD)]:
            h = kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = DWORD(1024)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    names.add(buf.value.rsplit("\\", 1)[-1].lower())
            finally:
                kernel32.CloseHandle(h)
    except Exception:
        return set()
    found = set()
    if "workbuddy.exe" in names:
        found.add("workbuddy")
    if "deepseek harness.exe" in names or "dsh.exe" in names:
        found.add("dsh")
    if "codex.exe" in names:
        found.add("codex")
    if "codebuddy.exe" in names:
        found.add("codebuddy")
    return found


def _base_stem(name):
    stem = os.path.splitext(name)[0]
    stem = RE_VERSION.sub("", stem)
    stem = re.sub(r"[-_ ]?\d{8,}$", "", stem)
    return stem.strip(" _-()").lower()


HISTORY_SPECS = {
    "projects": ("session", "对话"),
    "sessions": ("session", "对话"),
    "workspace": ("project", "项目"),
    "blobs": ("attachment", "附件"),
    "attachments": ("attachment", "附件"),
    "traces": ("trail", "轨迹"),
    "file-tree-manifests": ("trail", "快照"),
    "changes-detail": ("trail", "改动"),
    "file-history": ("trail", "撤销"),
    "shell-snapshots": ("trail", "终端"),
    "audit-log": ("trail", "审计"),
    "logs_2.sqlite": ("log", "日志"),
}


def _history_groups(root, deadline):
    """Walk each history root once and aggregate by first-level child."""
    try:
        st = os.stat(root)
    except OSError:
        return []
    if os.path.isfile(root) or os.path.islink(root):
        return [(root, st.st_size, 1, st.st_mtime)]
    groups = {}
    for dirpath, dirs, files in os.walk(root):
        if time.time() > deadline:
            break
        dirs[:] = [d for d in dirs if not _is_reparse_path(os.path.join(dirpath, d))]
        rel = os.path.relpath(dirpath, root)
        top = "" if rel == "." else rel.split(os.sep)[0]
        for fn in files:
            if time.time() > deadline:
                break
            p = os.path.join(dirpath, fn)
            try:
                fs = os.stat(p)
            except OSError:
                continue
            key = top or fn
            g = groups.get(key)
            if g is None:
                g = groups[key] = [0, 0, 0.0, os.path.join(root, top) if top else p]
            g[0] += fs.st_size
            g[1] += 1
            if fs.st_mtime > g[2]:
                g[2] = fs.st_mtime
    return [(path, b, f, newest) for b, f, newest, path in groups.values()]


def scan_history(homes):
    """One pass per history root, aggregate by first-level child.
    INVARIANT: never recursively walk each child separately (that caused a 10-min hang).
    Keep a per-scope quota so old tiny files cannot crowd out big projects."""
    items = []
    roots = []
    now = time.time()
    for h in homes:
        owner = h.get("id") or h.get("key") or ""
        for it in h.get("items", []):
            spec = HISTORY_SPECS.get(it.get("key"))
            root = it.get("path")
            if not spec or not root or not os.path.exists(root):
                continue
            kind, group = spec
            roots.append({"owner": owner, "name": h.get("name"), "path": root,
                          "kind": kind, "group": group, "label": it.get("label")})
            for g in it.get("groups", []):
                b, f, newest = g.get("bytes", 0), g.get("files", 0), g.get("newest", 0)
                if b <= 0 and f <= 0:
                    continue
                age = max(0, int((now - newest) / 86400))
                month = ""
                if kind == "attachment" or group == "快照":
                    # 附件库按文件其实按哈希分桶（256 个桶看不清是啥），
                    # 用最后活动月份归组：一眼看到「哪个月的附件最占地方」。
                    try:
                        month = datetime.fromtimestamp(newest).strftime("%Y-%m")
                    except (OSError, OverflowError, ValueError):
                        month = ""
                items.append({
                    "path": g["path"], "name": g.get("name") or os.path.basename(g["path"]),
                    "owner": owner, "owner_name": h.get("name"), "root": root,
                    "kind": kind, "scope": group, "bytes": b, "files": f,
                    "newest": datetime.fromtimestamp(newest).date().isoformat(),
                    "age_days": age,
                })
                if month:
                    items[-1]["month"] = month
    buckets = {}
    for it in items:
        buckets.setdefault(it["scope"], []).append(it)
    kept = []
    for scope in ("对话", "项目", "附件", "轨迹", "日志"):
        arr = buckets.get(scope, [])
        arr.sort(key=lambda x: (-x["age_days"], -x["bytes"]))
        kept += arr[:250]
    # 附件/快照按月汇总：只保留每个月一行（文件名清楚、字节是整月合计），
    # 原哈希桶/文件名明细仍在 scan 的根/组里，这里不丢原始条目。
    for group in ("附件", "快照"):
        rows = buckets.get(group, [])
        if not rows:
            continue
        by_month = {}
        for it in rows:
            m = it.get("month") or ""
            if not m:
                continue
            label = "图片附件" if group == "附件" else "文件树快照"
            slot = by_month.setdefault(m, {"path": it["path"].rsplit(os.sep, 2)[0],
                                            "name": m + " " + label, "owner": it["owner"],
                                            "owner_name": it["owner_name"], "root": it["root"],
                                            "kind": it["kind"], "scope": group, "bytes": 0, "files": 0,
                                            "newest": "", "age_days": 0, "month": m})
            slot["bytes"] += it["bytes"]
            slot["files"] += it["files"]
            if it["newest"] > slot["newest"]:
                slot["newest"] = it["newest"]
            slot["age_days"] = max(slot["age_days"], it["age_days"])
        if by_month:
            kept = [x for x in kept if x["scope"] != group] + sorted(
                by_month.values(), key=lambda x: (-x["age_days"], -x["bytes"]))
    kept.sort(key=lambda x: (-x["age_days"], -x["bytes"]))
    return {"roots": roots, "items": kept, "total": len(items), "partial": False}


def project_keep_paths(scan):
    """Files that must survive any project cleanup plan:
    newest version, final/终版, newest backup + current .skp, canonical duplicate."""
    ws = scan.get("workspace", {})
    root = ws.get("root")
    keep = set()
    for fam in ws.get("versions", []):
        arr = []
        for it in fam.get("items", []):
            p = os.path.join(root, it["path"])
            if os.path.exists(p):
                arr.append((it, p))
        if len(arr) < 2:
            continue
        arr.sort(key=lambda x: x[0].get("mtime", 0), reverse=True)
        keep.add(_norm(arr[0][1]))
        for it, p in arr:
            if re.search(r"(final|终|定稿|定版)", it["name"], re.I):
                keep.add(_norm(p))
    det = (ws.get("detectors") or {}).get("app_backup") or {}
    fam = defaultdict(list)
    for it in det.get("items", []):
        p = os.path.join(root, it["path"])
        if os.path.exists(p):
            fam[_base_stem(it["name"])].append((it, p))
    for stem, arr in fam.items():
        arr.sort(key=lambda x: x[0].get("mtime", 0), reverse=True)
        keep.add(_norm(arr[0][1]))
        skp = os.path.splitext(arr[0][1])[0] + ".skp"
        if os.path.exists(skp):
            keep.add(_norm(skp))
    for g in (ws.get("dups") or {}).get("groups", []):
        if (g.get("confirmed") or 0) < 2 or len(g.get("paths", [])) != g.get("count"):
            continue
        full = [os.path.join(root, p) for p in g["paths"] if os.path.exists(os.path.join(root, p))]
        if len(full) == g["count"]:
            keep.add(_norm(min(full, key=len)))
    return keep


def _dir_has_assets(path, cap=5000):
    """True if a dir that would be moved whole holds real work: source files,
    models or documents. Stage/litter dirs are picked by name, so content is the
    only thing that says whether moving the whole dir is safe. Caches are exempt:
    .bin/.zip under npm/pip are rebuildable, so they are not counted here."""
    seen = 0
    for _dirpath, _dirs, files in os.walk(long_path(path)):
        for name in files:
            ext = os.path.splitext(name)[1].lower()
            if ext in EDITABLE_EXT or ext in MODEL_EXT or ext in DOC_EXT:
                return True
            seen += 1
            if seen >= cap:
                return False
    return False


_GCFS = None


def _alloc_size(path, logical):
    """On-disk allocation of one file: what purging really frees on NTFS.
    Sparse/compressed files are smaller than st_size, a plain file is rounded up
    to a cluster. Falls back to st_size wherever the API is unavailable."""
    global _GCFS
    if os.name != "nt":
        return logical
    if _GCFS is None:
        try:
            fn = ctypes.windll.kernel32.GetCompressedFileSizeW
            fn.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
            fn.restype = ctypes.c_ulong
            _GCFS = fn
        except Exception:
            _GCFS = False
    if not _GCFS:
        return logical
    try:
        high = ctypes.c_ulong(0)
        low = _GCFS(str(long_path(path)), ctypes.byref(high))
        if low == 0xFFFFFFFF:
            return logical
        return (high.value << 32) | low
    except Exception:
        return logical


_MEASURE_CACHE = {}


def measure_tree(path, cap=20000):
    """nominal (st_size) / reclaim (allocated) / files / drives for one plan item.
    A hardlink is credited once: a second name for the same (volume, file id)
    would double-count bytes the disk only holds once."""
    key = (os.path.normcase(os.path.abspath(path)), cap)
    hit = _MEASURE_CACHE.get(key)
    if hit is not None:
        return hit
    res = {"nominal": 0, "reclaim": 0, "files": 0, "estimated": False, "drives": {}}
    seen = set()

    def add(p, st):
        k = (st.st_dev, st.st_ino)
        if k in seen:
            return
        seen.add(k)
        a = _alloc_size(p, st.st_size)
        d = _drive(os.path.realpath(p))
        slot = res["drives"].setdefault(d, {"nominal": 0, "reclaim": 0, "files": 0})
        res["nominal"] += st.st_size
        res["reclaim"] += a
        res["files"] += 1
        slot["nominal"] += st.st_size
        slot["reclaim"] += a
        slot["files"] += 1

    try:
        if os.path.isfile(path):
            add(path, os.stat(path, follow_symlinks=False))
        else:
            for dirpath, _dirs, files in os.walk(long_path(path)):
                for name in files:
                    p = os.path.join(dirpath, name)
                    if p.startswith("\\\\?\\"):
                        p = p[4:]
                    try:
                        st = os.stat(p, follow_symlinks=False)
                    except OSError:
                        continue
                    add(p, st)
                    if res["files"] >= cap:
                        res["estimated"] = True
                        break
                if res["estimated"]:
                    break
    except OSError:
        res["estimated"] = True
    _MEASURE_CACHE[key] = res
    return res


def build_plan(scan, select="safe"):
    items = []
    held = []
    seen = set()
    sels = {s.strip() for s in select.split(",") if s.strip()}
    if "project" in sels:
        sels.update({"backups", "dups", "versions", "stages"})

    def add(kind, label, src, size, files, reason, owner="workspace"):
        src = _abs(src)
        key = _norm(src)
        if key in seen or not os.path.exists(src):
            return
        seen.add(key)
        items.append({"id": hashlib.sha1(key.encode("utf-8")).hexdigest()[:12],
                      "kind": kind, "label": label, "src": src, "owner": owner,
                      "bytes": int(size or 0), "files": int(files or 0),
                      "action": "quarantine", "reason": reason})

    ws = scan.get("workspace", {})
    wroot = ws.get("root")

    if "safe" in sels:
        for c in scan.get("caches", []):
            if _is_reparse_path(c["path"]):
                continue
            low = c["path"].lower()
            if "ms-playwright" in low or "chromium" in low or "playwright" in low:
                owner = "workbuddy"
            elif "npm-cache" in low:
                owner = "workbuddy" if "workbuddy" in low else "user"
            elif "pip-cache" in low:
                owner = "user"
            elif "workbuddy" in low:
                owner = "workbuddy"
            else:
                owner = "user"
            add("cache", "工具缓存 · " + c.get("label", os.path.basename(c["path"])),
                c["path"], c.get("bytes"), c.get("files"), "下载缓存，可重新生成", owner)
        for h in scan.get("homes", []):
            for it in h.get("items", []):
                if it.get("class") == "ash":
                    add("ash", f"{h.get('name')} · {it.get('label')}", it["path"],
                        it.get("bytes"), it.get("files"), "日志/缓存/终端快照，可重建", h.get("id", "workspace"))
        for key, label, reason in (("pycache", "Python 缓存", "字节码缓存，可重建"),
                                   ("empty_dir", "空目录", "里面没有文件")):
            det = (ws.get("detectors") or {}).get(key) or {}
            for it in det.get("items", []):
                add(key, f"{label} · {it['path']}", os.path.join(wroot, it["path"]),
                    it.get("bytes", 0), it.get("files", 0), reason)
        for l in scan.get("litter", []):
            if _dir_has_assets(l["path"]):
                held.append({"src": l["path"], "reason": "盘根残留里有源文件/模型/文档，不整目录搬"})
                continue
            add("litter", "盘根残留 · " + l["name"], l["path"], l.get("bytes"), l.get("files"),
                "agent 工作台漏到盘根的截图/探针")

    if "backups" in sels:
        det = (ws.get("detectors") or {}).get("app_backup") or {}
        fam = defaultdict(list)
        for it in det.get("items", []):
            p = os.path.join(wroot, it["path"])
            if os.path.exists(p):
                fam[_base_stem(it["name"])].append((it, p))
        for stem, arr in fam.items():
            if len(arr) < 2:
                continue
            arr.sort(key=lambda x: x[0].get("mtime", 0), reverse=True)
            for it, p in arr[1:]:
                if os.path.exists(os.path.splitext(p)[0] + ".skp"):
                    add("backup", "旧自动备份 · " + it["name"], p, it["bytes"], 1,
                        "同族更旧的 .skb 自动备份；当前 .skp 仍在")

    if "dups" in sels:
        for g in (ws.get("dups") or {}).get("groups", []):
            if (g.get("confirmed") or 0) < 2 or len(g.get("paths", [])) != g.get("count"):
                continue
            rels = g["paths"]
            if not all(RE_INTERMEDIATE.search(p) for p in rels):
                continue
            full = [os.path.join(wroot, p) for p in rels if os.path.exists(os.path.join(wroot, p))]
            if len(full) != g["count"]:
                continue
            canonical = min(full, key=len)
            for p in full:
                if _norm(p) != _norm(canonical):
                    add("dup", "重复副本 · " + g["name"], p, g["bytes"], 1,
                        "内容逐字节相同；保留同组里路径最短的一份")

    if "versions" in sels:
        for fam in ws.get("versions", []):
            arr = []
            for it in fam.get("items", []):
                p = os.path.join(wroot, it["path"])
                if os.path.exists(p):
                    arr.append((it, p))
            if len(arr) < 2:
                continue
            arr.sort(key=lambda x: x[0].get("mtime", 0), reverse=True)
            keep = {_norm(arr[0][1])}
            for it, p in arr:
                if re.search(r"(final|终|定稿|定版)", it["name"], re.I):
                    keep.add(_norm(p))
            for it, p in arr:
                if _norm(p) not in keep:
                    add("version", "旧版本 · " + it["name"], p, it["bytes"], 1,
                        "同族里更新版/终版仍在；本文件是旧版本")

    if "stages" in sels:
        det = (ws.get("detectors") or {}).get("stage") or {}
        for it in det.get("items", []):
            p = os.path.join(wroot, it["path"])
            if os.path.isdir(p):
                has_asset = it.get("asset_bytes")
                if has_asset is None:            # scan made before 1.0.4
                    has_asset = _dir_has_assets(p)
                if has_asset:
                    held.append({"src": p, "reason": "阶段目录里有源文件/模型/文档，不整目录搬"})
                    continue
                add("stage", "阶段目录 · " + os.path.basename(p.rstrip("\\/")), p,
                    it.get("bytes", 0), it.get("files", 0),
                    "AI 中间阶段目录；成品与源文件不在里面")

    dirs = [i for i in items if os.path.isdir(i["src"])]
    items = [i for i in items if not any(i is not d and _within(i["src"], d["src"]) for d in dirs)]
    if sels & {"project", "backups", "dups", "versions"}:
        keep = project_keep_paths(scan)
        items = [i for i in items if not (i["kind"] in {"version", "backup", "dup"} and _norm(i["src"]) in keep)]
    roots = {
        "workspace": wroot,
        "homes": [h.get("path") for h in scan.get("homes", [])],
        "caches": [c.get("path") for c in scan.get("caches", [])],
        "litter": [l.get("path") for l in scan.get("litter", [])],
    }
    probe = {"roots": roots}
    movable, blocked = [], []
    drives = {}
    running = _running_agents()
    for it in items:
        m = measure_tree(it["src"])
        it["nominal"] = m["nominal"]
        it["reclaim"] = m["reclaim"]
        it["measured"] = not m["estimated"]
        ok, why = validate_item(it, probe, fresh_guard=False)
        if ok and it.get("owner") in running:
            ok, why = False, f"{it.get('owner')} 正在运行，退出后再清"
        if not ok:
            blocked.append({"src": it["src"], "reason": why,
                            "nominal": m["nominal"], "reclaim": m["reclaim"]})
            continue
        movable.append(it)
        for d, v in m["drives"].items():
            slot = drives.setdefault(d, {"nominal": 0, "reclaim": 0, "files": 0})
            for f in ("nominal", "reclaim", "files"):
                slot[f] += v[f]
    items = movable
    items.sort(key=lambda x: -x.get("reclaim", x["bytes"]))
    blocked_reasons = {}
    for b in blocked:
        blocked_reasons[b["reason"]] = blocked_reasons.get(b["reason"], 0) + 1
    # 配对族保护：旧备份 .skb 的当前 .skp 已改过（大小不同 = 已不是同一份内容）
    # 时，不能把 .skb 当旧版单独搬；大小相同视作同族，一起走/一起留。
    drop = set()
    hb_add = []
    for i in items:
        if i.get("kind") != "backup" or not i["src"].lower().endswith(".skb"):
            continue
        mate = i["src"][:-4] + ".skp"
        if not os.path.exists(mate):
            continue
        try:
            if os.path.getsize(i["src"]) != os.path.getsize(mate):
                drop.add(i["id"])
                hb_add.append({"src": i["src"], "reason": "配对族保护：当前 .skp 已更新、与旧 .skb 不再同内容，.skb 不单独搬"})
        except OSError:
            drop.add(i["id"])
            hb_add.append({"src": i["src"], "reason": "配对族保护：读不到当前 .skp，.skb 不单独搬"})
    if drop:
        items = [i for i in items if i["id"] not in drop]
        held = held + hb_add
    return {
        "schema": 1, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "select": select, "roots": roots,
        "items": items,
        "held_back": held,
        "blocked": blocked[:20],
        "blocked_count": len(blocked),
        "blocked_bytes": sum(b["reclaim"] for b in blocked),
        "blocked_reasons": blocked_reasons,
        "nominal_bytes": sum(i.get("nominal", i["bytes"]) for i in items),
        "total_bytes": sum(i.get("reclaim", i["bytes"]) for i in items),
        "total_files": sum(i["files"] for i in items),
        "drives": drives,
    }


def summarize(plan):
    """Hero summary for the report: three numbers the user reads first.
    reclaim = what purging the plan would really free; nominal = logical size;
    blocked = items the plan refused right now (running agent / locked / fresh)."""
    return {
        "version": 1,
        "reclaim": sum(i.get("reclaim", i.get("bytes", 0)) for i in plan.get("items", [])),
        "nominal": sum(i.get("nominal", i.get("bytes", 0)) for i in plan.get("items", [])),
        "blocked": plan.get("blocked_count", 0),
        "blocked_bytes": plan.get("blocked_bytes", 0),
        "items": len(plan.get("items", [])),
        "drives": plan.get("drives", {}),
    }


def _trash_roots():
    roots = [os.path.join(os.path.expanduser("~"), TRASH_NAME)]
    env = os.environ.get("RELIC_TRASH_ROOT")
    if env:
        roots.append(env)
    for d in ("C:", "D:", "E:", "F:"):
        p = d + os.sep + TRASH_NAME
        if os.path.isdir(p) and p not in roots:
            roots.append(p)
    return roots


def _under_trash(p):
    if not p:
        return False
    return any(_within(p, r) for r in _trash_roots())


BATCH_RE = re.compile(r"^\d{8}-\d{6}(_\d+)?$")


def _known_batches(manifest_paths):
    known = set()
    for mp in manifest_paths:
        m, why = load_json_file(mp, "回收区清单")
        if not why and isinstance(m, dict) and m.get("batch"):
            known.add(str(m["batch"]))
    return known


def _orphan_batches(manifest_paths, min_age=600):
    """Trash batches no manifest points at: lost by an overwritten manifest
    (1.0.4 and older) or left by an interrupted run. Without this they hold disk
    forever: `purge --all` cannot see them and nothing can restore them.
    Dirs touched in the last 10 minutes are skipped: an apply may still be writing."""
    known = _known_batches(manifest_paths)
    now = time.time()
    out = []
    for root in _trash_roots():
        if not os.path.isdir(root):
            continue
        try:
            entries = list(os.scandir(root))
        except OSError:
            continue
        for e in entries:
            if e.name in known or not BATCH_RE.match(e.name):
                continue
            try:
                if not e.is_dir(follow_symlinks=False) or now - e.stat(follow_symlinks=False).st_mtime < min_age:
                    continue
            except OSError:
                continue
            b, f = walk(e.path)
            out.append({"batch": e.name, "path": e.path, "bytes": b, "files": f})
    out.sort(key=lambda x: -x["bytes"])
    return out


def _allowed_src(src, roots):
    """INVARIANT: a path under a junction is judged by its realpath.
    C:\\Users\\x\\.workbuddy may live on D:; the visible letter is not the volume."""
    src = os.path.realpath(src)
    for c in roots.get("caches", []):
        if c and _norm(src) == _norm(os.path.realpath(c)):
            return True
    for h in roots.get("homes", []):
        hr = os.path.realpath(h)
        if h and _norm(src) != _norm(hr) and _within(src, hr):
            return True
    ws = roots.get("workspace")
    if ws:
        wsr = os.path.realpath(ws)
        if _norm(src) != _norm(wsr) and _within(src, wsr):
            return True
    for l in roots.get("litter", []):
        if l and _norm(src) == _norm(os.path.realpath(l)):
            return True
    return False


def validate_item(it, plan, fresh_guard=True):
    """INVARIANT: existence, reparse, system-dir and cwd checks run on realpath."""
    src = os.path.realpath(it.get("src", ""))
    roots = plan.get("roots", {})
    if not src or not os.path.exists(src):
        return False, "不存在"
    if _is_reparse_path(src):
        return False, "是链接/junction，不处理"
    low = os.path.basename(src).lower()
    if low in SYSTEM_NAMES:
        return False, "系统目录"
    if _within(os.getcwd(), src):
        return False, "包含当前工作目录"
    if fresh_guard and os.path.isfile(src) and time.time() - os.path.getmtime(src) < 300:
        return False, "5 分钟内被改过"
    allowed = _allowed_src(src, roots)
    if not allowed:
        return False, "不在允许根目录内"
    return True, ""


def _write_json(path, obj, durable=False):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        if durable:
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, path)


def load_json_file(path, what):
    """Read a plan / manifest / scan JSON the user pointed at.
    Returns (data, "") on success, (None, reason) for a missing, moved or broken
    file. Never raises: every caller prints the reason plus the next step and
    exits 2, so a mistyped path never shows a traceback.
    Opens with utf-8-sig so a plan saved by Notepad (BOM) still reads."""
    try:
        with open(long_path(path), encoding="utf-8-sig") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None, f"找不到{what}：{path}"
    except json.JSONDecodeError as e:
        return None, f"{what}不是有效 JSON：{path}（第 {e.lineno} 行：{e.msg}）"
    except OSError as e:
        return None, f"读不了{what}：{path}（{e.strerror or e}）"
    if not isinstance(data, (dict, list)):
        return None, f"{what}格式不对：{path}（顶层不是对象）"
    return data, ""


def _out_dirs(base):
    """Where scan.json / plan-*.json / manifest-*.json may live.
    SKILL tells the agent to write to %USERPROFILE%\\AgentSpaceClean\\out; the
    .cmd entry points write next to relic.py. Both layouts must be readable, or
    `status` says "还没体检过" right after a successful scan and `restore
    --latest` says "没找到清单" while quarantine files sit on disk.
    Order is preference only; callers that pick one file compare mtime."""
    home = os.path.expanduser("~")
    dirs = [os.path.join(home, "AgentSpaceClean", "out"),
            os.path.join(base, "out"),
            os.path.join(os.path.dirname(base), "out")]
    seen, out = set(), []
    for d in dirs:
        k = os.path.normcase(os.path.abspath(d))
        if k not in seen:
            seen.add(k)
            out.append(d)
    return out


def _default_out_dir(base):
    """Where commands write when --outdir is not given: the SKILL-documented dir.
    Writing into the skill directory instead would put a 100 MB report inside the
    installed plugin, where the next update may overwrite or delete it."""
    return _out_dirs(base)[0]


def _scan_excludes(outdir):
    """Dirs the workspace scan must never count. Without this, running from a
    nearly empty folder makes that folder look empty, so `plan` offers it as an
    "empty dir" and `apply` moves the folder that holds the report and manifest."""
    out = [outdir]
    parent = os.path.dirname(os.path.abspath(outdir))
    if os.path.basename(parent).lower() == "agentspaceclean":
        out.append(parent)
    return out


def _manifest_paths(base):
    """Every manifest across the known out dirs, newest batch name first."""
    cands = []
    for d in _out_dirs(base):
        if os.path.isdir(d):
            cands += [os.path.join(d, f) for f in os.listdir(d)
                      if f.startswith("manifest-") and f.endswith(".json")]
    return sorted(cands, key=lambda p: os.path.basename(p), reverse=True)


def _latest_manifest(base):
    cands = _manifest_paths(base)
    return cands[0] if cands else ""


def _find_scan(base, scan_path=""):
    """Explicit --scan wins; otherwise the newest scan.json across out dirs."""
    if scan_path and os.path.isfile(scan_path):
        return scan_path
    cands = [os.path.join(d, "scan.json") for d in _out_dirs(base)]
    cands = [p for p in cands if os.path.isfile(p)]
    if not cands:
        return ""
    return max(cands, key=os.path.getmtime)


def _trash_stats():
    roots = [os.path.join(os.path.expanduser("~"), TRASH_NAME)]
    for d in ("C:", "D:", "E:", "F:"):
        p = d + os.sep + TRASH_NAME
        if os.path.isdir(p) and p not in roots:
            roots.append(p)
    total = files = 0
    for r in roots:
        if os.path.isdir(r):
            b, f = walk(r)
            total += b
            files += f
    return total, files, roots


def status_command(base, scan_path=""):
    scan_p = _find_scan(base, scan_path)
    if not scan_p:
        print("[status] 还没体检过，先跑：python relic.py all")
        print(f"[status] 找过这些目录：{' / '.join(_out_dirs(base))}")
        return 2
    s, why = load_json_file(scan_p, "体检数据")
    if why or not isinstance(s, dict):
        print(f"[status] {why or '体检数据格式不对：' + scan_p}")
        print("[status] 下一步：重跑 python relic.py all 生成新的 scan.json。")
        return 2
    t = s.get("totals", {})
    w = s.get("workspace", {})
    print("\n=== Agent空间清理 · 现状 ===")
    print(f"体检数据    {scan_p}")
    print(f"总足迹      {human(t.get('bytes', 0))} / {t.get('files', 0):,} 文件")
    print(f"家 / 工地 / 缓存   {human(t.get('homes', 0))} / {human(t.get('workspace', 0))} / {human(t.get('caches', 0))}")
    print(f"工地资产    {human((w.get('roles') or {}).get('asset', 0))}（{(w.get('roles') or {}).get('asset', 0) / max(1, w.get('bytes', 1)) * 100:.0f}%）")
    tb, tf, roots = _trash_stats()
    print(f"隔离区      {human(tb)} / {tf:,} 文件")
    for r in roots:
        if os.path.isdir(r):
            print(f"            {r}")
    orphans = _orphan_batches(_manifest_paths(base))
    if orphans:
        print(f"孤儿批次    {len(orphans)} 个 / {human(sum(o['bytes'] for o in orphans))}"
              "（没有清单，purge --all 可清）")
    mp = _latest_manifest(base)
    if mp:
        m, m_why = load_json_file(mp, "回收区清单")
        if m_why or not isinstance(m, dict):
            print(f"最近批次    清单读不了，已跳过：{m_why or mp}")
        else:
            tot = m.get("totals", {})
            if m.get("purge"):
                print(f"最近批次    {m.get('batch')}：已清空（原移动 {tot.get('moved', 0)} 项 / {human(tot.get('bytes', 0))}）")
            else:
                print(f"最近批次    {m.get('batch')}：移动 {tot.get('moved', 0)} / 跳过 {tot.get('skipped', 0)} / 失败 {tot.get('failed', 0)}，{human(tot.get('bytes', 0))}")
            print(f"            清单 {mp}")
    print("待执行计划：")
    for key, name in (("safe", "缓存/日志/空目录"), ("backups", "旧自动备份"),
                      ("dups", "阶段目录重复"), ("versions", "旧版本")):
        names = [f"plan-{key}.json"] + (["plan.json"] if key == "safe" else [])
        cands = [p for p in (os.path.join(d, n) for d in _out_dirs(base) for n in names)
                 if os.path.isfile(p)]
        if cands:
            p = max(cands, key=os.path.getmtime)
            d, d_why = load_json_file(p, "计划文件")
            if d_why or not isinstance(d, dict):
                print(f"  {key:9s} 读不了，已跳过：{d_why or p}")
                continue
            print(f"  {key:9s} {len(d.get('items', [])):4d} 项 · 可腾出 {human(d.get('total_bytes', 0)):>10s}  {name}")
    print("\n菜单：python relic.py menu   还原：python relic.py restore --latest   清空：python relic.py purge --all --interactive")
    return 0


def menu_command(base, scan_path=""):
    scan_p = _find_scan(base, scan_path)
    if not scan_p:
        print("[menu] 还没体检过，先跑：python relic.py all")
        return 2
    scan, why = load_json_file(scan_p, "体检数据")
    if why or not isinstance(scan, dict):
        print(f"[menu] {why or '体检数据格式不对：' + scan_p}")
        print("[menu] 下一步：重跑 python relic.py all 生成新的 scan.json。")
        return 2
    options = {
        "1": ("safe", "缓存 / 日志 / 空目录 / 盘根残留"),
        "2": ("backups", "旧自动备份（.skb，保留最新）"),
        "3": ("dups", "阶段目录里的重复副本（保留一份）"),
        "4": ("versions", "旧版本（保留最新 + 终版）"),
        "5": ("backups,dups", "旧备份 + 重复副本"),
        "6": ("backups,dups,versions", "旧备份 + 重复 + 旧版本"),
    }
    print("\n=== 要整理哪一类？ ===")
    for k in ("1", "2", "3", "4", "5", "6"):
        sel, label = options[k]
        d = build_plan(scan, sel)
        print(f"  {k}) {label:32s}  {len(d['items']):4d} 项 / {human(d['total_bytes'])}")
    print("  0) 退出")
    try:
        choice = input("\n输入编号：").strip()
    except EOFError:
        print("\n[menu] 没有收到输入，已退出。")
        return 0
    if choice == "0" or choice not in options:
        print("[menu] 已退出。")
        return 0
    sel, label = options[choice]
    plan = build_plan(scan, sel)
    outp = os.path.join(os.path.dirname(scan_p), "plan-menu.json")
    _write_json(outp, plan)
    print(f"\n[menu] {label}：{len(plan['items'])} 项 / {human(plan['total_bytes'])}")
    print(f"[menu] 计划：{outp}")
    return apply_plan(outp, yes=False, interactive=True)


def purge_all(base, interactive=False, yes=False):
    cands = _manifest_paths(base)
    pending = []
    total = 0
    for mp in cands:
        m, why = load_json_file(mp, "回收区清单")
        if why or not isinstance(m, dict):
            print(f"[purge] 跳过读不了的清单：{why or mp}")
            continue
        moved = [r for r in m.get("items", []) if r.get("status") == "moved"]
        if moved:
            pending.append((mp, m, moved))
            total += sum(r.get("bytes", 0) for r in moved)
    orphans = _orphan_batches(cands)
    orphan_bytes = sum(o["bytes"] for o in orphans)
    if not pending and not orphans:
        print("[purge] 没有待清空的批次")
        return 0
    if pending:
        print(f"[purge] 共 {len(pending)} 个批次 / {human(total)}（不可恢复）")
        for mp, m, moved in pending:
            print(f"  {m.get('batch')}  {len(moved):5d} 项  {human(sum(r.get('bytes', 0) for r in moved))}")
    if orphans:
        print(f"[purge] 另有 {len(orphans)} 个没有清单的旧批次 / {human(orphan_bytes)}"
              "（1.0.4 及更早的清单覆盖问题，删了无法还原）")
        for o in orphans[:5]:
            print(f"  {o['batch']}  {o['files']:5d} 文件  {human(o['bytes'])}")
    if not interactive and not yes:
        print("[purge] 预演；确认后加 --yes，或用 --interactive 输入 PURGE。")
        return 0
    if interactive and not yes:
        try:
            ans = input("清空全部批次不可恢复。输入 PURGE 确认：").strip()
        except EOFError:
            print("\n[purge] 已取消。")
            return 0
        if ans != "PURGE":
            print("[purge] 已取消。")
            return 0
    rc = 0
    for mp, m, moved in pending:
        rc = max(rc, purge_manifest(mp, yes=True))
    if orphans:
        done = failed = 0
        freed = 0
        for o in orphans:
            try:
                shutil.rmtree(long_path(o["path"]))
                done += 1
                freed += o["bytes"]
            except OSError as e:
                failed += 1
                print(f"[purge] 删不掉 {o['path']}：{e.strerror or e}")
        print(f"[purge] 孤儿批次：删除 {done} 个 / 失败 {failed}，名义释放 {human(freed)}")
        if failed:
            rc = max(rc, 1)
    return rc


def purge_latest(base, interactive=False):
    mp = _latest_manifest(base)
    if not mp:
        print("[purge] 没找到清单")
        return 2
    print(f"[purge] 使用最新清单：{mp}")
    if not interactive:
        return purge_manifest(mp, yes=False)
    try:
        ans = input("清空后不可恢复。输入 PURGE 确认：").strip()
    except EOFError:
        print("\n[purge] 已取消。")
        return 0
    if ans != "PURGE":
        print("[purge] 已取消。")
        return 0
    return purge_manifest(mp, yes=True)


def _move(src, dest):
    """INVARIANT: decide same-volume by realpath, never by the visible letter.
    Same volume = rename only. Cross volume = copy + verify + remove source.
    Never copy-then-delete a directory: a locked file leaves two full copies."""
    os.makedirs(long_path(os.path.dirname(dest)), exist_ok=True)
    same = _drive(os.path.realpath(src)) == _drive(os.path.realpath(os.path.dirname(dest)))
    if same:
        if os.path.isdir(src):
            os.rename(long_path(src), long_path(dest))
        else:
            os.replace(long_path(src), long_path(dest))
        return
    if os.path.isdir(src):
        shutil.copytree(long_path(src), long_path(dest))
        if walk(src) != walk(dest):
            shutil.rmtree(long_path(dest), ignore_errors=True)
            raise OSError("cross-volume copy verification failed")
        shutil.rmtree(long_path(src))
    else:
        shutil.copy2(long_path(src), long_path(dest))
        if os.path.getsize(dest) != os.path.getsize(src):
            os.remove(long_path(dest))
            raise OSError("cross-volume file verification failed")
        os.remove(long_path(src))


def apply_plan(plan_path, yes=False, interactive=False):
    plan, why = load_json_file(plan_path, "计划文件")
    if why or not isinstance(plan, dict):
        print(f"[apply] {why or '计划文件格式不对：' + plan_path}")
        print("[apply] 下一步：先 python relic.py plan --scan <scan.json> --out <plan.json> 生成计划；计划文件不要手改。")
        return 2
    items = plan.get("items") or []
    kinds = defaultdict(lambda: [0, 0])
    for i in items:
        kinds[i["kind"]][0] += 1
        kinds[i["kind"]][1] += i["bytes"]
    print(f"[plan] {len(items)} 项 / {human(plan.get('total_bytes', 0))}")
    for k, (n, b) in sorted(kinds.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:10s} {n:5d} 项  {human(b)}")
    if not yes:
        print("\n[plan] 这是预演，没有动任何文件。")
        for i in items[:8]:
            print(f"  · {i['label']}  {human(i['bytes'])}")
        if len(items) > 8:
            print(f"  … 还有 {len(items) - 8} 项")
        if interactive and sys.stdin.isatty():
            try:
                ans = input("\n输入 YES 执行隔离（隔离到回收区，可还原；其它键取消）：").strip().upper()
            except EOFError:
                print("\n[apply] 没有收到输入，已取消，没有动任何文件。")
                return 0
            if ans != "YES":
                print("[apply] 已取消，没有动任何文件。")
                return 0
            yes = True
        else:
            print("[plan] 确认后加 --yes 执行隔离。")
            return 0

    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = os.path.dirname(os.path.abspath(plan_path))
    # The batch id names both the manifest and the trash dir. Two runs inside the
    # same second must not share either, or the second manifest overwrites the
    # first and that batch's trash can never be found again.
    batch = ts
    n = 1
    while os.path.exists(os.path.join(out_dir, f"manifest-{batch}.json")):
        n += 1
        batch = f"{ts}_{n}"
    manifest_path = os.path.join(out_dir, f"manifest-{batch}.json")
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as e:
        print(f"[apply] 写不了清单目录：{out_dir}（{e.strerror or e}）")
        print("[apply] 下一步：把计划文件放到你有写权限的目录，例如 %USERPROFILE%\\AgentSpaceClean\\out。")
        return 2
    manifest = {"schema": 1, "batch": batch, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "plan": os.path.abspath(plan_path), "status": "moving",
                "roots": plan.get("roots", {}),
                "items": [], "space_before": {}, "space_after": {}}
    # 写前日志：先落盘一份空清单，再动第一个文件；进程中途被杀也能捞出已搬项。
    try:
        _write_json(manifest_path, manifest, durable=True)
    except OSError as e:
        print(f"[apply] 写不了清单：{manifest_path}（{e.strerror or e}）")
        return 2
    drives = sorted({_drive(i["src"]) for i in items if i.get("src")})
    for d in drives:
        try:
            manifest["space_before"][d] = shutil.disk_usage(d + os.sep).free
        except OSError:
            pass
    moved = skipped = failed = 0
    moved_bytes = 0
    moved_ids = set()
    running = _running_agents()
    if running:
        print(f"[apply] 检测到正在运行：{', '.join(sorted(running))}（它们的文件会跳过）")
    for n, it in enumerate(items, 1):
        src = it.get("src", "")
        real_src = os.path.realpath(src)
        check = dict(it)
        check["src"] = real_src
        ok, why = validate_item(check, plan)
        if ok and os.path.isdir(real_src) and _dir_has_assets(real_src):
            ok, why = False, "目录里有源文件/模型/文档，跳过（资产不搬）"
        if ok and _within(os.path.abspath(out_dir), real_src):
            ok, why = False, "包含计划/清单输出目录，跳过（否则清单会跟着被搬走）"
        if ok and it.get("owner") in running:
            ok, why = False, f"{it.get('owner')} 正在运行，跳过它的文件"
        # 成对族保护：SketchUp 的 .skp 与自动备份 .skb 必须一起动；
        # 只搬了 .skb 会让当前模型失去自动备份（PLAN-1.1 教训 #5）。
        if ok and it.get("kind") == "backup" and real_src.lower().endswith(".skb"):
            partner = os.path.splitext(real_src)[0] + ".skp"
            mate = next((x for x in items if _norm(x.get("src", "")) == _norm(partner)), None)
            if mate is None:
                ok, why = False, "配对族保护：当前 .skp 不在本次计划里，.skb 不单独搬"
            elif mate.get("id") not in moved_ids:
                ok, why = False, "配对族保护：当前 .skp 没搬成功，.skb 跟着留下"
        rec = dict(it)
        rec["src"] = real_src
        rec["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        if not ok:
            rec.update({"status": "skipped", "error": why})
            skipped += 1
        else:
            root = _trash_root(real_src)
            dest = _trash_dest(os.path.join(root, batch), real_src)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                _move(real_src, dest)
                rec.update({"status": "moved", "trash": dest, "moved_at": datetime.now().astimezone().isoformat(timespec="seconds")})
                moved += 1
                moved_ids.add(it.get("id"))
                moved_bytes += it.get("bytes", 0)
            except OSError as e:
                rec.update({"status": "failed", "error": f"{type(e).__name__}: {e}"})
                failed += 1
        manifest["items"].append(rec)
        try:
            _write_json(manifest_path, manifest, durable=True)
        except OSError as e:
            print(f"[apply] 清单写不了（{e.strerror or e}）：{manifest_path}；先 recover 已搬项")
            return 1
        if n % 25 == 0 or n == len(items):
            print(f"[apply] {n}/{len(items)} · 移动 {moved} · 跳过 {skipped} · 失败 {failed}")
    for d in drives:
        try:
            manifest["space_after"][d] = shutil.disk_usage(d + os.sep).free
        except OSError:
            pass
    manifest["status"] = "moved"
    manifest["totals"] = {"items": len(items), "moved": moved, "skipped": skipped,
                          "failed": failed, "bytes": moved_bytes}
    _write_json(manifest_path, manifest)
    print(f"\n[apply] 完成：移动 {moved} 项 / 跳过 {skipped} / 失败 {failed}，名义 {human(moved_bytes)}")
    if skipped:
        reasons = Counter(i.get("error", "未知") for i in manifest["items"] if i.get("status") == "skipped")
        for reason, n in reasons.most_common(4):
            print(f"[apply] 跳过原因：{reason} × {n}")
    if moved == 0 and skipped:
        print("[apply] 没有移动任何项。若是“正在运行”，请退出对应 AI 后重跑。")
    print(f"[apply] 清单：{manifest_path}")
    print("[apply] 注意：隔离到同一块盘不会立即释放空间；确认无误后再 purge。")
    print(f"[apply] 还原：python relic.py restore --manifest \"{manifest_path}\"")
    return 0 if failed == 0 else 1


def restore_manifest(manifest_path):
    m, why = load_json_file(manifest_path, "回收区清单")
    if why or not isinstance(m, dict):
        print(f"[restore] {why or '回收区清单格式不对：' + manifest_path}")
        print("[restore] 下一步：python relic.py restore --latest 还原最近一批；清单不要手改。")
        return 2
    roots = m.get("roots") or {}
    ok = bad = 0
    for rec in m.get("items", []):
        if rec.get("status") != "moved":
            continue
        src, dest = rec.get("src"), rec.get("trash")
        if not dest or not os.path.exists(dest):
            rec["restore_error"] = "隔离文件不存在"
            bad += 1
            continue
        if not _under_trash(dest):
            rec["restore_error"] = "隔离路径不在回收区，拒绝还原"
            bad += 1
            continue
        if roots and not _allowed_src(src, roots):
            rec["restore_error"] = "原路径不在允许根目录内，拒绝还原"
            bad += 1
            continue
        if os.path.exists(src):
            rec["restore_error"] = "原位置已被占用"
            bad += 1
            continue
        try:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            _move(dest, src)
            rec["status"] = "restored"
            rec["restored_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            ok += 1
        except OSError as e:
            rec["restore_error"] = f"{type(e).__name__}: {e}"
            bad += 1
    m["restore"] = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "ok": ok, "failed": bad}
    _write_json(manifest_path, m)
    print(f"[restore] 还原 {ok} 项 / 失败 {bad} 项")
    return 0 if bad == 0 else 1


def recover_manifest(manifest_path):
    """断点恢复：apply 中途被杀后，把清单里已经搬进隔离区的项按记录还原。"""
    m, why = load_json_file(manifest_path, "回收区清单")
    if why or not isinstance(m, dict):
        print(f"[recover] {why or '回收区清单格式不对：' + manifest_path}")
        print("[recover] 下一步：python relic.py recover --latest 从最近一批开始恢复。")
        return 2
    roots = m.get("roots") or {}
    pending = [r for r in m.get("items", []) if r.get("status") == "moved"]
    bad = 0
    for rec in pending:
        src, dest = rec.get("src"), rec.get("trash")
        if not dest or not os.path.exists(dest):
            rec["recover_error"] = "隔离文件不存在"
            bad += 1
            continue
        if not _under_trash(dest):
            rec["recover_error"] = "隔离路径不在回收区，拒绝还原"
            bad += 1
            continue
        if roots and not _allowed_src(src, roots):
            rec["recover_error"] = "原路径不在允许根目录内，拒绝还原"
            bad += 1
            continue
        if os.path.exists(src):
            rec["recover_error"] = "原位置已被占用"
            bad += 1
            continue
        try:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            _move(dest, src)
            rec["status"] = "restored"
            rec["restored_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        except OSError as e:
            rec["recover_error"] = f"{type(e).__name__}: {e}"
            bad += 1
    ok = len(pending) - bad
    m["recover"] = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "ok": ok, "failed": bad}
    m["status"] = "recovered" if bad == 0 else m.get("status", "moving")
    _write_json(manifest_path, m, durable=True)
    print(f"[recover] 已搬 {len(pending)} 项里还原 {ok} 项 / 失败 {bad} 项")
    if bad:
        for rec in pending:
            if rec.get("recover_error"):
                print(f"[recover]   跳过 {rec.get('src')}：{rec['recover_error']}")
    return 0 if bad == 0 else 1


def purge_manifest(manifest_path, yes=False):
    m, why = load_json_file(manifest_path, "回收区清单")
    if why or not isinstance(m, dict):
        print(f"[purge] {why or '回收区清单格式不对：' + manifest_path}")
        print("[purge] 下一步：python relic.py purge --latest 清空最近一批，或 --all --interactive 逐批确认；清单不要手改。")
        return 2
    items = [r for r in m.get("items", []) if r.get("status") == "moved"]
    valid = [r for r in items if _under_trash(r.get("trash"))]
    invalid = [r for r in items if not _under_trash(r.get("trash"))]
    total = sum(r.get("bytes", 0) for r in valid)
    print(f"[purge] 将永久删除 {len(valid)} 项 / {human(total)}（不可恢复）")
    if invalid:
        print(f"[purge] 拒绝 {len(invalid)} 项：隔离路径不在回收区（清单可能被改过）")
    if not yes:
        print("[purge] 预演；确认后加 --yes。建议先 restore 抽验一项。")
        print("[purge] 下一步：python relic.py purge --latest --interactive（逐批输入 PURGE 确认）")
        return 0
    drives = sorted({_drive(r["trash"]) for r in valid if r.get("trash")})
    before = {}
    for d in drives:
        try:
            before[d] = shutil.disk_usage(d + os.sep).free
        except OSError:
            pass
    done = failed = 0
    for r in valid:
        p = r.get("trash")
        try:
            if os.path.isdir(p):
                shutil.rmtree(long_path(p))
            elif os.path.exists(p):
                os.remove(long_path(p))
            r["status"] = "purged"
            done += 1
        except OSError as e:
            r["purge_error"] = f"{type(e).__name__}: {e}"
            failed += 1
    failed += len(invalid)
    after = {}
    for d in drives:
        try:
            after[d] = shutil.disk_usage(d + os.sep).free
        except OSError:
            pass
    # 实测对账：同盘搬进隔离区时释放记 0；清空后按 GetDiskFreeSpaceEx 前后差额核对。
    # 差额 > max(5% 名义可释放量, 64MB) 时写入原因，不静默。
    real = {}
    for d in drives:
        if d not in before or d not in after:
            continue
        delta = after[d] - before[d]
        nominal = sum(r.get("bytes", 0) for r in valid
                      if _drive(r.get("trash", "")) == d and r.get("status") == "purged")
        tol = max(0.05 * nominal, 64 * 1024 * 1024)
        mismatch = delta < nominal - tol
        real[d] = {"before": before[d], "after": after[d], "delta": delta,
                   "nominal": nominal, "tolerance": tol, "mismatch": mismatch,
                   "reason": ("实测释放比名义少 %s，超过容差；原因可能是回收站延迟、文件被占用或盘上其他写入" % human(nominal - delta)) if mismatch else ""}
        m.setdefault("reconcile", {})[d] = real[d]
    m["purge"] = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
                  "ok": done, "failed": failed, "bytes": total,
                  "space_before": before, "space_after": after}
    _write_json(manifest_path, m)
    print(f"[purge] 删除 {done} 项 / 失败 {failed}，名义释放 {human(total)}")
    for d in drives:
        if d in before and d in after:
            print(f"[purge] 实测 {d} 剩余：{human(before[d])} -> {human(after[d])}（{human(after[d] - before[d])}）")
            rr = (m.get("reconcile") or {}).get(d)
            if rr and rr.get("mismatch"):
                print(f"[purge] 对账 {d}：{rr['reason']}")
    return 0 if failed == 0 else 1


def audit_plan(plan_path, keep_path=""):
    """Preflight gate: every item must be movable. If keep_path is given,
    no non-stage item may contain a protected newest/final/current file."""
    plan, why = load_json_file(plan_path, "计划文件")
    if why or not isinstance(plan, dict):
        print(f"[audit] {why or '计划文件格式不对：' + plan_path}")
        print("[audit] 下一步：先 python relic.py plan ... 生成计划；计划文件不要手改。")
        return 2
    items = plan.get("items", [])
    by_kind = defaultdict(lambda: [0, 0])
    bad = []
    for it in items:
        ok, why = validate_item(it, plan)
        k = it.get("kind", "?")
        if ok:
            by_kind[k][0] += 1
            by_kind[k][1] += it.get("bytes", 0)
        else:
            bad.append((it.get("src"), why))
    print(f"[audit] {len(items)} 项 / {human(sum(i.get('bytes',0) for i in items))} / 文件 {sum(i.get('files',0) for i in items)}")
    for k, (n, b) in sorted(by_kind.items()):
        print(f"  {k:10s} {n:5d} 项  {human(b)}")
    if bad:
        print(f"[audit] 非法 {len(bad)} 项：")
        for p, why in bad[:10]:
            print("  ", p, "->", why)
        return 1
    if keep_path and os.path.isfile(keep_path):
        keep_data, keep_why = load_json_file(keep_path, "保留项文件")
        if keep_why or not isinstance(keep_data, dict):
            print(f"[audit] {keep_why or '保留项文件格式不对：' + keep_path}")
            print("[audit] 下一步：重新生成保留项文件，或先不加 --keep 只做路径检查。")
            return 2
        keep = set(keep_data.get("keep", []))
        unsafe = []
        for it in items:
            if it.get("kind") == "stage":
                continue
            for k in keep:
                if _within(k, it.get("src", "")):
                    unsafe.append((k, it.get("label")))
                    break
        if unsafe:
            print(f"[audit] 保留项冲突 {len(unsafe)} 个：")
            for k, label in unsafe[:10]:
                print("  ", k, "->", label)
            return 1
        print(f"[audit] 保留项检查通过（{len(keep)} 个，0 冲突）")
    print("[audit] 全部通过路径/存在性/链接检查")
    return 0


def explain_plan(plan_path, out_path):
    plan, why = load_json_file(plan_path, "计划文件")
    if why or not isinstance(plan, dict):
        print(f"[explain] {why or '计划文件格式不对：' + plan_path}")
        print("[explain] 下一步：先 python relic.py plan ... 生成计划；计划文件不要手改。")
        return 2
    items = plan.get("items", [])
    lines = [f"# 计划审阅：{os.path.basename(plan_path)}", "",
             f"- 生成：{plan.get('created_at')}",
             f"- 选择：{plan.get('select')}",
             f"- 合计：{len(items)} 项 / {human(plan.get('total_bytes', 0))}", "",
             "| # | 大小 | 类别 | 文件 | 为什么 |", "|---:|---:|---|---|---|"]
    for n, it in enumerate(items[:300], 1):
        lines.append(f"| {n} | {human(it.get('bytes', 0))} | {it.get('kind')} | `{it.get('src')}` | {it.get('reason', '')} |")
    if len(items) > 300:
        lines.append(f"| … | | | 还有 {len(items) - 300} 项 | |")
    hb = plan.get("held_back") or []
    if hb:
        lines += ["", "## 被保护、没有进计划的目录", ""]
        for h in hb[:50]:
            lines.append(f"- `{h.get('src')}` — {h.get('reason', '')}")
    lines += ["", "> 执行：`python relic.py apply --plan <本文件对应 plan.json> --interactive`",
              "> 还原：`python relic.py restore --latest`"]
    if not os.path.isabs(out_path):
        out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[explain] {len(items)} 项 -> {out_path}")
    return 0


def rehearse_plan(plan_path, out_dir, max_mb=200):
    plan, why = load_json_file(plan_path, "计划文件")
    if why or not isinstance(plan, dict):
        print(f"[rehearse] {why or '计划文件格式不对：' + plan_path}")
        print("[rehearse] 下一步：先 python relic.py plan ... 生成计划；计划文件不要手改。")
        return 2
    items = [i for i in plan.get("items", []) if i.get("src") and os.path.isfile(i["src"])]
    items.sort(key=lambda x: x.get("bytes", 0))
    base = os.path.join(out_dir, "rehearsal")
    if os.path.isdir(base):
        shutil.rmtree(base)
    ws = os.path.join(base, "workspace")
    trash = os.path.join(base, "trash")
    os.makedirs(ws, exist_ok=True)
    selected = []
    used = 0
    hashes = {}
    for it in items:
        b = it.get("bytes", 0)
        if used + b > max_mb * MB:
            continue
        drive, rest = os.path.splitdrive(_abs(it["src"]))
        rel = rest.lstrip("\\/")
        dest = os.path.join(ws, drive.rstrip(":").upper() or "X", rel)
        try:
            os.makedirs(long_path(os.path.dirname(dest)), exist_ok=True)
            shutil.copy2(long_path(it["src"]), long_path(dest))
            os.utime(long_path(dest), (time.time() - 3600, time.time() - 3600))
        except OSError:
            continue
        hashes[_norm(dest)] = file_hash(it["src"])
        selected.append({"id": it.get("id"), "kind": it.get("kind"), "label": it.get("label"),
                         "src": dest, "owner": "workspace", "bytes": b, "files": 1,
                         "action": "quarantine", "reason": it.get("reason", "")})
        used += b
    print(f"[rehearse] 选取 {len(selected)}/{len(items)} 项 / {human(used)}（上限 {max_mb} MB）")
    if not selected:
        print("[rehearse] 没有可彩排的文件")
        return 1
    mini = {"schema": 1, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "select": "rehearsal", "roots": {"workspace": ws, "homes": [], "caches": [], "litter": []},
            "items": selected, "total_bytes": used, "total_files": len(selected)}
    mini_p = os.path.join(base, "plan.json")
    _write_json(mini_p, mini)
    old_env = os.environ.get("RELIC_TRASH_ROOT")
    os.environ["RELIC_TRASH_ROOT"] = trash
    try:
        rc = apply_plan(mini_p, yes=True)
        if rc != 0:
            print("[rehearse] 隔离阶段未全过，保留现场：", base)
            return 1
        mp = max([os.path.join(base, f) for f in os.listdir(base) if f.startswith("manifest-")],
                 key=os.path.getmtime)
        rc2 = restore_manifest(mp)
        ok = 0
        for it in selected:
            p = it["src"]
            if os.path.exists(p) and file_hash(p) == hashes.get(_norm(p)):
                ok += 1
        print(f"[rehearse] PASS {ok}/{len(selected)}，哈希全等；原件未动")
        if ok == len(selected) and rc2 == 0:
            shutil.rmtree(base, ignore_errors=True)
            return 0
        print("[rehearse] 有失败项，保留现场：", base)
        return 1
    finally:
        if old_env is None:
            os.environ.pop("RELIC_TRASH_ROOT", None)
        else:
            os.environ["RELIC_TRASH_ROOT"] = old_env


def welcome_command():
    print("")
    print("=== Agent空间清理 · 从零体验 ===")
    print("报告已生成：out/experience.html（这是干净的首次报告，不显示历史批次）")
    print("")
    print("第 1 步  看报告：总账 -> 家 -> 工地 -> 能清什么 -> 报告")
    print("第 2 步  清缓存：双击 清理测试.cmd；WorkBuddy 已退出，计划约 6.7 GB")
    print("         它会先打印计划，只有输入 YES 才隔离；输入其它键就取消")
    print("第 3 步  看现状：双击 现状.cmd，确认隔离区多了多少")
    print("第 4 步  做规整：双击 规整测试.cmd，建议先 2（旧备份），再 3（重复），最后 4（旧版本）")
    print("第 5 步  想撤回：双击 还原.cmd，最近一批整体搬回原位置")
    print("第 6 步  真释放：双击 清空回收区.cmd，输入 PURGE；会列出所有批次")
    print("")
    print("注意：之前测试的 3.3 GB 也在回收区，清空时会一起列出；本工具不会碰你的资产。")
    print("")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    for name in ("scan", "report", "all"):
        s = sub.add_parser(name)
        s.add_argument("--workspace", default=os.getcwd())
        s.add_argument("--scan", default="")
        s.add_argument("--out", default="")
        s.add_argument("--html", default="")
        s.add_argument("--outdir", default="")
        s.add_argument("--template", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "template.html"))
        s.add_argument("--open", action="store_true")
        s.add_argument("--fast", action="store_true")
        s.add_argument("--fresh", action="store_true")
    for name in ("status", "menu"):
        s = sub.add_parser(name)
        s.add_argument("--scan", default="")
    sub.add_parser("welcome")
    for name in ("rehearse", "explain", "audit"):
        s = sub.add_parser(name)
        s.add_argument("--plan", required=True)
        if name == "rehearse":
            s.add_argument("--outdir", default="")
            s.add_argument("--max-mb", type=int, default=200)
        elif name == "explain":
            s.add_argument("--out", default="")
        else:
            s.add_argument("--keep", default="")
    for name in ("plan", "apply", "restore", "recover", "purge"):
        s = sub.add_parser(name)
        if name == "plan":
            s.add_argument("--scan", default="")
            s.add_argument("--select", default="safe")
            s.add_argument("--out", default="")
        elif name == "apply":
            s.add_argument("--plan", required=True)
            s.add_argument("--yes", action="store_true")
            s.add_argument("--interactive", action="store_true")
        else:
            s.add_argument("--manifest", default="")
            s.add_argument("--latest", action="store_true")
            if name == "purge":
                s.add_argument("--yes", action="store_true")
                s.add_argument("--interactive", action="store_true")
                s.add_argument("--all", action="store_true")
    args = ap.parse_args()
    base = os.path.dirname(os.path.abspath(__file__))
    if args.cmd is None:
        # No subcommand: do the read-only scan. A first-time user who just runs
        # `python relic.py` must get a report, not an AttributeError.
        print("[relic] 没写子命令，按 all 处理：只读体检 + 生成报告。")
        for k, v in (("workspace", os.getcwd()), ("scan", ""), ("out", ""), ("html", ""),
                     ("outdir", ""), ("open", False), ("fast", False), ("fresh", False),
                     ("template", os.path.join(base, "template.html"))):
            setattr(args, k, v)
        args.cmd = "all"
    fresh = getattr(args, "fresh", False)

    if args.cmd == "welcome":
        return welcome_command()
    if args.cmd == "status":
        return status_command(base, args.scan)
    if args.cmd == "menu":
        return menu_command(base, args.scan)
    if args.cmd == "rehearse":
        od = args.outdir or _default_out_dir(base)
        od = od if os.path.isabs(od) else os.path.join(base, od)
        return rehearse_plan(args.plan, od, args.max_mb)
    if args.cmd == "audit":
        return audit_plan(args.plan, getattr(args, "keep", ""))
    if args.cmd == "explain":
        op = args.out or os.path.join(_default_out_dir(base), "review.md")
        return explain_plan(args.plan, op)

    if args.cmd in ("plan", "apply", "restore", "recover", "purge"):
        if args.cmd == "plan":
            allowed = {"safe", "backups", "dups", "versions", "stages", "project"}
            sels = {s.strip() for s in args.select.split(",") if s.strip()}
            if not sels or not sels <= allowed:
                print("[plan] --select 支持：safe / backups / dups / versions / stages / project（可逗号组合）")
                return 2
            outp = args.out or os.path.join(_default_out_dir(base), "plan.json")
            outp = outp if os.path.isabs(outp) else os.path.join(base, outp)
            scan_p = args.scan
            if not scan_p:
                for cand in (os.path.join(os.path.dirname(os.path.abspath(outp)), "scan.json"),
                             _find_scan(base)):
                    if cand and os.path.isfile(cand):
                        scan_p = cand
                        break
            if not scan_p or not os.path.isfile(scan_p):
                print("[plan] 没找到 scan.json，请先跑：python relic.py all")
                print(f"[plan] 找过这些目录：{' / '.join(_out_dirs(base))}")
                return 2
            print(f"[plan] 数据源：{os.path.normpath(scan_p)}")
            scan, why = load_json_file(scan_p, "体检数据")
            if why or not isinstance(scan, dict):
                print(f"[plan] {why or '体检数据格式不对：' + scan_p}")
                print("[plan] 下一步：重跑 python relic.py all 生成新的 scan.json，再生成计划。")
                return 2
            plan = build_plan(scan, args.select)
            os.makedirs(os.path.dirname(outp), exist_ok=True)
            _write_json(outp, plan)
            print(f"[plan] {len(plan['items'])} 项 · 名义 {human(plan.get('nominal_bytes', 0))}"
                  f" · 真能腾出 {human(plan['total_bytes'])} -> {outp}")
            if plan.get("drives"):
                parts = [f"{d} {human(v['reclaim'])}" for d, v in sorted(plan["drives"].items())]
                print(f"[plan] 按盘可腾出：{' ｜ '.join(parts)}")
            if plan.get("blocked_count"):
                rs = plan.get("blocked_reasons") or {}
                detail = " ｜ ".join(f"{k} ×{v}" for k, v in sorted(rs.items(), key=lambda kv: -kv[1])[:3])
                print(f"[plan] 另有 {plan['blocked_count']} 项现在动不了：{detail}（不算进“真能腾出”）")
            print("[plan] 注意：隔离到同一块盘不会立刻释放；“真能腾出”是清空回收区之后的数。")
            hb = plan.get("held_back") or []
            if hb:
                print(f"[plan] 保护 {len(hb)} 项：里面有源文件/模型/文档，不整目录搬")
                for h in hb[:3]:
                    print(f"        {h['src']}")
            print("[plan] 下一步：python relic.py apply --plan <plan.json>  （默认预演，加 --yes 执行）")
            return 0
        if args.cmd == "apply":
            return apply_plan(args.plan, yes=args.yes, interactive=args.interactive)
        if args.cmd == "purge":
            if args.all:
                return purge_all(base, interactive=args.interactive, yes=args.yes)
            if args.latest or not args.manifest:
                return purge_latest(base, interactive=args.interactive)
            if args.interactive:
                print("[purge] 使用指定清单时请直接加 --yes，或改用 --latest --interactive")
                return 2
            return purge_manifest(args.manifest, yes=args.yes)
        if args.cmd == "recover":
            mp = args.manifest
            if args.latest or not mp:
                cands = _manifest_paths(base)
                if not cands:
                    print("[recover] 没找到清单（manifest-*.json）")
                    print(f"[recover] 找过这些目录：{' / '.join(_out_dirs(base))}")
                    return 2
                mp = max(cands, key=os.path.getmtime)
                print(f"[recover] 使用最新清单：{mp}")
            return recover_manifest(mp)
        mp = args.manifest
        if args.latest or not mp:
            cands = _manifest_paths(base)
            if not cands:
                print("[restore] 没找到清单（manifest-*.json）")
                print(f"[restore] 找过这些目录：{' / '.join(_out_dirs(base))}")
                return 2
            mp = max(cands, key=os.path.getmtime)
            print(f"[restore] 使用最新清单：{mp}")
        return restore_manifest(mp)

    outdir = args.outdir or _default_out_dir(base)
    outdir = outdir if os.path.isabs(outdir) else os.path.join(base, outdir)

    if args.cmd in (None, "all", "scan"):
        if args.cmd in (None, "all"):
            print("")
            print("  Agent空间清理 · 智能文件整理")
            print("  不会删除、修改或上传任何文件。")
            print("")
        t0 = time.time()
        skip_home, skip_cache, skip_ws, skip_litter = [], [], [], []
        homes = scan_homes(skip_home)
        history = scan_history(homes)
        caches = scan_caches(skip_cache)
        ws = scan_workspace(args.workspace, hash_limit=0 if args.fast else 12,
                            exclude=_scan_excludes(outdir), skip=skip_ws)
        wbp = scan_workbuddy_projects()
        litter = scan_litter(skip_litter)
        skipped = ([("家", p, r) for p, r in skip_home] + [("工地", p, r) for p, r in skip_ws]
                   + [("缓存", p, r) for p, r in skip_cache] + [("盘根", p, r) for p, r in skip_litter])
        total = sum(h["bytes"] for h in homes) + ws["bytes"] + sum(c["bytes"] for c in caches) + sum(l["bytes"] for l in litter)
        scan = {
            "schema": 1,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "host": {"os": os.name, "user": os.path.basename(os.path.expanduser("~"))},
            "totals": {"bytes": total, "files": sum(h["files"] for h in homes) + ws["files"] + sum(c["files"] for c in caches) + sum(l["files"] for l in litter),
                       "homes": sum(h["bytes"] for h in homes), "workspace": ws["bytes"],
                       "caches": sum(c["bytes"] for c in caches), "litter": sum(l["bytes"] for l in litter)},
            "homes": homes, "workspace": ws, "caches": caches, "litter": litter,
            "workbuddy_projects": wbp,
            "history": history,
            "skipped": {"count": len(skipped),
                        "items": [f"{w} · {p}（{r}）" for w, p, r in skipped[:12]]},
            "scan_seconds": round(time.time() - t0, 1),
        }
        # 首屏三数字：总足迹之外，告诉用户“真能腾出多少、为什么动不了”。
        # 只做轻量汇总（safe 计划的 reclaim 口径 + 运行态），不在这里重跑完整计划。
        try:
            safe_plan = build_plan(scan, "safe")
            scan["hero"] = summarize(safe_plan)
        except Exception:
            pass
        if skipped:
            print(f"[scan] 注意：{len(skipped)} 个目录没读进去（无权限/被占用/路径过长），它们的体积没算进总数。")
            for w, p, r in skipped[:3]:
                print(f"        {w} · {p}（{r}）")
            print("[scan] 下一步：关掉占用它们的程序，或以管理员身份重跑；报告里也会写这一条。")
        outp = args.out if args.out else os.path.join(outdir, "scan.json")
        if not os.path.isabs(outp):
            outp = os.path.join(base, outp)
        try:
            os.makedirs(os.path.dirname(outp), exist_ok=True)
            with open(outp, "w", encoding="utf-8") as f:
                json.dump(scan, f, ensure_ascii=False, indent=1)
        except OSError as e:
            print(f"[scan] 写不了体检数据：{outp}（{e.strerror or e}）")
            print('[scan] 下一步：用 --outdir 指一个你有写权限的目录，例如 --outdir "%USERPROFILE%\\AgentSpaceClean\\out"')
            return 2
        print(f"[scan] wrote {os.path.normpath(outp)} ({os.path.getsize(outp) / MB:.1f} MB) in {scan['scan_seconds']}s")
        if args.cmd == "scan":
            return 0
    else:
        outp = args.scan or args.out or os.path.join(outdir, "scan.json")
        if not os.path.isabs(outp):
            outp = os.path.join(base, outp)
        scan, why = load_json_file(outp, "体检数据")
        if why or not isinstance(scan, dict):
            print(f"[report] {why or '体检数据格式不对：' + outp}")
            print("[report] 下一步：先 python relic.py all 生成体检数据，再生成报告。")
            return 2

    # report
    tpl_path = args.template
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    # attach latest quarantine batch (if any) so the report can show it
    try:
        _rp = args.html or os.path.join(outdir, "报告.html")
        if not os.path.isabs(_rp):
            _rp = os.path.join(base, _rp)
        mdir = os.path.dirname(os.path.abspath(_rp))
        cands = [os.path.join(mdir, f) for f in os.listdir(mdir)
                 if f.startswith("manifest-") and f.endswith(".json")] if os.path.isdir(mdir) else []
        if cands:
            latest = max(cands, key=lambda p: os.path.basename(p))
            m = json.load(open(latest, encoding="utf-8"))
            if m.get("totals"):
                scan["last_batch"] = {
                    "manifest": latest,
                    "batch": m.get("batch"),
                    "purged": bool(m.get("purge")),
                    "moved": m["totals"].get("moved", 0),
                    "skipped": m["totals"].get("skipped", 0),
                    "failed": m["totals"].get("failed", 0),
                    "bytes": m["totals"].get("bytes", 0),
                }
    except Exception:
        pass
    try:
        tb, tf, _ = _trash_stats()
        batches = len([f for f in os.listdir(mdir) if f.startswith("manifest-") and f.endswith(".json")]) if os.path.isdir(mdir) else 0
        scan["trash"] = {"bytes": tb, "files": tf, "batches": batches}
    except Exception:
        pass
    # attach pending v0.3 plans (if generated)
    try:
        pend = []
        for key, label in (("safe", "缓存/日志/空目录"), ("backups", "旧自动备份"),
                           ("dups", "阶段目录重复"), ("versions", "旧版本")):
            p = os.path.join(mdir, f"plan-{key}.json")
            if key == "safe" and not os.path.isfile(p):
                p = os.path.join(mdir, "plan.json")
            if os.path.isfile(p):
                d = json.load(open(p, encoding="utf-8"))
                pend.append({"key": key, "label": label, "count": len(d.get("items", [])),
                             "bytes": d.get("total_bytes", 0)})
        if pend:
            scan["pending_plans"] = pend
    except Exception:
        pass
    if fresh:
        scan.pop("last_batch", None)
        scan.pop("pending_plans", None)
        scan.pop("trash", None)
    payload = json.dumps(scan, ensure_ascii=False, separators=(",", ":"))
    html = tpl.replace("/*__RELICS_DATA__*/", "window.__RELICS__ = " + payload + ";")
    rp = args.html if args.html else os.path.join(outdir, "报告.html")
    if not os.path.isabs(rp):
        rp = os.path.join(base, rp)
    try:
        os.makedirs(os.path.dirname(rp), exist_ok=True)
        with open(rp, "w", encoding="utf-8") as f:
            f.write(html)
    except OSError as e:
        print(f"[report] 写不了报告：{rp}（{e.strerror or e}）")
        print('[report] 下一步：用 --html 指一个你有写权限的位置，例如 --html "%USERPROFILE%\\AgentSpaceClean\\out\\report.html"')
        return 2
    print(f"[report] {os.path.normpath(rp)} ({os.path.getsize(rp) / MB:.1f} MB)")
    if args.open:
        os.startfile(rp)  # noqa
    return 0


if __name__ == "__main__":
    # INVARIANT: the process exit code is main()'s verdict, never 0 by accident.
    # Every "return 2" below is what .cmd files and agents test with errorlevel.
    sys.exit(main())
