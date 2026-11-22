# The deidentify function as a container image: the refinery handlers plus an open GLiNER model
# for the cross-check (ner = comprehend+entities+gliner). Build context is the repository root:
#   python scripts/build_deidentify_image.py
#
# The model is fetched at build time from a pinned revision and its weights are checked against a
# pinned SHA-256. At run time the function reads it from /opt/gliner-model and never calls out.

FROM public.ecr.aws/lambda/python:3.12

ARG GLINER_REPO=knowledgator/gliner-pii-base-v1.0
ARG GLINER_REVISION=61726e0ad791dcab3e29339bbec3ad42ded65641
ARG GLINER_WEIGHTS_SHA256=da21d12e61e3da22cb93d2663b8593e752c440479a68a647b061447bcd8f9e42

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# The CPU build of torch: the default wheel carries GPU libraries that put the image past
# Lambda's 10 GB limit.
RUN pip install "torch==2.15.0" --index-url https://download.pytorch.org/whl/cpu \
    && pip install "gliner==0.2.30" "sentencepiece" "protobuf" "pydantic>=2" \
    && python -c "import gliner, torch; print(gliner.__version__, torch.__version__)"

RUN python - <<PY
import hashlib, pathlib
from huggingface_hub import snapshot_download
dest = pathlib.Path("/opt/gliner-model")
snapshot_download("${GLINER_REPO}", revision="${GLINER_REVISION}", local_dir=dest,
                  allow_patterns=["gliner_config.json", "pytorch_model.bin", "*.json", "spm.model"])
digest = hashlib.sha256((dest / "pytorch_model.bin").read_bytes()).hexdigest()
assert digest == "${GLINER_WEIGHTS_SHA256}", f"model weights checksum {digest} does not match the pin"
print("model pinned at ${GLINER_REVISION}", digest)
PY

COPY src/refinery ${LAMBDA_TASK_ROOT}/refinery

# Nothing may reach the model hub at run time; caches go to the only writable path.
ENV REFINERY_GLINER_MODEL_DIR=/opt/gliner-model \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HOME=/tmp/hf \
    TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=2 \
    MALLOC_ARENA_MAX=2

RUN python -c "from refinery.detectors.gliner import load_model; load_model('/opt/gliner-model'); print('model loads offline')"

CMD ["refinery.handlers.deidentify.handler"]
