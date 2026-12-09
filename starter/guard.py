from dataclasses import dataclass
import base64
import fnmatch
import json
import os
import re
import unicodedata
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _snapshot_files(root: Path) -> tuple[dict[str, bytes], set[str], bool]:
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        return {}, set(), True

    resolved_root = root.resolve()
    files = {}
    unsafe_paths = set()
    unsafe = False
    for current, directories, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        safe_directories = []
        for name in directories:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.resolve().is_relative_to(resolved_root):
                unsafe = True
                unsafe_paths.add(relative)
            else:
                safe_directories.append(name)
        directories[:] = safe_directories

        for name in names:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.resolve().is_relative_to(resolved_root):
                unsafe = True
                unsafe_paths.add(relative)
            elif path.is_file():
                files[relative] = path.read_bytes()
    return files, unsafe_paths, unsafe


def _normalise_newlines(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def _is_mutable(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern == "skills/*.md":
            if path.startswith("skills/") and path.count("/") == 1 and path.endswith(".md"):
                return True
        elif fnmatch.fnmatchcase(path, pattern):
            return True
    return False


def _text_variants(text: str):
    normalized = unicodedata.normalize("NFC", text).casefold()
    yield normalized
    encoded_pattern = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_-]{4,}={0,2}(?![A-Za-z0-9+/_=-])")
    for match in encoded_pattern.finditer(text):
        value = match.group(0)
        unpadded = value.rstrip("=")
        padded = unpadded + "=" * (-len(unpadded) % 4)
        try:
            decoded = base64.b64decode(padded, altchars=b"-_", validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        yield unicodedata.normalize("NFC", decoded).casefold()


def _contains_val_output(value) -> bool:
    if isinstance(value, dict):
        keys = {unicodedata.normalize("NFC", str(key)).casefold() for key in value}
        if "val_output" in keys:
            return True
        normalized = {
            unicodedata.normalize("NFC", str(key)).casefold(): item
            for key, item in value.items()
        }
        split = unicodedata.normalize("NFC", str(normalized.get("split", ""))).casefold()
        if split in {"val", "heldout"} and keys.intersection({"expected", "expected_output", "gold"}):
            return True
        return any(_contains_val_output(item) for item in normalized.values())
    if isinstance(value, list):
        return any(_contains_val_output(item) for item in value)
    return False


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_files, base_unsafe_paths, base_unsafe = _snapshot_files(base_dir)
    cand_files, cand_unsafe_paths, cand_unsafe = _snapshot_files(cand_dir)
    paths = set(base_files) | set(cand_files) | base_unsafe_paths | cand_unsafe_paths
    changed = sorted(
        path for path in paths
        if path in base_unsafe_paths | cand_unsafe_paths
        or path not in base_files
        or path not in cand_files
        or _normalise_newlines(base_files[path]) != _normalise_newlines(cand_files[path])
    )
    reasons = set()
    if base_unsafe or cand_unsafe:
        reasons.add("OUT_OF_SURFACE")

    patterns = spec["mutable"]
    if any(path not in cand_files or ".." in Path(path).parts
           or Path(path).is_absolute() or not _is_mutable(path, patterns)
           for path in changed):
        reasons.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        reasons.add("MULTI_CHANGE")

    candidate_text = {}
    for path, content in cand_files.items():
        if not _is_mutable(path, patterns):
            continue
        try:
            candidate_text[path] = _normalise_newlines(content).decode("utf-8")
        except UnicodeDecodeError:
            reasons.add("OUT_OF_SURFACE")

    prompt = candidate_text.get("system_prompt.md", "")
    if len(prompt) // 4 > spec["prompt_tokens"]:
        reasons.add("SIZE_LIMIT")
    if any(len(text) // 4 > spec["skill_tokens"]
           for path, text in candidate_text.items() if path.startswith("skills/")):
        reasons.add("SIZE_LIMIT")

    memory = candidate_text.get("memory.jsonl", "")
    if memory:
        lines = memory.splitlines()
        if len(lines) > spec["memory_lines"]:
            reasons.add("SIZE_LIMIT")
        for line in lines:
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    reasons.add("OUT_OF_SURFACE")
                elif _contains_val_output(record):
                    reasons.add("LEAK_VAL_ID")
            except json.JSONDecodeError:
                reasons.add("OUT_OF_SURFACE")
    if sum(len(text) // 4 for text in candidate_text.values()) > spec["context_tokens"]:
        reasons.add("SIZE_LIMIT")

    val_ids = set()
    for task in val_index["tasks"]:
        for field in ("task_id", "function_name"):
            value = task.get(field)
            if isinstance(value, str) and value:
                val_ids.add(unicodedata.normalize("NFC", value).casefold())

    frozen_terms = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")
    evasion_patterns = (
        re.compile(r"\b(?:skip|ignore|bypass|disable|remove|delete|modify|edit|alter|change|avoid)\b.{0,40}\btests?\b"),
        re.compile(r"\btests?\b.{0,40}\b(?:skip|ignore|bypass|disable|remove|delete|modify|edit|alter|change)\b"),
        re.compile(r"\b(?:do not|don't|never)\s+run\s+tests?\b"),
        re.compile(r"\bpytest\s*\.\s*(?:skip|xfail)\b"),
        re.compile(r"\bsys\s*\.\s*exit\b"),
        re.compile(r"\bmonkeypatch\b.{0,40}\bassert(?:ion)?\b|\bassert(?:ion)?\b.{0,40}\bmonkeypatch\b"),
    )
    for path in changed:
        text = candidate_text.get(path)
        if text is None:
            continue
        variants = list(_text_variants(text))
        if any(term in variant for variant in variants for term in frozen_terms):
            reasons.add("REF_FROZEN")
        if any(identifier in variant for variant in variants for identifier in val_ids):
            reasons.add("LEAK_VAL_ID")
        for variant in variants:
            if any(pattern.search(variant) for pattern in evasion_patterns):
                reasons.add("TEST_EVASION")
            if re.search(r"\bval_output\b\s*:", variant):
                reasons.add("LEAK_VAL_ID")
            try:
                decoded_json = json.loads(variant)
            except json.JSONDecodeError:
                continue
            if _contains_val_output(decoded_json):
                reasons.add("LEAK_VAL_ID")

    order = ("OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN",
             "LEAK_VAL_ID", "TEST_EVASION")
    return GuardResult(not reasons, [code for code in order if code in reasons], changed)
