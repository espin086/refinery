import sys

from refinery.training import train


def test_defaults():
    a = train.parse_args([])
    assert a.base_model == "google/gemma-4-E4B-it"
    assert a.revision == "main"
    assert a.task == "issue-category"
    assert a.epochs == 3
    assert a.lr == 2e-4
    assert (a.lora_r, a.lora_alpha) == (16, 32)
    assert (a.max_seq_len, a.batch_size, a.grad_accum) == (2048, 4, 4)
    assert (a.eval_fraction, a.seed, a.max_eval) == (0.1, 42, 500)
    assert a.hf_token_env == "HF_TOKEN"  # noqa: S105


def test_overrides_and_no_heavy_imports():
    a = train.parse_args(["--categories", "a,b", "--epochs", "1", "--dataset_version", "v@1"])
    assert a.categories == "a,b"
    assert a.epochs == 1
    assert a.dataset_version == "v@1"
    assert "torch" not in sys.modules
    assert "transformers" not in sys.modules
