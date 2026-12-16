import re
from datetime import timezone

from .content import project_id
from .guides import extract_guide
from .timeutil import iso, parse_iso, utcnow


TARGETS = [
    ("创意编程", r"creative[- ]coding|generative[- ]art|创意编程|生成艺术"),
    ("动画交互", r"\banimation\b|\bpuppet\b|\binteractive\b|动画|交互|桌宠"),
    ("影像创作", r"\bvideo\b|\bimage\b|\bvisuali[sz]ation\b|视频|图像|可视化"),
    ("声音创作", r"\bmusic\b|\baudio\b|\bsound\b|音乐|音频|声音"),
    ("游戏与三维", r"\b3d\b|\bgame\b|\bgaming\b|\brobot\b|\brobotics\b|游戏|三维|机器人"),
    ("设计工具", r"\bdesign[- ]tool\b|\bcanvas\b|\bwhiteboard\b|设计工具|画布|创作者"),
    ("智能工具", r"\bai[- ]agent\b|\bai[- ]assistant\b|\bagentic\b|智能体|创作助手"),
]
CATEGORY_NAMES = {"companions": "陪伴与互动", "creation": "创作工具", "learning": "学习与理解", "agents": "智能工具", "other": "待判断"}


def _valid_model(result):
    if not isinstance(result, dict) or set(result) != {"summary", "score", "reasons", "weaknesses"}:
        raise ValueError("model schema")
    if type(result["score"]) is not int or not 0 <= result["score"] <= 100:
        raise ValueError("model score")
    if not isinstance(result["summary"], str) or not 8 <= len(result["summary"].strip()) <= 180:
        raise ValueError("model summary")
    for field in ("reasons", "weaknesses"):
        if not isinstance(result[field], list) or len(result[field]) > 6 or any(not isinstance(x, str) or not 1 <= len(x.strip()) <= 180 for x in result[field]):
            raise ValueError("model explanations")
    if not result["reasons"]:
        raise ValueError("model evidence")
    return result


def evaluate(metadata, readme, media, live_demos, threshold=70, auto_publish=True, now=None, model=None):
    now = now or utcnow()
    text = " ".join([metadata.get("name") or "", metadata.get("description") or "",
                     " ".join(metadata.get("topics") or []), readme[:8000]]).lower()
    labels = [label for label, pattern in TARGETS if re.search(pattern, text, re.I)]
    audience = min(35, 18 + 6 * (len(labels) - 1)) if labels else 0
    has_video = any(item.get("kind") in ("video", "gif") for item in media)
    demo = (18 if has_video else 10 if media else 0) + (7 if live_demos else 0)
    usage = bool(re.search(r"\b(install|installation|usage|quickstart|getting started|tutorial)\b|安装|使用|快速开始", readme, re.I))
    examples = bool(re.search(r"\b(examples?|features|architecture)\b|示例|功能|架构", readme, re.I))
    docs = (8 if len(readme.strip()) >= 500 else 3 if len(readme.strip()) >= 80 else 0) + (4 if usage else 0) + (3 if examples else 0)
    pushed = parse_iso(metadata.get("pushed_at"))
    days = max(0, (now - pushed).days) if pushed else None
    maintenance = 10 if days is not None and days <= 30 else 7 if days is not None and days <= 90 else 3 if days is not None and days <= 365 else 0
    license_info = metadata.get("license")
    license_name = license_info.get("spdx_id") if isinstance(license_info, dict) else None
    has_license = bool(license_name and license_name not in ("NOASSERTION", "NONE"))
    license_score = 8 if has_license else 0
    stars = metadata.get("stargazers_count") or 0
    community = 7 if stars >= 1000 else 4 if stars >= 100 else 2 if stars >= 10 else 0
    reasons = ["受众相关度 %s/35：%s。" % (audience, "、".join(labels) if labels else "未发现明确的创作或可体验用途"),
               "演示资料 %s/25：%s 项官方媒体，%s 个官方入口。" % (demo, len(media), len(live_demos)),
               "说明完整度 %s/15：README %s 字，%s使用说明，%s示例或功能说明。" % (docs, len(readme.strip()), "有" if usage else "缺少", "有" if examples else "缺少"),
               "维护情况 %s/10：%s。" % (maintenance, "%s 天内有代码更新" % days if days is not None else "缺少最近代码更新时间"),
               "许可证 %s/8：%s。" % (license_score, license_name if has_license else "没有明确的可识别许可证"),
               "社区使用 %s/7：累计 %s Star，仅作为辅助依据。" % (community, stars)]
    weaknesses = []
    if not labels:
        weaknesses.append("目标受众相关度不足，需人工判断是否适合独立开发者与创作者。")
    if not media:
        weaknesses.append("尚未提取到可展示的官方图片或视频；封面使用项目名回退。")
    if not has_license:
        weaknesses.append("未确认许可证，先保留候选，使用前请查看仓库授权说明。")
    if len(readme.strip()) < 80:
        weaknesses.append("README 资料不足，尚不能说明如何体验。")
    if maintenance == 0:
        weaknesses.append("近期维护资料不足，需核对实际可用性。")
    score = audience + demo + docs + maintenance + license_score + community
    collection = bool(re.search(r"awesome[- ]list|curated list|list of|资源合集|项目合集", text[:1500]))
    if collection:
        score -= 20
        weaknesses.append("仓库主要是资源集合，缺少可直接体验的独立创作项目。")
    if metadata.get("archived"):
        score -= 45
        weaknesses.append("仓库已归档，不自动收录。")
    score = max(0, min(100, score))
    category = "other"
    if labels:
        category = "companions" if re.search(r"\bpet\b|\bcompanion\b|桌宠|陪伴", text[:2000]) else "learning" if re.search(r"\beducation\b|\blearning\b|教学|学习工具", text[:2000]) else "agents" if re.search(r"\bagent\b|\bassistant\b|\bagentic\b|智能体|创作助手", text[:2000]) else "creation"
    result = {"score": score, "reasons": reasons, "weaknesses": weaknesses,
              "mode": "rules", "decision": "candidate", "category": category}
    if model:
        try:
            extra = _valid_model(model({"repository": {key: metadata.get(key) for key in ("full_name", "description", "topics", "license")},
                                       "readmeExcerpt": readme[:10000], "mediaCount": len(media), "rules": result}))
            result["score"] = round(score * 0.7 + extra["score"] * 0.3)
            result["summary"] = extra["summary"].strip()
            result["reasons"] = reasons + ["模型辅助：" + item for item in extra["reasons"]]
            result["weaknesses"] = weaknesses + ["模型辅助：" + item for item in extra["weaknesses"]]
            result["mode"] = "model"
        except Exception:
            result["weaknesses"].append("模型辅助未完成或返回格式不正确，已回退规则评分；本次未使用模型结果。")
    eligible = (audience >= 18 and bool(media) and len(readme.strip()) >= 80 and has_license
                and not metadata.get("archived") and not collection)
    if auto_publish and eligible and result["score"] >= threshold:
        result["decision"] = "published"
    return result


def build_project(collected, evaluation, discovered_at=None):
    metadata = collected["metadata"]
    name = metadata.get("name") or metadata["full_name"].split("/")[-1]
    description = re.sub(r"\s+", " ", metadata.get("description") or "").strip()
    subtitle = evaluation.get("summary") or description[:1000]
    notes = extract_guide(collected.get("readme"), subtitle)
    if not subtitle:
        subtitle = notes["watch"] or "仓库尚未提供清晰的用途说明。"
        notes["watch"] = ""
    media = collected["media"]
    demos = collected["liveDemos"]
    preferred = next((item for item in media if item.get("poster")), None) or next((item for item in media if item["kind"] in ("gif", "image")), None) or (media[0] if media else None)
    topics = [str(topic)[:40] for topic in (metadata.get("topics") or [])[:4]]
    return {"id": project_id(metadata["full_name"], metadata.get("id")), "name": name, "subtitle": subtitle,
            "tags": [CATEGORY_NAMES[evaluation["category"]]] + topics, "category": evaluation["category"],
            **notes,
            "repo": "https://github.com/" + metadata["full_name"], "readme": collected["readmeUrl"],
            "media": media, "featuredId": preferred["id"] if preferred else None,
            "sources": collected["sources"], "liveDemos": demos[:8], "evaluation": evaluation,
            "discoveredAt": discovered_at or iso(), "origin": "github-discovery"}
