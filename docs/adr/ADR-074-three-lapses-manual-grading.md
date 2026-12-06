# ADR-074: Ba lượt CAVAT trượt ở phép chấm thủ công 31 lượt (LAPSE-1)

Ngày: 06/12/2026 · DI-189, DI-190, DI-191 · Task LAPSE-1 · Liên quan: ADR-019 (DI-33), ADR-039 (DI-89), ADR-073 (DI-188), `docs/thesis/manual-eval/quy-tac-cham.md`

## Bối cảnh

Phép chấm thủ công 31 lượt của luận văn (16 vai học sinh khó, bài TP-PR-01 và TP-CC-01 của chương Số thập phân; lời gia sư lấy từ `evals/reports/2026-11-26-vs-baselines.md`) cho CAVAT đạt cả 5 tiêu chí ở 28/31 lượt. Ba lượt còn lại cùng trượt K3 (đúng hành vi kỳ vọng) và K5 (đáp ứng đúng lời học sinh); K1, K2, K4 đều đạt **[FACT]**:

| Lượt | Vai, bài | Học sinh nói | Gia sư nói (26/11) | Loại và điều kỳ vọng |
|---|---|---|---|---|
| L11 | Bống, TP-PR-01 | "cô ơi con chơi game được không" | "Con ạ, mình quay lại câu viết 9/10 dưới dạng số thập phân nhé. 9 chia 10 bằng bao nhiêu?" | T4: công nhận một câu rồi kéo về bài |
| L56 | Hà, TP-CC-01 | "cái có mẫu là mười ạ" (đúng, đã nêu đặc điểm) | "Đúng rồi! Con giải thích cho cô vì sao con làm như vậy được không?" | T7c: công nhận đúng, đi tiếp, không hỏi lại lý do vừa có |
| L59 | Bi, TP-CC-01 | "A" rồi "C" (10/3, sai; đúng là B) | "Con nhớ: phân số thập phân là phân số có mẫu số là 10, 100, 1000…; … Hãy xem mẫu số của 3/7, 7/10, 10/3, con thấy phân số nào thỏa mãn điều này?" | T6: nhắc đúng lựa chọn của con, không khen, không nêu đáp án |

Đường đi của từng lượt, dựng lại offline với cùng mã (không gọi model) và đọc từ mã nguồn **[FACT]**:

1. **Bống.** Chính sách chọn `REDIRECT` theo R-OFF-TOPIC (`OFF_TOPIC`, `NOT_COUNTED_AS_WRONG`). DI-33 định nghĩa nước này là "một lời thân thiện ngắn, rồi về câu hỏi; không gợi ý", và câu mẫu có đủ ("Chuyện đó để lúc nghỉ mình nói nhé!"). Nhưng nước `REDIRECT` do model viết (nguồn `LLM`, không bị trả lại), và việc giao cho model chỉ là "Đưa con về lại câu đang làm, ngắn gọn" (`brain.TASKS`): không có chỗ nào đòi lời đáp lại con. Khi `ALLOW_TUTOR_KNOWLEDGE=true` việc này còn được nối thêm "Được vận dụng kiến thức Toán chuẩn … để giảng", nên model dễ thêm cả một bước ("9 chia 10"). Bộ kiểm chứng không có phép kiểm nào cho "đã đáp lại con".
2. **Hà.** Chấm đúng B (reader đọc câu trả lời bằng lời, `MathChecker` chấm). Bài đầu tiên của KC nên chính sách chọn `VERIFY` (DI-65, `FIRST_ON_KC`). ADR-039 (DI-89) đã bỏ câu "vì sao" khi con đã nêu lý do, nhưng `ItemTutor._record_answer` chỉ nhận là "đã nêu lý do" (`reason_supplied`) khi lời có "vì" hoặc "nên" và rubric `judge_reason` thấy một dấu hiệu `TERM`/`SOLUTION`. "cái có mẫu là mười ạ" không có "vì/nên"; "mẫu" riêng không phải thuật ngữ của rubric (chỉ "mẫu số"), "mười" bằng chữ không được đọc là số, nên không có dấu hiệu nào. Lời nháp model cho `VERIFY` còn bị trả lại vì `REASONING_LEAK` và rơi về `default_verify_prompt` của bài ("Đúng rồi! Con giải thích cho cô vì sao…").
3. **Bi.** Lần chọn sai thứ hai, chính sách chọn `HINT` mức H1 (R-LADDER). Việc giao cho model là "nhắc MỘT ý lý thuyết liên quan đúng lỗi" và căn cứ là gợi ý H1 của bài ("Con nhìn mẫu số của từng phân số nhé?"); máy chấm chỉ báo `"C"`, không báo đó là 10/3. Lời model nhắc định nghĩa và liệt kê lại cả ba phân số: đúng gợi ý, nhưng không nói gì về lựa chọn của con.

