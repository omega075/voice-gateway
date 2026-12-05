from fastapi import FastAPI, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import edge_tts
import tempfile
import os
import uuid
import boto3

from botocore.client import Config

S3_BUCKET = os.getenv("S3_BUCKET")
S3_ENDPOINT = os.getenv("S3_ENDPOINT")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY")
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


@app.get("/")
async def root():
    return {
        "name": "Voice Gateway",
        "status": "running"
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


@app.post("/v1/audio/speech")
async def speech(req: SpeechRequest):
    
if req.model != "tts-1":

    print(
    f"[MODEL] Unsupported model={req.model}",
    flush=True,
)
    raise HTTPException(
        status_code=404,
        detail="Model not found"
    )
    tmp_path = None

    try:
        
        print(
            f"[TTS] Voice={req.voice}",
            flush=True,
        )
        
        with tempfile.NamedTemporaryFile(
            suffix=".mp3",
            delete=False
        ) as tmp:
            tmp_path = tmp.name

        comm = edge_tts.Communicate(
            text=req.input,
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

        print(
            f"[R2] Uploaded {object_name} "
            f"({file_size} bytes)",
            flush=True,
        )
 
        with open(tmp_path, "rb") as f:
            audio = f.read()
            
        print(
            f"[TTS] Completed {object_name}",
            flush=True,
        )
        return Response(
            content=audio,
            media_type="audio/mpeg"
        )

    except Exception as e:

        print(
            f"[ERROR] {type(e).__name__}: {e}",
    flush=True,
        )
        
        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)
