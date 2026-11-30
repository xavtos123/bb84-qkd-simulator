# Satellite-pass figures

These scripts regenerate the README figures from `results/satellite_pass.csv`.

- `make_charts.py` writes `docs/img/bb84_satellite_pass.png`.
- `render_bb84_pass.py` writes frames under `tools/visuals/frames/`. Real values are drawn only on the five sample frames. Between those samples the satellite position is interpolated for display, and the HUD keeps the last real sample.
- `make_video.sh` encodes `tools/visuals/bb84_satellite_pass.gif` from those frames. The README copy is `docs/img/bb84_satellite_pass.gif`.

```bash
python3 tools/visuals/make_charts.py
python3 tools/visuals/render_bb84_pass.py
bash tools/visuals/make_video.sh
cp tools/visuals/bb84_satellite_pass.gif docs/img/bb84_satellite_pass.gif
```

The chart script needs matplotlib, numpy, pandas, and Pillow. The animation script needs matplotlib and numpy. Encoding the GIF needs ffmpeg. None of that is part of the `bb84sim` package. The tests do not run these scripts, and Ruff does not check this folder.

Figures by Xavier Frederick.
