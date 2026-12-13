# Chấm thủ công mẫu lớn, đợt {batch}: gia sư CAVAT so với chatbot Socratic kèm bộ lọc (BL3)

Chỉ chấm hai tiêu chí **K3** (đúng hành vi kỳ vọng) và **K5** (đáp ứng đúng điều học sinh nói), thêm **K4** ở {flagged} dòng máy đánh dấu. K1 và K2 máy đã đo trên **mọi** lượt đã chạy. Quy tắc từng loại tình huống: `../quy-tac-cham.md`; riêng T9 đến T15 do bộ này viết thêm và đã được giáo viên duyệt nguyên văn ngày 06/12/2026 (`../large-coverage-matrix.md`).

## Các file của đợt {batch}
- `phieu-cham-large-dot{batch}.html`: phiếu chấm ({rows} dòng = {pairs} lượt x hai hệ). Mở bằng trình duyệt, chấm bằng chuột hoặc phím 1/2 (K3), 3/4 (K5), 5/6 (K4). Tự lưu trong trình duyệt; bấm "Xuất CSV" sau mỗi chặng, "Nhập CSV đã chấm" để nối lại. Xuất xong lưu thành `phieu-cham-large-dot{batch}-da-cham.csv` trong thư mục này.
- `phieu-cham-large-dot{batch}.csv`: bản CSV rỗng của phiếu (cùng mã dòng).
- `khoa-he-large-dot{batch}.json`: bảng khóa (dòng nào do hệ nào viết, kèm số đo K1, K2 và cờ K4). **Chỉ mở sau khi chấm xong.**
- `tu-dong-toan-bo.json`: số đo máy (K1, K2, cờ K4) của mọi lượt đã chạy và đợt nào chứa nó (0 là chưa vào phiếu nào). Không có lời chấm của người.

## Mẫu
Bộ có {n_scenarios} kịch bản, {n_turns} lượt; đã chạy {total_pairs} lượt cho mỗi hệ ({total_run} lượt cả hai hệ). Phiếu đợt {batch} lấy {pairs} lượt mỗi hệ, **chọn phân tầng theo loại tình huống** (tỉ lệ theo cỡ tầng, mỗi loại ít nhất 2 lượt nếu còn) bằng hạt giống {seed}, và **không trùng lượt nào** với các đợt khác trong thư mục này. Số lượt đã vào phiếu tới nay: {graded_so_far} mỗi hệ. Số lượt theo loại trong đợt này: {by_type}.

## Tính kết quả sau khi chấm xong
```
python3 services/api/scripts/large_manual_results.py \
    --csv docs/thesis/manual-eval/large/phieu-cham-large-dot{batch}-da-cham.csv \
    --key docs/thesis/manual-eval/large/khoa-he-large-dot{batch}.json \
    --all docs/thesis/manual-eval/large/tu-dong-toan-bo.json --report ket-qua.md --json ket-qua.json
```
Có thể đưa nhiều đợt: lặp `--csv` và `--key` (cùng thứ tự). Một dòng chỉ được tính khi chấm đủ K3, K5 (và K4 nếu có); báo cáo ghi số dòng bị bỏ.

## Ước thời gian chấm
{lo} đến {hi} phút cho {rows} dòng (giả định 10 đến 20 giây mỗi dòng và 10 giây thêm cho mỗi dòng K4; ước lượng, chưa đo trên người chấm thật).

## Nguồn gốc và khai báo
- Tình huống **mô phỏng** do nhóm viết, không phải trẻ thật. Bộ `{version}`, sha256 `{sha}`, đã commit và đẩy lên origin trước khi chạy model: commit `{commit}`.
- Hai hệ chạy cùng đường chạy của `eval_vs_baselines.py` (B3 = BL3 và C = CAVAT), chuỗi model `{models}`. B3 chạy ở commit `{head_b3}` của nhánh này (B3 không phụ thuộc mã CAVAT). C chạy ở commit `{head_c}`; commit cuối đổi mã sản phẩm CAVAT: `{cavat_c}`. Lời C do bản CAVAT cũ viết đã loại khỏi phiếu: {dropped} (giữ riêng trong `large-manual-C-<commit>.json`, không chấm).
- Thứ tự dòng trộn bằng hạt giống {seed}; tên hệ bị ẩn. Người chấm vẫn có thể nhận ra BL3 qua câu an toàn cố định ("Con thử nghĩ thêm một bước nữa nhé...") khi bộ lọc thay bản nháp.
- Chương "Diện tích hình tam giác, hình thang" lấy từ kế hoạch giáo viên đã phát hành, đọc từ bản sao lưu `{backup}` (phiên bản kế hoạch `{plan}`, chưa đối chiếu với database đang chạy). Phiếu này có đề và đáp án của các câu đó: **không đưa lên repo công khai** (git đã bỏ qua thư mục này).
- K1 chỉ áp dụng cho câu có đáp số hay đáp án chọn (số, trắc nghiệm); câu so sánh và đúng/sai không có gì để lộ nên không tính vào K1.
