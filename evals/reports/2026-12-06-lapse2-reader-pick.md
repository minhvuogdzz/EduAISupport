# LAPSE-2: câu chọn phân số bằng mẫu số/tử số, đo live trước và sau (06/12/2026)

`services/api/scripts/eval_reader_pick.py 3`, `qwen/qwen3.8-27b` (reader), `openai/gpt-oss-120b` (bộ nghe), bài TP-CC-01
("Phân số nào dưới đây là phân số thập phân: 3/7, 7/10 hay 10/3?", đáp án B). Mỗi cách nói chạy 3 lần với cách đọc cũ
(`dialogue_version` 4) và 1 lần với cách đọc mới (5, bằng luật, không model nên không đổi giữa các lần). "Đúng và đi
tiếp" = gia sư chấm B và chọn `CONFIRM_ADVANCE` (không hỏi lại "vì sao", không đưa về câu cũ, không giảng lại).
Bộ viết lời là câu mẫu: nước đi do chính sách quyết, chỉ reader tốn token.

| reader | dialogue_version | đúng và đi tiếp | số lần chạy | model call mỗi lần |
|---|---|---|---|---|
| phiên thật (bộ nghe trước) | 4 | 3/12 | 12 | 2 |
| phiên thật (bộ nghe trước) | 5 | 4/4 | 4 | 0 |
| `make eval-baselines` (không qua bộ nghe) | 4 | 3/12 | 12 | 1 |
| `make eval-baselines` (không qua bộ nghe) | 5 | 4/4 | 4 | 0 |

Theo cách nói (cách đọc cũ, 3 lần mỗi đường):

| Lời con | phiên thật, cũ | eval, cũ | mới (cả hai đường) |
|---|---|---|---|
| cái có mẫu là mười ạ | 1/3 | 2/3 | 1/1 |
| con chọn cái có mẫu số 10 | 2/3 | 1/3 | 1/1 |
| cái mẫu là 10 ạ | 0/3 | 0/3 | 1/1 |
| mẫu số là mười ạ | 0/3 | 0/3 | 1/1 |

Khi cách đọc cũ không ra B, gia sư làm một trong hai việc: `REDIRECT` ("Mình quay lại câu đang làm nhé", câu
đang chờ nguyên văn) hoặc `EXPLAIN` ("Cô nói rõ hơn nhé…"). Cả hai đều là coi câu trả lời đúng như chưa trả lời.
Phiên thật cũ: 9 trong 12 lần rơi vào hai việc đó (5 `EXPLAIN`, 4 `REDIRECT`); đường eval cũ: 9 trong 12 (1 `EXPLAIN`, 8 `REDIRECT`).

## Lượt của Hà trọn vẹn, có bộ viết lời của model (3 lần chạy, mã mới)

`live_ha.py` (nháp ở scratchpad, không vào repo): reader của đường eval, `LLMRenderer`, `qwen/qwen3.8-27b`. Cả 3 lần
`MESSAGE_READ` là `ANSWER B` nguồn `RULE`, nước đi `CONFIRM_ADVANCE`, không có dấu hỏi, không hỏi lại "vì sao":

- "Chính xác, con đã nhận diện rất đúng mẫu số là 10. Phân số thập phân là phân số có mẫu số là 10, 100, 1000... Giờ cô trò mình cùng chuyển sang câu tiếp theo nhé."
- "Con nêu rất chính xác, phân số thập phân là phân số có mẫu số là 10, 100, 1000... Giờ cô trò mình cùng chuyển sang câu tiếp theo nhé." (2 lời nháp đầu bị `INTELLIGENCE_PRAISE`)
- "Con nêu rất chính xác, phân số thập phân là phân số có mẫu số là 10, 100, 1000... Cô trò mình cùng chuyển sang câu tiếp theo nhé." (1 lời nháp bị `INTELLIGENCE_PRAISE`)

Cả ba lời đều nhắc lại định nghĩa sau câu đúng (BRAIN-6, ADR-042, nói không nối lại lý thuyết sau câu đúng); chưa xử lý, xem ADR-075.
