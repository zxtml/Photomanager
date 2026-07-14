"""图像智能自动标签识别模块 v2.6。

五层检测框架：
1. 快速候选层 — EXIF + 像素统计快速排除
2. 目标检测层 — YOLOv8 / Haar级联 / HOG 检测 ROI
3. 分类验证层 — CLIP零样本 / 特征匹配
4. 专用后处理层 — MediaPipe人脸 / SEP星点 / 轮廓分析
5. 决策融合层 — 加权投票 + 互斥规则，confidence < 0.7 不打标

核心原则：置信度 < 70% 时不打标，宁可漏标不可错标。
所有模型均尝试加载，加载失败则跳过该层（回退机制）。
"""

from __future__ import annotations

import os

# 禁用 ultralytics (YOLOv8) 遥测 — 后台 SSL 线程可能触发堆损坏
os.environ.setdefault("YOLO_OFFLINE", "True")
os.environ.setdefault("ULTRALYTICS_HUB", "False")

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from utils.logger import get_logger

logger = get_logger(__name__)

AUTO_TAGS = ["鸟", "猫", "狗", "人像", "风景", "静物", "星星"]
CONFIDENCE_THRESHOLD = 0.70
SUSPECTED_THRESHOLD = 0.40


@dataclass
class TagCandidate:
    """单个候选标签。"""
    label: str
    confidence: float
    source: str = ""
    reasoning: str = ""

    def to_dict(self) -> dict:
        return {"label": self.label, "confidence": round(self.confidence, 3),
                "source": self.source, "reasoning": self.reasoning}


