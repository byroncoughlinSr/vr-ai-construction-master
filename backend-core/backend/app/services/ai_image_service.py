"""Stable Diffusion renders of the house, with Compel for prompts past CLIP's 77 tokens."""

import asyncio
import base64
import io
import logging
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

import torch
from compel import Compel
from diffusers import DPMSolverMultistepScheduler, StableDiffusionPipeline

from ..config import settings

logger = logging.getLogger(__name__)

MODEL_ID = "SG161222/Realistic_Vision_V5.1_noVAE"

NEGATIVE_PROMPT = (
    "cartoon, anime, sketch, drawing, painting, illustration, 3d render, cgi, toy, miniature, plastic, "
    "low quality, blurry, distorted, deformed, ugly, bad architecture, bad proportions, unrealistic, "
    "multiple structures, people, animals, text, watermark, signature, extra elements, "
    "oversaturated, undersaturated"
)

LIGHTING = {
    "day": "natural daylight, clear sky, soft shadows",
    "night": "evening lighting, warm interior lights, twilight sky",
    "sunset": "golden hour, warm sunset lighting, long shadows",
    "golden_hour": "golden hour photography, warm tones, dramatic lighting",
    "overcast": "overcast soft lighting, even illumination, cloudy sky",
}

ProgressCallback = Callable[[dict], Awaitable[Any]]


