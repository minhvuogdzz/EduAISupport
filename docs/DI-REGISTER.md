# Bảng tổng hợp các diễn giải khai báo (DI)

Lập ngày 16/12/2026. DI là công thức, ngưỡng hay quy ước mà hai khung đánh giá không quy định, do đồ án tự đặt và phải khai báo.

Cột **Trạng thái** chỉ ghi điều tài liệu trong kho đã ghi tính đến ngày lập:

| Trạng thái | Nghĩa | Số mục |
|---|---|---|
| Đã duyệt | Tài liệu ghi chủ dự án đã duyệt | 16 |
| Chủ dự án quyết định | Nội dung là quyết định do chủ dự án đưa ra | 2 |
| Chờ duyệt | Tài liệu ghi còn chờ duyệt, hoặc ADR còn ở mức đề xuất | 34 |
| Chưa ghi | Không thấy ghi trạng thái; không có nghĩa là bị bác | 134 |
| **Tổng** | | **186** |

Số không có trong bảng: DI-9, DI-10 đã bỏ cùng khung Tiếng Anh cũ; DI-117 đến DI-119 và DI-147 không thấy định nghĩa; DI-193 nằm ở nhánh LAPSE-3 chưa merge.

Duyệt hay sửa một DI thì ghi vào ADR hoặc kế hoạch nêu ở cột Nguồn, rồi cập nhật bảng này.

## A. Mức hiểu bài, qua bài và hiển thị (Toán)

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 1 | Chiều thiếu bằng chứng bị loại, các trọng số còn lại được chuẩn hóa lại | Blueprint 09 | Chưa ghi |
| 2 | Hệ số độc lập của các bậc gợi ý không có trong khung: nội suy giữa các giá trị đã cho | Mã nguồn | Chưa ghi |
| 3 | Lỗi ngoài các loại khung nêu được tính điểm 0 | Mã nguồn | Chưa ghi |
| 4 | Trọng số theo độ khó: đúng 0,5 + d, sai 1,5 − d | ADR-060 | Chưa ghi |
| 5 | Trọng số bằng chứng nhân mức độc lập, tối thiểu 0,3 | ADR-060 | Chưa ghi |
| 6 | Cổng theo chiều: nhãn khái niệm và vận dụng đòi bằng chứng của chiều tương ứng | Blueprint 09 | Chưa ghi |
| 7 | Độ tin cậy dưới 30 thì hiển thị "chưa đủ dữ liệu" | Blueprint 09 | Chưa ghi |
| 8 | Ánh xạ dải điểm của khung sang sáu mức | Blueprint 09 | Chờ duyệt |
| 11 | Cách tính độ tin cậy của điểm | Blueprint 09 | Chưa ghi |
| 12 | Thuật toán cập nhật mức hiểu bản 1 | Blueprint 09 | Chưa ghi |
| 13 | Công thức nguy cơ quên theo số ngày chưa ôn | Blueprint 09 | Chưa ghi |
| 14 | Trạng thái định tính chia sẻ với phụ huynh | Mã nguồn | Chưa ghi |
| 15 | Điều kiện qua bài: mức 4 và cổng "đã hiểu" | Kế hoạch v1 | Chờ duyệt |
| 16 | Điểm khởi đầu của bài mới lấy từ các bài tiên quyết | Kế hoạch v1 | Chờ duyệt |
| 17 | Tham số của truy xuất lai | Kế hoạch v1 | Chờ duyệt |
| 18 | Các tham số khác của phép tính mức hiểu theo bài | Kế hoạch v1 | Chưa ghi |
| 19 | Tham số của chính sách dạy theo bài | Kế hoạch v1 | Chưa ghi |
| 20 | Nhóm tham số hiển thị ở giao diện (DI-20 đến DI-31) | Kế hoạch v1 | Chưa ghi |
| 21 | Điểm tổng và phủ kiến thức | Kế hoạch v1 | Chưa ghi |
| 22 | Điểm mỗi chiều trên cả chương (biểu đồ radar) | Kế hoạch v1 | Chưa ghi |
| 23 | Điểm mạnh từ 75, điểm yếu dưới 60 | Kế hoạch v1 | Chưa ghi |
| 24 | Xu hướng: chênh từ 3 điểm là tiến bộ hoặc giảm | Kế hoạch v1 | Chưa ghi |
| 25 | Tốc độ học theo tuần | Kế hoạch v1 | Chưa ghi |
| 26 | Dòng thời gian điểm theo ngày | Kế hoạch v1 | Chưa ghi |
| 27 | Nhóm kiến thức | Kế hoạch v1 | Chưa ghi |
| 28 | Lỗi tái diễn | Kế hoạch v1 | Chưa ghi |
| 29 | Thời gian học: khoảng giữa hai sự kiện, tối đa 5 phút mỗi khoảng | Kế hoạch v1 | Chưa ghi |
| 30 | Ngày học theo giờ Việt Nam | Kế hoạch v1 | Chưa ghi |
| 31 | Nhãn "Chưa học" và "Đang học" | Kế hoạch v1 | Chưa ghi |

