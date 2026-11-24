from huggingface_hub import snapshot_download

p = snapshot_download(
    "google/gemma-4-E4B-it",
    revision="4ecc2ba63bcac23ba4a767fc87025b1450f84c9c",
    local_dir="models/gemma-4-E4B-it-4ecc2ba",
    allow_patterns=["*.json", "*.safetensors", "tokenizer*", "*.model", "*.jinja"],
)
print("downloaded", p)