class AIImageService:
    """One Stable Diffusion pipeline, used by one generation at a time.

    Diffusers pipelines are not safe to run concurrently and loading twice doubles
    VRAM, so callers share ``get_image_service()``.
    """

    def __init__(self) -> None:
        """Pick the device; the model loads on the first generation."""
        self._lock = asyncio.Lock()
        self.pipe = None
        self.compel = None
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info(f"AI Image Service initialized with device: {self.device}")

    def _load_model_sync(self) -> StableDiffusionPipeline:
        """Load the pipeline (blocking; run in a worker thread).

        Returns:
            The pipeline on ``self.device`` with a DPM++ scheduler.
        """
        logger.info("Loading Stable Diffusion model (Realistic Vision)...")
        pipe = StableDiffusionPipeline.from_pretrained(
            MODEL_ID,
            torch_dtype=torch.float16 if self.device == "cuda" else torch.float32,
            safety_checker=None,
            requires_safety_checker=False,
        )
        pipe.scheduler = DPMSolverMultistepScheduler(
            beta_start=0.00085,
            beta_end=0.012,
            beta_schedule="scaled_linear",
            num_train_timesteps=1000,
            algorithm_type="dpmsolver++",
            solver_order=2,
            final_sigmas_type="sigma_min",
        )
        return pipe.to(self.device)

    async def initialize_model(self) -> None:
        """Load the pipeline and Compel once. Callers hold ``self._lock``.

        Compel encodes long prompts in 77-token chunks (``truncate_long_prompts=False``)
        so the style and lighting text after a long description is not dropped.
        """
        if self.pipe is not None:
            return
        try:
            loop = asyncio.get_running_loop()
            self.pipe = await loop.run_in_executor(None, self._load_model_sync)
            self.compel = Compel(
                tokenizer=self.pipe.tokenizer,
                text_encoder=self.pipe.text_encoder,
                truncate_long_prompts=False,
            )
            logger.info("Stable Diffusion model loaded successfully with Compel support")
        except Exception as e:
            logger.error(f"Failed to load Stable Diffusion model: {e}")
            raise

    async def generate_image(
        self,
        prompt: str,
        negative_prompt: Optional[str] = None,
        width: int = 768,
        height: int = 512,
        num_inference_steps: int = 50,
        guidance_scale: float = 8.0,
        num_images: int = 1,
        progress_callback: Optional[ProgressCallback] = None,
        generation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Render ``prompt``, waiting for any generation already running.

        Args:
            prompt: What to draw (any length).
            negative_prompt: What to avoid; a short default when None.
            width, height: Image size in pixels.
            num_inference_steps: Denoising steps.
            guidance_scale: How closely to follow the prompt.
            num_images: Images per prompt.
            progress_callback: Awaited with ``{generation_id, step, total_steps,
                percentage, status}`` after every step (needs ``generation_id``).
            generation_id: Names the files and the progress messages.

        Returns:
            ``{"success": True, "images": [{image_data (base64 PNG), filename, path,
            image_url}], "count"}``, or ``{"success": False, "error"}``.
        """
        async with self._lock:
            return await self._generate_image_locked(
                prompt, negative_prompt, width, height, num_inference_steps,
                guidance_scale, num_images, progress_callback, generation_id,
            )

    async def _generate_image_locked(
        self,
        prompt: str,
        negative_prompt: Optional[str],
        width: int,
        height: int,
        num_inference_steps: int,
        guidance_scale: float,
        num_images: int,
        progress_callback: Optional[ProgressCallback],
        generation_id: Optional[str],
    ) -> dict[str, Any]:
        """``generate_image`` with the lock held; same arguments and result."""
        try:
            await self.initialize_model()
            loop = asyncio.get_running_loop()
            negative_prompt = negative_prompt or "cartoon, low quality, blurry, text"

            def on_step(step: int, _timestep: Any, _latents: Any) -> None:
                """Hand one step's progress back to the event loop (runs in the worker)."""
                if not (progress_callback and generation_id):
                    return
                try:
                    asyncio.run_coroutine_threadsafe(progress_callback({
                        "generation_id": generation_id,
                        "step": step + 1,
                        "total_steps": num_inference_steps,
                        "percentage": min(int((step + 1) / num_inference_steps * 100), 100),
                        "status": "generating",
                    }), loop)
                except Exception as e:
                    logger.warning(f"Callback failure: {e}")

            pipeline_kwargs = {
                "width": width,
                "height": height,
                "num_inference_steps": num_inference_steps,
                "guidance_scale": guidance_scale,
                "num_images_per_prompt": num_images,
                "callback": on_step if progress_callback else None,
                "callback_steps": 1,
            }

            def generate_sync() -> Any:
                """Run the pipeline (blocking). Returns its output with ``images``."""
                with torch.no_grad():
                    if self.compel is None:
                        return self.pipe(prompt=prompt, negative_prompt=negative_prompt, **pipeline_kwargs)
                    prompt_embeds = self.compel.build_conditioning_tensor(prompt)
                    negative_embeds = self.compel.build_conditioning_tensor(negative_prompt)
                    prompt_embeds, negative_embeds = self.compel.pad_conditioning_tensors_to_same_length(
                        [prompt_embeds, negative_embeds]
                    )
                    return self.pipe(prompt_embeds=prompt_embeds, negative_prompt_embeds=negative_embeds,
                                     **pipeline_kwargs)

            result = await loop.run_in_executor(None, generate_sync)

            output_dir = Path(settings.generated_images_dir)
            output_dir.mkdir(parents=True, exist_ok=True)
            images = []
            for i, img in enumerate(result.images):
                filename = f"generated_{generation_id or int(time.time() * 1000)}_{i}.png"
                filepath = output_dir / filename
                img.save(str(filepath))
                buffer = io.BytesIO()
                img.save(buffer, format="PNG")
                images.append({
                    "image_data": base64.b64encode(buffer.getvalue()).decode("utf-8"),
                    "filename": filename,
                    "path": str(filepath),
                    "image_url": f"/generated_images/{filename}",
                })
            return {"success": True, "images": images, "count": len(images)}

        except Exception as e:
            logger.error(f"Generation failed: {e}")
            return {"success": False, "error": str(e)}

    async def generate_architectural_visualization(
        self,
        design_description: str,
        style: str = "modern",
        time_of_day: str = "day",
        view_type: str = "exterior",
        progress_callback: Optional[ProgressCallback] = None,
        generation_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Render a photo-style picture of the described house.

        Args:
            design_description: The spoken or typed description.
            style: Architectural style (modern, craftsman, farmhouse...).
            time_of_day: A ``LIGHTING`` key; unknown values light it by day.
            view_type: exterior, interior, aerial or detail.
            progress_callback, generation_id: As for ``generate_image``.

        Returns:
            ``generate_image``'s result (one 768 × 512 image).
        """
        logger.info(f"Generating architectural visualization: {style} {view_type}")
        return await self.generate_image(
            prompt=build_architectural_prompt(design_description, style, time_of_day, view_type),
            negative_prompt=NEGATIVE_PROMPT,
            width=768,
            height=512,
            num_inference_steps=50,
            guidance_scale=8.0,
            num_images=1,
            progress_callback=progress_callback,
            generation_id=generation_id,
        )


def build_architectural_prompt(description: str, style: str = "modern", time_of_day: str = "day",
                               view_type: str = "exterior") -> str:
    """The full prompt for a description.

    Returns:
        The description framed as an architectural photograph of ``style``, lit for
        ``time_of_day`` (Compel takes any length).
    """
    lighting = LIGHTING.get(time_of_day, LIGHTING["day"])
    return (
        f"professional architectural {view_type} photograph, "
        f"SUBJECT: {description}, "
        f"STYLE: {style} architectural design, residential construction aesthetic, clean professional craftsmanship, "
        f"LIGHTING: {lighting}, "
        "QUALITY: photorealistic architectural visualization, professional real estate photography quality, "
        "sharp focus, high detail, natural materials and textures, 8k resolution, architectural digest style"
    )


_shared_service: Optional[AIImageService] = None


def get_image_service() -> AIImageService:
    """The process-wide image service. Use this instead of ``AIImageService()``.

    Returns:
        The one ``AIImageService``, created on first use.
    """
    global _shared_service
    if _shared_service is None:
        _shared_service = AIImageService()
    return _shared_service