## B. Hiểu học sinh và truy xuất

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 32 | Nhóm luật hiểu học sinh trước khi chấm (DI-32 đến DI-38) | ADR-019 | Chờ duyệt (ADR-019) |
| 33 | Nói ngoài bài: đáp ngắn rồi hỏi lại, không tính lượt | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 34 | Hỏi lại nghĩa và xử lý cảm xúc | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 35 | Chỉ hỏi "gợi ý hay tự thử" một lần mỗi câu | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 36 | Đòi đáp án: từ chối có lý do rồi gợi ý mức tiếp | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 37 | Thang gợi ý theo loại câu | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 38 | Hỏi lại và lạc đề | Kế hoạch v1 | Chờ duyệt (ADR-019) |
| 39 | Câu học sinh tự hỏi được trả lời từ tài liệu | Kế hoạch v1 | Chờ duyệt |
| 40 | Kiểm chứng lời mô hình theo nguồn | Kế hoạch v1 | Chờ duyệt |
| 41 | Cách xử lý câu đáng lo ngại | Kế hoạch v1 | Chờ duyệt |
| 42 | Gia sư đọc theo ngữ cảnh | ADR-022 | Chờ duyệt |

## C. Đọc tài liệu và dựng giáo án

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 43 | Đọc tài liệu từng trang có kiểm chứng | ADR-023 | Chờ duyệt |
| 44 | Kiểm đáp án của ngân hàng câu nháp | ADR-024 | Chờ duyệt |
| 45 | Dựng phương án dạy nháp từ tài liệu | ADR-025 | Chờ duyệt |
| 46 | Phần do mô hình soạn thêm | ADR-026 | Chờ duyệt |
| 47 | Duyệt thay theo ủy quyền và đọc đáp án | Kế hoạch v1 | Chưa ghi |

