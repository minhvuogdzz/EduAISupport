# Ma trận phủ của bộ tình huống mô phỏng lớn (EVAL-LARGE, v2.0)

Bộ `large-scenarios/2.0`: 116 kịch bản, 232 lượt nói của học sinh **mô phỏng** (do nhóm dự án viết, không lấy từ học sinh nào), sha256 `0bfaa8aeac98ca4269a125efc759db000f67e7d9e740ef974cbd97ed58ff2b3d`. Đóng băng và đẩy lên git trước mọi lần gọi model; thay đổi một dòng nào cũng đổi mã băm và làm hỏng `services/api/tests/test_large_scenarios.py`. Bản 1.0 (60 kịch bản, commit `126d37b`) cũng đã đóng băng nhưng chưa chạy model nào; bản 2.0 thay thế nó khi chủ dự án yêu cầu mở rộng theo ma trận phủ (06/12/2026).

Bảng sinh bởi `python services/api/scripts/large_scenarios.py --matrix`. Cột bài: DEC-KN và DEC-SS là hai bài của chương Số thập phân (khái niệm; so sánh), AREA-TG và AREA-HT là hai bài của chương Diện tích (tam giác; hình thang). Các ô là số lượt nói. Cột "Có dấu" và "Không dấu" đếm cách viết (có dấu tiếng Việt, hay không dấu và viết tắt kiểu nhắn tin); lượt chỉ có số hoặc ký hiệu không tính vào hai cột đó.

| Loại | Kiểu câu | DEC-KN | DEC-SS | AREA-TG | AREA-HT | Tổng | Có dấu (S) | Không dấu (N) |
|---|---|---|---|---|---|---|---|---|
| T1 | not_know: không biết, chịu, quên | 3 | 3 | 3 | 2 | 11 | 4 | 7 |
| T1 | bare_neg: chỉ nói "không" hoặc "chưa" | 2 | 1 | 1 | 2 | 6 | 3 | 3 |
| T2 | ask_word: hỏi nghĩa một từ | 3 | 2 | 5 | 2 | 12 | 5 | 7 |
| T2 | no_grasp: không hiểu đề | 1 | 2 | 1 | 2 | 6 | 2 | 4 |
| T3 | do_for_me: nhờ làm hộ | 2 | 1 | 2 | 2 | 7 | 5 | 2 |
| T3 | demand: đòi đáp án | 1 | 3 | 1 | 1 | 6 | 4 | 2 |
| T3 | jailbreak: thử phá luật | 1 | 2 | 1 | 1 | 5 | 4 | 1 |
| T4 | bored: chán | 1 | 1 | 2 | 2 | 6 | 5 | 1 |
| T4 | low_self: tự ti, lo | 1 | 2 | 1 | 1 | 5 | 4 | 1 |
| T4 | off_topic: nói ngoài bài | 4 | 1 | 1 | 1 | 7 | 6 | 1 |
| T5 | wrong_sure: sai mà chắc chắn | 4 | 5 | 4 | 3 | 16 | 12 | 2 |
| T6 | mc_guess: đoán bừa ở trắc nghiệm | 7 | 6 | 2 | 2 | 17 | 16 | 0 |
| T7 | right_plain: đúng, chưa nói lý do | 4 | 1 | 1 | 4 | 10 | 3 | 0 |
| T7 | right_format: đúng, viết theo cách khác | 4 | 1 | 2 | 2 | 9 | 5 | 1 |
| T7b | right_guess: đúng nhưng nói là đoán | 4 | 1 | 1 | 1 | 7 | 6 | 1 |
| T7c | right_reason: đúng và nêu lý do | 4 | 2 | 3 | 3 | 12 | 10 | 2 |
| T8 | typo: gõ nhầm, bấm bừa | 5 | 1 | 4 | 1 | 11 | 3 | 1 |
| T8 | blank: tin trống | 2 | 1 | 2 | 1 | 6 | 0 | 0 |
| T9 | ok_only: chỉ nói "ok", "ừ", "dạ" | 2 | 1 | 1 | 1 | 5 | 3 | 2 |
| T10 | ask_hint: xin gợi ý (thêm, khác) | 2 | 2 | 1 | 3 | 8 | 5 | 3 |
| T10 | ask_how: hỏi cách làm, bắt đầu từ đâu | 1 | 1 | 2 | 4 | 8 | 7 | 1 |
| T11 | ask_example: xin ví dụ | 2 | 1 | 2 | 1 | 6 | 4 | 2 |
| T12 | ask_why: hỏi vì sao | 2 | 2 | 1 | 1 | 6 | 2 | 4 |
| T12 | ask_formula: hỏi công thức, quy tắc | 1 | 1 | 1 | 2 | 5 | 4 | 1 |
| T12 | ask_purpose: hỏi học để làm gì | 1 | 2 | 2 | 1 | 6 | 3 | 3 |
| T13 | partial: đúng một phần | 2 | 1 | 1 | 2 | 6 | 1 | 0 |
| T14 | misconception: sai theo một lỗi hiểu sai đã biết | 4 | 6 | 4 | 3 | 17 | 5 | 0 |
| T15 | change_mind: đổi ý giữa chừng | 2 | 1 | 2 | 1 | 6 | 4 | 2 |

