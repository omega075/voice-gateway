from fastapi import FastAPI, Response, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import edge_tts
import tempfile
import os
import uuid
import boto3
import re
import httpx

from datetime import datetime, UTC
from botocore.client import Config


# ==========================================
# ENVIRONMENT CONFIGURATION
# ==========================================

S3_BUCKET = os.getenv("S3_BUCKET")
S3_ENDPOINT = os.getenv("S3_ENDPOINT")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY")

ENABLE_R2_UPLOAD = (
    os.getenv("ENABLE_R2_UPLOAD", "true")
    .strip()
    .lower() == "true"
)

PIPER_URL = os.getenv("PIPER_URL")
PIPER_API_KEY = os.getenv("PIPER_API_KEY")


PIPER_VOICE_MAP = {
    "es-PR-KarinaNeural": "es_MX-claude-high",
    "es-PR-VictorNeural": "es_MX-ald-medium",
    "es-ES-ElviraNeural": "es_ES-davefx-medium",
    "es-AR-ElenaNeural": "es_AR-daniela-high",
}


# ==========================================
# LOGGING
# ==========================================

def log(message: str):
    print(
        f"{datetime.now(UTC).isoformat()} {message}",
        flush=True,
    )


# ==========================================
# APPLICATION
# ==========================================

app = FastAPI(
    title="Voice Gateway",
    version="0.2.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# OPTIONAL R2 CLIENT
# ==========================================

s3 = None

if ENABLE_R2_UPLOAD:

    s3 = boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
        config=Config(
            signature_version="s3v4"
        ),
    )


# ==========================================
# REQUEST MODEL
# ==========================================

class SpeechRequest(BaseModel):
    model: str = "tts-1"
    input: str
    voice: str = "es-MX-DaliaNeural"


# ==========================================
# TEXT PROCESSING
# ==========================================

def clean_speech_text(text: str) -> str:

    text = re.sub(r'#+\s*', '', text)
    text = text.replace('*', '')
    text = re.sub(r'\d+\.\s*', '', text)

    return text.strip()


def clean_stream_text(text: str) -> str:

    text = re.sub(r'\*[^*]+\*', ' ', text)
    text = re.sub(r'\[[^\]]+\]', ' ', text)
    text = re.sub(r'/[^/]+/', ' ', text)

    text = text.replace('"', '')
    text = text.replace("'", '')

    return re.sub(r'\s+', ' ', text).strip()


# ==========================================
# HOME
# ==========================================

@app.get("/home", response_class=HTMLResponse)
async def home():

    return """
    <html>
        <head>
            <title>Voice Gateway</title>
        </head>
        <body>
            <h1>Voice Gateway</h1>
            <p>Status: running</p>
            <ul>
                <li><a href="/health">Health</a></li>
                <li><a href="/">Info</a></li>
                <li><a href="/v1/models">Models</a></li>
                <li><a href="/v1/audio/voices">Voices</a></li>
                <li><a href="/docs">Swagger Docs</a></li>
            </ul>
        </body>
    </html>
    """


@app.get("/")
async def root():

    return {
        "name": "Voice Gateway",
        "status": "running",
        "version": "0.2.0",
        "provider": "edge-tts",
        "models": [
            "tts-1",
            "tts-piper",
        ],
        "endpoints": {
            "health": "/health",
            "models": "/v1/models",
            "voices": "/v1/audio/voices",
            "speech": {
                "method": "POST",
                "path": "/v1/audio/speech",
            },
            "docs": "/docs",
        },
    }


@app.get("/health")
async def health():

    return {
        "status": "ok"
    }


# ==========================================
# MODELS
# ==========================================

@app.get("/v1/models")
async def models():

    return {
        "object": "list",
        "data": [
            {
                "id": "tts-1",
                "object": "model",
                "owned_by": "edge-tts",
            },
            {
                "id": "tts-piper",
                "object": "model",
                "owned_by": "piper",
            },
        ],
    }


@app.get("/v1/models/{model_id}")
async def model(model_id: str):

    if model_id not in ["tts-1", "tts-piper"]:

        raise HTTPException(
            status_code=404,
            detail="Model not found"
        )

    return {
        "id": model_id,
        "object": "model",
        "owned_by": "voice-gateway",
    }