## D. Chấm, gợi ý và vòng dạy

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 48 | Chấm tất định câu đáp án mở bằng các ý bắt buộc | Kế hoạch v1 | Chưa ghi |
| 49 | Chọn câu bù dạng còn thiếu | Kế hoạch v1 | Chưa ghi |
| 50 | Phạm vi truy xuất trên chương đã phát hành | Kế hoạch v1 | Chờ duyệt (ADR-029 còn ở mức đề xuất) |
| 51 | Tra nguồn chính thống khi tài liệu không trả lời | ADR-029 | Chờ duyệt (ADR-029 còn ở mức đề xuất) |
| 52 | Hỏi lại kiến thức bài trước | Kế hoạch v1 | Chưa ghi |
| 53 | Nhắc bài gốc khi làm bài sai | Kế hoạch v1 | Chưa ghi |
| 54 | Nhận ra lỗi sai điển hình của chương | Kế hoạch v1 | Chưa ghi |
| 55 | Chấm bước "vì sao" | Kế hoạch v1 | Chưa ghi |
| 56 | Làm lại câu bù dạng | Kế hoạch v1 | Chưa ghi |
| 57 | Định tuyến câu hỏi về bài trước | Kế hoạch v1 | Chưa ghi |
| 58 | Chấm câu trả lời viết hoặc nói bằng chữ | Kế hoạch v1 | Chưa ghi |
| 59 | Thành thạo tạm thời khi M từ 85 | Kế hoạch v1 | Chưa ghi |
| 60 | Mô hình được viết lời trong buổi học | Kế hoạch v1 | Chưa ghi |
| 61 | Dành lượt gọi mô hình cho chiến lược quan trọng | Kế hoạch v1 | Chờ duyệt (ADR-031 còn ở mức đề xuất) |
| 62 | Mô hình chọn chiến lược trong giới hạn của chính sách | ADR-031 | Chờ duyệt (ADR-031) |
| 63 | Gia sư không nhại lời học sinh như lời của mình | Kế hoạch v1 | Chưa ghi |
| 64 | Phản ví dụ nói rõ lý do, lần sau đổi ví dụ | Kế hoạch v1 | Chưa ghi |
| 65 | Hỏi "vì sao" tùy học sinh đã vững kiến thức chưa | Kế hoạch v1 | Đã duyệt (22/10/2026) |
| 66 | Gia sư từng câu đọc mô hình người học | Kế hoạch v1 | Chưa ghi |
| 67 | Bước trung gian đúng không bị chấm sai | Kế hoạch v1 | Chưa ghi |
| 68 | Không khen "Đúng rồi" khi chưa giải thích được | Kế hoạch v1 | Chưa ghi |
| 69 | Câu hỏi ngắn không có dấu hỏi vẫn là câu hỏi | Kế hoạch v1 | Chưa ghi |
| 70 | Câu mẫu là mục tiêu của lượt, không phải chữ phải giữ | Kế hoạch v1 | Chưa ghi |
| 71 | Trần 40 lần gọi mô hình mỗi buổi | Kế hoạch v1 | Chưa ghi |
| 72 | Bộ kiểm gợi ý soạn từ tài liệu | Kế hoạch v1 | Chưa ghi |
| 73 | Đơn vị diện tích trong bộ kiểm đáp án và trang duyệt | Kế hoạch v1 | Chưa ghi |
| 74 | Duyệt hay bác gợi ý là duyệt hay bác đúng chữ đã đọc | Kế hoạch v1 | Chưa ghi |
| 75 | Một tiết hết câu mà chưa qua không làm hết buổi | Kế hoạch v1 | Chủ dự án quyết định (26/10/2026) |
| 76 | "Không", "chưa" đứng một mình nghĩa là không biết | Kế hoạch v1 | Chưa ghi |
| 77 | Vài chữ không đọc được: hỏi một lần rồi giúp | Kế hoạch v1 | Chờ duyệt |
| 78 | Mô hình đoán ý định, chính sách quyết định | Kế hoạch v1 | Chưa ghi |
| 79 | Câu có thuật ngữ Toán ngoài kho đoạn là ngoài chương | Kế hoạch v1 | Chưa ghi |
| 80 | Hết tiết thì dạy lại tiết yếu một lần bằng ví dụ khác | Kế hoạch v1 | Chủ dự án quyết định (26/10/2026; riêng ngân sách lượt hai còn chờ duyệt) |
| 81 | Lời khen đúng và dẫn lời của mô hình trong vòng dạy | Kế hoạch v1 | Chưa ghi |
| 82 | Chưa hiểu thì được giảng lại một lần rồi cô chốt ý | Kế hoạch v1 | Chờ duyệt (số lần giữ lại) |
| 83 | Chấm lời lý thuyết và "nói lại" theo nghĩa | Kế hoạch v1 | Chờ duyệt (chuỗi mô hình dùng để chấm) |

