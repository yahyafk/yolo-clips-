import os, re, shutil, subprocess, uuid
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, HttpUrl, Field

ROOT = Path(os.getenv('WORK_DIR', '/tmp/yolo-clips'))
ROOT.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='YOLO CLIPS AI Backend', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_credentials=False, allow_methods=['*'], allow_headers=['*'])

class GenerateRequest(BaseModel):
    url: HttpUrl
    clip_length: int = Field(default=30, ge=15, le=90)
    quantity: int = Field(default=3, ge=1, le=10)

@app.get('/')
def root():
    return {'name': 'YOLO CLIPS AI', 'status': 'running', 'note': 'MVP backend; video processing is available for source URLs accessible to yt-dlp.'}

@app.get('/health')
def health():
    return {'ok': True}

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or 'Command failed')[-1800:])
    return p.stdout

def process_job(job_dir: Path, url: str, clip_length: int, quantity: int):
    # Only process content the user owns or is authorized to download/edit, and that the source permits access to.
    video = job_dir / 'source.mp4'
    run(['yt-dlp', '--no-playlist', '-f', 'bv*[height<=1080]+ba/b[height<=1080]', '--merge-output-format', 'mp4', '-o', str(video), url])
    probe = run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(video)])
    duration = float(probe.strip())
    if duration < clip_length:
        raise RuntimeError('The source video is shorter than the requested clip length.')
    # Basic MVP moment selection: split the source into evenly spaced candidate windows.
    # Replace this heuristic with transcript/LLM scoring in a later iteration.
    count = min(quantity, max(1, int(duration // clip_length)))
    starts = []
    if count == 1:
        starts = [max(0, (duration - clip_length) / 2)]
    else:
        last = max(0, duration - clip_length)
        starts = [last * i / (count - 1) for i in range(count)]
    clips = []
    for i, start in enumerate(starts, 1):
        out = job_dir / f'clip-{i}.mp4'
        run(['ffmpeg', '-y', '-ss', str(start), '-i', str(video), '-t', str(clip_length), '-vf', "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920", '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-c:a', 'aac', '-movflags', '+faststart', str(out)])
        clips.append({'id': i, 'url': f'/files/{job_dir.name}/{out.name}', 'start_seconds': round(start, 1), 'length_seconds': clip_length})
    return clips

@app.post('/generate')
def generate(req: GenerateRequest):
    job_id = uuid.uuid4().hex[:12]
    job_dir = ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    try:
        clips = process_job(job_dir, str(req.url), req.clip_length, req.quantity)
        return {'job_id': job_id, 'status': 'completed', 'clips': clips, 'message': 'MVP clips created. Automatic viral-moment ranking, animated captions and title generation are not included yet.'}
    except Exception as e:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(e))

from fastapi.staticfiles import StaticFiles
app.mount('/files', StaticFiles(directory=str(ROOT)), name='files')
