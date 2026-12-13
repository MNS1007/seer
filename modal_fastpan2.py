"""Run FastPAN2 (open weights, IFM/FastPAN2) on a Modal B200.

One-time weight download (CPU only, ~70 GB into a Modal Volume):
  modal run modal_fastpan2.py::download

Generate (caption = PAN2 7-key JSON; write one with caption.py):
  modal run modal_fastpan2.py --caption runs/cap.json --image desk.jpg --seconds 5 --seeds 1,2,3

Cost: B200 is billed per second while the container is up. scaledown_window keeps it
warm for 5 min between runs; stop early with `modal app stop fastpan2`.
"""
import time
from pathlib import Path

import modal

app = modal.App("fastpan2")
vol = modal.Volume.from_name("fastpan2-weights", create_if_missing=True)
CACHE = "/weights"

# PyPI fastvideo 0.2.1 has no PAN2 pipeline, and FastVideo's FastPAN2 recipe says its VSA2 kernels
# build on first use from a source checkout. So: CUDA 13 devel base (nvcc), FastVideo from git main,
# torch from the cu130 index, matching FastVideo's own docker/Dockerfile.
image = (
    modal.Image.from_registry("nvidia/cuda:13.0.0-cudnn-devel-ubuntu22.04", add_python="3.12")
    .apt_install("ffmpeg", "git", "build-essential", "cmake", "libgl1", "libglib2.0-0")
    .run_commands(
        "git clone --depth 1 https://github.com/hao-ai-lab/FastVideo /FastVideo",
        "cd /FastVideo && pip install -e . --extra-index-url https://download.pytorch.org/whl/cu130",
        # torchaudio's binary didn't match torch (libtorchaudio.so failed to load); FastPAN2 has no audio.
        "pip uninstall -y torchaudio",
        "pip install huggingface_hub git+https://github.com/ifm-ai/pan2-guardrail",
    )
    .env({"HF_HOME": CACHE, "CUDA_HOME": "/usr/local/cuda", "TORCH_CUDA_ARCH_LIST": "10.0a"})
)


@app.function(image=image, volumes={CACHE: vol}, timeout=3600, cpu=8, memory=16384)
def download():
    from huggingface_hub import snapshot_download

    t0 = time.time()
    path = snapshot_download("IFM/FastPAN2")
    vol.commit()
    print(f"downloaded to {path} in {time.time() - t0:.0f}s")


@app.function(image=image, timeout=600)
def check():
    """CPU-only import check, so a broken image fails cheaply before any GPU starts."""
    import fastvideo  # noqa: F401
    from fastvideo import VideoGenerator  # noqa: F401
    import transformers.models.bloom.modeling_bloom  # noqa: F401  (the import that crashed before)
    print("imports ok")


@app.cls(image=image, gpu="B200", volumes={CACHE: vol}, timeout=1800, scaledown_window=120, max_containers=1)
class FastPAN2:
    @modal.enter()
    def load(self):
        from fastvideo import VideoGenerator

        t0 = time.time()
        self.gen = VideoGenerator.from_pretrained("IFM/FastPAN2", num_gpus=1, text_encoder_cpu_offload=True)
        print(f"model loaded in {time.time() - t0:.0f}s")

    @modal.method()
    def generate(self, caption: str, image_bytes: bytes | None, seconds: int, seed: int) -> tuple[bytes, float]:
        import tempfile

        frames = 4 * -(-seconds * 24 // 4) + 1  # frames = 4 * ceil(seconds * 24 / 4) + 1
        with tempfile.TemporaryDirectory() as d:
            img = None
            if image_bytes:
                img = f"{d}/start.png"
                Path(img).write_bytes(image_bytes)
            out = f"{d}/out.mp4"
            t0 = time.time()
            self.gen.generate_video(
                caption, image_path=img, height=704, width=1248,
                num_frames=frames, seed=seed, output_path=out, save_video=True,
            )
            dt = time.time() - t0
            return Path(out).read_bytes(), dt


@app.local_entrypoint()
def main(caption: str, image: str = "", seconds: int = 5, seeds: str = "1", out: str = "runs"):
    cap = Path(caption).read_text().strip()
    img = Path(image).read_bytes() if image else None
    folder = Path(out) / time.strftime("modal-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "caption.json").write_text(cap)
    model = FastPAN2()
    for seed in [int(s) for s in seeds.split(",")]:
        t0 = time.time()
        video, gen_s = model.generate.remote(cap, img, seconds, seed)
        (folder / f"seed-{seed}.mp4").write_bytes(video)
        print(f"seed {seed}: generation {gen_s:.1f}s, round trip {time.time() - t0:.1f}s")
    print("clips in", folder)
