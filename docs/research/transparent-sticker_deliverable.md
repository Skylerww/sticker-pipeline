# Transparent Sticker Delivery Recommendation

Date: 2026-03-31

## Short Answer

Yes. There is an existing official service for strict transparent-background sticker images: veImageX "智能背景移除". It is a better fit than trying to force `doubao-seedream` to emit transparent alpha directly.

For video, there is also an official "智能抠图" capability in Intelligent Processing, but it should be treated as a separate delivery lane from your current MP4 generation path.

## What I Recommend

### Images

Use this chain:

`user image -> TOS -> Doubao planning -> Seedream image generation -> veImageX smart background removal -> upload transparent PNG to TOS -> return sticker URL`

Why:

- It is explicitly designed to produce transparent-background images.
- It supports fine edge refinement.
- It supports `png` output.
- It gives you a deterministic post-process instead of relying on prompt luck.

### Videos

Split the requirement in two:

1. Transparent sticker image: guarantee this.
2. Sticker video: decide whether you need transparent delivery or just a normal preview/share video.

If you only need normal preview/share video:

- keep the current Seedance -> MP4 path
- use the transparent PNG sticker as the primary business asset

If you truly need transparent video delivery:

- add Intelligent Processing "智能抠图" after video generation
- deliver `webm` or `mov`
- test client compatibility before productizing

## Why the Current Pipeline Is Not Enough

- The current code only tells the model to make a transparent background.
- There is no alpha-channel verification.
- Real runs already returned `image/jpeg`, which proves the current path does not guarantee transparency.

## Suggested Implementation Detail

For each generated sticker image:

1. Call veImageX `GetSegmentImage`.
2. Set:
   - `Refine=true`
   - `TransBg=true`
   - `OutFormat=png`
3. Choose model class:
   - `humanv2` for human/portrait-like stickers
   - `productv2` for object-like stickers
   - `general` when type is mixed or unclear
4. Use `GetResourceURL` to obtain the result URL.
5. Download or relay-upload that PNG into your own TOS.
6. Return your own TOS URL to the caller.

Add one guardrail:

- reject or retry if the returned PNG lacks alpha or if the edge mask quality is below your threshold

## Practical Product Decision

The highest-confidence version of your product is:

- strict transparent PNG stickers
- optional opaque MP4 sticker videos

If later you confirm your clients can consume transparent `webm`/`mov`, then add transparent-video delivery as phase 2.
