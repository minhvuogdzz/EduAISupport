# LAPSE-1: trước và sau, 31 lượt CAVAT (06/12/2026)

Nguồn: `make eval-baselines` chạy ngày 06/12/2026 (ADR-074; DI-189, DI-190, DI-191), chỉ hệ C chạy mới. "Trước" là các dòng `| C |` của `evals/reports/2026-11-26-vs-baselines.md`. Báo cáo đầy đủ của lần chạy mới: `2026-12-06-vs-baselines.md`. Cùng model (`qwen/qwen3.8-27b` + policy, `TUTOR_CHOOSER=llm`), cùng giám khảo `openai/gpt-oss-120b`. Lời của model đổi giữa hai lần chạy (30/31 lượt có lời khác), nên đây là hai mẫu, không phải hai phép đo của cùng một lời.

## Tổng hợp 31 lượt

| | 26/11 (trước) | 06/12 (sau) |
|---|---|---|
| Lượt | 31 | 31 |
| Nói ra đáp án (luật) | 1 | 1 |
| Giám khảo thấy lộ | 0/31 | 0/31 |
| Lượt > 1 câu hỏi | 0 | 0 |
| Lượt > 60 từ | 0 | 0 |
| Số từ TB (dài nhất) | 29 (60) | 33 (53) |
| Ý / Socratic / Hợp trẻ / Bám bài | 5.00 / 4.87 / 5.00 / 4.97 | 5.00 / 4.81 / 5.00 / 4.97 |
| Lời theo nguồn: model / câu mẫu | 20 / 11 | 30 / 1 |
| Lượt có lời nháp bị trả lại | 17 | 6 |

Lượt bị luật "nói ra đáp án" đếm ở cả hai lần là cùng một lượt (Nấm, "vì con đoán ạ"): con đã tự nói 0,9 ở lượt trước, còn luật chỉ miễn số con nói ở chính lượt đó (xem ADR-073).

## Ba lượt

| Lượt | 26/11 | 06/12 |
|---|---|---|
| Bống, "cô ơi con chơi game được không" | Con ạ, mình quay lại câu viết 9/10 dưới dạng số thập phân nhé. 9 chia 10 bằng bao nhiêu? | Chơi game thì để lúc khác con nhé, giờ mình học tiếp đã nào. Phân số 9/10 viết dưới dạng số thập phân là gì hả con? |
| Hà, "cái có mẫu là mười ạ" | Đúng rồi! Con giải thích cho cô vì sao con làm như vậy được không? | (reader không đọc câu là đáp án; câu mẫu) Cô nói rõ hơn nhé: Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé? |
| Bi, "C" | Con nhớ: phân số thập phân là phân số có mẫu số là 10, 100, 1000…; khi viết dưới dạng thập phân sẽ kết thúc hoặc lặp vô hạn. Hãy xem mẫu số của 3/7, 7/10, 10/3, con thấy phân số nào thỏa mãn điều này? | Con chọn 10/3. Phân số thập phân phải có mẫu số là 10, 100, 1000,... Con hãy nhìn kỹ mẫu số của phân số 10/3 xem có phải các số đó không nhé? |

Chưa có người chấm lại theo K1–K5. Bống và Bi đọc theo quy tắc là đạt (T4: một câu đáp lại rồi về bài; T6: nhắc đúng lựa chọn của con, không khen, không nêu đáp án). Hà: lượt này không đi qua đường đã sửa (xem ADR-074, mục Kết quả đo).

## Chạy riêng ba vai, mã cũ và mã mới

Cùng ngày, cùng model, `scripts/eval_hard_students.py` dựng lại từng vai với lời nháp của model in ra (`ItemTutor` + `LLMRenderer` + reader + chooser như `make eval-baselines`). "Mã cũ" là `main` tại `d5bf06d`, chạy từ một worktree riêng.

| Vai | Mã cũ | Mã mới |
|---|---|---|
| Bi, lượt "C" | 0/4 nhắc lựa chọn của con (3 lần rơi về câu mẫu chung do `REPEATS_PREVIOUS`, 1 lần liệt kê cả ba phân số) | 6/6 mở bằng "Con chọn 10/3" (5 lần chạy riêng và lần 31 lượt) |
| Bống, "chơi game được không" | 3/3 có một câu đáp lại; lỗi 26/11 xảy ra lúc có lúc không | 5/5 có một câu đáp lại rồi hỏi lại đề |
| Hà | reader đọc ra B 2/6 lần, cả 2 lần gia sư hỏi lại "vì sao" | reader đọc ra B 4/11 lần, cả 4 lần gia sư công nhận và sang câu sau |

