import io
import os

import soundfile as sf
import torch
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

SAMPLE_RATE = 48000
DEVICE = torch.device("cpu")

THREADS = int(os.getenv("SILERO_THREADS", "2"))
torch.set_num_threads(THREADS)

app = FastAPI(title="Silero TTS Worker")

print("Loading Silero model...")

model, _ = torch.hub.load(
    repo_or_dir="snakers4/silero-models",
    model="silero_tts",
    language="es",
    speaker=os.getenv("SILERO_MODEL_SPEAKER", "v3_es"),
)

model.to(DEVICE)

print("Silero model loaded successfully")

SPEAKER_MAP = {
    "0": "es_0",
    "1": "es_1",
    "2": "es_2",
    "3": "random",

    "es_0": "es_0",
    "es_1": "es_1",
    "es_2": "es_2",

    "random": "random",
}


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)
    speaker: str = Field(default="0")
    speed: float = Field(default=1.0, ge=0.6, le=1.4)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "engine": "silero",
        "threads": THREADS,
    }


@app.get("/voices")
def voices():
    return {
        "voices": [
            "silero-0",
            "silero-1",
            "silero-2",
            "silero-3",
        ]
    }


@app.post("/synthesize")
def synthesize(req: TTSRequest):
    speaker_id = SPEAKER_MAP.get(str(req.speaker).strip())

    if not speaker_id:
        raise HTTPException(
            status_code=400,
            detail="Speaker inválido. Usa 0..3 o es_0..es_3."
        )

    try:
        audio = model.apply_tts(
            text=req.text,
            speaker=speaker_id,
            sample_rate=SAMPLE_RATE,
        )

        wav_buffer = io.BytesIO()

        sf.write(
            wav_buffer,
            audio.numpy(),
            samplerate=SAMPLE_RATE,
            format="WAV",
        )

        wav_buffer.seek(0)

        return StreamingResponse(
            wav_buffer,
            media_type="audio/wav"
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error generando audio: {exc}"
        )