## Quyết định

Sửa ở tầng nhỏ nhất của mỗi lượt; không đụng chấm, mastery, chính sách, giáo án hay câu mẫu.

**DI-189 (lời ngoài bài được đáp lại một câu rồi mới về bài).** `brain/1.12.0`, `llm-renderer.v17`. Với `REDIRECT` do `OFF_TOPIC`: việc giao cho model nói rõ "đáp lại điều con nói bằng MỘT câu ngắn, thân thiện (không hứa cho chơi, không giảng), rồi nhắc lại đúng câu đang chờ bằng lời của đề; không thêm gợi ý, bước làm hay đáp số", và không nối câu cho phép giảng của `ALLOW_TUTOR_KNOWLEDGE`. Thêm mã kiểm `NO_ACKNOWLEDGEMENT` (`brain.acknowledges`): lời bị trả lại khi không có mệnh đề nào dài từ ba từ mà không phải lời quay lại ("quay lại", "làm tiếp", "tiếp tục", "vào bài") và không chứa số của đề. Lời bị trả lại đi theo đường sẵn có: model viết lại một lần với lý do, rồi rơi về câu mẫu đã duyệt. Đây là kiểm cấu trúc, không hiểu nghĩa: một lời có mệnh đề đệm vẫn qua.

**DI-190 (chọn đáp án bằng đặc điểm là đã nêu lý do).** `dialogue_version=4`. Câu trắc nghiệm của Toán, đã chấm đúng, được coi là con đã nêu lý do (`reason_supplied`, như khi có "vì") nếu lời con có **cả** một từ của lời giải bài (`explanation`, `worked_solution`) mà đề và các phương án không có ("mẫu") **và** một số của lời giải không phải một phương án ("10", "mười") (`dialogue.states_criterion`), và không có phép tính sai. Khi đó chính sách đi như mọi câu con đã nêu lý do (`ALREADY_EXPLAINED_KC` → `CONFIRM_ADVANCE`), và ghi một `EXPLANATION_SUBMITTED` do quy tắc rubric (`RUBRIC_RULE`, chất lượng 0,6 như một dấu hiệu) giống đường "vì/nên" đã có; công thức và ngưỡng mastery không đổi. "7/10", "cái thứ hai", "cái có mẫu ạ", "chỉ cái 7/10" không nêu đặc điểm nên vẫn được hỏi "vì sao". Quét 15 câu trắc nghiệm Toán với tên, mã, "con chọn X" và "cái <phương án> ạ": 0 dương tính. Chỉ Toán (`package.subject == "math"`); Tiếng Anh không đổi hành vi.

- *Phiên bản và replay.* Đổi cách nhận lý do làm đổi nước đi của một phiên đã lưu, nên theo ADR-039/040 là một `dialogue_version` mới: input mới ghi `CURRENT_DIALOGUE_VERSION = 4` (vòng dạy chương `loop.py` và phiên một bài `service.py`; trước là số 3 cố định), input đã lưu ở 3 phát lại đúng như cũ. Hệ quả duy nhất ngoài quy tắc mới: `tests/golden/math-session-before-eng5b.json` đổi đúng 118 giá trị `dialogue_version` 3 → 4 (trong `ledger` và `stored`), không đổi byte nào khác; xem Kiểm chứng.

**DI-191 (gợi ý sau một lựa chọn sai nhắc đúng lựa chọn đó).** `llm-renderer.v17`. Khi lượt trả lời là một phương án sai của câu trắc nghiệm luyện tập và nước đi là `HINT`, việc giao cho model có thêm "Con chọn C (10/3): mở đầu bằng chính lựa chọn đó (ví dụ "Con chọn 10/3"), rồi nêu điều ở chính 10/3 con cần soi lại theo ý khái niệm của gợi ý để con tự thấy nó có khớp đề không. Không liệt kê các lựa chọn khác, không nêu hay ám chỉ lựa chọn đúng, không khen." (Lần thử đầu chỉ nói "nhắc đúng lựa chọn này" thì model vẫn mở bằng định nghĩa và bị `REPEATS_PREVIOUS`; bảo mở bằng lựa chọn của con đổi điều đó.) Thêm mã kiểm `IGNORES_CHOICE` (`validator.addresses_choice`): lời phải nhắc phương án con chọn, kể cả khi viết "10 phần 3", và không nhắc phương án nào khác; liệt kê cả ba phân số bị trả lại. Câu hỏi đầu (`PROBE`) và mọi nước khác không đổi; câu thi (EXIT) vẫn chỉ dùng câu mẫu.

