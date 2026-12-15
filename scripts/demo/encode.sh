#!/bin/sh
# demo-assets/capture.mp4 -> docs/demo/demo.mp4 (h264) and docs/demo/demo.gif (palette-optimised). Both aim for < 10 MB.
set -eu
cd "$(dirname "$0")/../.."
in=demo-assets/capture.mp4
mkdir -p docs/demo
ffmpeg -y -loglevel error -i "$in" -vf "fps=30,scale=1280:-2" -c:v libx264 -crf 28 -preset slow \
  -pix_fmt yuv420p -movflags +faststart -an docs/demo/demo.mp4
ffmpeg -y -loglevel error -i "$in" \
  -vf "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4" \
  docs/demo/demo.gif
ls -lh docs/demo/demo.mp4 docs/demo/demo.gif
