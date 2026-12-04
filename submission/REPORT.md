# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Số đơn vị lỗi theo từng chiều và hành động tương ứng là: `Q01` (`accuracy`): 32/4054 lỗi (`HOLD`), `Q02` (`consistency`): 8/2000 lỗi (`HOLD`), `Q03` (`completeness`): 9/4252 lỗi (`QUARANTINE`), `Q04` (`validity`): 27/4252 lỗi (`QUARANTINE`), `Q05` (`uniqueness`): 162/4090 lỗi (`WARN`), và `Q06` (`timeliness`): 60/4252 lỗi (`PASS` do tỷ lệ đạt 98,59% vượt ngưỡng 95%). Hai rule dùng `WARN` thay cho `HOLD` là `Q05` và `Q06` vì bản ghi trùng lặp hoặc trễ hạn có thể xử lý khử trùng hoặc hậu kiểm mà không làm sai lệch số dư thanh toán gốc; nếu đổi `Q05` sang `HOLD`, toàn bộ lô tích hợp sẽ bị chặn công bố dù lớp Silver đã khử trùng được 150 bản ghi replay. Tầng Gold đối soát theo nhóm (`compare_groups` và `compare_orders` trong `starter/quality.py` / `gate.py`) để bảo đảm tổng hợp doanh thu và số lượng đơn theo từng phân nhóm khớp tuyệt đối với bảng Silver trước khi chuyển con trỏ công bố, tránh bỏ sót hoặc nhân đôi bản ghi ở cấp tổng hợp. Tại `results/gate.json` (`hold.order_diffs`), đơn `O-1042` có `silver_amount` là 240.000 VND nhưng ứng viên Gold ghi nhận `gold_amount` là 480.000 VND (chênh lệch +240.000 VND), kích hoạt quyết định `HOLD` (`GROUP_MISMATCH`) và giữ nguyên con trỏ tại `gold-prev`.

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Trong `results/quarantine.jsonl` (dòng `ingest_id: "orders:2:369"`, `raw_ref: "order_events.jsonl#L370"`, mã lỗi `ACCURACY_MISMATCH`), sự kiện của đơn `O-01136` với `source_seq = 2` khai báo `amount_vnd` là `256500`, `currency` là `"VND"` và `status` là `"paid"`. Bản ghi này vượt qua `Q04` (`validity`) vì `256500` là số nguyên dương đúng kiểu `integer` và các trường `currency`, `status` đều nằm trong miền giá trị hợp lệ của `contracts/orders.odcs.yaml`, nhưng bị `Q01` (`accuracy`) chặn lại do đối chiếu với `data/integration/payments_ledger.csv` (dòng 2326: `O-01136,2,256000`) cho thấy số tiền thực thu chỉ là `256000` VND (lệch 500 VND). Điều này chứng minh `validity` chỉ kiểm tra tính hợp lệ về hình thức và miền giá trị nội tại của từng bản ghi, hoàn toàn không phát hiện được sai lệch nghiệp vụ hay gian lận so với thực tế phát sinh. Trong hệ thống thực tế, pipeline cần đối chiếu với nguồn sự thật độc lập ngoài luồng CDC như sổ cái thanh toán (`payments_ledger`), sao kê cổng thanh toán/ngân hàng hoặc đối soát chứng từ kế toán độc lập.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

