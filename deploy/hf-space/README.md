---
title: Media Transcription
emoji: 🎙️
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# Media Transcription (demo)

Upload an audio or video file, get a timestamped transcript (TXT, SRT, VTT, JSON). FastAPI plus faster-whisper on free CPU.

Demo limits: `base` model, 50 MB and 10 minutes per file, no Hebrew routing, storage is wiped on restart. The first request after a cold start waits for the model to load.

Source and full-size deployment: https://github.com/Yuvalalex/media-transcription-service
