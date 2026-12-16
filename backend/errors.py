import uuid


class DiscoveryError(Exception):
    def __init__(self, code, message, action, field=None, status=400, retry_at=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.action = action
        self.field = field
        self.status = status
        self.retry_at = retry_at

    def as_dict(self, request_id=None):
        result = {"code": self.code, "message": self.message, "action": self.action,
                  "requestId": request_id or uuid.uuid4().hex[:12]}
        if self.field:
            result["field"] = self.field
        if self.retry_at:
            result["retryAt"] = self.retry_at
        return result
