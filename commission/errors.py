"""领域错误：错误码与建议的 HTTP 状态码。

审批接口把 DuplicateEffectiveDateError 映射为 409 加错误码
DUPLICATE_EFFECTIVE_DATE；选不到版本映射为 422 加 NO_EFFECTIVE_VERSION。
"""

from __future__ import annotations


class CommissionError(Exception):
    code = "COMMISSION_ERROR"
    http_status = 400


class DuplicateEffectiveDateError(CommissionError):
    code = "DUPLICATE_EFFECTIVE_DATE"
    http_status = 409


class NoEffectiveVersionError(CommissionError):
    code = "NO_EFFECTIVE_VERSION"
    http_status = 422


class VersionStateError(CommissionError):
    code = "INVALID_VERSION_STATE"
    http_status = 409
