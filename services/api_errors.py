"""Safe API errors: keep diagnostics server-side and a request ID client-side."""
import logging
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from services.llm import LocalLLMUnavailableError

logger = logging.getLogger(__name__)


def install_error_handlers(app):
    @app.exception_handler(LocalLLMUnavailableError)
    async def model_error(request: Request, error):
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @app.exception_handler(SQLAlchemyError)
    async def storage_error(request: Request, error):
        request_id = uuid4().hex[:12]
        logger.error("存储请求失败 request=%s path=%s", request_id, request.url.path, exc_info=error)
        return JSONResponse(status_code=503, content={"detail": "数据服务暂不可用，请稍后重试", "request_id": request_id})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, error):
        request_id = uuid4().hex[:12]
        logger.error("未处理异常 request=%s path=%s", request_id, request.url.path, exc_info=error)
        return JSONResponse(status_code=500, content={"detail": "服务处理失败，请凭请求编号查看后台日志", "request_id": request_id})
