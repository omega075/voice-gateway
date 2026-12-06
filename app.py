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

from datetime import datetime, UTC
from botocore.client import Config

S3_BUCKET = os.getenv("S3_BUCKET")
S3_ENDPOINT = os.getenv("S3_ENDPOINT")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY")

def log(message: str):
    print(f"{datetime.now(UTC).isoformat()} {message}",
        flush=True,
    )
app = FastAPI(
    title="Voice Gateway",
    version="0.1.0"
)

s3 = boto3.client(
    "s3",
    endpoint_url=S3_ENDPOINT,
    aws_access_key_id=S3_ACCESS_KEY,
    aws_secret_access_key=S3_SECRET_KEY,
    config=Config(
        signature_version="s3v4"
    ),
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SpeechRequest(BaseModel):
    model: str = "tts-1"
    input: str
    voice: str = "es-MX-DaliaNeural"

@app.get("/home", response_class=HTMLResponse)
async def home():
    return """
    <html>
        <head>
            <title>Voice Gateway</title>
        </head>
        <body>
            <h1>🎙️ Voice Gateway</h1>

            <p>Status: running</p>

            <ul>
                <li><a href="/health">Health</a></li>
                <li><a href="/api">API Info</a></li>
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
        ...
    }
@app.get("/")
async def root():
    return {
        "name": "Voice Gateway",
        "status": "running",
        "version": "0.1.0",
        "provider": "edge-tts",
        "models": [
            "tts-1"
        ],
        "endpoints": {
            "health": "/health",
            "models": "/v1/models",
            "voices": "/v1/audio/voices",
            "speech": {
                "method": "POST",
                "path": "/v1/audio/speech"
                 },
                "docs": "/docs"
}
                }
    

@app.get("/health")
async def health():
    return {
        "status": "ok"
    }


@app.get("/v1/models")
async def models():
    return {
        "object": "list",
        "data": [
            {
                "id": "tts-1",
                "object": "model",
                "owned_by": "voice-gateway",
            }
        ],
    }
@app.get("/v1/models/{model_id}")
async def model(model_id: str):

    if model_id != "tts-1":
        raise HTTPException(
            status_code=404,
            detail="Model not found"
        )

    return {
        "id": "tts-1",
        "object": "model",
        "owned_by": "voice-gateway",
    }


@app.get("/v1/audio/voices")
async def voices():
    voice_list = await edge_tts.list_voices()

    return {
        "data": [
            {
                "name": v["ShortName"],
                "locale": v["Locale"],
                "gender": v.get("Gender", "Unknown")
            }
            for v in voice_list
        ]
    }

@app.post("/v1/audio/speech/stream")
async def speech_stream(req: SpeechRequest):

    log(
        f"[STREAM] model={req.model}"
    )

    log(
        f"[STREAM] voice={req.voice}"
    )

    async def audio_generator():
        
        clean_text = req.input

        # Eliminar acciones de rol
        clean_text = re.sub(r'\*[^*]+\*', ' ', clean_text)
        clean_text = re.sub(r'\[[^\]]+\]', ' ', clean_text)
        clean_text = re.sub(r'/[^/]+/', ' ', clean_text)

        # Eliminar comillas
        clean_text = clean_text.replace('"', '')
        clean_text = clean_text.replace("'", '')

        # Normalizar espacios
        clean_text = re.sub(r'\s+', ' ', clean_text).strip()

        log(f"[RAW] {req.input}")
        log(f"[CLEAN] {clean_text}")

        clean_text = req.input

        clean_text = re.sub(r'\*[^*]+\*', ' ', clean_text)
        clean_text = re.sub(r'\[[^\]]+\]', ' ', clean_text)
        clean_text = re.sub(r'/[^/]+/', ' ', clean_text)

        clean_text = clean_text.replace('"', '')
        clean_text = clean_text.replace("'", '')

        clean_text = re.sub(r'\s+', ' ', clean_text).strip()

        log(f"[RAW] {req.input}")
        log(f"[CLEAN] {clean_text}")     
        communicate = edge_tts.Communicate(
            text=clean_text,
            voice=req.voice
        )

        async for chunk in communicate.stream():

            if chunk["type"] == "audio":
                yield chunk["data"]

    return StreamingResponse(
        audio_generator(),
        media_type="audio/mpeg"
    )
@app.post("/v1/audio/speech")
async def speech(req: SpeechRequest):

    log(
        f"[REQUEST] model={req.model}"
    )

    tmp_path = None

    try:

        log(
            f"[TTS] Voice={req.voice}"
        )
        
        log("######### FILTER V2 ACTIVE #########")
        clean_text = req.input

            # Eliminar acciones de rol
            clean_text = re.sub(r'\*[^*]+\*', ' ', clean_text)
            clean_text = re.sub(r'\[[^\]]+\]', ' ', clean_text)
            clean_text = re.sub(r'/[^/]+/', ' ', clean_text)

            # Eliminar encabezados markdown
            clean_text = re.sub(r'^\s*#+\s*', '', clean_text, flags=re.MULTILINE)

            # Eliminar bullets
            clean_text = re.sub(r'^\s*\*\s+', '', clean_text, flags=re.MULTILINE)
            clean_text = re.sub(r'^\s*-\s+', '', clean_text, flags=re.MULTILINE)

            # Eliminar listas numeradas
            clean_text = re.sub(r'^\s*\d+\.\s+', '', clean_text, flags=re.MULTILINE)

            # Eliminar comillas
            clean_text = clean_text.replace('"', '')
            clean_text = clean_text.replace("'", '')

            # Limpiar símbolos sueltos
            clean_text = clean_text.replace('#', ' ')
            clean_text = clean_text.replace('*', ' ')
            clean_text = clean_text.replace('_', ' ')

           # Normalizar espacios
           clean_text = re.sub(r'\s+', ' ', clean_text).strip()

           log(f"[RAW] {req.input}")
           log(f"[CLEAN] {clean_text}")
           )

        with tempfile.NamedTemporaryFile(
            suffix=".mp3",
            delete=False
        ) as tmp:
            tmp_path = tmp.name

        comm = edge_tts.Communicate(
            text=clean_text,
            voice=req.voice
        )

        await comm.save(tmp_path)
        
        object_name = (
        f"audio/{uuid.uuid4()}.mp3"
        )

        s3.upload_file(
            tmp_path,
            S3_BUCKET,
            object_name,
      )

        file_size = os.path.getsize(
            tmp_path
        )

        log(
           f"[R2] Uploaded {object_name} "
           f"({file_size} bytes)"
        )
 
        with open(tmp_path, "rb") as f:
            audio = f.read()
            
        log(
    f"[TTS] Completed {object_name}"
    )
        return Response(
            content=audio,
            media_type="audio/mpeg"
        )

    except Exception as e:

        log(
            f"[ERROR] {type(e).__name__}: {e}"
    )
        
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)
