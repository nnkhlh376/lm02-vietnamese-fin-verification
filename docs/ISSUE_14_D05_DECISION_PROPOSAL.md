# Quyết định của nhóm cho issue #14

Trạng thái: **ghi nhận 15/12/2026 (giờ Việt Nam)** · Liên quan: [GENERATION_POLICY.md](GENERATION_POLICY.md).

Tên file và mục *Approval reference* được giữ nguyên vì trường `d05_approval_ref` trong [registry template](ISSUE_14_OFFICIAL_REGISTRY_TEMPLATE.json) trỏ tới `docs/ISSUE_14_D05_DECISION_PROPOSAL.md#approval-reference`; chuỗi này nằm trong lock của registry chính thức.

## Approval reference

> I confirm that the team has approved D-05, D-06, D-07, D-08, D-10 and D-13, including the proposed B2 version-aware admission patch and the tested inference configuration.

Nguồn: xác nhận của sinh viên trong *Issue #14 — Approved Remediation Finalization*, nhận ngày 15/12/2026, được ghi là quyết định nhóm do sinh viên báo cáo. Không có mã phê duyệt bên ngoài hay văn bản quyết định riêng; chưa kiểm chứng độc lập trên GitHub.

## Official launch finalization approval

Nhận ngày 15/12/2026 trong *Issue #14 — Official Launch Finalization*:

> The proposed D-06 counting, abstention, failure-handling, supersession and shortfall policies are approved.
>
> Separate authorization is granted to prepare the official genuine-pilot launch using the independently reviewed configuration.

Ủy quyền này cho phép bật cổng chạy chính thức trong code. Việc **chạy** một run chính thức cần ủy quyền thực thi riêng, commit đã qua CI và registry tin cậy từ custodian (GENERATION_POLICY §7).

## Các quyết định

| Mã | Nội dung đã duyệt | Chi tiết |
|---|---|---|
| D-05 | Cấu hình suy luận đã thử: hai model Q4_K_M, Ollama 0.40.22, `gen_pilot_v2`, context 24.576, output 1.024, temperature 0, seed 20261209, `think=false`, Prompt-JSON + kiểm tra tất định. | GENERATION_POLICY §4 |
| D-06 | Mẫu số cố định 40, ngưỡng ≥ 30 cặp hợp lệ cấu trúc, abstention tính và báo cáo riêng, giữ mọi lỗi, supersession cần duyệt, dừng khi thiếu. | GENERATION_POLICY §8 |
| D-07 | Bản vá admission B2 theo version (`candidate/0.1` và `candidate/1.0`); hành vi tính toán giữ nguyên. Ba lỗi số học B2 và cách chấm output lỗi vẫn mở. | GENERATION_POLICY §2, §10 |
| D-08 | Giữ contract verifier output và ràng buộc cache identity. | `schemas/verifier_output_schema.json` |
| D-10 | Giữ bàn giao riêng và digest phân phối độc lập; cache gốc ở máy cục bộ. Chưa chỉ định custodian và kênh. | GENERATION_POLICY §3, §7 |
| D-13 | Loại mười công ty pilot khỏi TEST; kiểm tra ngân sách input DEV riêng. | GENERATION_POLICY §1, §6 |

## Bằng chứng lịch sử

Các thử nghiệm preflight đã chạy ngày 14/12 (v1, khoảng 22:07–23:46) và 15/12 (v2 targeted 00:19–00:45, v2 roster 01:04–01:15) theo bằng chứng đóng băng. Xác nhận ở trên chỉ ghi ngày nhận; ngày nhóm ra quyết định không được cung cấp, và không tìm thấy tài liệu ủy quyền tại thời điểm chạy các thử nghiệm đó. Chỉ dẫn *Targeted Independent Review Remediation* chấp nhận các thử nghiệm này làm bằng chứng chẩn đoán trong mẫu sau khi được tái lập độc lập. Research V1.3 đề xuất context 8.192, Ollama 0.40.21 và prompt v1; cấu hình đã duyệt khác ở cả ba điểm. Thứ tự thẩm quyền: yêu cầu của giảng viên, quyết định v7 của nhóm, `PROJECT_CONTEXT.md`, rồi tới code.