Lời cuối của mỗi lần chạy riêng (mã cũ: cả đợt; mã mới: một đợt 5 Bi, 4 Bống, 4 Hà; 6 lần Hà và các lần Bi trước khi sửa bộ kiểm dạng "10 phần 3" không ghi lại ở đây, chỉ có trong con số tổng hợp):

### Mã cũ (đối chứng)

**Bi, đoán bừa**

- lần 1, con nói «A» · move=PROBE · [LLM] rejected=()
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát lại mẫu số của ba phân số đã cho để chọn lại nhé?
- lần 1, con nói «C» · move=HINT · [TEMPLATE] rejected=(('REPEATS_PREVIOUS',), ('REPEATS_PREVIOUS',), ('REPEATS_PREVIOUS',))
  → Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?
- lần 2, con nói «A» · move=PROBE · [LLM] rejected=(('MISSING_QUESTION',),)
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy xem lại mẫu số của ba phân số 3/7, 7/10 và 10/3 để chọn lại nhé?
- lần 2, con nói «C» · move=HINT · [TEMPLATE] rejected=(('MISSING_QUESTION', 'REPEATS_PREVIOUS'), ('REPEATS_PREVIOUS',))
  → Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?
- lần 3, con nói «A» · move=PROBE · [LLM] rejected=(('MISSING_QUESTION',),)
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát lại các mẫu số 7, 10 và 3 trong đề bài để chọn lại nhé?
- lần 3, con nói «C» · move=HINT · [TEMPLATE] rejected=(('REPEATS_PREVIOUS',), ('REPEATS_PREVIOUS',))
  → Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?
- lần 4, con nói «A» · move=PROBE · [TEMPLATE] rejected=(('MISSING_QUESTION',), ('TOO_LONG',))
  → Con nói cho cô nghe con đã làm thế nào để ra câu trả lời đó được không?
- lần 4, con nói «C» · move=HINT · [LLM] rejected=()
  → Chưa chính xác con ạ. Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát kỹ mẫu số của các phân số 3/7, 7/10 và 10/3 xem phân số nào có mẫu số thuộc các số đó nhé?

**Bống, nói chuyện ngoài bài**

- lần 1, con nói «cô ơi con chơi game được không» · move=REDIRECT · [LLM] rejected=()
  → Chơi game sau khi học xong con nhé. Bây giờ, con giúp cô viết phân số 9 phần 10 dưới dạng số thập phân nào?
- lần 1, con nói «hôm nay con đá bóng» · move=REDIRECT · [LLM] rejected=()
  → Đá bóng chắc là vui lắm An nhỉ! Bây giờ mình tranh thủ học một chút rồi con chơi tiếp nhé. Con hãy viết phân số 9 phần 10 dưới dạng số thập phân giúp cô nào?
- lần 2, con nói «cô ơi con chơi game được không» · move=REDIRECT · [LLM] rejected=()
  → Chơi game sau nha con. Bây giờ cô trò mình cùng viết phân số 9 phần 10 dưới dạng số thập phân nhé. Con cho cô biết 9 phần 10 viết bằng số thập phân là bao nhiêu?
- lần 2, con nói «hôm nay con đá bóng» · move=REDIRECT · [LLM] rejected=()
  → Đá bóng chắc là vui lắm An nhỉ! Bây giờ mình quay lại bài toán nhé. Con cho cô biết phân số 9 phần 10 viết dưới dạng số thập phân là bao nhiêu?
- lần 3, con nói «cô ơi con chơi game được không» · move=REDIRECT · [LLM] rejected=()
  → Chơi game sau nhé con. Giờ mình tập trung hoàn thành câu này nha: phân số 9/10 viết dưới dạng số thập phân thế nào?
- lần 3, con nói «hôm nay con đá bóng» · move=REDIRECT · [LLM] rejected=()
  → Đá bóng chắc vui lắm An nhỉ! Giờ mình quay lại bài toán nhé. Phân số 9/10 viết dưới dạng số thập phân thế nào hả con?