# ==========================================
# COMPATIBILITY ENDPOINTS
# ==========================================

@app.post("/")
async def root_post():
    return await root()


@app.post("/v1")
async def root_v1_post():
    return await root()


# ==========================================
# VOICES
# ==========================================

@app.get("/v1/audio/voices")
async def voices():

    voice_list = await edge_tts.list_voices()

    return {
        "data": [
            {
                "name": v["ShortName"],
                "locale": v["Locale"],
                "gender": v.get("Gender", "Unknown"),
            }
            for v in voice_list
        ]
    }


@app.post("/v1/audio/voices")
async def voices_post():

    return await voices()


# ==========================================
# SPEECH GET
# ==========================================

@app.get("/v1/audio/speech")
async def speech_get():

    log("[GET] /v1/audio/speech")

    return {
        "status": "GET reached"
    }


# ==========================================
# STREAMING AUDIO
# ==========================================

@app.post("/v1/audio/speech/stream")
async def speech_stream(req: SpeechRequest):

    log(f"[STREAM] model={req.model}")
    log(f"[STREAM] voice={req.voice}")

    clean_text = clean_stream_text(req.input)

    async def audio_generator():

        communicate = edge_tts.Communicate(
            text=clean_text,
            voice=req.voice,
        )

        async for chunk in communicate.stream():

            if chunk["type"] == "audio":
                yield chunk["data"]

    return StreamingResponse(
        audio_generator(),
        media_type="audio/mpeg",
    )


# ==========================================
# MAIN SPEECH ENDPOINT
# ==========================================

@app.post("/v1/audio/speech")
async def speech(req: SpeechRequest):

    log(f"[REQUEST] model={req.model}")
    log(f"[TTS] Voice={req.voice}")

    tmp_path = None

    try:

        clean_text = clean_speech_text(req.input)

        with tempfile.NamedTemporaryFile(
            suffix=".mp3",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name

        # ----------------------------------
        # EDGE TTS
        # ----------------------------------

        if req.model in ["tts-edge", "tts-1"]:

            comm = edge_tts.Communicate(
                text=clean_text,
                voice=req.voice,
            )

            await comm.save(tmp_path)

        # ----------------------------------
        # PIPER
        # ----------------------------------

        elif req.model == "tts-piper":

            log(
                f"[PIPER] Forwarding voice={req.voice}"
            )

            async with httpx.AsyncClient(
                timeout=120
            ) as client:

                response = await client.post(
                    f"{PIPER_URL}/v1/audio/speech",
                    headers={
                        "Authorization": (
                            f"Bearer {PIPER_API_KEY}"
                        )
                    },
                    json={
                        "model": "tts-1",
                        "voice": PIPER_VOICE_MAP.get(
                            req.voice,
                            "es_MX-claude-high",
                        ),
                        "input": clean_text,
                    },
                )

                response.raise_for_status()

                with open(tmp_path, "wb") as f:
                    f.write(response.content)

        else:

            raise HTTPException(
                status_code=400,
                detail=f"Unsupported model: {req.model}",
            )

        # ----------------------------------
        # AUDIO SIZE
        # ----------------------------------

        file_size = os.path.getsize(tmp_path)

        # ----------------------------------
        # OPTIONAL R2 UPLOAD
        # ----------------------------------

        if ENABLE_R2_UPLOAD:

            object_name = (
                f"audio/{uuid.uuid4()}.mp3"
            )

            s3.upload_file(
                tmp_path,
                S3_BUCKET,
                object_name,
            )

            log(
                f"[R2] Uploaded {object_name} "
                f"({file_size} bytes)"
            )

        else:

            log(
                "[R2] Upload disabled. "
                f"Audio delivered directly ({file_size} bytes)"
            )

        # ----------------------------------
        # RETURN AUDIO
        # ----------------------------------

        with open(tmp_path, "rb") as f:
            audio = f.read()

        log(
            f"[TTS] Completed ({file_size} bytes)"
        )

        return Response(
            content=audio,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition":
                    "inline; filename=speech.mp3"
            },
        )

    except HTTPException:
        raise

    except Exception as e:

        log(
            f"[ERROR] {type(e).__name__}: {e}"
        )

        raise HTTPException(
            status_code=500,
            detail="Audio generation failed",
        )

    finally:

        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)
