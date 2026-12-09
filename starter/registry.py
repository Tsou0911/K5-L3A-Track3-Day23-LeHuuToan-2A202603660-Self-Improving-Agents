import json
import os
import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label
from harness.registry_ops import snapshot


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    if approve is not True or version != "v1":
        raise ReleaseBlocked("Phê duyệt tường minh và phiên bản v1 là bắt buộc")

    lock = Path(lock)
    workspace = lock.parent.parent
    try:
        from tools import lock as lock_ops

        locked = lock_ops.verify(workspace, lock)
        report = read_json(gate_report)
        if (report.get("decision") != "ACCEPT" or type(report.get("exit_code")) is not int
                or report["exit_code"] != 0
                or report.get("lock_hash") != file_hash(lock)
                or report.get("cand_hash") != locked["cand_hash"]
                or report.get("prereg_hash") != locked["prereg_hash"]):
            raise ReleaseBlocked("Biên bản gate không khớp lock hoặc không ACCEPT")
        candidate = lock_ops.candidate_path(workspace, locked["candidate"])
        registry = workspace / "versions"
        registry.mkdir(parents=True, exist_ok=True)
        active_path = registry / "ACTIVE"
        if active_path.is_symlink() or (active_path.exists() and not active_path.is_file()):
            raise ReleaseBlocked("Con trỏ ACTIVE không hợp lệ")

        with tempfile.TemporaryDirectory(prefix=".release-v1-", dir=registry) as temporary:
            temporary_snapshot = Path(temporary) / "snapshot"
            shutil.copytree(candidate, temporary_snapshot)
            state_path = temporary_snapshot / "state.json"
            state = read_json(state_path)
            state["memory_sha256"] = file_hash(temporary_snapshot / "memory.jsonl")
            write_json(state_path, state)

            smoke_result = smoke(temporary_snapshot, workspace)
            if smoke_result != {"passed": 3, "total": 3}:
                raise ReleaseBlocked("Smoke chưa đạt 3/3")
            snapshot_hash = tree_hash(temporary_snapshot)
            version_path = registry / version
            if version_path.exists() or version_path.is_symlink():
                if version_path.is_symlink() or tree_hash(version_path) != snapshot_hash:
                    raise ReleaseBlocked("Snapshot v1 đã tồn tại với nội dung khác")
            else:
                os.replace(temporary_snapshot, version_path)

        write_json(registry / f"{version}.sha256.json", {"snapshot_hash": snapshot_hash})
        snapshot(registry, version)
        atomic_text(active_path, version + "\n")
        return {"active": version, "smoke": smoke_label(smoke_result), "snapshot_hash": snapshot_hash}
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ReleaseBlocked("Không thể phát hành phiên bản đã khóa") from exc


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    try:
        path, state = snapshot(registry_dir, to)
        smoke_result = smoke(path)
        if smoke_result != {"passed": 3, "total": 3}:
            raise ReleaseBlocked("Smoke chưa đạt 3/3")

        active_path = registry_dir / "ACTIVE"
        if active_path.is_symlink() or (active_path.exists() and not active_path.is_file()):
            raise ReleaseBlocked("Con trỏ ACTIVE không hợp lệ")
        state_sha256 = file_hash(path / "state.json")
        memory_sha256 = state["memory_sha256"]
        if not active_path.exists() or active_path.read_text(encoding="utf-8").strip() != to:
            atomic_text(active_path, to + "\n")
        return {
            "active": to,
            "smoke": smoke_label(smoke_result),
            "state_restored": True,
            "state_sha256": state_sha256,
            "memory_sha256": memory_sha256,
        }
    except ReleaseBlocked:
        raise
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ReleaseBlocked("Không thể khôi phục snapshot") from exc
