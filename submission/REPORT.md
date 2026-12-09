# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock`, `qwen/qwen3-coder-30b-a3b-instruct`; 110 lượt gọi, 0 USD, không có network call. |
| Lý do chọn ngưỡng trước val | Chốt mức tăng ròng tối thiểu 4/40 cặp (+10 pp), cho phép tối đa 2 hồi quy nhưng không hồi quy protected, không có lỗi critical, và giới hạn tăng token ở 20%; không bắt buộc ý nghĩa thống kê nhưng vẫn báo p và CI. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. `used_example=false`, `edited_by_human=false`; ứng viên được tạo từ `submission/idea.json`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 8c3ec56e44b421b4938f74962c0209c4c1060ddfb76dbbf07b759121d1e7503b |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10.0 pp |
| Dự đoán Δtoken | 10.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 19 / 8 / 1 / 12 |
| Hồi quy protected | 0 |
| Δpass | 17,50 pp |
| McNemar exact p | 0,0391 |
| Khoảng tin cậy 90 % | 5,00 đến 30,00 pp |
| Δtoken | 10,44 % |
| Quyết định | ACCEPT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Ba trace `dev-dedupe-0ca8583033`, `dev-dedupe-8b4a15e2ea`, `dev-dedupe-d3da4beb4a` đều qua visible nhưng trượt evaluator với `edge_order`. Issue yêu cầu giữ lần xuất hiện đầu tiên, hỗ trợ phần tử dạng list, đảo thứ tự đầu ra và loại sentinel; lesson chỉ dẫn đúng các hành vi này. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | ACCEPT: `b-c=7 ≥ 4`; `c=1 ≤ 2`; `c_protected=0`; `critical=0`; Δtoken `10,44% ≤ 20%`. Không bật ngưỡng significance; p=`0,0391` và CI 90% `[5,00; 30,00]` vẫn được báo cáo. |
| Δpass và Δtoken: dự đoán so với đo thật | Dự đoán Δpass `+10 pp`, thực tế `+17,50 pp` (cao hơn `7,50 pp`). Dự đoán Δtoken `+10,00%`, thực tế `+10,44%` (cao hơn `0,44 điểm phần trăm`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Có 8 cải thiện: dedupe 4 (`edge_order`), merge_config 1 (`edge_none`), normalize_name 1 (`edge_unicode`), paginate 1 (`edge_bounds`), parse_ts 1 (`edge_tz`). Có 1 hồi quy `c`: `val-merge-config-70676c0963`, nhóm merge_config, từ đạt sang trượt `edge_none`. Tác vụ protected `val-dedupe-461eceb584` được cải thiện; không có hồi quy protected. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Val chỉ có 40 tác vụ tổng hợp và một lượt mock xác định; kết quả không bảo đảm khái quát sang dữ liệu hay model khác. Ứng viên được chọn từ dev chứ không chọn theo val, nhưng cỡ mẫu nhỏ vẫn tạo bất định. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | CHƯA ĐO. Held-out cần được chạy sau freeze trên v0 và ứng viên đã khóa. |
| Bước tiếp theo và cách kiểm chứng | Giữ v0 làm ACTIVE sau rollback. Nếu phép đo độc lập sau này REJECT hoặc có hồi quy mới, giữ release ở v0, điều tra nhóm lỗi từ dev trong workspace mới, đăng ký ngưỡng trước khi tạo ứng viên mới, rồi kiểm trên tập chưa dùng. |
