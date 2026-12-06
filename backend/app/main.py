from http import HTTPStatus
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app import admin, api, corpus, logs

logs.setup()
app = FastAPI(title="IustitIA API", version="0.1.0")
app.include_router(api.public)
app.include_router(api.router)
app.include_router(admin.router)


def error_response(status: int, code: str, message: str, details=None, headers=None):
    body = {"error": {"code": code, "message": message, "details": details}}
    return JSONResponse(jsonable_encoder(body), status_code=status, headers=headers)


@app.exception_handler(HTTPException)
def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    code = HTTPStatus(exc.status_code).phrase.lower().replace(" ", "_").replace("-", "_")
    if exc.status_code == 422:  # p. ej. un PDF ilegible en CU-03: mismo código que el esquema
        code = "validation_error"
    return error_response(exc.status_code, code, str(exc.detail), headers=exc.headers)


@app.exception_handler(RequestValidationError)
def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(
        422,
        "validation_error",
        "Solicitud inválida.",
        [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()],
    )


@app.middleware("http")
async def upload_limit(request: Request, call_next):
    """Corta subidas de PDF grandes antes de leer el cuerpo: FastAPI lee el formulario entero
    (a disco) antes de comprobar la sesión, y en Render no hay Nginx que limite el tamaño."""
    if request.method in ("POST", "PUT") and request.url.path.startswith("/api/v1/documents"):
        length = request.headers.get("content-length", "")
        if not length.isdigit():  # sin longitud (chunked) no se puede acotar antes de leer
            return http_error(request, HTTPException(411, "Falta la cabecera Content-Length."))
        # Margen de 1 MB para los campos del formulario: el 413 exacto lo da corpus.read_pdf.
        if int(length) > corpus.max_upload_bytes() + 2**20:
            message = f"El PDF supera el límite de {corpus.max_upload_bytes() // 2**20} MB."
            return http_error(request, HTTPException(413, message))
    return await call_next(request)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    def internal_error(request_id: str) -> JSONResponse:
        details = {"request_id": request_id}
        return error_response(500, "internal_error", "Error interno del servidor.", details)

    return await logs.request_logging(request, call_next, internal_error)


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
async def health() -> HealthResponse:
    """Indica que la API responde; no comprueba corpus, base de datos ni IA."""
    return HealthResponse(status="ok")
