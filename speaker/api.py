"""Authenticated localhost API for a speaker client; no public bind by default."""
import hmac
import os
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import Field

from speaker.runtime import SpeakerEngine
from speaker.schema import Settings, StrictModel
from speaker.speech import MAX_AUDIO_BYTES, Speech


class CommandRequest(StrictModel):
    text: str = Field(min_length=1,max_length=1000)
    request_id: str | None = Field(default=None,min_length=1,max_length=100)


def create_app(config: Settings, engine: SpeakerEngine | None = None, token: str | None = None):
    secret=os.getenv("SPEAKER_API_TOKEN","") if token is None else token

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine=engine or SpeakerEngine(config)
        try:
            yield
        finally:
            if engine is None:
                await app.state.engine.close()

    app=FastAPI(title="Home Brain Local Speaker",lifespan=lifespan)

    async def authorize(authorization: str | None = Header(default=None)):
        if not secret:
            raise HTTPException(503,"Set SPEAKER_API_TOKEN to enable command/audio endpoints")
        if not hmac.compare_digest((authorization or "").encode(),("Bearer "+secret).encode()):
            raise HTTPException(401,"Speaker authorization required")

    @app.get("/healthz")
    async def health():
        return {"status":"ready","mode":config.mode,"command_api_enabled":bool(secret)}

    @app.post("/v1/command",dependencies=[Depends(authorize)])
    async def command(body: CommandRequest,request: Request):
        try:
            return await request.app.state.engine.handle(body.text,body.request_id)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/v1/audio",dependencies=[Depends(authorize)])
    async def audio(request: Request,x_request_id: str | None = Header(default=None)):
        data=bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data)>MAX_AUDIO_BYTES:
                raise HTTPException(413,"Audio is too large")
        engine=request.app.state.engine
        try:
            text=await Speech(config,engine.client).transcribe(bytes(data))
            # Audio is discarded; the SQLite journal stores a hash and result, not raw WAV.
            return await engine.handle(text,x_request_id)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(502,"Local speech recognition is unavailable") from exc

    return app