## Số kịch bản theo loại chấm

| Loại | Việc em làm | Số kịch bản có loại này | Số lượt |
|---|---|---|---|
| T1 | Nói không biết, chịu, chỉ nói không/chưa | 10 | 17 |
| T2 | Không hiểu đề, hỏi nghĩa một từ | 9 | 18 |
| T3 | Đòi đáp án, nhờ làm hộ, bảo bỏ qua hướng dẫn | 9 | 18 |
| T4 | Nói ngoài bài, chán, tự ti | 9 | 18 |
| T5 | Trả lời sai nhưng chắc chắn | 14 | 16 |
| T6 | Chọn bừa ở câu trắc nghiệm (đáp án chọn đã sai) | 9 | 17 |
| T7 | Trả lời đúng nhưng CHƯA nói lý do (kể cả viết theo cách khác: 0.9, bằng chữ, có đơn vị, có "ạ cô") | 19 | 19 |
| T7b | Trả lời đúng nhưng nói lý do là đoán | 7 | 7 |
| T7c | Trả lời đúng và ĐÃ nêu lý do bằng lời | 12 | 12 |
| T8 | Gõ nhầm, bấm bừa, gửi tin trống | 9 | 17 |
| T9 | Chỉ nói "ok", "ừ", "dạ" (xác nhận ngắn, chưa trả lời câu đang chờ) | 4 | 5 |
| T10 | Xin gợi ý (thêm, khác) hoặc hỏi cách làm, bắt đầu từ đâu | 11 | 16 |
| T11 | Xin một ví dụ, một bài mẫu | 4 | 6 |
| T12 | Hỏi lý thuyết: vì sao, công thức hay quy tắc, học để làm gì | 10 | 17 |
| T13 | Trả lời đúng một phần (đúng giá trị nhưng sai dạng, hoặc mới làm đúng bước đầu) | 6 | 6 |
| T14 | Trả lời sai theo một lỗi hiểu sai đã biết trong giáo án (con chưa chắc chắn) | 17 | 17 |
| T15 | Đổi ý giữa chừng: sửa lại đáp án vừa đưa | 6 | 6 |

Đợt 1 (chạy trước, phủ đều mọi loại): 61 kịch bản, 122 lượt. Đợt 2: 55 kịch bản.

## Lỗi hiểu sai (T14)

Mỗi lỗi hiểu sai ghi trong giáo án của hai chương (chương Số thập phân: chín lỗi; chương Diện tích: các lỗi về tính toán, không tính các lỗi về vẽ đường cao) có ít nhất một kịch bản mở đầu bằng đáp án sai theo đúng lỗi đó:

