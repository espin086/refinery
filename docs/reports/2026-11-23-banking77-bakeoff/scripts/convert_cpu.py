import mlx.core as mx

mx.set_default_device(mx.cpu)
from mlx_lm import convert

convert(
    "models/gemma-4-E4B-it-4ecc2ba", mlx_path="models/gemma-4-E4B-it-4bit", quantize=True, q_bits=4
)
print("CONVERT_DONE")
