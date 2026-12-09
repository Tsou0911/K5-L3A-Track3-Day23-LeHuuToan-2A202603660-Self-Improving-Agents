from math import comb

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow, is_hash
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        tasks = lock["tasks"]
        if (not isinstance(tasks, dict) or not tasks or not is_hash(lock["lock_hash"])
                or not is_hash(lock["base_hash"]) or not is_hash(lock["cand_hash"])
                or not is_hash(lock["evaluator_hash"]) or not is_hash(lock["budget_hash"])):
            raise EvidenceError("Lock thiếu danh sách tác vụ hoặc hash hợp lệ")
        expected_ids = set(tasks)
        if len(expected_ids) != len(tasks):
            raise EvidenceError("Lock có task_id trùng")

        indexed = []
        for rows, version, config_hash in (
            (base, "v0", lock["base_hash"]),
            (cand, "v1", lock["cand_hash"]),
        ):
            by_id = {}
            for raw in rows:
                try:
                    row = TraceRow.from_dict(raw).to_dict()
                except (TypeError, ValueError, KeyError) as exc:
                    raise EvidenceError("Trace không đúng schema") from exc
                task_id = row["task_id"]
                if (not isinstance(row["model"], str) or not row["model"]
                        or not isinstance(row["run_id"], str) or not row["run_id"]
                        or type(row["pair_order"]) is not int or row["pair_order"] < 0):
                    raise EvidenceError(f"Trace {version} có định danh hoặc thứ tự không hợp lệ")
                if task_id in by_id:
                    raise EvidenceError(f"Trace {version} có task_id trùng: {task_id}")
                by_id[task_id] = row
            if set(by_id) != expected_ids:
                raise EvidenceError(f"Trace {version} thiếu hoặc thừa task_id")
            for task_id, row in by_id.items():
                locked_task = tasks[task_id]
                if (row["split"] != "val" or row["version"] != version
                        or row["config_hash"] != config_hash
                        or row["task_hash"] != locked_task["sha256"]
                        or row["family"] != locked_task["family"]
                        or row["protected"] != locked_task["protected"]
                        or row["evaluator_hash"] != lock["evaluator_hash"]
                        or row["budget_hash"] != lock["budget_hash"]
                        or row["lock_hash"] != lock["lock_hash"]):
                    raise EvidenceError(f"Trace {version} không khớp lock: {task_id}")
                call_ids = row["usage"].get("call_ids")
                if (not isinstance(call_ids, list) or not 1 <= len(call_ids) <= 3
                        or len(set(call_ids)) != len(call_ids)
                        or any(not isinstance(call_id, str) or not call_id for call_id in call_ids)):
                    raise EvidenceError(f"Usage call_ids không hợp lệ: {task_id}")
            indexed.append(by_id)

        signatures = {
            (row["mode"], row["model"], row["seed"], row["run_id"])
            for branch in indexed for row in branch.values()
        }
        if len(signatures) != 1:
            raise EvidenceError("Hai nhánh không dùng cùng mode, model, seed và run_id")

        for index, task_id in enumerate(sorted(expected_ids)):
            expected_base_order = 2 * index if index % 2 == 0 else 2 * index + 1
            expected_cand_order = 2 * index + 1 if index % 2 == 0 else 2 * index
            if (indexed[0][task_id]["pair_order"] != expected_base_order
                    or indexed[1][task_id]["pair_order"] != expected_cand_order):
                raise EvidenceError(f"pair_order không hợp lệ: {task_id}")
    except EvidenceError:
        raise
    except (KeyError, TypeError, ValueError) as exc:
        raise EvidenceError("Lock không đúng schema") from exc


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by_id = {row["task_id"]: row for row in base}
    cand_by_id = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips = []
    for task_id in sorted(base_by_id):
        before, after = base_by_id[task_id], cand_by_id[task_id]
        if before["passed"] and after["passed"]:
            n11 += 1
        elif not before["passed"] and after["passed"]:
            b += 1
            flips.append({"task_id": task_id, "family": after["family"], "direction": "b",
                          "protected": task_id in protected})
        elif before["passed"] and not after["passed"]:
            c += 1
            is_protected = task_id in protected
            c_protected += int(is_protected)
            flips.append({"task_id": task_id, "family": after["family"], "direction": "c",
                          "protected": is_protected})
        else:
            n00 += 1
    return {"n11": n11, "b": b, "c": c, "n00": n00,
            "c_protected": c_protected, "flips": flips}


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if type(b) is not int or type(c) is not int or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    discordant = b + c
    if discordant == 0:
        return 1.0
    tail = min(b, c)
    probability = 2 * sum(comb(discordant, i) for i in range(tail + 1)) / (2 ** discordant)
    return min(1.0, probability)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons = []
    if stats["b"] - stats["c"] < prereg["min_net_gain"]:
        reasons.append("Mức tăng ròng thấp hơn ngưỡng đã đăng ký")
    if stats["c"] > prereg["max_broken"]:
        reasons.append("Số hồi quy vượt ngưỡng đã đăng ký")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append("Có hồi quy ở tác vụ protected")
    if stats["critical"] > prereg["max_critical"]:
        reasons.append("Số lỗi critical vượt ngưỡng đã đăng ký")
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append("Mức tăng token vượt ngưỡng đã đăng ký")
    if prereg["require_significance"] and stats["p_value"] > prereg["alpha"]:
        reasons.append("Kết quả không đạt ngưỡng ý nghĩa thống kê")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