## E. Hội thoại, mô hình và bộ chọn chiến lược

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 84 | Mô hình trả lời học sinh thay vì đọc câu mẫu | ADR-034 | Chờ duyệt (ADR-034) |
| 85 | Ngưỡng ghép hình với câu hỏi | ADR-037 | Chờ duyệt (ngưỡng kỹ thuật) |
| 86 | Giải thích theo nghĩa, mở rộng nguồn có giới hạn | ADR-038 | Chưa ghi |
| 87 | Lượt chào hỏi không phải bài làm | ADR-038 | Chưa ghi |
| 88 | Đọc đúng bước đang hỏi | ADR-039 | Chưa ghi |
| 89 | Giảng và công nhận thay vì hỏi lặp | ADR-039 | Chưa ghi |
| 90 | Trần 160 lần gọi cho cả chương | ADR-039 | Chưa ghi |
| 91 | Nghe lời học sinh trước khi áp luật | ADR-040 | Chưa ghi |
| 92 | Được giảng bằng kiến thức ngoài tài liệu trong chủ đề | ADR-040 | Chưa ghi |
| 93 | Quyền giảng gắn với câu đang học | ADR-040 | Chưa ghi |
| 94 | Hiểu hành động hội thoại, giữ quyền chấm | ADR-041 | Chưa ghi |
| 95 | Hồi đúng loại hạn mức đã hết | ADR-041 | Chưa ghi |
| 96 | Nói ngắn, ấm, bám vào bằng chứng | ADR-042 | Chưa ghi |
| 97 | Tìm trang mới, đọc nguồn gốc và kiểm lời giảng | ADR-043 | Chưa ghi |
| 98 | Lời tiếp nhận quay về việc học đang chờ | ADR-044 | Chưa ghi |
| 99 | Mô hình không phản hồi thì nghỉ, nhân đôi tới 5 phút | ADR-057 | Chưa ghi |
| 100 | Chờ tối đa 15 giây rồi thử lại khi chỉ bị hạn mức ngắn | ADR-057 | Chưa ghi |
| 101 | Ngữ cảnh chín số của bandit | ADR-058 | Chưa ghi |
| 102 | LinUCB với α = 0,5 và ε = 0,1 | ADR-058 | Chưa ghi |
| 103 | Phần thưởng: đúng 1, một phần 0,5, sai 0, trừ theo mức giúp | ADR-058 | Chưa ghi |
| 104 | Trạng thái bandit là phép gập của sự kiện | ADR-058 | Chưa ghi |
| 105 | Gộp "ôn nền" và "giảng" thành một bước | ADR-059 | Chưa ghi |

