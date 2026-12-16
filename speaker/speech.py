"""Local speech endpoints, bounded PCM capture, and optional acoustic wake word."""
import asyncio
import io
import math
import wave
from pathlib import Path

import httpx

from speaker.schema import Settings

MAX_AUDIO_BYTES = 512_000  # A maximum of 15 seconds of 16 kHz mono PCM plus header.


def inspect_wav(data: bytes):
    if len(data)>MAX_AUDIO_BYTES:
        raise ValueError("Audio is too large; use at most 15 seconds of mono 16 kHz PCM")
    try:
        with wave.open(io.BytesIO(data),"rb") as audio:
            if audio.getcomptype()!="NONE" or audio.getsampwidth()!=2 or audio.getnchannels()!=1 or audio.getframerate()!=16000:
                raise ValueError("Input must be uncompressed mono 16-bit PCM WAV at 16000 Hz")
            frames=audio.getnframes()
            raw=audio.readframes(frames)
            if not 0<frames<=240000 or len(raw)!=frames*2:
                raise ValueError("WAV is empty, truncated, or longer than 15 seconds")
            return frames/16000
    except (wave.Error,EOFError) as exc:
        raise ValueError("Invalid WAV audio") from exc


def pcm_wav(pcm: bytes, rate=16000):
    buffer=io.BytesIO()
    with wave.open(buffer,"wb") as audio:
        audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(rate);audio.writeframes(pcm)
    return buffer.getvalue()


class Speech:
    def __init__(self, config: Settings, client: httpx.AsyncClient):
        self.config,self.client=config,client
        self.lock=asyncio.Lock()

    async def transcribe(self, audio: bytes):
        inspect_wav(audio)
        response=await self.client.post(self.config.asr_url+"/inference",
            files={"file":("command.wav",audio,"audio/wav")},
            data={"response_format":"json","temperature":"0.0"},timeout=60)
        response.raise_for_status()
        text=response.json().get("text","").strip()
        if not text or len(text)>1000:
            raise ValueError("Speech recognition returned no usable command")
        return text

    async def synthesize(self,text: str):
        if not 1<=len(text)<=1500:
            raise ValueError("Response is too long for a spoken announcement")
        response=await self.client.post(self.config.tts_url+"/synthesize",json={"text":text},timeout=30)
        response.raise_for_status()
        if len(response.content)>4_000_000 or not response.content.startswith(b"RIFF"):
            raise ValueError("TTS returned an invalid or oversized WAV response")
        # Parse the actual WAV header; microphone-rate constraints do not apply to TTS.
        with wave.open(io.BytesIO(response.content),"rb") as audio:
            if audio.getsampwidth()!=2 or audio.getcomptype()!="NONE" or audio.getnchannels() not in {1,2}:
                raise ValueError("TTS must return 16-bit PCM WAV")
            if len(audio.readframes(audio.getnframes()))!=audio.getnframes()*audio.getnchannels()*2:
                raise ValueError("TTS returned truncated WAV audio")
        return response.content

    async def say(self,text: str):
        async with self.lock:
            audio=await self.synthesize(text)
            await asyncio.to_thread(play_wav,audio)


def audio_modules():
    try:
        import numpy as np
        import sounddevice as sd
        return np,sd
    except (ImportError,OSError) as exc:
        raise RuntimeError("Install speaker/requirements-audio.txt and the system PortAudio library for microphone/playback") from exc


def play_wav(data: bytes):
    np,sd=audio_modules()
    with wave.open(io.BytesIO(data),"rb") as audio:
        frames=np.frombuffer(audio.readframes(audio.getnframes()),dtype="<i2")
        frames=frames.reshape(-1,audio.getnchannels())
        sd.play(frames,audio.getframerate());sd.wait()


def ready_tone():
    np,_=audio_modules()
    samples=np.arange(1920)
    envelope=np.sin(math.pi*samples/1920)**2
    tone=(1200*np.sin(2*math.pi*660*samples/16000)*envelope).astype("<i2")
    play_wav(pcm_wav(tone.tobytes()))


def record_utterance(device=None, maximum_seconds=10, silence_seconds=.8, rms_threshold=300, stop_event=None):
    """Basic energy VAD for a quiet-room prototype; no always-on disk recording."""
    np,sd=audio_modules()
    block=1280  # 80 ms, also the openWakeWord input frame size.
    chunks=[];started=False;quiet=0
    with sd.RawInputStream(samplerate=16000,blocksize=block,channels=1,dtype="int16",device=device) as stream:
        for _ in range(int((maximum_seconds+5)/.08)):
            if stop_event is not None and stop_event.is_set():
                return None
            raw,overflow=stream.read(block)
            if overflow:
                raise RuntimeError("Microphone overflow; lower model load or choose another audio device")
            data=bytes(raw)
            level=float(np.sqrt(np.mean(np.frombuffer(data,dtype="<i2").astype(float)**2)))
            if level>=rms_threshold:
                started=True;quiet=0
            elif started:
                quiet+=1
            if started:
                chunks.append(data)
                if quiet*.08>=silence_seconds or len(chunks)*.08>=maximum_seconds:
                    break
    if not chunks:
        raise ValueError("No speech detected; check the microphone and room noise threshold")
    return pcm_wav(b"".join(chunks))


def wait_for_wake(model_path: str, device=None, threshold=.6, stop_event=None):
    path=Path(model_path).expanduser()
    if not path.is_file():
        raise ValueError("Supply an existing trained wake-word .onnx model; a phrase string is not a wake model")
    np,sd=audio_modules()
    try:
        from openwakeword.model import Model
    except ImportError as exc:
        raise RuntimeError("Install openwakeword in a compatible environment for acoustic wake-word mode") from exc
    # Do not download models automatically while listening in a client's home.
    model=Model(wakeword_models=[str(path)],inference_framework="onnx")
    hits=0
    with sd.RawInputStream(samplerate=16000,blocksize=1280,channels=1,dtype="int16",device=device) as stream:
        while True:
            if stop_event is not None and stop_event.is_set():
                return False
            raw,overflow=stream.read(1280)
            if overflow:
                hits=0;model.reset();continue
            scores=model.predict(np.frombuffer(bytes(raw),dtype="<i2"))
            hits=hits+1 if scores and max(float(x) for x in scores.values())>=threshold else 0
            if hits>=2:
                return True
