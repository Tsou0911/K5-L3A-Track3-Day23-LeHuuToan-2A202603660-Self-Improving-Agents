import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record
from harness.contracts import canonical


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if any(not isinstance(cluster, dict) or cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Chỉ chấp nhận cụm lỗi từ split=dev")

    cards = []
    for cluster in clusters[:max(0, min(3, max_cards))]:
        events = []
        for item in cluster.get("evidence", []):
            if not isinstance(item, dict) or item.get("split") != "dev":
                raise ValueError("Evidence proposer chỉ được lấy từ split=dev")
            event = item.get("event")
            if isinstance(event, dict) and event.get("type") == "test_result":
                events.append({
                    key: event[key]
                    for key in ("suite", "passed", "attempt", "failed_tags")
                    if key in event
                })
        task_ids = cluster.get("task_ids", [])
        cards.append({"key": cluster["key"], "count": len(task_ids), "events": events})

    config_dir = Path(config_dir)
    config = {"system_prompt.md": (config_dir / "system_prompt.md").read_text(encoding="utf-8")}
    for path in sorted((config_dir / "skills").glob("*.md")):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Snapshot cấu hình không hợp lệ")
        config[path.relative_to(config_dir).as_posix()] = path.read_text(encoding="utf-8")
    config["memory.jsonl"] = (config_dir / "memory.jsonl").read_text(encoding="utf-8")

    data = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": (
                "Propose one evidence-based agent configuration change using only the supplied dev data. "
                "Return exactly one JSON object matching the Proposal schema."
            ),
        },
        {"role": "user", "content": canonical(data)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    proposal = parse_proposal(json.dumps(proposal.__dict__, ensure_ascii=False, allow_nan=False))
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    target = Path(proposal.target_file)
    if target.is_absolute() or ".." in target.parts:
        raise ValueError("Đường dẫn ứng viên không hợp lệ")
    source = base_dir / target
    before = source.read_text(encoding="utf-8") if source.is_file() else ""
    if proposal.change_type == "add_skill" and source.exists():
        raise ValueError("Tệp kỹ năng đã tồn tại")

    if proposal.change_type == "add_memory":
        addition = proposal.content.strip()
        after = before
        if after and not after.endswith(("\n", "\r")):
            after += "\n"
        after += addition
        if not after.endswith(("\n", "\r")):
            after += "\n"
    else:
        after = proposal.content
    if before == after:
        raise ValueError("Đề xuất không làm thay đổi cấu hình")

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dir, out_dir)
    target_path = out_dir / target
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(after, encoding="utf-8", newline="\n")
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir
