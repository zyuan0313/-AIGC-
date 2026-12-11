"""Load the app's editable prompt and quality skill drafts."""

from pathlib import Path


SKILL_ROOT = Path(__file__).resolve().parents[2] / "skills"

_SKILL_DEFINITIONS = [
    ("requirement-understanding", "需求理解与类型分流", "需求理解", "requirement-understanding"),
    ("seedream-prompt", "Seedream 生图提示词", "需求理解 / 生图", "seedream-prompt"),
    ("seedance-2-prompt", "Seedance 2.0 剧本、分镜与提示词", "需求理解 / 生视频", "seedance-2-prompt"),
    ("seedance-20-prompt-faq", "Seedance 2.0 Badcase FAQ", "生视频 / 效果优化", "seedance-20-badcase-faq"),
    ("seedance-25-prompt-faq", "Seedance 2.5 Badcase FAQ", "生视频 / 效果优化", "seedance-25-badcase-faq"),
    ("seedance-badcase", "Seedance Badcase 优化", "效果优化", "seedance-badcase-optimize"),
    ("seedream-badcase", "Seedream Badcase 优化", "效果优化", "seedream-badcase-optimize"),
]

SKILLS = [
    {
        "key": key,
        "name": name,
        "status": "draft",
        "runtime_enabled": True,
        "stage": stage,
        "path": f"skills/{folder}/SKILL.md",
    }
    for key, name, stage, folder in _SKILL_DEFINITIONS
]

_SKILL_FILES = {
    key: [f"{folder}/SKILL.md"]
    for key, _, _, folder in _SKILL_DEFINITIONS
}
_SKILL_FILES["seedream-prompt"].append(
    "seedream-prompt/references/official-guide.md"
)
_SKILL_FILES["seedance-2-prompt"].append(
    "seedance-2-prompt/references/official-guide.md"
)
_SKILL_FILES["seedance-20-prompt-faq"].append(
    "seedance-20-badcase-faq/references/official-badcase-faq.md"
)
_SKILL_FILES["seedance-25-prompt-faq"].append(
    "seedance-25-badcase-faq/references/official-badcase-faq.md"
)


def load_skill_instructions(*keys):
    """Return selected skill instructions, including their official FAQ reference."""
    sections = []
    names = {item[0]: item[1] for item in _SKILL_DEFINITIONS}
    for key in keys:
        for relative_path in _SKILL_FILES.get(key, []):
            path = SKILL_ROOT / relative_path
            try:
                content = path.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if content.startswith("---"):
                _, _, content = content.split("---", 2)
                content = content.strip()
            sections.append(f"## Skill：{names.get(key, key)}\n\n{content}")
    return "\n\n---\n\n".join(sections)


def build_seedance_model_prompt(display_prompt, assets):
    """Keep editable UI text separate from the ordered provider-facing prompt."""
    prompt = display_prompt.strip()
    counters = {"image": 0, "video": 0, "audio": 0}
    labels = {"image": "图片", "video": "视频", "audio": "音频"}
    mapping = []
    for asset in assets:
        key = asset.kind if asset.kind in counters else "image"
        counters[key] += 1
        marker = f"{labels[key]} {counters[key]}"
        prompt = prompt.replace(f"@{asset.original_name}", marker, 1)
        mapping.append(f"{marker} 对应参考文件《{asset.original_name}》")
    if not mapping:
        return prompt
    return f"{prompt}\n\n参考素材对应关系：\n" + "\n".join(mapping)


def build_seedream_model_prompt(display_prompt, assets):
    prompt = display_prompt.strip()
    mapping = []
    for index, asset in enumerate([item for item in assets if item.kind == "image"], 1):
        prompt = prompt.replace(f"@{asset.original_name}", f"@image{index}", 1)
        mapping.append(f"@image{index} 对应参考图《{asset.original_name}》")
    return f"{prompt}\n\n参考图映射：\n" + "\n".join(mapping) if mapping else prompt
