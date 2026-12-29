"""HTTP statuses for `examples.failures`' errors, for every router with an AI route."""

from fastapi import status

from examples.failures import AIBusyError, AIError, AIFailedError, AINoAnswerError, AITimeoutError

STATUS_FOR_AI_ERROR: dict[type[AIError], int] = {
    AINoAnswerError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    AIBusyError: status.HTTP_503_SERVICE_UNAVAILABLE,
    AITimeoutError: status.HTTP_504_GATEWAY_TIMEOUT,
    AIFailedError: status.HTTP_502_BAD_GATEWAY,
}
