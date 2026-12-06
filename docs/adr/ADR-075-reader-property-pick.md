# ADR-075: Chọn phương án bằng đặc điểm của phân số được đọc bằng luật (LAPSE-2)

Ngày: 06/12/2026 · DI-192 · Task LAPSE-2 · Tiếp ADR-074 (LAPSE-1, DI-190) · Liên quan: ADR-039 (DI-89), ADR-040 (DI-91), `context-reader`, `docs/thesis/manual-eval/quy-tac-cham.md`

## Bối cảnh

ADR-074 sửa lượt của Hà (L56, TP-CC-01, "cái có mẫu là mười ạ") ở phía sau reader: khi câu được đọc là đáp án B thì gia sư công nhận và sang câu sau, không hỏi lại "vì sao" (DI-190). Phần chưa sửa là phía trước: reader (model) có đọc câu đó thành B hay không. Ở ADR-074, reader đọc ra B ở 4/11 lần chạy live; các lần còn lại gia sư coi là chưa trả lời **[FACT]**.

Đường đi của câu này, dựng lại offline và đọc từ mã **[FACT]**:

1. `check_answer` cho `UNPARSEABLE`: không có phân số, không có chữ cái phương án, và "mười" bằng chữ không được `extract_numbers` đọc là số.
2. Phiên thật dùng reader `semantic=True` (`session/api.py`): `ItemTutor._conversation` gọi **bộ nghe** (`listener.v6`, một model call) trước. Bộ nghe có thể trả `REPAIR` hay `AMBIGUOUS_REPLY` cho một câu như vậy và gia sư xử lý như lời xin giảng. Script `make eval-baselines` và `eval_hard_students` dùng `LiveReader(ModelReader(router))` không `semantic`, nên **không đi qua bộ nghe**: số đo của ADR-074 là của đường đó, không phải của phiên thật.
3. Nếu bộ nghe cho qua, `ModelReader.read` (`READ_SYSTEM`) mới đề xuất nhãn `ANSWER` kèm đáp án. Nhãn này phụ thuộc model nên đổi giữa các lần chạy.

Cả hai bước model chỉ để tìm ra **phương án nào có mẫu số bằng 10**, một phép khớp mà câu trắc nghiệm phân số cho phép làm tất định.

## Quyết định

**DI-192 (chọn phân số bằng mẫu số/tử số của nó được đọc bằng luật, không token).** `context-reader/0.8.0`, `dialogue_version=5`.

`reader.rule_property_reading(item, said, last_tutor)` đề xuất một phương án khi câu trắc nghiệm là chọn giữa **các phân số trần** (`3/7`, `7/10`, …) và lời con nêu một thuộc tính của phân số ("có mẫu là mười", "mẫu số 100", "tử là 7"; số bằng chữ số, "mười", "một trăm", "một nghìn/ngàn") mà **đúng một** phương án có. Nhiều thuộc tính cùng lúc ("mẫu là 10 và tử là 7") phải cùng đúng ở phương án đó. Luật chỉ **đề xuất** phương án (nhãn `ANSWER`, nguồn `RULE`); việc chấm vẫn là `MathChecker` (quy tắc 2): "cái có mẫu là 7" là chọn A và bị chấm sai như chọn A.

Luật đứng yên (trả `None`, đường cũ giữ nguyên) khi: lời có phủ định, hỏi, bỏ ngỏ ("hay", "hoặc"), nêu một phân số hay "phần" (checker đã đọc); có hai giá trị cho một thuộc tính; số dài hơn số luật biết ("mười bảy", "một trăm linh năm"); không phương án nào hay nhiều phương án cùng có thuộc tính ("tử là 7" ở 7/10, 7/100, 7/1000). **"mẫu là 3" ngay sau một gợi ý nói về mẫu/tử** là câu trả lời cho câu hỏi nhỏ của gợi ý (một bước, DI-67), không phải chọn 10/3: luật không đọc nó; "có mẫu …" nói rõ phân số nào nên vẫn đọc sau gợi ý.

Chỗ nối trong `ItemTutor`: (1) trước `_read`, một câu `UNPARSEABLE` mà luật đọc được thì ghi `MESSAGE_READ` (nhãn `ANSWER`, nguồn `RULE`) rồi `MathChecker` chấm phương án đó; (2) trong `_conversation`, một câu như vậy không gọi bộ nghe nữa (tiết kiệm một model call và bỏ đường `REPAIR`/`AMBIGUOUS_REPLY`). Câu được chấm đúng đi tiếp qua DI-190 (`states_criterion`) nên không bị hỏi lại "vì sao".

