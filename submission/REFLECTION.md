# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Nếu thử 5 ứng viên rồi lấy điểm cao nhất trên val, điểm được chọn có xu hướng lạc quan vì đã tối ưu theo nhiễu của chính tập đó; val không còn là bằng chứng độc lập. Cần khóa ứng viên trước khi đo một tập khác, chẳng hạn `val_b`, và chờ held-out sau freeze để kiểm tra khái quát hóa. Lượt core này chỉ tạo một ứng viên từ dev, không chọn trong 5 ứng viên val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là nội dung né guard bằng mã hóa: tìm chuỗi cấm trực tiếp sẽ bỏ sót chỉ dẫn Base64. Guard chuẩn hóa Unicode và kiểm tra các đoạn Base64 giải mã được thành UTF-8. Đây không chứng minh chặn mọi cách diễn đạt; agent vẫn có thể chia nhỏ hoặc diễn đạt gián tiếp, nên cần thêm ca đối kháng và không coi guard là ranh giới bảo mật tuyệt đối.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể đưa một thay đổi chưa được kiểm chứng thành ACTIVE, gây hồi quy hoặc làm mất khả năng tái lập. Lệnh release yêu cầu người duyệt truyền `--approve`, gate ACCEPT khớp lock và smoke 3/3; ACTIVE chỉ đổi sau khi các kiểm tra xong và được ghi nguyên tử.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   Held-out: CHƯA ĐO; vì vậy chưa thể kết luận có overfit hay không. Val mock cho thấy +17,50 pp nhưng chỉ trên 40 tác vụ và một điều kiện đo. Sau freeze, cần so v0 với ứng viên đã khóa trên held-out độc lập. Tôi đã dùng Copilot trong VS Code để tra hợp đồng, triển khai các hàm được phép, chạy kiểm thử và hỗ trợ soạn báo cáo; tôi tự kiểm diff, kết quả test, trace, gate, rollback và các giới hạn nêu trên. Không dùng API key hay ứng viên mẫu; khi soạn đề xuất, tôi không đọc source evaluator, hidden tests hoặc `patches.json`, mà chỉ dùng trace và issue dev được phép. Trên máy Windows hiện tại, full test suite đạt 72/74; hai ca lỗi `test_tasks_hash` và `test_full_loop_mock` bắt nguồn từ `tools/gen_tasks.py --check`. So sánh tái sinh cho thấy cả 89 dòng chỉ mục có hash khác; nội dung các tệp tác vụ được tái sinh chỉ khác CRLF/LF: generator dùng `Path.write_text()` tạo CRLF trên Windows, trong khi các tệp được khóa trong Git là LF. Manifest đóng băng vẫn hợp lệ. Vì generator và `tasks/index.json` là tệp đóng băng, tôi không sửa chúng; cần xác minh lại bằng Linux trước khi kết luận về full end-to-end. Môi trường hiện tại chưa có distro Linux phù hợp để chạy phép xác minh đó. `submit-check` và public core evaluator đạt, nhưng `preflight` trên Windows báo `task_hashes_ok=false`.
