#!/bin/bash
# Encode frames/ -> MP4 (H.264, 24 fps) and GIF (12 fps, 800 px, palette). Still = s2 (90 deg) frame.
set -e
cd "$(dirname "$0")"
ffmpeg -y -loglevel error -framerate 24 -i frames/f%04d.png -c:v libx264 -pix_fmt yuv420p -crf 20 -preset slow -movflags +faststart bb84_satellite_pass.mp4
ffmpeg -y -loglevel error -framerate 24 -i frames/f%04d.png -vf "fps=12,scale=800:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" bb84_satellite_pass.gif
cp frames/f0240.png bb84_satellite_pass_still_s2_90deg.png
ls -la bb84_satellite_pass*
