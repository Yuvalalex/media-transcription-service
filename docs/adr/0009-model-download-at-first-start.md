# 0009. The model downloads at first start, into a volume

Status: Accepted (2026-12-15)

## Decision
The image does not bake in model weights. On first start the model downloads to the `hf-cache` volume; `make models` does it ahead of time into that volume (`make preload` into the host cache, without Docker). While it loads, a `model.loading_progress` log line every 10 s and the UI banner (from `/ready`'s `downloaded_mb`) show it is alive. `/ready` is 503 until loading finishes; uploads during loading are accepted and wait in the queue; if loading fails, intake returns 503 `model_unavailable`.

## Consequences
Fast build and small image; first start takes minutes (measured in the README). After that the service runs offline.