Trong `results/ci/results.xml` và `results/ci/summary.json`, ma trận kiểm tra 3 trường hợp qua hàm `contract_gate` (`starter/contract_ci.py`) trả về hai trường hợp `BLOCK` và một trường hợp `PASS`: ca `minor_rename` bị chặn với `BREAKING_REQUIRES_MAJOR` do xóa cột `status` và thêm `order_status` tạo 2 thay đổi `BREAKING` nhưng chỉ tăng phiên bản minor (`1.4.0` lên `1.5.0`); ca `major_unapproved` bị chặn với `MISSING_CONSUMER_APPROVAL` do đã tăng major lên `2.0.0` nhưng thiếu chữ ký phê duyệt khớp digest SHA-256 từ các consumer bắt buộc; ca `major_approved` đạt `PASS` với `MIGRATION_VERIFIED` nhờ đủ phê duyệt, khớp bảng ánh xạ chuyển đổi và vượt qua kiểm tra fixture (`fixture_check: PASS`). Khi đổi tên `status` sang `order_status`, cần nâng phiên bản lên `2.0.0` (major), duy trì song song cả hai cột tối thiểu 14–30 ngày (tương đương 1–2 chu kỳ phát hành/đối soát của các consumer) trước khi gỡ cột cũ, và yêu cầu phê duyệt từ toàn bộ `required_consumers` (`analytics_orders`, `orders_agent`, `payments_recon`). Theo `contracts/ownership.yaml`, một dòng phân công RACI chuẩn cho hợp đồng `orders` là: **Accountable (A)**: `data-platform-lead` (duy nhất một người chịu trách nhiệm cuối cùng), **Responsible (R)**: `orders-producer-team`, **Consulted (C)**: `payments-recon`, **Informed (I)**: `analytics_orders`, `orders_agent`.

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Theo `results/lineage/deck/events.jsonl` và `results/lineage/deck/impact.json`, tác vụ `normalize_orders` chạy với `runId` là `11111111-1111-4111-8111-111111111102` (sự kiện `COMPLETE` nối từ `bronze.orders_cdc/status` sang `silver.orders/status`), và đường truyền tác động tới trường đích `serving.orders_agent/order_status` đi qua 3 nút: `bronze.orders_cdc/status -> silver.orders/status -> serving.orders_agent/order_status`. Trong bản `deck` (`results/lineage/deck/impact.json`), `coverage` đạt `2/3` vì hệ thống mới quan sát được 2 cạnh là `bronze.orders_cdc/status -> silver.orders/status` và `silver.orders/amount_vnd -> serving.orders_agent/amount_vnd`, trong khi cạnh biến đổi trực tiếp `silver.orders/status -> serving.orders_agent/order_status` chưa xuất hiện trong sự kiện thực thi. Độ phủ `2/3` chỉ cho phép kết luận `serving.orders_agent/order_status` ở mức `POSSIBLE_IMPACT` (có khả năng chịu tác động theo thiết kế kỳ vọng nhưng chưa được chứng thực bằng dữ liệu chạy thật); để xác nhận lên `CONFIRMED_IMPACT` (`coverage: 3/3` như ở `results/lineage/full/impact.json`), hệ thống cần thu thập thêm `RunEvent` loại `COMPLETE` của job tạo view `serving.orders_agent` có đính kèm `columnLineage` facet ghi nhận ánh xạ từ `silver.orders/status` sang `serving.orders_agent/order_status`.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

Đối chiếu trong `results/audit.jsonl` và `results/access.json` (`sql_queries: 1` với allow và `0` với deny): yêu cầu `req-01` (`principal_id: "agent_north"`, `role: "agent"`, `action: "read"`, `resource: "orders_agent"`, `region: "NORTH"`) được cấp phép với `decision: "ALLOW"`, `reason: "ALLOW_REGION"` và chỉ trả về 1 bản ghi vùng `NORTH`; ngược lại, yêu cầu `req-02` từ cùng `agent_north` nhưng truy vấn `region: "SOUTH"` bị chặn tại PDP với `decision: "DENY"`, `reason: "REGION_DENIED"` và không phát sinh bất kỳ truy vấn SQL nào. Theo `results/pii.json`, `errors` là danh sách rỗng (`[]`), không ghi nhận ca báo nhầm hay bỏ sót nào trên tập mẫu kiểm thử (`detect_pii` và `find_pii_spans` đạt chuẩn). Khi detector theo mẫu regex bỏ sót dữ liệu ngoài định dạng (ví dụ họ tên tự do `full_name`), nhãn `classification: restricted` khai báo tĩnh trong `contracts/customers.odcs.yaml` kết hợp cơ chế projection của view `serving.orders_agent` giúp loại bỏ hoàn toàn các cột nhạy cảm khỏi tầm nhìn của agent. Căn cứ Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15 (Điều 2 định nghĩa dữ liệu cá nhân cơ bản và nhạy cảm; Điều 9 về mục đích và tối thiểu hóa dữ liệu; Điều 13 về lưu trữ/xóa dữ liệu) và Nghị định 356/2025/NĐ-CP (Điều 3 phân loại dữ liệu; Điều 14–15 về biện pháp kỹ thuật che giấu và kiểm soát truy cập) nêu tại [LEGAL_NOTES](../docs/LEGAL_NOTES.md), các trường `full_name`, `email`, `phone`, `national_id` (và PII phát sinh trong `delivery_note`) cần được bảo vệ nghiêm ngặt; view `serving.orders_agent` đã đáp ứng yêu cầu bằng cách loại bỏ `full_name`, `phone`, `national_id`, che `email` thành `masked_email` (`n***@orders.invalid`), thay thế PII trong `delivery_note` và giới hạn dòng theo `region`, đồng thời dữ liệu trong vùng cách ly `quarantine` chỉ nên lưu giữ tối đa 30 ngày để phục vụ điều tra đối soát rồi xóa hoặc ẩn danh hóa theo nguyên tắc lưu trữ có thời hạn.
