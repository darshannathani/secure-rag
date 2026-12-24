# The model is added at build time, so the running demo downloads nothing.
FROM --platform=$BUILDPLATFORM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS model
RUN pip install --no-cache-dir huggingface_hub==2.8.0
RUN hf download sentence-transformers/all-MiniLM-L6-v2 \
      --revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 \
      --include "*.json" --include "vocab.txt" --include "model.safetensors" --include "onnx/model.onnx" \
      --local-dir /model \
 && rm -rf /model/.cache

FROM ghcr.io/huggingface/text-embeddings-inference:cpu-1.8@sha256:8de25e75ce39617f17f2f6c77d60a4f75b65e779ed5005420eb1400072a15c1c
COPY --from=model /model /model
ENV HF_HUB_OFFLINE=1
CMD ["--model-id", "/model", "--port", "80"]