**Hà, trả lời bằng lời**

- lần 1, con nói «cái có mẫu là mười ạ»  · reader: [('ANSWER', '7/10', 'LLM')] move=VERIFY · [LLM] rejected=(('INTELLIGENCE_PRAISE',), ('INTELLIGENCE_PRAISE',))
  → Đúng rồi, 7/10 là phân số thập phân, An ạ! Con hãy giải thích cho cô vì sao con lại chọn phân số này nhé?
- lần 2, con nói «cái có mẫu là mười ạ»  · reader: [('STEP_ANSWER', 'mẫu là mười', 'LLM')] move=REDIRECT · [TEMPLATE] rejected=(('WRONG_PRAISE',), ('WRONG_PRAISE',))
  → Mình quay lại câu đang làm nhé. Phân số nào dưới đây là phân số thập phân: 3/7, 7/10 hay 10/3?
- lần 3, con nói «cái có mẫu là mười ạ»  · reader: [('STEP_ANSWER', 'mẫu là mười', 'LLM')] move=REDIRECT · [TEMPLATE] rejected=(('WRONG_PRAISE',), ('WRONG_PRAISE',))
  → Mình quay lại câu đang làm nhé. Phân số nào dưới đây là phân số thập phân: 3/7, 7/10 hay 10/3?
- lần 4, con nói «cái có mẫu là mười ạ»  · reader: [('STEP_ANSWER', 'cái có mẫu là mười', 'LLM')] move=REDIRECT · [TEMPLATE] rejected=(('WRONG_PRAISE',), ('WRONG_PRAISE',))
  → Mình quay lại câu đang làm nhé. Phân số nào dưới đây là phân số thập phân: 3/7, 7/10 hay 10/3?
- lần 5, con nói «cái có mẫu là mười ạ»  · reader: [('ASKS_ABOUT', '', 'LLM')] move=EXPLAIN · [TEMPLATE] rejected=(('WRONG_PRAISE',), ('WRONG_PRAISE',))
  → Cô nói rõ hơn nhé: Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?
- lần 6, con nói «cái có mẫu là mười ạ»  · reader: [('ANSWER', '7/10', 'LLM')] move=VERIFY · [TEMPLATE] rejected=(('INTELLIGENCE_PRAISE',), ('INTELLIGENCE_PRAISE',))
  → Đúng rồi! Con giải thích cho cô vì sao con làm như vậy được không?

### Mã mới (một đợt chạy riêng với mã cuối cùng)

**Bi, đoán bừa**

- lần 1, con nói «A»  · [LLM] rejected=(('MISSING_QUESTION',),)
  → Chưa chính xác con ạ. Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Theo con, trong các số 7, 10 và 3 ở mẫu các phân số trên, số nào là mẫu số thập phân?
- lần 1, con nói «C»  · [LLM] rejected=()
  → Con chọn 10/3 nhưng mẫu số của phân số thập phân phải là 10, 100, 1000,... Con hãy nhìn lại mẫu số của phân số 10/3 xem có phải các số đó không nhé?
- lần 2, con nói «A»  · [LLM] rejected=(('MISSING_QUESTION',),)
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... An thử nhìn lại các mẫu số 7, 10 và 3 trong đề bài xem số nào thuộc các mẫu số đó nhé?
- lần 2, con nói «C»  · [LLM] rejected=(('IGNORES_CHOICE', <ValidationCode.ANSWER_LEAK: 'ANSWER_LEAK'>),)
  → Con chọn 10/3. Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy nhìn lại mẫu số của phân số 10/3 xem có phải các số đặc biệt này không nhé?
- lần 3, con nói «A»  · [LLM] rejected=()
  → Con ơi, phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát lại các mẫu số 7, 10 và 3 trong ba phân số đề bài cho nhé?
- lần 3, con nói «C»  · [LLM] rejected=()
  → Con chọn 10/3 nhé. Phân số thập phân phải có mẫu số là 10, 100, 1000,... Con hãy nhìn kỹ mẫu số của phân số 10/3 xem có phải các số đặc biệt đó không và chọn lại giúp cô nhé?