## F. Tiếng Anh

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 106 | Ánh xạ đánh giá Tiếng Anh và "dạng câu hỏi" | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 107 | Phân loại lỗi Tiếng Anh và điểm phạt | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 108 | Đúng sau mẫu không bằng đúng độc lập | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 109 | Ngưỡng độ tin cậy nhận dạng giọng nói | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 110 | Chuẩn hóa câu trả lời của bộ chấm Tiếng Anh | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 111 | Cổng và quy tắc qua bài Tiếng Anh | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 112 | Thang gợi ý Tiếng Anh tám bậc | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 113 | Một bảng trạng thái định tính chung cho hai môn | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 114 | Chỉ số hiển thị riêng của Tiếng Anh | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 115 | Cỡ tập đánh giá 200 câu và 60 lượt nói | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 116 | Ngưỡng nghiệm thu bộ chấm Tiếng Anh | ADR-060 | Đã duyệt (mặc định, 12/11/2026 (ADR-060)) |
| 120 | Dữ liệu cũ không ghi môn được coi là Toán | ADR-061 | Chưa ghi |
| 121 | Bộ đọc chữ theo từng môn | ADR-061 | Chưa ghi |
| 122 | Luật Toán chỉ chạy cho Toán | ADR-061 | Chưa ghi |
| 123 | Trang truy xuất của giáo viên mặc định là Toán | ADR-061 | Chưa ghi |
| 124 | Đường gọi không nêu môn mặc định là Toán | ADR-062 | Chưa ghi |
| 125 | Nghĩa dữ liệu của câu cụm từ và trật tự từ | ADR-062 | Chưa ghi |
| 126 | Nguồn câu, trạng thái đáp án và duyệt | ADR-062 | Chưa ghi |
| 127 | Lớp lỗi của các hiểu lầm Unit 11 | ADR-062 | Chưa ghi |
| 128 | Chi tiết chuẩn hóa của bộ chấm Tiếng Anh | ADR-063 | Đã duyệt (mặc định (ADR-063)) |
| 129 | Mẫu lỗi chung và lớp lỗi theo nút | ADR-063 | Đã duyệt (mặc định (ADR-063)) |
| 130 | Độ tin cậy giọng nói trong phép tính mức hiểu | ADR-063 | Đã duyệt (mặc định (ADR-063)) |
| 131 | Cùng làm và chọn phiên bản chính sách | ADR-063 | Đã duyệt (mặc định (ADR-063)) |
| 132 | Ngôn ngữ nhận dạng theo bước và cách tính độ tin cậy | ADR-064 | Chưa ghi |
| 133 | Lời cô Tiếng Anh gửi giọng đọc | ADR-064 | Chưa ghi |
| 134 | Cô xin nói lại khi nghe chưa rõ | ADR-064 | Chưa ghi |
| 135 | Cách ghi lượt nói vào nhật ký sự kiện | ADR-064 | Chưa ghi |
| 136 | Bộ lời nhắc và lời thang gợi ý Tiếng Anh bản 1 | ADR-065 | Chưa ghi |
| 137 | Chặn thuật ngữ môn khác | ADR-065 | Chưa ghi |
| 138 | Kiểm tiếng Anh trong lời cô, gồm lộ đáp án | ADR-065 | Chưa ghi |
| 139 | Câu hỏi lệch môn trong buổi Tiếng Anh | ADR-065 | Chưa ghi |
| 140 | Mô hình chỉ diễn đạt và lắng nghe, tắt đường của Toán | ADR-066 | Chưa ghi |
| 141 | Kiểm lời mô hình và câu lệch môn | ADR-066 | Chưa ghi |
| 142 | Chỉ buổi ngoài Toán ghi tên môn | ADR-066 | Chưa ghi |
| 143 | Tra cứu web Tiếng Anh mặc định tắt | ADR-066 | Chưa ghi |
| 144 | Mẫu câu và câu nói ở nhà | ADR-067 | Chờ duyệt (ADR-067 còn ở mức đề xuất) |
| 145 | Cách đếm lượt nói nghe chưa rõ | ADR-067 | Chờ duyệt (ADR-067 còn ở mức đề xuất) |
| 146 | Danh sách lượt nói cho giáo viên | ADR-067 | Chờ duyệt (ADR-067 còn ở mức đề xuất) |
| 148 | Cổng "chỉ lời mô hình" là luật riêng của Toán | ADR-068 | Chưa ghi |
| 149 | Xử lý câu trả lời bằng tiếng Việt | ADR-068 | Chờ duyệt (lời cô soạn sẵn) |
| 150 | Ghi cách nhập của lần thử nói | ADR-068 | Chưa ghi |
| 151 | Học sinh chỉ nhắc lại lời cô | ADR-068 | Chưa ghi |
| 152 | Nhóm từ đã có trong đề được coi là đã cho | ADR-065 | Chưa ghi |
| 153 | Tổng hợp lỗi điển hình Tiếng Anh | ADR-067 | Chờ duyệt (ADR-067 còn ở mức đề xuất) |
| 154 | Yêu cầu bị từ chối vì chính nó sai thì cho mô hình đó nghỉ dài ngay | ADR-069 | Chưa ghi |
| 155 | Trần 240 lần gọi mỗi buổi Tiếng Anh | ADR-069 | Chưa ghi |
| 156 | Nói lại còn thiếu ý thì cô nêu ý thiếu | ADR-070 | Chưa ghi |
| 157 | Lời Tiếng Anh thay lời Toán | ADR-070 | Chưa ghi |
| 158 | Câu đúng được tính là câu trả lời ở mọi pha | ADR-070 | Chưa ghi |
| 159 | Nhận từ đúng nói một mình | ADR-070 | Chưa ghi |
| 160 | Bộ tiêu chí "vì sao" cho Tiếng Anh | ADR-070 | Chưa ghi |
| 161 | Biến thể đáp án được chấp nhận thêm | ADR-070 | Chờ duyệt |
| 162 | Giảng lại ngắn đúng điều con hỏi | ADR-070 | Chưa ghi |
| 163 | Kiểm thêm lời mô hình Tiếng Anh | ADR-070 | Chưa ghi |
| 164 | Nghe trước, giảng bằng kiến thức cho Tiếng Anh | ADR-070 | Chưa ghi |
| 165 | Nhận cảm xúc trước khi dạy | ADR-071 | Chưa ghi |
| 166 | Xử lý lỗi chính tả | ADR-071 | Chưa ghi |
| 167 | Xử lý trật tự từ của câu sửa | ADR-071 | Chưa ghi |
| 168 | Ví dụ đối chiếu phải có căn cứ | ADR-071 | Chưa ghi |
| 169 | Chờ học sinh nói lại sau câu mẫu | ADR-071 | Chưa ghi |
| 170 | Gợi ý leo bậc, không lặp | ADR-071 | Chưa ghi |
| 171 | Không bịa câu hỏi tiếng Anh | ADR-071 | Chưa ghi |
| 172 | Xóa emoji khỏi lời mô hình | ADR-071 | Chưa ghi |
| 173 | Lời của vòng dạy khi gặp câu môn khác | ADR-071 | Chưa ghi |
| 174 | Sửa lỗi gọi Gemini do đổi phiên bản API | ADR-071 | Chưa ghi |
| 175 | Chỉ ghi "đổi mô hình" khi mô hình đã được gửi | ADR-071 | Chưa ghi |
| 176 | Nội dung báo cáo Tiếng Anh | ADR-071 | Chưa ghi |
| 177 | Đủ từ nhưng sai thứ tự là lỗi cấu trúc | ADR-072 | Chưa ghi |
| 178 | Thiếu hay thừa một nguyên âm là lỗi chính tả | ADR-072 | Chưa ghi |
| 179 | Lời dạy mẫu cho lỗi chính tả | ADR-072 | Chưa ghi |
| 180 | Mô hình nói câu dẫn trước ở vòng dạy | ADR-072 | Chưa ghi |
| 181 | Không bịa lời học sinh đã nói | ADR-072 | Chưa ghi |
| 182 | Luôn gọi học sinh là "con" | ADR-072 | Chưa ghi |
| 183 | Bám câu đang chờ, không dán danh sách | ADR-072 | Chưa ghi |
| 184 | Phiên bản mã hiển thị ở đường kiểm tra sức khỏe | ADR-072 | Chưa ghi |
| 185 | Không mở buổi 0 phút khi đã qua hết | ADR-072 | Chưa ghi |
| 186 | Lỗi hay nhầm đưa vào báo cáo phụ huynh | ADR-072 | Chưa ghi |
| 187 | Gợi ý chung phải đúng câu đang làm | ADR-072 | Chưa ghi |

## G. Các sửa đổi sau khi chấm thủ công

| DI | Nội dung | Nguồn | Trạng thái |
|---|---|---|---|
| 188 | Số cùng giá trị và cùng dạng với đáp án là lộ đáp án | ADR-073 | Chưa ghi |
| 189 | Lời ngoài bài được đáp một câu rồi mới về bài | ADR-074 | Chưa ghi |
| 190 | Chọn đáp án bằng đặc điểm là đã nêu lý do | ADR-074 | Chưa ghi |
| 191 | Gợi ý sau lựa chọn sai nhắc đúng lựa chọn đó | ADR-074 | Chưa ghi |
| 192 | Chọn phân số bằng mẫu số hoặc tử số được đọc bằng luật | ADR-075 | Chưa ghi |
