import re

from lib.types import (AccessRequest, Classification, Decision, GatewayConnection,
                       PiiSpan, PiiType, Principal)
from lib.vn_codes import PROVINCE_CODES

# Mẫu email cấp sẵn. Mẫu điện thoại và CCCD viết theo bảng trong docs/POLICY.md.
_EMAIL = r"[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_\x60{|}~-]+)*@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.[A-Za-z]{2,63}"

# Điện thoại VN: 0 + đầu số di động (3,5,7,8,9) + 8 số hoặc +84/84 + đầu số (3,5,7,8,9) + 8 số (cho phép khoảng trắng/dấu gạch)
_PHONE = r"(?:(?:\+84|84)[\s.-]?|0)(?:[35789](?:[\s.-]?\d){8}|2(?:[\s.-]?\d){9})"

# CCCD VN: 12 chữ số (3 số đầu là mã tỉnh thuộc PROVINCE_CODES)
_NATIONAL_ID = r"\d{12}"

_EMAIL_FULL_RE = re.compile(rf"^{_EMAIL}$")
_PHONE_FULL_RE = re.compile(rf"^{_PHONE}$")
_NATIONAL_ID_FULL_RE = re.compile(rf"^{_NATIONAL_ID}$")

# Ranh giới từ/mã nghiệp vụ: không dính liền chữ cái, số hoặc dấu gạch nối/gạch dưới xung quanh
_SPAN_RE = re.compile(
    rf"(?<![A-Za-z0-9_-])(?:(?P<EMAIL>{_EMAIL})|(?P<NATIONAL_ID>{_NATIONAL_ID})|(?P<PHONE>{_PHONE}))(?![A-Za-z0-9_-])"
)

# Câu lệnh cố định của PEP. Tham số duy nhất là vùng lấy từ Decision.
_QUERY = ("SELECT order_id, region, order_status, amount_vnd, masked_email, delivery_note "
          "FROM serving.orders_agent WHERE region = ? ORDER BY order_id")

def _valid_national_id(digits: str) -> bool:
    return len(digits) == 12 and digits.isdigit() and digits[:3] in PROVINCE_CODES

def detect_pii(value: str | None) -> PiiType | None:
    """Nhận một giá trị chuỗi hoặc None.
    Trả EMAIL, PHONE, NATIONAL_ID khi toàn giá trị khớp, ngược lại trả None.
    Giá trị trống và mã đơn lẫn trong chuỗi được loại. Xét mã tỉnh cho CCCD.
    Số di động có 9 chữ số sau +84 có thể khớp PHONE, còn hotline 1900 6868 thì không.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if value is None or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None

    if _EMAIL_FULL_RE.fullmatch(cleaned):
        return "EMAIL"
    if _NATIONAL_ID_FULL_RE.fullmatch(cleaned) and _valid_national_id(cleaned):
        return "NATIONAL_ID"
    if _PHONE_FULL_RE.fullmatch(cleaned):
        return "PHONE"

    return None

def find_pii_spans(text: str) -> list[PiiSpan]:
    """Nhận văn bản tự do, ví dụ ghi chú giao hàng.
    Trả danh sách PiiSpan theo thứ tự vị trí, offset đầu bao gồm và cuối loại trừ.
    Văn bản rỗng cho danh sách rỗng. Bỏ match nằm giữa mã nghiệp vụ và tránh span chồng lấp.
    Chuỗi `Mã 240000` có 0 span. Chuỗi chứa một email độc lập có 1 span.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not text:
        return []

    spans: list[PiiSpan] = []
    last_end = -1

    for match in _SPAN_RE.finditer(text):
        start, end = match.span()
        if start < last_end:
            continue

        kind = match.lastgroup
        matched_str = match.group(0)
        if kind == "NATIONAL_ID" and not _valid_national_id(matched_str):
            continue
        if kind in ("EMAIL", "PHONE", "NATIONAL_ID"):
            spans.append(PiiSpan(start=start, end=end, type=kind))  # type: ignore[arg-type]
            last_end = end

    return spans

def classify_columns(samples: dict[str, list[str | None]],
                     threshold: float = 0.8) -> dict[str, Classification]:
    """Nhận ánh xạ tên cột sang danh sách mẫu và ngưỡng từ 0 đến 1.
    Trả ánh xạ tên cột sang nhãn Classification.
    Bỏ mẫu trống. Cột là restricted khi tỉ lệ giá trị detect_pii nhận ra đạt ngưỡng,
    ngược lại là internal. Khi không có mẫu sử dụng được, mặc định restricted.
    4/5 giá trị khớp ở ngưỡng 0,8 cho nhãn restricted.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    result: dict[str, Classification] = {}
    for col, values in samples.items():
        usable = [v for v in values if isinstance(v, str) and v.strip()]
        if not usable:
            result[col] = "restricted"
            continue

        pii_hits = sum(1 for v in usable if detect_pii(v) is not None)
        ratio = pii_hits / len(usable)
        result[col] = "restricted" if (ratio + 1e-12) >= threshold else "internal"

    return result

def decide(principal: Principal | None, request: AccessRequest) -> Decision:
    """Nhận principal từ registry hoặc None và một AccessRequest.
    Trả Decision gồm allow, mã nguyên nhân và vùng tin cậy khi cho phép.
    Thiếu principal, sai danh tính hoặc thiếu vùng bị từ chối. Xét đúng thứ tự lý do.
    Ma trận 8 request fixture có 2 allow và 6 deny, trong đó agent NORTH yêu cầu SOUTH bị từ chối.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if principal is None:
        return Decision(allow=False, reason="UNKNOWN_PRINCIPAL", region=None)
    if principal.principal_id != request.principal_id:
        return Decision(allow=False, reason="PRINCIPAL_MISMATCH", region=None)
    if principal.role != "agent":
        return Decision(allow=False, reason="ROLE_DENIED", region=None)
    if request.resource not in ("orders_agent", "serving.orders_agent"):
        return Decision(allow=False, reason="RESOURCE_DENIED", region=None)
    if request.action != "read":
        return Decision(allow=False, reason="ACTION_DENIED", region=None)
    if not principal.region or not principal.region.strip():
        return Decision(allow=False, reason="MISSING_REGION", region=None)
    if not request.region or request.region != principal.region:
        return Decision(allow=False, reason="REGION_DENIED", region=None)

    return Decision(allow=True, reason="ALLOW_REGION", region=principal.region)

def read_orders(con: GatewayConnection, decision: Decision) -> list[dict]:
    """Nhận kết nối gateway và Decision từ PDP.
    Trả hàng của view agent dưới dạng danh sách dict.
    Deny hoặc không có vùng trả danh sách rỗng và không thực thi SQL.
    Khi cho phép: con.execute(_QUERY, [vùng]) trả cursor; cursor.description cho tên cột
    và cursor.fetchall() cho các hàng.
    Trong fixture, một allow NORTH trả 1 hàng 240.000 VND, một deny thực hiện 0 truy vấn.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch7 s67–s82 và s97.
    """
    if not decision.allow or not decision.region or not decision.region.strip():
        return []

    cursor = con.execute(_QUERY, [decision.region])
    columns = [col[0] for col in cursor.description]
    rows = cursor.fetchall()
    return [dict(zip(columns, row)) for row in rows]