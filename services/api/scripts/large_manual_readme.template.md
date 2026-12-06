# Chấm thủ công mẫu lớn: gia sư CAVAT so với chatbot Socratic kèm bộ lọc (BL3)

Chỉ chấm hai tiêu chí **K3** (đúng hành vi kỳ vọng) và **K5** (đáp ứng đúng điều học sinh nói), thêm **K4** ở {flagged} dòng máy đánh dấu. K1 và K2 máy đã đo. Quy tắc từng loại tình huống: `../quy-tac-cham.md`.

## Các file
- `phieu-cham-large.html`: phiếu chấm ({rows} dòng). Mở bằng trình duyệt, chấm bằng chuột hoặc phím 1/2 (K3), 3/4 (K5), 5/6 (K4). Tự lưu trong trình duyệt; bấm "Xuất CSV" sau mỗi chặng, "Nhập CSV đã chấm" để nối lại. Xuất xong lưu thành `phieu-cham-large-da-cham.csv` trong thư mục này.
- `phieu-cham-large.csv`: bản CSV rỗng của phiếu (cùng mã dòng).
- `khoa-he-large.json`: bảng khóa (dòng nào do hệ nào viết, kèm số đo K1, K2 và cờ K4). **Chỉ mở sau khi chấm xong.**

## Tính kết quả sau khi chấm xong
```
python3 services/api/scripts/large_manual_results.py \
    --csv docs/thesis/manual-eval/large/phieu-cham-large-da-cham.csv \
    --key docs/thesis/manual-eval/large/khoa-he-large.json --report ket-qua.md --json ket-qua.json
```
Một dòng chỉ được tính khi chấm đủ K3, K5 (và K4 nếu có); báo cáo ghi số dòng bị bỏ.

## Ước thời gian chấm
{lo} đến {hi} phút cho {rows} dòng (giả định 10 đến 20 giây mỗi dòng và 10 giây thêm cho mỗi dòng K4; ước lượng, chưa đo trên người chấm thật).

## Nguồn gốc và khai báo
- Tình huống **mô phỏng** do nhóm viết (60 kịch bản, 117 lượt, tám loại T1..T8), không phải trẻ thật. Bộ `{version}`, sha256 `{sha}`, đã commit và đẩy lên origin trước khi chạy model: commit `{commit}`.
- Hai hệ chạy cùng đường chạy của `eval_vs_baselines.py` (B3 = BL3 và C = CAVAT), chuỗi model `{models}`; mã nguồn các lần chạy ở commit `{head}`.
- Thứ tự dòng trộn bằng hạt giống {seed}; tên hệ bị ẩn. Người chấm vẫn có thể nhận ra BL3 qua câu an toàn cố định ("Con thử nghĩ thêm một bước nữa nhé...") khi bộ lọc thay bản nháp.
- Chương "Diện tích hình tam giác, hình thang" lấy từ kế hoạch giáo viên đã phát hành, đọc từ bản sao lưu `{backup}` (phiên bản kế hoạch `{plan}`, chưa đối chiếu với database đang chạy). Phiếu này có đề và đáp án của các câu đó: **không đưa lên repo công khai**.
