"""Roda na VM do Colab: consome /content/pf/jobs/*.json e grava em /content/pf/out.

Um modelo por processo. Quando o tipo do job muda, o processo se reinicia (execv),
o que devolve toda a RAM e VRAM sem depender do garbage collector.
"""
import json, os, subprocess, sys, time, traceback
from pathlib import Path

ROOT = Path("/content/pf"); JOBS = ROOT/"jobs"; OUT = ROOT/"out"
FLUX = "black-forest-labs/FLUX.2-klein-4B"
WAN = "Wan-AI/Wan2.2-I2V-A14B-Diffusers"
GGUF = "QuantStack/Wan2.2-I2V-A14B-GGUF"
LIGHT = "lightx2v/Wan2.2-Lightning"
LIGHT_DIR = "Wan2.2-I2V-A14B-4steps-lora-rank64-Seko-V1/"
T0 = time.time()


def log(*a):
    print(f"{time.time()-T0:.0f}s |", *a, flush=True)


def native_dtype():
    import torch
    return torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16


def load_image_model():
    """FLUX.2 klein com o codificador de texto em 4 bits: ~11 GB de VRAM, quase nada de RAM."""
    from diffusers import Flux2KleinPipeline, Flux2Transformer2DModel
    from transformers import BitsAndBytesConfig, Qwen3ForCausalLM
    dt = native_dtype()
    text = Qwen3ForCausalLM.from_pretrained(FLUX, subfolder="text_encoder", torch_dtype=dt, device_map={"": 0},
        quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dt))
    transformer = Flux2Transformer2DModel.from_pretrained(FLUX, subfolder="transformer", torch_dtype=dt, device_map="cuda")
    pipe = Flux2KleinPipeline.from_pretrained(FLUX, text_encoder=text, transformer=transformer, torch_dtype=dt)
    pipe.vae.to("cuda")
    return pipe


def load_video_model():
    """Wan 2.2 14B em GGUF Q4 + LoRA de 4 passos: ~12 GB de VRAM, ~23 GB de RAM."""
    from concurrent.futures import ThreadPoolExecutor
    import torch
    from diffusers import (AutoencoderKLWan, FlowMatchEulerDiscreteScheduler, GGUFQuantizationConfig,
                           WanImageToVideoPipeline, WanTransformer3DModel)
    from huggingface_hub import hf_hub_download
    from transformers import UMT5EncoderModel
    dt = native_dtype()
    with ThreadPoolExecutor(2) as ex:
        high, low = ex.map(lambda n: hf_hub_download(GGUF, f"{n}Noise/Wan2.2-I2V-A14B-{n}Noise-Q4_K_S.gguf"), ("High", "Low"))

    def transformer(path, sub):
        return WanTransformer3DModel.from_single_file(path, config=WAN, subfolder=sub, torch_dtype=dt,
                                                      quantization_config=GGUFQuantizationConfig(compute_dtype=dt))
    pipe = WanImageToVideoPipeline.from_pretrained(
        WAN, transformer=transformer(high, "transformer"), transformer_2=transformer(low, "transformer_2"),
        text_encoder=UMT5EncoderModel.from_pretrained(WAN, subfolder="text_encoder", torch_dtype=torch.bfloat16),
        vae=AutoencoderKLWan.from_pretrained(WAN, subfolder="vae", torch_dtype=torch.float32))
    pipe.load_lora_weights(LIGHT, weight_name=LIGHT_DIR+"high_noise_model.safetensors", adapter_name="high")
    pipe.load_lora_weights(LIGHT, weight_name=LIGHT_DIR+"low_noise_model.safetensors", adapter_name="low",
                           load_into_transformer_2=True)
    pipe.scheduler = FlowMatchEulerDiscreteScheduler(shift=5.0)
    pipe.vae.enable_tiling(); pipe.enable_model_cpu_offload()
    return pipe


def run_image(pipe, job):
    import torch
    from PIL import Image
    kw = {"image": [Image.open(OUT/r).convert("RGB") for r in job["refs"]]} if job["refs"] else {}
    im = pipe(prompt=job["prompt"], width=job["width"], height=job["height"], num_inference_steps=4, guidance_scale=1.0,
              generator=torch.Generator("cpu").manual_seed(job["seed"]), **kw).images[0]
    save(job["name"]+".png", im.save)


def run_video(pipe, job):
    import numpy as np, torch
    from PIL import Image
    first = Image.open(OUT/job["start"]).convert("RGB")
    last = Image.open(OUT/job["end"]).convert("RGB")

    def step(_, i, __, kw):
        log(job["name"], f"passo {i+1}/4"); return kw
    v = pipe(image=first, last_image=last, prompt=job["prompt"], width=first.width, height=first.height,
             num_frames=job["frames"], num_inference_steps=4, guidance_scale=1.0, guidance_scale_2=1.0,
             generator=torch.Generator("cpu").manual_seed(job["seed"]), callback_on_step_end=step).frames[0]
    v = (np.nan_to_num(v)*255).round().clip(0, 255).astype(np.uint8)
    save(job["name"]+".npz", lambda p: np.savez_compressed(p, a=v))


def save(name, write):
    """Grava e renomeia: quem baixa nunca ve arquivo pela metade."""
    tmp = OUT/("tmp_"+name); write(tmp); tmp.rename(OUT/name)


def next_job():
    for f in sorted(JOBS.glob("*.json")):
        try: return f, json.loads(f.read_text())
        except ValueError: pass      # upload em andamento
    return None, None


def main():
    kind = pipe = None
    log("worker pronto")
    while True:
        f, job = next_job()
        if not job:
            time.sleep(1); continue
        if kind and job["kind"] != kind:
            log("trocando de modelo"); os.execv(sys.executable, [sys.executable, __file__])
        t = time.time()
        try:
            if pipe is None:
                kind = job["kind"]; log("carregando modelo de", kind)
                pipe = {"image": load_image_model, "video": load_video_model}[kind](); log("modelo pronto")
            {"image": run_image, "video": run_video}[kind](pipe, job)
            log("OK", job["name"], f"{time.time()-t:.0f}s")
        except Exception:
            traceback.print_exc(); log("FALHOU", job["name"])
            (OUT/(job["name"]+".err")).write_text(traceback.format_exc()[-1500:])
            f.rename(f.with_suffix(".failed"))
            if pipe is None: os.execv(sys.executable, [sys.executable, __file__])
            import torch; torch.cuda.empty_cache(); continue
        f.rename(f.with_suffix(".done"))


if __name__ == "__main__":
    if "--install" in sys.argv:
        JOBS.mkdir(parents=True, exist_ok=True); OUT.mkdir(exist_ok=True)
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "bitsandbytes>=0.46", "gguf>=0.10", "ftfy"],
                           capture_output=True, text=True)
        print("pip", r.returncode, r.stderr[-300:] if r.returncode else "")
        sys.exit(r.returncode)
    main()