Chỉ áp dụng cho Toán (`package.subject == "math"`) và bài luyện tập (không phải bài kiểm tra `EXIT`): đường chấm của bài kiểm tra và của Tiếng Anh không đổi.

- *Phiên bản và replay.* Đổi cách đọc làm đổi nước đi của một phiên đã lưu, nên theo ADR-039/040/074 là một `dialogue_version` mới: input mới ghi `CURRENT_DIALOGUE_VERSION = 5` (vòng dạy chương `loop.py`, phiên một bài `service.py`); input đã lưu ở 4 trở xuống phát lại đúng như cũ. Hệ quả duy nhất ngoài quy tắc mới: `tests/golden/math-session-before-eng5b.json` đổi đúng 118 giá trị `dialogue_version` 4 → 5 (trong `ledger` và `stored`), không đổi byte nào khác.
- *Một test cũ.* `test_context.py::test_the_model_proposes_a_reading_…` dùng chính câu "con nghĩ là cái có mẫu mười ạ" (câu của chủ dự án ở CTX-1) để thử đường model. Câu đó nay do luật đọc nên test đổi sang "con nghĩ là cái nhỏ hơn một ạ" (luật không đọc); ý của test (model đề xuất, checker chấm) giữ nguyên, và câu cũ có ca riêng ở `test_lapse2.py`.

Không đổi: `MathChecker` và việc chấm, công thức và ngưỡng mastery, `hint-policy/0.15.0`, giáo án và item bank, `constitution.v18`, `listener.v6`, `READ_SYSTEM` (prompt của reader không đổi), `curriculum-check.v12`, bộ câu mẫu, module Tiếng Anh. Câu trắc nghiệm không phải phân số trần (đọc số, hàng của chữ số, so sánh) vẫn qua bộ nghe và reader model như trước.

## Kiểm chứng

- Test offline `services/api/tests/test_lapse2.py` (30 ca): luật chọn đúng phương án ở 10 cách nói (kể cả câu của chủ dự án ở CTX-1) và đứng yên ở 12 trường hợp (phủ định, hỏi, bỏ ngỏ, có phân số, số dài hơn, hai giá trị, nhiều phương án chung thuộc tính, trả lời cho câu hỏi nhỏ của gợi ý); trong gia sư: đúng thì được chấm, công nhận và sang câu sau không cần reader hay model, sai thì chấm sai ở A, bộ nghe không bị gọi (`FakeChatModel` rỗng không nhận lệnh nào), input ở `dialogue_version=4` phát lại như cũ, bài `EXIT` và gói Tiếng Anh không bị luật đọc. Gỡ từng chốt (cổng phiên bản, thoát sớm ở `_conversation`, nối vào `on_student`, cổng bài kiểm tra, cổng môn, số dài hơn, câu hỏi nhỏ của gợi ý, phủ định, "đúng một phương án") thì có ca đỏ (đã thử).
- `make test` (2968 passed) và `make lint` xanh offline. Bộ golden Toán xanh; chỉ `math-session-before-eng5b.json` được sửa, đúng 118 dòng `dialogue_version`, đã đối chiếu từng giá trị.
- `make trial` (4 học sinh giả lập × 2 chương đã xuất bản, chỉ câu mẫu, chỉ đọc database của `.env`): 8 bản ghi hội thoại giống hệt nhánh LAPSE-1 từng chữ. `eval_hard_students.py hold`: đầu ra giống hệt.

## Kết quả đo

`services/api/scripts/eval_reader_pick.py 3` chạy ngày 06/12/2026 (`qwen/qwen3.8-27b` cho reader, `openai/gpt-oss-120b` cho bộ nghe, bài TP-CC-01, bộ viết lời là câu mẫu vì nước đi do chính sách quyết và chỉ reader tốn token) **[FACT]**. Bốn cách nói của con; mỗi cách chạy 3 lần với cách đọc cũ (`dialogue_version` 4, cũng là mã của ADR-074) và 1 lần với cách đọc mới (5; luật tất định nên không đổi giữa các lần). "Đúng và đi tiếp" = gia sư chấm B và chọn `CONFIRM_ADVANCE`, không hỏi lại "vì sao":

