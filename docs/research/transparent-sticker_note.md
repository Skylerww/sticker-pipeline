# Transparent Sticker Research Note

Date: 2026-03-31

## Research Question

Can this pipeline produce strict transparent-background sticker assets with existing services, and if so, what is the most reliable way to integrate them?

## Workspace Context

- Current pipeline prompts the image model for "transparent background" but does not validate alpha or run any background-removal post-process.
- Current generated video path uploads MP4 assets back to TOS.
- Therefore, "transparent background" is currently a prompt wish, not a guaranteed output property.

## Source Inventory

1. veImageX AI capabilities guide:
   - https://www.volcengine.com/docs/508/1963713?lang=zh
2. veImageX smart background removal API:
   - https://www.volcengine.com/docs/508/1254830?lang=zh
3. veImageX get resource URL API:
   - https://www.volcengine.com/docs/508/1327400?lang=zh
4. veImageX Python SDK example for smart background removal:
   - https://www.volcengine.com/docs/508/192413
5. Intelligent Processing smart cutout overview:
   - https://www.volcengine.com/docs/6448/101186?lang=zh
6. Intelligent Processing smart cutout template doc:
   - https://www.volcengine.com/docs/6448/78057?lang=zh
7. Intelligent Processing submit job API:
   - https://www.volcengine.com/docs/6448/76377?lang=zh

## Extracted Claims

### Image transparent background

- Fact: veImageX "智能背景移除" is described as generating "背景透明的图片" and is part of AI capabilities 2.0.
  - Source: https://www.volcengine.com/docs/508/1963713?lang=zh
- Fact: `GetSegmentImage` supports static images, accepts either a stored URI or a publicly accessible URL, and stores the result under a veImageX service.
  - Source: https://www.volcengine.com/docs/508/1254830?lang=zh
- Fact: `GetSegmentImage` supports `Refine=true` for finer edges, `TransBg=true` for transparent-background crop behavior, and `OutFormat=png`.
  - Source: https://www.volcengine.com/docs/508/1254830?lang=zh
- Fact: the API returns `ResUri`, and `GetResourceURL` can convert a service ID + domain + URI into a fetchable result URL.
  - Source: https://www.volcengine.com/docs/508/1327400?lang=zh
- Fact: veImageX provides a Python SDK entry point `ImagexService().get_segment_image(...)`.
  - Source: https://www.volcengine.com/docs/508/192413

### Video transparent background

- Fact: Intelligent Processing has a "智能抠图" capability for video, including portrait segmentation and green-screen cutout.
  - Source: https://www.volcengine.com/docs/6448/101186?lang=zh
- Fact: the smart cutout template page says output is a cutout video, with container format defaulting to `webm` and supporting `mov`.
  - Source: https://www.volcengine.com/docs/6448/78057?lang=zh
- Fact: the doc requires creating a smart cutout template, wiring it into a workflow template, and then submitting a processing job.
  - Source: https://www.volcengine.com/docs/6448/78057?lang=zh
- Fact: the job submission API is `SubmitJob`, and output is controlled through workflow/template configuration.
  - Source: https://www.volcengine.com/docs/6448/76377?lang=zh

## Contradiction Check

- There is no contradiction on image transparency: the official docs explicitly position veImageX smart background removal as generating transparent-background images.
- For video, the docs clearly show a cutout-video capability and `webm/mov` output containers, but they do not explicitly spell out "alpha channel" in the text reviewed here.
  - Inference: because the feature is named smart cutout and the output containers are `webm` / `mov` instead of the current pipeline's `mp4`, the service is likely intended for foreground-video delivery rather than opaque MP4-only delivery.
  - Residual unknown: whether the exact output you need is true alpha video across your target players must be verified with one live test.

## Decision

- Best path for strict transparent-background sticker images: use veImageX smart background removal as an explicit post-process after image generation.
- Best path for sticker videos:
  - If transparent video is optional, keep current MP4 video generation for preview/share and only guarantee transparent PNG stickers.
  - If transparent video is mandatory, add Intelligent Processing smart cutout as a second-stage video process and switch delivery expectations away from MP4-only.

## Integration Sketch

1. User image -> TOS.
2. TOS URL -> Doubao prompt planning.
3. Seedream generates sticker image candidates.
4. For each candidate, call veImageX `GetSegmentImage` with:
   - `Class=general` or `humanv2` depending on asset type
   - `Refine=true`
   - `TransBg=true`
   - `OutFormat=png`
5. Resolve `ResUri` to URL via `GetResourceURL`.
6. Upload transparent PNG result to your own TOS and return that URL.
7. Optional: run alpha validation before returning.
8. For video, either:
   - keep current MP4 path and document it as non-transparent, or
   - send the generated video through Intelligent Processing smart cutout and deliver `webm`/`mov`.

## Recommended Validation

- Validate that returned PNG has an alpha channel and not just a white background.
- Validate edge quality on hair, antennae, claws, glass edges, and motion blur.
- Validate your client can actually play the returned video container if you adopt smart cutout for video.