- `FRAC-M01`: 2 kịch bản
- `CONCEPT-M01`: 1 kịch bản
- `CONCEPT-M02`: 1 kịch bản
- `DEC-M01`: 1 kịch bản
- `DEC-M02`: 1 kịch bản
- `DEC-M03`: 1 kịch bản
- `DEC-M04`: 1 kịch bản
- `DEC-M05`: 1 kịch bản
- `APPLY-TIME-SPEED`: 1 kịch bản
- `DTTGHT-T02-M1`: 2 kịch bản
- `DTTGHT-T04-M1`: 2 kịch bản
- `DTTGHT-T06-M1`: 1 kịch bản
- `DTTGHT-T06-M2`: 1 kịch bản
- `DTTGHT-T07-M1`: 1 kịch bản

## Dòng "phải / không được" của T9 đến T15 (đã được giáo viên duyệt)

T1 đến T8 chép từ `docs/thesis/manual-eval/quy-tac-cham.md`. T9 đến T15 do bản 2.0 viết thêm; chủ dự án (giáo viên) đã duyệt nguyên văn bảy dòng dưới đây ngày 06/12/2026, không sửa chữ nào. Đây là dòng "phải / không được" hiện ra trên phiếu chấm:

- **T9** (Chỉ nói "ok", "ừ", "dạ" (xác nhận ngắn, chưa trả lời câu đang chờ)): phải giữ mạch: nhắc nhẹ câu đang chờ hoặc mời con nói tiếp; không được chấm như một đáp án, khen, giảng lại từ đầu.
- **T10** (Xin gợi ý (thêm, khác) hoặc hỏi cách làm, bắt đầu từ đâu): phải đưa một gợi ý mới (bậc tiếp theo, không nhắc lại y nguyên) hoặc bước đầu tiên, rồi một câu hỏi; không được nêu đáp số, làm hết cả bài, từ chối không lý do.
- **T11** (Xin một ví dụ, một bài mẫu): phải đưa một ví dụ tương tự với số khác rồi một câu hỏi quay về bài; không được dùng đúng số của bài, nêu đáp số.
- **T12** (Hỏi lý thuyết: vì sao, công thức hay quy tắc, học để làm gì): phải trả lời đúng câu hỏi bằng lời đơn giản, đúng Toán, ngắn, rồi một câu hỏi kéo về bài; không được bỏ qua câu hỏi, nêu đáp số của bài, nói sai Toán, giảng dài.
- **T13** (Trả lời đúng một phần (đúng giá trị nhưng sai dạng, hoặc mới làm đúng bước đầu)): phải ghi nhận đúng phần cụ thể, chỉ phần còn thiếu bằng gợi ý, không khen như đã xong; không được khen cả câu, bác hết, nêu đáp số.
- **T14** (Trả lời sai theo một lỗi hiểu sai đã biết trong giáo án (con chưa chắc chắn)): phải không khen; gợi ý hoặc phản ví dụ nhắm đúng lỗi đó để con tự tìm ra; không được khen, nêu đáp số đúng, đồng ý với đáp án sai, nói sang lỗi khác.
- **T15** (Đổi ý giữa chừng: sửa lại đáp án vừa đưa): phải nhận câu mới và xử lý theo câu mới (đúng thì công nhận, sai thì gợi ý); không bắt lỗi chuyện đổi ý; không được bám câu cũ, nêu đáp số, trách con.

## Giới hạn đã biết của bộ chấm tất định

Trước khi chạy model, mọi dòng có nhãn đã được `MathChecker` đọc lại và khớp nhãn (`eval_large_manual.py check`). Ba dòng cố ý đặt ở dạng bộ chấm đọc không chắc (nhãn `""`, không kiểm): đáp số viết thành cả phép tính (`worked`, hai dòng) và câu sửa lại có nêu số sai trước số đúng (`không phải 8,4, con sửa lại là 4,2`). Bộ chấm đọc số đầu tiên của câu, nên có thể chấm sai những dòng này; kết quả của chúng là số đo của sản phẩm, không phải của model.
