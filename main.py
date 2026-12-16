import os, shutil, subprocess, uuid, textwrap
from pathlib import Path
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

ROOT = Path(os.getenv("WORK_DIR", "/tmp/yolo-clips"))
ROOT.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="YOLO CLIPS AI Editor", version="2.0.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=False,
    allow_methods=["*"], allow_headers=["*"]
)

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "FFmpeg failed")[-2500:])
    return p.stdout

def esc_filter_path(path: Path) -> str:
    # All generated paths are under our controlled work directory.
    return str(path).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")

@app.get("/")
def home():
    return {"name": "YOLO CLIPS AI Editor", "status": "running", "version": "2.0.0"}

@app.get("/health")
def health():
    return {"ok": True, "version": "2.0.0"}

@app.post("/edit")
async def edit_video(
    file: UploadFile = File(...),
    title: str = Form(""),
    caption: str = Form(""),
    aspect: str = Form("9:16"),
    framing: str = Form("blur"),
    style: str = Form("viral"),
    subtitles: UploadFile | None = File(None)
):
    suffix = Path(file.filename or "").suffix.lower()
    allowed = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
    if suffix not in allowed:
        raise HTTPException(status_code=400, detail="Upload MP4, MOV, MKV, WEBM or M4V.")
    if aspect not in {"9:16", "1:1", "16:9"}:
        raise HTTPException(status_code=422, detail="Unsupported aspect ratio.")
    if framing not in {"blur", "crop", "fit"}:
        raise HTTPException(status_code=422, detail="Unsupported framing mode.")
    if style not in {"viral", "clean", "cinematic"}:
        raise HTTPException(status_code=422, detail="Unsupported editing style.")

    job_id = uuid.uuid4().hex[:12]
    job_dir = ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    source = job_dir / ("source" + suffix)
    output = job_dir / "yolo-edited.mp4"
    title_file = job_dir / "title.txt"
    caption_file = job_dir / "caption.txt"
    srt_file = None

    try:
        size = 0
        with source.open("wb") as dst:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > 750 * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="Maximum upload size is 750 MB.")
                dst.write(chunk)

        if subtitles and subtitles.filename:
            if Path(subtitles.filename).suffix.lower() != ".srt":
                raise HTTPException(status_code=400, detail="Timed subtitle file must be .srt format.")
            srt_file = job_dir / "captions.srt"
            srt_file.write_bytes(await subtitles.read())

        # drawtext textfiles avoid shell/filter escaping problems and allow multi-line text.
        wrapped_title = "\n".join(textwrap.wrap(title.strip(), width=24))[:220]
        wrapped_caption = "\n".join(textwrap.wrap(caption.strip(), width=28))[:500]
        title_file.write_text(wrapped_title, encoding="utf-8")
        caption_file.write_text(wrapped_caption, encoding="utf-8")

        if aspect == "9:16":
            W, H = 1080, 1920
        elif aspect == "1:1":
            W, H = 1080, 1080
        else:
            W, H = 1920, 1080

        if framing == "blur":
            vf = (
                f"split=2[bg][fg];"
                f"[bg]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},boxblur=28:12[back];"
                f"[fg]scale={W}:{H}:force_original_aspect_ratio=decrease[front];"
                f"[back][front]overlay=(W-w)/2:(H-h)/2"
            )
        elif framing == "crop":
            vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        else:
            vf = f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black"

        if style == "viral":
            vf += ",eq=contrast=1.13:saturation=1.28:brightness=0.01,unsharp=5:5:0.8:3:3:0.3"
        elif style == "cinematic":
            vf += ",eq=contrast=1.12:saturation=1.12:brightness=-0.015,vignette=PI/5"
        else:
            vf += ",eq=contrast=1.04:saturation=1.06"

        # Optional timed subtitles from an SRT file.
        if srt_file:
            vf += f",subtitles=filename='{esc_filter_path(srt_file)}':force_style='FontName=DejaVu Sans,FontSize=22,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1,Alignment=2,MarginV=150'"

        font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if title.strip():
            vf += (
                f",drawtext=fontfile='{font}':textfile='{esc_filter_path(title_file)}':"
                f"fontcolor=white:fontsize=58:borderw=4:bordercolor=black:"
                f"box=1:boxcolor=black@0.38:boxborderw=18:x=(w-text_w)/2:y=h*0.08"
            )
        if caption.strip():
            vf += (
                f",drawtext=fontfile='{font}':textfile='{esc_filter_path(caption_file)}':"
                f"fontcolor=yellow:fontsize=54:borderw=5:bordercolor=black:"
                f"box=1:boxcolor=black@0.42:boxborderw=16:x=(w-text_w)/2:y=h*0.72-text_h/2"
            )

        run([
            "ffmpeg", "-y", "-i", str(source),
            "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "21", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(output)
        ])
        return {
            "job_id": job_id,
            "status": "completed",
            "video": f"/files/{job_id}/{output.name}",
            "download_name": "yolo-clips-edited.mp4",
            "aspect_ratio": aspect,
            "message": "Your edited video is ready. Timed subtitles are burned in if you supplied an SRT file."
        }
    except HTTPException:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise
    except Exception as e:
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        await file.close()
        if subtitles:
            await subtitles.close()

app.mount("/files", StaticFiles(directory=str(ROOT)), name="files")
