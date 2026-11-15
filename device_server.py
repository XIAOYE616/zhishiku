"""LAN-only device entry point sharing 智识库 services and user data."""
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI
from routers.device import router
from routers.device_terminal import router as terminal_router, initialize_terminal
from routers.xiaozhi import router as xiaozhi_router

app = FastAPI(title="智识库硬件入口", redoc_url=None, swagger_ui_oauth2_redirect_url=None)
from services.api_errors import install_error_handlers
install_error_handlers(app)
app.include_router(router)
app.include_router(terminal_router)
app.include_router(xiaozhi_router)

@app.on_event('startup')
async def startup_terminal():
    await initialize_terminal()


@app.on_event('shutdown')
async def shutdown_speech():
    import asyncio
    from services.terminal_speech import close_speech_worker
    await asyncio.to_thread(close_speech_worker)
