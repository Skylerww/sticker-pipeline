# Sticker Pipeline

这个目录现在是一套纯 Python 的 OpenClaw 表情包资产链路。

当前能力：

1. 用户上传本地图片后，先上传到你自己的火山 TOS。
2. 使用 `doubao-seed-2-0-lite-260215` 做图片理解、表情包状态推断和提示词规划。
3. 使用图片生成模型生成一组可爱表情包图。
4. 使用视频生成模型基于表情包图生成短视频。
5. 把生成后的图片和视频重新上传到你自己的 TOS，并返回最终可交付的 URL。

说明：

- `doubao-seed-2.0-lite` 在这条链路里承担“理解 + 规划 prompt”的角色，不直接产出最终图片或视频。
- 最终出图走 Ark 图片生成 API，最终出视频走 Ark 视频生成任务 API。
- 返回给业务层的是你自己 TOS 下的 URL，不依赖 Ark 临时资源链接长期存活。

## Files

- `state-schema.json`: Canonical sticker state contract.
- `pyproject.toml`: Python package metadata and CLI entry.
- `sticker_pipeline/build_sticker_prompt.py`: Prompt normalization and render key building.
- `sticker_pipeline/ark_client.py`: Ark Responses / Images / Video Tasks client.
- `sticker_pipeline/tos_client.py`: TOS upload client for local and remote asset -> URL.
- `sticker_pipeline/generator.py`: Full orchestration from concept -> images -> videos -> TOS.
- `sticker_pipeline/cli.py`: CLI entry.
- `sticker_pipeline/prompts/`: Prompt templates.

## Suggested Chain

`local image -> upload to TOS -> Doubao concept planning -> image generation -> upload generated images to TOS -> video generation -> upload generated videos to TOS`

## Install / Run

```bash
python3 -m pip install -e .
cp .env.example .env
```

然后编辑 `.env`：

```dotenv
VOLCENGINE_ARK_API_KEY=your-ark-api-key

# prompt planning / concept extraction
STICKER_GENERATION_MODEL=doubao-seed-2-0-lite-260215

# image generation
STICKER_IMAGE_MODEL=doubao-seedream-4-5-251128
STICKER_IMAGE_SIZE=2K
STICKER_IMAGE_COUNT=4

# video generation
STICKER_VIDEO_MODEL=doubao-seedance-1-5-pro-251215
STICKER_VIDEO_DURATION=5
STICKER_VIDEO_RATIO=1:1
STICKER_VIDEO_RESOLUTION=480p
STICKER_VIDEO_COUNT=1
STICKER_GENERATE_VIDEO=true

# output layout in your own TOS bucket
STICKER_REFERENCE_TOS_PREFIX=reference-images
STICKER_OUTPUT_IMAGE_TOS_PREFIX=sticker-images
STICKER_OUTPUT_VIDEO_TOS_PREFIX=sticker-videos

VOLCENGINE_TOS_ACCESS_KEY=your-tos-access-key
VOLCENGINE_TOS_SECRET_KEY=your-tos-secret-key
VOLCENGINE_TOS_ENDPOINT=https://tos-cn-beijing.volces.com
VOLCENGINE_TOS_REGION=cn-beijing
VOLCENGINE_TOS_BUCKET=your-bucket-name
VOLCENGINE_TOS_PREFIX=reference-images
VOLCENGINE_TOS_RETURN_SIGNED_URL=true
VOLCENGINE_TOS_SIGNED_URL_EXPIRES=3600
```

TOS 配置建议：

- `VOLCENGINE_TOS_ENDPOINT` 和 `VOLCENGINE_TOS_REGION` 必须和桶所在地域匹配。
- 如果桶保持私有，设置 `VOLCENGINE_TOS_RETURN_SIGNED_URL=true`，链路返回签名 URL。
- 如果你有公开读域名，也可以改成 `VOLCENGINE_TOS_PUBLIC_BASE_URL=...` 返回公开 URL。

## Python Example

```python
from sticker_pipeline import generate_sticker_assets

result = generate_sticker_assets(
    {
        "sourceText": "别催，我在排查了",
        "sceneTags": ["debug", "terminal"],
        "visualHints": ["magnifier"],
    },
    reference_image_path="./demo/cat.png",
    sticker_count=4,
    video_count=1,
)

print(result["referenceImage"]["url"])
print(result["stickerImages"][0]["tos"]["url"])
print(result["stickerVideos"][0]["tosVideo"]["url"])
```

## CLI Example

只上传本地图片到 TOS，返回 URL：

```bash
python3 -m sticker_pipeline \
  --reference-image-path ./demo/cat.png \
  --upload-only
```

只生成 concept / prompt，不实际出图：

```bash
python3 -m sticker_pipeline \
  --text "别催，我在排查了" \
  --scene-tag debug \
  --visual-hint magnifier \
  --reference-image-path ./demo/cat.png
```

完整跑通：输入图 -> 表情包图组 -> 短视频 -> 全部回写到 TOS：

```bash
python3 -m sticker_pipeline \
  --render-assets \
  --text "别催，我在排查了" \
  --scene-tag debug \
  --visual-hint magnifier \
  --reference-image-path ./demo/cat.png \
  --sticker-count 4 \
  --video-count 1
```