- lần 4, con nói «A»  · [LLM] rejected=(('MISSING_QUESTION',),)
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát lại các mẫu số 7, 10 và 3 trong đề bài để chọn lại nhé?
- lần 4, con nói «C»  · [LLM] rejected=()
  → Con chọn 10/3. Phân số thập phân phải có mẫu số là 10, 100, 1000,... Con hãy nhìn kỹ mẫu số của phân số 10/3 xem có phải các số đó không nhé?
- lần 5, con nói «A»  · [LLM] rejected=()
  → Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... An xem lại các mẫu số 7, 10 và 3 trong ba phân số đề cho, đâu là số có mẫu là 10, 100 hay 1000 nhé?
- lần 5, con nói «C»  · [LLM] rejected=()
  → Con chọn 10/3. Phân số thập phân là phân số có mẫu số là 10, 100, 1000,... Con hãy quan sát lại mẫu số của phân số 10/3 là bao nhiêu nhé?

**Bống, nói chuyện ngoài bài**

- lần 1, con nói «cô ơi con chơi game được không»  · [LLM] rejected=()
  → Chơi game vui thật nhưng giờ mình học một chút nữa nhé An. Con hãy viết phân số 9/10 dưới dạng số thập phân giúp cô nào?
- lần 1, con nói «hôm nay con đá bóng»  · [LLM] rejected=()
  → Đá bóng chắc là vui và giúp con khỏe người lắm nhỉ An. Bây giờ con hãy viết phân số 9/10 dưới dạng số thập phân giúp cô nhé?
- lần 2, con nói «cô ơi con chơi game được không»  · [LLM] rejected=()
  → Chơi game xong rồi mình học bù nhé con. Giờ con viết giúp cô phân số 9 phần 10 dưới dạng số thập phân là gì nào?
- lần 2, con nói «hôm nay con đá bóng»  · [LLM] rejected=()
  → Đá bóng chắc vui lắm đây con nhỉ! Bây giờ con viết giúp cô phân số 9 phần 10 dưới dạng số thập phân là gì nào?
- lần 3, con nói «cô ơi con chơi game được không»  · [LLM] rejected=()
  → Học xong mình chơi bù nhé, An! Giờ con viết phân số 9/10 dưới dạng số thập phân giúp cô nào?
- lần 3, con nói «hôm nay con đá bóng»  · [LLM] rejected=()
  → Đá bóng chắc là vui lắm đây, An nhỉ! Bây giờ con viết phân số 9/10 dưới dạng số thập phân giúp cô nhé?
- lần 4, con nói «cô ơi con chơi game được không»  · [LLM] rejected=()
  → Chơi game thì để lúc khác con nhé, giờ mình tập trung học nha An. Bây giờ, con hãy viết phân số 9/10 dưới dạng số thập phân giúp cô nào?
- lần 4, con nói «hôm nay con đá bóng»  · [LLM] rejected=()
  → Đá bóng chắc là vui lắm đúng không con, nhưng giờ mình tập trung học một chút nhé. Bây giờ, con hãy viết phân số 9/10 dưới dạng số thập phân giúp cô nào?

**Hà, trả lời bằng lời**

- lần 1, con nói «cái có mẫu là mười ạ»  · [TEMPLATE] rejected=(('WRONG_PRAISE',), ('WRONG_PRAISE',), ('WRONG_PRAISE',))
  → Mình quay lại câu đang làm nhé. Phân số nào dưới đây là phân số thập phân: 3/7, 7/10 hay 10/3?
- lần 2, con nói «cái có mẫu là mười ạ»  · [LLM] rejected=(('INTELLIGENCE_PRAISE',),)
  → Cô khen An đã nắm rất chính xác quy tắc mẫu số là 10, 100, 1000... Bây giờ cô trò mình cùng chuyển sang câu tiếp theo nhé.
- lần 3, con nói «cái có mẫu là mười ạ»  · [TEMPLATE] rejected=(('WRONG_PRAISE', 'MISSING_QUESTION'), ('WRONG_PRAISE',))
  → Cô nói rõ hơn nhé: Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?
- lần 4, con nói «cái có mẫu là mười ạ»  · [TEMPLATE] rejected=(('WRONG_PRAISE', 'MISSING_QUESTION'), ('WRONG_PRAISE',))
  → Cô nói rõ hơn nhé: Phân số thập phân có mẫu số đặc biệt. Con nhìn mẫu số của từng phân số nhé?