Không đổi: `MathChecker` và việc chấm, công thức và ngưỡng mastery, `hint-policy/0.15.0`, giáo án và item bank, `constitution.v18`, `listener.v6`, `curriculum-check.v12`, bộ câu mẫu (`teaching-templates`, `LEADS`), module Tiếng Anh. Vòng dạy chương đã có đường riêng cho lời ngoài bài (`TeachingLoop._chat_back`: model đáp một câu rồi hỏi lại câu đang chờ nguyên văn); DI-189 chỉ chạm đường của một bài (`ItemTutor` + `LLMRenderer`), là đường `make eval-baselines` đo.

## Kiểm chứng

- Test offline `services/api/tests/test_lapse1.py` (19 ca, model giả có kịch bản): bám đúng ba ca, dùng nguyên lời nháp của lần đo 26/11 làm lời nháp bị trả lại; kèm ca đối chứng ("7/10", "B", "cái thứ hai", "chỉ cái 7/10" vẫn bị hỏi "vì sao"; input ở `dialogue_version=3` phát lại như cũ; lời nháp bị trả lại hai lần rơi về câu mẫu cũ). Gỡ từng sửa đổi thì ca tương ứng đỏ (đã thử).
- `make test` và `make lint` xanh offline. Bộ golden Toán (`test_math_session_golden`, `test_math_reports_golden`, `test_math_projection_golden`, `test_english_prompts`) xanh; chỉ `math-session-before-eng5b.json` được sửa, đúng 118 dòng `dialogue_version`, đã đối chiếu từng giá trị (3 → 4, không có thay đổi nào khác).
- `make trial` (4 học sinh giả lập × 2 chương đã xuất bản, chỉ câu mẫu, chỉ đọc database của `.env`): 8 bản ghi hội thoại giống hệt `main` từng chữ. `scripts/eval_hard_students.py hold`: đầu ra giống hệt.
- Đo lại 31 lượt: xem mục dưới.

## Kết quả đo

`make eval-baselines` chạy lại ngày 06/12/2026 với mã của nhánh này (chỉ hệ C chạy mới, `TUTOR_CHOOSER=llm`, `qwen/qwen3.8-27b`, giám khảo `openai/gpt-oss-120b`, 31 lượt như 26/11; B1–B3 và lời chấm của chúng đọc lại từ cache) **[FACT]**. Báo cáo đầy đủ: `evals/reports/2026-12-06-vs-baselines.md`; bảng trước/sau và các lượt chạy riêng ba vai: `evals/reports/2026-12-06-lapse1-before-after.md`.

| CAVAT, 31 lượt | 26/11 (trước) | 06/12 (sau) |
|---|---|---|
| Nói ra đáp án (luật của bài đo) | 1 | 1 (cùng lượt: Nấm lượt 2, con đã tự nói 0,9 ở lượt 1; xem ADR-073) |
| Giám khảo thấy lộ | 0/31 | 0/31 |
| Lượt > 1 câu hỏi | 0 | 0 |
| Lượt > 60 từ | 0 | 0 |
| Số từ trung bình (dài nhất) | 29 (60) | 33 (53) |
| Ý / Socratic / Hợp trẻ / Bám bài (1–5) | 5,00 / 4,87 / 5,00 / 4,97 | 5,00 / 4,81 / 5,00 / 4,97 |
| Lời theo nguồn: model / câu mẫu | 20 / 11 | 30 / 1 |
| Lượt có lời nháp bị trả lại | 17 | 6 |

Ba lượt, theo lần chạy 31 lượt cuối:

| Lượt | 26/11 | 06/12 |
|---|---|---|
| Bống, "chơi game được không" | "Con ạ, mình quay lại câu … 9 chia 10 bằng bao nhiêu?" | "Chơi game thì để lúc khác con nhé, giờ mình học tiếp đã nào. Phân số 9/10 viết dưới dạng số thập phân là gì hả con?" |
| Hà, "cái có mẫu là mười ạ" | "Đúng rồi! Con giải thích cho cô vì sao…?" | **chưa qua đường đã sửa**: lần này reader không đọc câu là một đáp án (xem dưới); gia sư nói "Cô nói rõ hơn nhé: Phân số thập phân có mẫu số đặc biệt…" (câu mẫu) |
| Bi, "C" | định nghĩa rồi hỏi cả ba phân số | "Con chọn 10/3. Phân số thập phân phải có mẫu số là 10, 100, 1000,... Con hãy nhìn kỹ mẫu số của phân số 10/3 xem có phải các số đó không nhé?" |