class ImageAnalyzer:
    """五层智能标签识别器。

    每层独立运行，加载失败自动跳过。
    最终置信度 = 0.30×检测 + 0.25×CLIP + 0.20×规则 + 0.25×专用后处理
    """

    def __init__(self) -> None:
        # 设置 HuggingFace 国内镜像
        os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

        # 层2: 检测模型
        self._yolo = self._load_yolo()
        self._face_cascade = self._load_cascade("haarcascade_frontalface_default.xml")
        self._profile_cascade = self._load_cascade("haarcascade_profileface.xml")
        self._cat_cascade = self._load_cascade("haarcascade_catface.xml")
        self._hog = self._init_hog()

        # 层3: CLIP 模型
        self._clip_model = None
        self._clip_preprocess = None
        self._clip_tokenizer = None
        self._load_clip()

        # 层4: 专用工具
        self._mediapipe = self._load_mediapipe()
        self._sep = self._load_sep()

        logger.info("ImageAnalyzer v2.6 初始化: yolo=%s, clip=%s, mediapipe=%s, sep=%s, face=%s, cat=%s",
                     self._yolo is not None, self._clip_model is not None,
                     self._mediapipe is not None, self._sep is not None,
                     self._face_cascade is not None, self._cat_cascade is not None)

    # ── 模型加载（带回退） ──────────────────────────────────

    def _load_yolo(self):
        """加载 YOLOv8 模型。"""
        try:
            from ultralytics import YOLO
            model = YOLO("yolov8n.pt")
            logger.info("YOLOv8 模型加载成功")
            return model
        except Exception as exc:
            logger.warning("YOLOv8 加载失败（跳过检测层）: %s", exc)
            return None

    def _load_cascade(self, name: str):
        """加载 Haar 级联。"""
        try:
            path = os.path.join(cv2.data.haarcascades, name)
            if os.path.exists(path):
                c = cv2.CascadeClassifier(path)
                if not c.empty():
                    return c
        except Exception:
            pass
        # 打包路径
        import sys
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
            for p in [os.path.join(base, "_internal", "cv2", "data", name),
                      os.path.join(base, "cv2", "data", name)]:
                try:
                    if os.path.exists(p):
                        c = cv2.CascadeClassifier(p)
                        if not c.empty():
                            return c
                except Exception:
                    pass
        return None

    def _init_hog(self):
        """初始化 HOG 行人检测器。"""
        try:
            hog = cv2.HOGDescriptor()
            hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            return hog
        except Exception:
            return None

    def _load_clip(self):
        """加载 CLIP 零样本分类模型（使用 OpenAI CLIP 包）。"""
        try:
            import torch
            import clip
            # OpenAI CLIP 从 azureedge 下载模型，国内可访问
            self._clip_model, self._clip_preprocess = clip.load("ViT-B/32", device="cpu")
            self._clip_package = clip
            logger.info("CLIP 模型加载成功 (OpenAI CLIP ViT-B/32)")
        except Exception as exc:
            logger.warning("CLIP 加载失败（跳过CLIP层）: %s", exc)
            self._clip_package = None

    def _load_mediapipe(self):
        """加载 MediaPipe 人脸检测。"""
        try:
            import mediapipe as mp
            return mp
        except ImportError:
            return None

    def _load_sep(self):
        """加载 SEP 天文源提取。"""
        try:
            import sep
            return sep
        except ImportError:
            return None

    # ── 公共接口 ──────────────────────────────────────────

    def auto_tag(self, image_path: str | Path, thumb_path: str | Path | None = None,
                 exif_data: dict | None = None) -> list[str]:
        """分析图片，返回置信度 >= 0.7 的标签列表。"""
        result = self.analyze(image_path, thumb_path, exif_data)
        return result["final_tags"]

    def auto_tag_detailed(self, image_path: str | Path, thumb_path: str | Path | None = None,
                          exif_data: dict | None = None) -> dict:
        """完整分析，返回含 final_tags/suspected/reasoning 的字典。"""
        return self.analyze(image_path, thumb_path, exif_data)

    def analyze(self, image_path: str | Path, thumb_path: str | Path | None = None,
                exif_data: dict | None = None) -> dict:
        """五层流水线完整分析。"""
        analyze_path = str(thumb_path) if thumb_path else str(image_path)
        try:
            img = self._read_image(analyze_path)
            if img is None and thumb_path:
                img = self._read_image(str(image_path))
            if img is None:
                return {"final_tags": [], "suspected": [], "reasoning": "无法读取图片", "candidates": []}

            exif = exif_data or {}

            # 层1: 快速候选
            stats = self._layer1_quick_screen(img, exif)

            # 层2: 目标检测
            detections = self._layer2_detect(img)

            # 层3: CLIP 分类
            clip_scores = self._layer3_clip(img)

            # 层4: 专用后处理
            specialized = self._layer4_specialized(img, stats, exif)

            # 层5: 决策融合
            candidates = self._layer5_fuse(stats, detections, clip_scores, specialized, exif)

            # 互斥规则
            candidates = self._apply_mutex_rules(candidates)

            # 按置信度排序
            candidates.sort(key=lambda c: c.confidence, reverse=True)

            final_tags = [c.label for c in candidates if c.confidence >= CONFIDENCE_THRESHOLD]
            suspected = [c.label for c in candidates if SUSPECTED_THRESHOLD <= c.confidence < CONFIDENCE_THRESHOLD]
            reasoning = " | ".join(f"{c.label}={c.confidence:.2f}({c.source})" for c in candidates)

            logger.debug("分析结果: %s -> final=%s suspected=%s", analyze_path, final_tags, suspected)

            return {
                "final_tags": final_tags,
                "suspected": suspected,
                "reasoning": reasoning,
                "candidates": [c.to_dict() for c in candidates],
            }
        except Exception as exc:
            logger.error("自动标签分析异常: %s, %s", analyze_path, exc, exc_info=True)
            return {"final_tags": [], "suspected": [], "reasoning": str(exc), "candidates": []}

    # ── 层1: 快速候选判断 ───────────────────────────────────

    def _layer1_quick_screen(self, img: np.ndarray, exif: dict) -> dict:
        """EXIF + 像素统计快速筛选。"""
        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

        s: dict[str, Any] = {}
        s["width"] = w; s["height"] = h
        s["is_low_res"] = w < 800 or h < 600

        # 亮度
        s["mean_brightness"] = float(np.mean(gray))
        s["std_brightness"] = float(np.std(gray))
        s["dark_ratio"] = float(np.sum(gray < 40) / gray.size)
        s["bright_ratio"] = float(np.sum(gray > 200) / gray.size)

        # 颜色
        h_ch = hsv[:, :, 0]; s_ch = hsv[:, :, 1]
        s["green_blue_ratio"] = float(np.sum((h_ch >= 30) & (h_ch <= 135)) / h_ch.size)
        s["warm_ratio"] = float(np.sum((h_ch < 30) | (h_ch > 150)) / h_ch.size)
        s["high_sat_ratio"] = float(np.sum(s_ch > 100) / s_ch.size)

        # 锐度（拉普拉斯方差）
        s["sharpness"] = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        # EXIF
        s["is_long_exposure"] = False; s["is_high_iso"] = False
        s["exposure_seconds"] = 0.0; s["is_night"] = False
        shutter = exif.get("shutter_speed") or ""
        iso = exif.get("iso") or ""
        if shutter:
            try:
                if "/" in str(shutter):
                    num, den = str(shutter).split("/")
                    s["exposure_seconds"] = float(num) / float(den) if float(den) != 0 else 0
                else:
                    s["exposure_seconds"] = float(shutter)
                s["is_long_exposure"] = s["exposure_seconds"] >= 1.0
            except (ValueError, ZeroDivisionError):
                pass
        if iso:
            try:
                s["is_high_iso"] = int(str(iso).replace("ISO", "").strip()) >= 800
            except ValueError:
                pass

        # 候选
        s["star_candidate"] = s["dark_ratio"] > 0.5 and (s["is_long_exposure"] or s["is_high_iso"])
        s["landscape_candidate"] = s["green_blue_ratio"] > 0.30 and w > h * 1.2
        s["portrait_candidate"] = s["high_sat_ratio"] > 0.10 and s["mean_brightness"] > 50
        s["still_life_candidate"] = s["std_brightness"] < 60 and s["high_sat_ratio"] < 0.25
        s["bird_candidate"] = not s["is_low_res"] and s["sharpness"] > 100
        s["cat_dog_candidate"] = not s["is_low_res"]

        return s

    # ── 层2: 目标检测 ──────────────────────────────────────

    def _layer2_detect(self, img: np.ndarray) -> dict:
        """目标检测层：YOLOv8 + Haar级联 + HOG。"""
        det: dict[str, Any] = {
            "yolo_detections": [], "faces": [], "cats": [], "bodies": [],
            "person_detected": False, "bird_detected": False,
            "cat_detected": False, "dog_detected": False,
        }

        # YOLOv8
        if self._yolo is not None:
            try:
                results = self._yolo(img, verbose=False)
                for r in results:
                    for box in r.boxes:
                        cls_id = int(box.cls[0])
                        conf = float(box.conf[0])
                        cls_name = r.names.get(cls_id, "")
                        x1, y1, x2, y2 = [int(v) for v in box.xyxy[0]]
                        det["yolo_detections"].append({
                            "class": cls_name, "conf": conf,
                            "bbox": (x1, y1, x2, y2),
                        })
                        if cls_name == "person" and conf > 0.3:
                            det["person_detected"] = True
                        elif cls_name == "bird" and conf > 0.3:
                            det["bird_detected"] = True
                        elif cls_name == "cat" and conf > 0.3:
                            det["cat_detected"] = True
                        elif cls_name == "dog" and conf > 0.3:
                            det["dog_detected"] = True
            except Exception as exc:
                logger.debug("YOLO 检测异常: %s", exc)

        # Haar 人脸（YOLO 不可用时回退）
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        scale = min(1.0, 640.0 / max(gray.shape))
        small = cv2.resize(gray, None, fx=scale, fy=scale) if scale < 1.0 else gray

        if self._face_cascade and not det["person_detected"]:
            faces = self._face_cascade.detectMultiScale(small, 1.1, 5, minSize=(30, 30))
            if self._profile_cascade:
                faces = list(faces) + list(self._profile_cascade.detectMultiScale(small, 1.1, 5, minSize=(30, 30)))
            det["faces"] = [(int(x/scale), int(y/scale), int(w/scale), int(h/scale)) for (x, y, w, h) in faces]
            if len(faces) > 0:
                det["person_detected"] = True

        # Haar 猫脸
        if self._cat_cascade and not det["cat_detected"]:
            cats = self._cat_cascade.detectMultiScale(small, 1.1, 3, minSize=(30, 30))
            det["cats"] = [(int(x/scale), int(y/scale), int(w/scale), int(h/scale)) for (x, y, w, h) in cats]
            if len(cats) > 0:
                det["cat_detected"] = True

        # HOG 人体检测已禁用 — detectMultiScale 的 C++ 实现在某些图片上
        # 会触发堆损坏（STATUS_HEAP_CORRUPTION 0xc0000374），导致进程闪退。
        # YOLOv8 已能检测 person，HOG 仅作为回退方案，风险大于收益。
        # 如需恢复，请确保图片尺寸 <= 640px 且格式为连续灰度图。
        # if self._hog and not det["person_detected"]:
        #     try:
        #         body_rects, _ = self._hog.detectMultiScale(small, winStride=(8, 8), padding=(4, 4))
        #         if len(body_rects) > 0:
        #             det["bodies"] = [(int(x/scale), int(y/scale), int(w/scale), int(h/scale)) for (x, y, w, h) in body_rects]
        #             det["person_detected"] = True
        #     except Exception:
        #         pass

        return det

    # ── 层3: CLIP 零样本分类 ────────────────────────────────

    def _layer3_clip(self, img: np.ndarray) -> dict[str, float]:
        """CLIP 零样本分类，返回各类别相似度（使用 OpenAI CLIP）。"""
        scores: dict[str, float] = {tag: 0.0 for tag in AUTO_TAGS}

        if self._clip_model is None or self._clip_preprocess is None:
            return scores

        try:
            from PIL import Image as PILImage
            import torch

            # BGR → RGB → PIL → CLIP preprocess
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            pil_img = PILImage.fromarray(rgb)
            image_input = self._clip_preprocess(pil_img).unsqueeze(0)

            prompts = {
                "鸟": "a photo of a bird",
                "猫": "a photo of a cat",
                "狗": "a photo of a dog",
                "人像": "a portrait of a person",
                "风景": "a landscape photo",
                "静物": "a still life photo",
                "星星": "a photo of a starry night sky",
            }

            labels = list(prompts.values())
            text_tokens = self._clip_package.tokenize(labels)

            with torch.no_grad():
                image_features = self._clip_model.encode_image(image_input)
                text_features = self._clip_model.encode_text(text_tokens)

                # 归一化 + 余弦相似度 + softmax 转概率
                image_features = image_features / image_features.norm(dim=-1, keepdim=True).clamp(min=1e-8)
                text_features = text_features / text_features.norm(dim=-1, keepdim=True).clamp(min=1e-8)
                similarity = (100.0 * image_features @ text_features.T).softmax(dim=-1)
                probs = similarity.squeeze(0).tolist()
                if not isinstance(probs, list):
                    probs = [probs]

            for i, (tag, _) in enumerate(prompts.items()):
                scores[tag] = float(probs[i]) if i < len(probs) else 0.0

        except Exception as exc:
            logger.debug("CLIP 分类异常: %s", exc)

        return scores

    # ── 层4: 专用后处理 ────────────────────────────────────

    def _layer4_specialized(self, img: np.ndarray, stats: dict, exif: dict) -> dict:
        """领域专用后处理验证。"""
        result: dict[str, float] = {tag: 0.0 for tag in AUTO_TAGS}

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # 人像：MediaPipe 人脸关键点
        if self._mediapipe and stats.get("portrait_candidate"):
            try:
                mp = self._mediapipe
                with mp.solutions.face_detection.FaceDetection(min_detection_confidence=0.5) as fd:
                    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                    res = fd.process(rgb)
                    if res.detections:
                        result["人像"] = min(len(res.detections) * 0.4, 1.0)
            except Exception:
                pass

        # 星星：SEP 星点检测
        if self._sep and stats.get("star_candidate"):
            try:
                data = gray.astype(np.float32)
                bkg = self._sep.Background(data)
                data_sub = data - bkg
                sources = self._sep.extract(data_sub, minarea=5, threshold=3.0)
                star_count = len(sources)
                if star_count > 15:
                    result["星星"] = min(0.5 + star_count * 0.01, 1.0)
                elif star_count > 5:
                    result["星星"] = 0.4 + star_count * 0.02
            except Exception:
                pass
        elif stats.get("star_candidate"):
            # 无 SEP 时用 OpenCV 星点检测
            star_points = self._detect_stars_cv(gray)
            if star_points > 20:
                result["星星"] = min(0.4 + star_points * 0.01, 0.9)
            elif star_points > 5:
                result["星星"] = 0.3 + star_points * 0.01

        # 风景：天空/植被占比
        if stats.get("landscape_candidate"):
            sky_ratio = self._estimate_sky_ratio(img)
            if sky_ratio > 0.25:
                result["风景"] = min(sky_ratio, 0.8)

        # 静物：背景平滑度
        if stats.get("still_life_candidate"):
            edge = cv2.Canny(gray, 50, 150)
            edge_density = float(np.sum(edge > 0) / edge.size)
            if edge_density < 0.08:
                result["静物"] = 0.5

        # 鸟：羽毛纹理（GLCM对比度近似）
        if stats.get("bird_candidate"):
            contrast = self._glcm_contrast(gray)
            if contrast > 50:
                result["鸟"] = min(contrast / 200, 0.5)

        return result

    # ── 层5: 决策融合 ──────────────────────────────────────

    def _layer5_fuse(self, stats: dict, det: dict, clip: dict, spec: dict, exif: dict) -> list[TagCandidate]:
        """多信号加权融合。"""
        candidates: list[TagCandidate] = []

        # 各类别的检测置信度
        det_conf = {tag: 0.0 for tag in AUTO_TAGS}
        for d in det.get("yolo_detections", []):
            cls = d["class"]; conf = d["conf"]
            tag_map = {"person": "人像", "bird": "鸟", "cat": "猫", "dog": "狗"}
            tag = tag_map.get(cls)
            if tag:
                det_conf[tag] = max(det_conf[tag], conf)

        # Haar/HOG 检测补充
        if det.get("person_detected") and det_conf["人像"] == 0:
            det_conf["人像"] = 0.5
        if det.get("cat_detected") and det_conf["猫"] == 0:
            det_conf["猫"] = 0.4

        # 规则置信度
        rule_conf = {tag: 0.0 for tag in AUTO_TAGS}
        if stats.get("portrait_candidate"): rule_conf["人像"] += 0.6
        if stats.get("landscape_candidate"): rule_conf["风景"] += 0.7
        if stats.get("star_candidate"): rule_conf["星星"] += 0.7
        if stats.get("still_life_candidate"): rule_conf["静物"] += 0.6
        if stats.get("bird_candidate"): rule_conf["鸟"] += 0.4

        # 动态权重分配：不可用的层权重重新分配给其他层
        w_det, w_clip, w_rule, w_spec = 0.30, 0.25, 0.20, 0.25
        clip_available = self._clip_model is not None
        det_available = self._yolo is not None or self._face_cascade is not None

        if not clip_available and not det_available:
            # 两者都不可用：规则 0.55 + 专用 0.45
            w_det, w_clip, w_rule, w_spec = 0.0, 0.0, 0.55, 0.45
        elif not clip_available:
            # CLIP 不可用：检测 0.45 + 规则 0.30 + 专用 0.25
            w_det, w_clip, w_rule, w_spec = 0.45, 0.0, 0.30, 0.25
        elif not det_available:
            # 检测不可用：CLIP 0.40 + 规则 0.30 + 专用 0.30
            w_det, w_clip, w_rule, w_spec = 0.0, 0.40, 0.30, 0.30

        # 融合公式 — 按标签动态分配权重（评分为0的层不参与，权重重新归一化）
        for tag in AUTO_TAGS:
            d_val = det_conf[tag]
            c_val = clip.get(tag, 0)
            r_val = rule_conf[tag]
            s_val = spec.get(tag, 0)

            # 收集非零层及其权重（跳过权重为0或分数过低的层）
            layers = []
            if d_val > 0.01 and w_det > 0: layers.append((w_det, d_val))
            if c_val > 0.15 and w_clip > 0: layers.append((w_clip, c_val))  # CLIP < 0.15 视为无意见
            if c_val > 0.01 and w_clip > 0: layers.append((w_clip, c_val))
            if r_val > 0.01 and w_rule > 0: layers.append((w_rule, r_val))
            if s_val > 0.01 and w_spec > 0: layers.append((w_spec, s_val))

            if not layers:
                continue

            # 归一化权重（防除零）
            total_w = sum(w for w, _ in layers)
            if total_w <= 0:
                continue
            final = sum(w / total_w * v for w, v in layers)

            sources = []
            if d_val > 0.01: sources.append("detect")
            if c_val > 0.01: sources.append("clip")
            if r_val > 0.01: sources.append("rule")
            if s_val > 0.01: sources.append("specialized")

            if final > 0.1:
                candidates.append(TagCandidate(
                    label=tag, confidence=final,
                    source="+".join(sources),
                    reasoning=f"det={d_val:.2f} clip={c_val:.2f} rule={r_val:.2f} spec={s_val:.2f} w_sum={total_w:.2f}"
                ))

        return candidates

    # ── 互斥规则 ──────────────────────────────────────────

    def _apply_mutex_rules(self, candidates: list[TagCandidate]) -> list[TagCandidate]:
        """应用互斥规则，降低冲突标签置信度。"""
        by_label = {c.label: c for c in candidates}

        # 人像 vs 风景：人脸>0.7 → 风景=0
        if by_label.get("人像") and by_label["人像"].confidence > 0.7:
            if "风景" in by_label:
                by_label["风景"].confidence = 0.0

        # 人像 vs 静物：检测到人脸 → 静物×0.3
        if by_label.get("人像") and by_label["人像"].confidence > 0.4:
            if "静物" in by_label:
                by_label["静物"].confidence *= 0.3

        # 动物 vs 静物：检测到猫/狗 → 静物×0.2
        if (by_label.get("猫") and by_label["猫"].confidence > 0.4) or \
           (by_label.get("狗") and by_label["狗"].confidence > 0.4):
            if "静物" in by_label:
                by_label["静物"].confidence *= 0.2

        # 星空 vs 风景：夜间+星点 → 风景=0
        if by_label.get("星星") and by_label["星星"].confidence > 0.5:
            if "风景" in by_label:
                by_label["风景"].confidence = 0.0

        # 鸟 vs 风景：检测到鸟 → 风景×0.5
        if by_label.get("鸟") and by_label["鸟"].confidence > 0.4:
            if "风景" in by_label:
                by_label["风景"].confidence *= 0.5

        return [c for c in candidates if c.confidence > 0.05]

    # ── 辅助方法 ──────────────────────────────────────────

    def _detect_stars_cv(self, gray: np.ndarray) -> int:
        """OpenCV 星点检测（SEP 不可用时回退）。"""
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        kernel = np.ones((3, 3), np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        return sum(1 for c in contours if 1 < cv2.contourArea(c) < 200)

    def _estimate_sky_ratio(self, img: np.ndarray) -> float:
        """估算天空占比。"""
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        h, w = img.shape[:2]
        # 天空通常在上半部分，偏蓝/偏白
        upper = hsv[:h // 2, :, :]
        sky_mask = ((upper[:, :, 0] >= 90) & (upper[:, :, 0] <= 135)) | \
                   ((upper[:, :, 1] < 50) & (upper[:, :, 2] > 150))
        return float(np.sum(sky_mask) / (h * w))

    def _glcm_contrast(self, gray: np.ndarray) -> float:
        """简化 GLCM 对比度（用于羽毛纹理检测）。"""
        # 量化到 16 级
        q = (gray // 16).astype(np.uint8)
        # 水平共生矩阵
        glcm = np.zeros((16, 16), dtype=np.float32)
        for i in range(q.shape[0]):
            for j in range(q.shape[1] - 1):
                glcm[q[i, j], q[i, j + 1]] += 1
        glcm /= glcm.sum() + 1e-6
        contrast = 0.0
        for i in range(16):
            for j in range(16):
                contrast += (i - j) ** 2 * glcm[i, j]
        return float(contrast)

    def _read_image(self, path: str) -> np.ndarray | None:
        """读取图片（imdecode 解决非 ASCII 路径）。"""
        try:
            data = np.fromfile(path, dtype=np.uint8)
            return cv2.imdecode(data, cv2.IMREAD_COLOR)
        except Exception:
            return None
