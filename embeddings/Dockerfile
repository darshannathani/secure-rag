# The model is added at build time, so the running demo downloads nothing.
FROM python:3.12-slim AS model
RUN pip install --no-cache-dir huggingface_hub
RUN hf download sentence-transformers/all-MiniLM-L6-v2 \
      --revision 1110a243fdf4706b3f48f1d95db1a4f5529b4d41 \
      --include "*.json" --include "vocab.txt" --include "model.safetensors" --include "onnx/model.onnx" \
      --local-dir /model \
 && rm -rf /model/.cache

FROM ghcr.io/huggingface/text-embeddings-inference:cpu-1.8
COPY --from=model /model /model
ENV HF_HUB_OFFLINE=1
CMD ["--model-id", "/model", "--port", "80"]
