"""Real Stable Diffusion renders (GPU and downloaded models only; skipped otherwise)."""

import pytest
import torch

from app.services.ai_image_service import AIImageService, build_architectural_prompt

needs_gpu = pytest.mark.skipif(not torch.cuda.is_available(), reason="needs a CUDA GPU and the Stable Diffusion model")

LONG = ("two storey craftsman house, cedar shingle siding painted sage green, white trim, deep front porch with "
        "tapered columns on stone piers, standing seam metal roof, dormer windows, flagstone path through a "
        "cottage garden of lavender and roses, mature oak tree, warm porch lights")


@needs_gpu
@pytest.mark.asyncio
async def test_a_prompt_past_77_tokens_renders():
    service = AIImageService()
    prompt = build_architectural_prompt(LONG, "craftsman", "sunset")
    result = await service.generate_image(prompt=prompt, num_inference_steps=4, width=256, height=256)
    assert result["success"], result.get("error")
    assert result["count"] == 1 and result["images"][0]["image_url"].startswith("/generated_images/")
    assert len(service.pipe.tokenizer.encode(prompt)) > 77


def test_the_prompt_frames_the_description():
    prompt = build_architectural_prompt("a red barn", "farmhouse", "no such light")
    assert "SUBJECT: a red barn" in prompt and "farmhouse architectural design" in prompt
    assert "natural daylight" in prompt
