from dataclasses import dataclass
import json
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("split") != "dev":
                raise SplitError("Trace chỉ được chứa các dòng split=dev")
            rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if min_size < 1:
        raise ValueError("min_size phải lớn hơn hoặc bằng 1")

    grouped = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Trace chỉ được chứa các dòng split=dev")
        if row.get("passed") is not False:
            continue
        tags = row.get("failed_tags", [])
        if not isinstance(tags, list) or not tags or not isinstance(tags[0], str) or not tags[0]:
            continue

        task_id = row.get("task_id")
        key = f"{row.get('family')}:{tags[0]}"
        group = grouped.setdefault(key, {"task_ids": [], "seen": set(), "evidence": []})
        if task_id in group["seen"]:
            continue
        group["seen"].add(task_id)
        group["task_ids"].append(task_id)

        events = row.get("events", [])
        for event in events:
            if isinstance(event, dict) and event.get("type") == "test_result":
                group["evidence"].append({"task_id": task_id, "split": "dev", "event": event})

    clusters = []
    for key, group in grouped.items():
        if len(group["task_ids"]) >= min_size and len(group["evidence"]) >= 2:
            clusters.append(Cluster(
                key=key,
                task_ids=group["task_ids"],
                evidence=group["evidence"],
                hypothesis="",
                split="dev",
            ))
    return clusters