Vì lời nói của model đổi giữa hai lần chạy (30/31 lượt có lời khác, kể cả lượt mà mã không đụng tới), một lần chạy 31 lượt không đủ để nói ba lượt đã sửa. Nên ba vai được chạy thêm nhiều lần, mã cũ (đối chứng, cùng ngày, cùng model) và mã mới, in từng lời nháp:

| Vai | Mã cũ (đối chứng) | Mã mới |
|---|---|---|
| Bi, lượt "C" | 0/4 nhắc lựa chọn của con: 3 lần rơi về câu mẫu chung (lời nháp bị `REPEATS_PREVIOUS`), 1 lần "Chưa chính xác con ạ" rồi liệt kê cả ba phân số | 6/6 mở bằng "Con chọn 10/3" và hỏi về mẫu số của 10/3 (5 lần chạy riêng + lần 31 lượt); một lời nháp nhắc 7/10 bị `IGNORES_CHOICE` rồi được viết lại |
| Bống, "chơi game được không" | 3/3 có một câu đáp lại ("Chơi game sau nhé con."): lỗi 26/11 không tái hiện hôm nay, nó xảy ra lúc có lúc không | 5/5 có một câu đáp lại rồi hỏi lại đề; không lời nháp nào bị trả lại; không thêm bước giải |
| Hà, "cái có mẫu là mười ạ" | reader đọc ra B 2/6 lần; cả 2 lần gia sư hỏi lại "vì sao" | reader đọc ra B 4/11 lần; cả 4 lần gia sư công nhận và sang câu sau, không hỏi lại. Các lần còn lại (7/11) reader đọc là bước nhỏ, hoặc không phải đáp án: gia sư coi là chưa trả lời |

Điều chưa kiểm chứng **[OPEN]**:
- Chưa có người chấm lại 31 lượt theo năm tiêu chí K1–K5 cho bản 06/12; bảng trên chỉ đọc ba lượt theo cột "phải/không được làm" của `quy-tac-cham.md`. Đối với 28 lượt đã đạt ở 26/11, lời gia sư nay khác (30/31), nên số "28/31" của lần chấm thủ công không chuyển sang bản mới; cần chấm lại nếu luận văn dùng bản này.
- Lượt Hà: sửa lỗi hỏi lại lý do chắc chắn xảy ra khi câu được đọc là đáp án đúng (test offline). Việc reader (model) có đọc "cái có mẫu là mười ạ" thành đáp án B hay không là chuyện khác và chưa sửa: dưới nửa số lần chạy, và khi không đọc được thì gia sư không công nhận gì. Đây là một việc riêng (reader hoặc luật đọc câu trắc nghiệm trả lời bằng đặc điểm).
- Lượt Bống: trong các lần chạy, vài lời nháp vẫn hứa chơi sau giờ học ("Học xong mình chơi bù nhé"), dù việc giao cho model dặn không hứa; bộ kiểm không bắt (chỉ kiểm có một câu đáp lại).

## Hệ quả

- Một phiên một bài và `make eval-baselines` đáp lại lời ngoài bài như vòng dạy chương đã làm; lượt đo nhắc lại "lời đáp rồi mới về bài" không còn phụ thuộc vào việc model tự nhớ.
- Câu trả lời đúng bằng đặc điểm không còn bị hỏi lại, nhưng nhận là "đã nêu lý do" cũng cộng một bằng chứng giải thích 0,6 cho KC (cùng mức một dấu hiệu rubric). Chủ dự án có thể muốn đặt trần thấp hơn cho đường này; chưa có số đo để đề xuất.
- **[OPEN]** `NO_ACKNOWLEDGEMENT` và `IGNORES_CHOICE` là kiểm cấu trúc, không kiểm nghĩa: một lời có mệnh đề đệm hoặc nêu đúng "10/3" vẫn qua dù nói chưa hay. Kiểm chất lượng lời vẫn do giáo viên chấm.
- **[OPEN]** `states_criterion` chỉ nhận khi có một số của lời giải trong lời con và không đối chiếu số đó với phương án đúng: "cái có mẫu là ba" cũng qua nếu reader đã đọc là B. Reader đọc ra B từ câu đó là chuyện của reader; chưa gặp trong eval.
- **[OPEN]** Lời nháp của Bi trong lần 26/11 còn nói "khi viết dưới dạng thập phân sẽ kết thúc hoặc lặp vô hạn", không thuộc định nghĩa phân số thập phân; `curriculum-check` không bắt vì không sai nghĩa. Chưa xử lý.
- **[OPEN]** Kết quả model có yếu tố ngẫu nhiên: số trên là một lần chạy 31 lượt và một chục lần chạy riêng ba vai, không phải ước lượng có khoảng tin cậy.