| Đường reader | `dialogue_version` | Đúng và đi tiếp | Model call mỗi lần |
|---|---|---|---|
| phiên thật (bộ nghe rồi reader) | 4 (cũ) | 3/12 | 2 |
| phiên thật | 5 (mới) | 4/4 | 0 |
| `make eval-baselines` (reader, không qua bộ nghe) | 4 (cũ) | 3/12 | 1 |
| `make eval-baselines` | 5 (mới) | 4/4 | 0 |

Theo cách nói (cũ, phiên thật / eval): "cái có mẫu là mười ạ" 1/3 và 2/3; "con chọn cái có mẫu số 10" 2/3 và 1/3; "cái mẫu là 10 ạ" 0/3 và 0/3; "mẫu số là mười ạ" 0/3 và 0/3; cách mới 1/1 ở cả bốn. Khi cách đọc cũ không ra B (9/12 lần ở mỗi đường), gia sư đưa con về câu đang chờ (`REDIRECT`, 4 lần ở phiên thật, 8 lần ở đường eval) hoặc nói "Cô nói rõ hơn nhé…" (`EXPLAIN`, 5 và 1 lần): coi một câu trả lời đúng như chưa trả lời. Con số 4/11 của ADR-074 là của câu "cái có mẫu là mười ạ" riêng; ở bốn cách nói gộp, cách đọc cũ cho 3/12, thấp hơn. Chi tiết: `evals/reports/2026-12-06-lapse2-reader-pick.md`.

Lượt của Hà trọn vẹn, có bộ viết lời của model (3 lần chạy, mã mới, đường eval): cả ba lần `MESSAGE_READ` là `ANSWER B` nguồn `RULE`, nước đi `CONFIRM_ADVANCE`, lời gia sư công nhận ("Con nêu rất chính xác …") rồi sang câu sau, không có dấu hỏi và không hỏi lại "vì sao". Lời nháp bị trả lại 2 lần vì `INTELLIGENCE_PRAISE` ("Giỏi lắm An") rồi được viết lại, như mọi lượt khác.

Điều chưa kiểm chứng **[OPEN]**:
- Chưa chạy lại cả 31 lượt `make eval-baselines`: việc này đổi lời ở ~30/31 lượt (ADR-074) mà không liên quan tới luật; lượt của Hà là lượt duy nhất mã mới đổi nước đi trong 31 lượt (đã chạy luật trên mọi lời của 16 vai: chỉ "cái có mẫu là mười ạ" được luật đọc). Chưa có người chấm lại K1–K5.
- Chạy 12 lần cho cách đọc cũ, 1 lần mỗi cách nói cho cách mới (tất định): số "3/12" là một mẫu nhỏ, không có khoảng tin cậy; đủ để nói cách đọc cũ hỏng thường xuyên với bốn câu này, không đủ để nói tỉ lệ chính xác.


## Hệ quả

- Câu trả lời đúng bằng thuộc tính của phân số được chấm đúng và công nhận, không còn phụ thuộc vào việc model có đọc ra hay không; nó cũng nhẹ hơn: không tốn model call nào.
- **[OPEN]** Luật chỉ phủ câu trắc nghiệm chọn giữa phân số trần: hai câu trong item bank (TP-CC-01, TP-PR-02). Câu trắc nghiệm khác (đọc số, hàng của chữ số, so sánh) mô tả phương án bằng lời; đường model vẫn chịu độ biến thiên cũ. Nếu cần phủ tổng quát, hướng sạch hơn là đưa danh sách phương án vào việc giao cho reader (đổi `READ_SYSTEM`, phải chạy lại eval), chưa làm.
- **[OPEN]** Số đo ở ADR-074 (4/11) là của đường không qua bộ nghe, còn phiên thật có thêm bộ nghe; hai đường đo khác nhau và `make eval-baselines` không đo đường của phiên thật. Chưa sửa script đo.
- **[OPEN]** Cả ba lời gia sư của Hà ở trên nhắc lại định nghĩa phân số thập phân sau câu đúng, trái với BRAIN-6 (ADR-042: không nối lại lý thuyết sau câu đúng). Đây là lời của bộ viết (`brain` / `constitution`), không phải của reader; chưa xử lý, là việc riêng nếu chủ dự án muốn.
- **[OPEN]** Luật không biết "một chục", "mười lăm", số có dấu phẩy ("mẫu là 10,5") và các cách gọi khác ("dưới gạch ngang"); những câu đó đi đường cũ.
