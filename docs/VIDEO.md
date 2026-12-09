# ABYSS — films

## 1. Blender dive (current trailer candidate)

`data/abyss_blender_15s.mp4` — 1920×1080, 24 fps, 15.0 s, H.264 + AAC.
Poster: `data/abyss_blender_15s_poster.png`.

This is a real 3D render of one surveyed seamount, not a dashboard:

| Component | Source |
|---|---|
| Terrain mesh | NCEI multibeam mosaic around `sm-00f7478069cd`, 70×70 grid samples (≈0.55 km spacing), peak-centred, 15.0 km across |
| Relief shown | 1,313 m (direct multibeam), rendered at **8× vertical exaggeration** |
| Lighting | overhead spot + point rig, gold summit key, volumetric scatter fog |
| Particles | marine snow |
| Audio | 48 Hz drone bed + four sonar pings, generated in `numpy` |

### Storyboard

| Time | Beat |
|---:|---|
| 0–3.4 | Terrain reveal, `1,313 m` and feature ID fade in |
| 3.6–7.6 | “A seamount with no name.” |
| 8.0–11.6 | “No catalog match within 20 km.” |
| 12.0–15.0 | “35 review candidates. 0 confirmed.” / “Next: a ship.” |

The nearest catalogued feature is 20.9 km away
(`data/candidates/review_set_35.csv`), so the 20 km line is literal. The film
shows 35 review candidates and 0 confirmed, never “discovered.”

### Re-render

```bash
# still
/Applications/Blender.app/Contents/MacOS/Blender -b \
  --python server/blender_sm00f.py -- --still 216

# 360 frames (≈16 min at 16 samples, Eevee)
/Applications/Blender.app/Contents/MacOS/Blender -b \
  --python server/blender_sm00f.py -- --frames 360

# overlays + audio bed
.venv/bin/python server/blender_overlays.py
.venv/bin/python server/blender_audio.py

# encode
ffmpeg -y -framerate 24 -i data/blender_frames_15s/frame_%04d.png \
  -framerate 24 -i data/blender_overlay/overlay_%04d.png \
  -i data/blender_audio.wav \
  -filter_complex "[0:v][1:v]overlay=0:0:format=auto,fade=t=out:st=13.4:d=1.6" \
  -c:v libx264 -pix_fmt yuv420p -crf 18 -preset medium \
  -c:a aac -b:a 192k -shortest -movflags +faststart \
  data/abyss_blender_15s.mp4
```

Known limits: the survey crop still ends on a skirted plinth, and the far water
horizon can show a faint seam on the shallowest camera angles (softened by the
top fade in the type layer). Fix both before a public cut.

## 2. 20-second animatic (kept as data explainer)

## Output

- `data/abyss_20s.mp4` — 1920×1080, 24 fps, 20 s
- `data/abyss_20s_poster.png` — poster frame
- `data/video_frames/` — 480 PNG frames
- `data/video_audio.wav` — generated drone + sonar bed
- `frontend/video.html` — deterministic WebGL animatic
- `server/render_video.py` — frame renderer

## Storyboard implemented

| Time | Beat |
|---:|---|
| 0–4 | 37,450 raw gravity anomalies; 5° replay box sweeps the Pacific |
| 4–9 | counter collapses to 35 sonar-backed + 33 strict targets |
| 9–14 | focus on `sm-00f7478069cd`, 1,313 m relief, NCEI profile |
| 14–18 | 33 deep-water multi-physics targets |
| 18–20 | ABYSS end card: 35 review candidates, 33 targets, 0 confirmed |

## Data shown

- `sm-00f7478069cd` — 1,313 m direct NCEI relief, audit survivor
- 35 sonar-backed review candidates (`review_set_35.csv`)
- 33 strict multi-physics targets (`unmapped_targets_strict.csv`)
- 37,450 raw candidates from the pipeline

## Honest labels

The video says **review candidates** and **targets**, not confirmed
discoveries. It shows **0 confirmed** on the end card. The 33 targets are
geophysical, not sonar-verified.

The original 9,442 “non-sonar” pool is 7,741 land / 1,701 ocean. The video shows
the raw 37,450 layer as the opening visual, then the filtered review set.

## Re-render

```bash
PYTHONPATH=src .venv/bin/python -m server.render_video
ffmpeg -y -framerate 24 \
  -i data/video_frames/frame_%04d.png \
  -i data/video_audio.wav \
  -c:v libx264 -pix_fmt yuv420p -crf 18 -preset medium \
  -c:a aac -b:a 192k -shortest -movflags +faststart \
  data/abyss_20s.mp4
```

## Publish notes

The end card currently says **OPEN PIPELINE · DOI PENDING** because no DOI has
been minted. Replace that text with the real URL/DOI before publishing.

Google Earth was not used for the dive because its ocean floor is too
low-resolution and would fake the seamount. The animatic uses the actual
pipeline globe and the NCEI cross-section.
