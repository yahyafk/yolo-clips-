# YOLO CLIPS AI Editor v2

Upload a video you own or have permission to edit. The `/edit` endpoint exports an edited MP4 with selectable aspect ratio, background framing, visual preset, optional headline and caption overlay, and optional timed SRT subtitles.

- Supported inputs: MP4, MOV, MKV, WEBM, M4V
- Maximum upload size: 750 MB
- Output: MP4 / H.264 + AAC
- Presets: Viral (contrast/saturation/sharpen), Clean, Cinematic
- Aspect ratios: 9:16, 1:1, 16:9
- Framing: blurred background, crop, fit
- Captions: static caption overlay or timed `.srt` subtitles

Deploy by replacing the backend repository files and letting Railway redeploy. The service stores generated files in `/tmp`; files can disappear after a restart or redeploy. This is an FFmpeg editing MVP, not yet word-by-word AI transcription, motion tracking, or automatic scene-aware reframing.
