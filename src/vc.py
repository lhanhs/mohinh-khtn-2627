"""
VISION CLASSIFIER
DINOv2-based few-shot image recognition with patch-level & multi-crop
scoring so localized lesions aren't drowned out on full-plant shots.

Dep installation: pip install numpy torch pillow transformers

Dataset:
    images/
        healthy/
        cercospora/
        anthracnose/
        powdery_mildew/
        gray_mold/
"""

import numpy as np
import torch
import torch.nn.functional as F

from pathlib import Path
from PIL import Image, ImageOps
from transformers import AutoImageProcessor, AutoModel


def _make_crops(image: Image.Image) -> list[Image.Image]:
    """Return full image plus overlapping crops for multi-scale coverage."""
    w, h = image.size
    crops = [image]
    if min(w, h) >= 256:
        crops.extend([
            image.crop((0, 0, int(w * 0.65), int(h * 0.65))),
            image.crop((int(w * 0.35), 0, w, int(h * 0.65))),
            image.crop((0, int(h * 0.35), int(w * 0.65), h)),
            image.crop((int(w * 0.35), int(h * 0.35), w, h)),
            image.crop((int(w * 0.175), int(h * 0.175), int(w * 0.825), int(h * 0.825))),
        ])
    return crops


class VC:

    def __init__(
        self,
        dataset="images",
        model_name="facebook/dinov2-base",
        device=None,
        healthy_class="healthy",
        patch_top_k=2,
        use_multicrop=True,
    ):
        self.dataset = Path(dataset)
        self.model_name = model_name
        self.healthy_class = healthy_class
        self.patch_top_k = max(1, int(patch_top_k))
        self.use_multicrop = bool(use_multicrop)

        self.device = device or (
            "cuda" if torch.cuda.is_available() else "cpu"
        )

        self.processor = None
        self.model = None

        self.prototypes = {}
        self.reference_counts = {}

        self.extensions = {
            ".jpg", ".jpeg", ".png",
            ".bmp", ".webp", ".tiff"
        }

        print(f"device: {self.device}")

    def load(self):
        if self.model is not None:
            return

        self.processor = AutoImageProcessor.from_pretrained(
            self.model_name
        )
        self.model = AutoModel.from_pretrained(
            self.model_name
        )
        self.model.to(self.device)
        self.model.eval()

    def _forward_tokens(self, images: list[Image.Image]):
        """Return L2-normalized CLS [B, D] and spatial patch tokens [B, P, D]."""
        self.load()

        inputs = self.processor(
            images=images,
            return_tensors="pt"
        )
        inputs = {
            key: value.to(self.device)
            for key, value in inputs.items()
        }

        with torch.inference_mode():
            outputs = self.model(**inputs)
            hidden = outputs.last_hidden_state

            # Standard DINOv2 has 1 CLS token at index 0 followed by spatial patches.
            # If using a register model with >1 non-patch token, adjust start index accordingly.
            cls_emb = F.normalize(hidden[:, 0], p=2, dim=-1)
            patch_emb = F.normalize(hidden[:, 1:], p=2, dim=-1)

        return cls_emb.cpu().numpy(), patch_emb.cpu().numpy()

    def extract(self, image):
        """Extract single normalized CLS embedding (kept for backwards compatibility)."""
        if isinstance(image, (str, Path)):
            image = Image.open(image)

        image = ImageOps.exif_transpose(image).convert("RGB")
        cls_emb, _ = self._forward_tokens([image])
        return cls_emb[0]

    def build(self):
        if not self.dataset.is_dir():
            raise FileNotFoundError(
                f"Dataset not found: {self.dataset}"
            )

        self.load()

        self.prototypes = {}
        self.reference_counts = {}

        classes = sorted([
            folder for folder in self.dataset.iterdir()
            if folder.is_dir()
        ])

        if len(classes) < 2:
            raise ValueError(
                "At least two class folders are required."
            )

        print("[VC] Building reference database...")

        for category in classes:
            images = [
                file for file in category.rglob("*")
                if file.is_file()
                and file.suffix.lower() in self.extensions
            ]

            if not images:
                print(f"[VC] Skipping empty class: {category.name}")
                continue

            embeddings = []

            print(
                f"[VC] Processing {category.name}: "
                f"{len(images)} images"
            )

            for image_path in images:
                try:
                    embedding = self.extract(image_path)
                    embeddings.append(embedding)
                except Exception as error:
                    print(
                        f"[VC] Skipped {image_path}: {error}"
                    )

            if not embeddings:
                continue

            prototype = np.mean(embeddings, axis=0)
            prototype /= (np.linalg.norm(prototype) + 1e-12)

            self.prototypes[category.name] = prototype
            self.reference_counts[category.name] = len(embeddings)

        if len(self.prototypes) < 2:
            raise ValueError(
                "At least two usable classes are required."
            )

        print("[VC] Reference database ready!")
        return self

    def _score_patches(self, patch_emb: np.ndarray, prototype: np.ndarray, is_healthy: bool) -> float:
        """
        patch_emb: [Crops, Patches, Dim] (L2-normalized)
        prototype: [Dim] (L2-normalized)
        """
        # Cosine similarity per crop and patch -> [Crops, Patches]
        sim = np.einsum("cpd,d->cp", patch_emb, prototype)

        if is_healthy:
            # Healthy requires broad agreement; take mean per crop, then min across crops
            crop_scores = np.mean(sim, axis=1)
            return float(np.min(crop_scores))

        # Disease can be localized; take top-k patch mean per crop, then max across crops
        k = min(self.patch_top_k, sim.shape[1])
        topk_sim = np.partition(sim, -k, axis=1)[:, -k:]
        crop_scores = np.mean(topk_sim, axis=1)
        return float(np.max(crop_scores))

    def recognize(
        self,
        image,
        top_k=4,
        min_similarity=None
    ):
        if not self.prototypes:
            raise RuntimeError(
                "No reference database. Run vc.build() first."
            )

        if isinstance(image, (str, Path)):
            image_path = Path(image)
            if not image_path.is_file():
                raise FileNotFoundError(image)
            pil_image = Image.open(image_path)
        else:
            pil_image = image

        pil_image = ImageOps.exif_transpose(pil_image).convert("RGB")
        crops = _make_crops(pil_image) if self.use_multicrop else [pil_image]

        _, patch_emb = self._forward_tokens(crops)

        scores = {}
        for category, prototype in self.prototypes.items():
            is_healthy = (category == self.healthy_class)
            scores[category] = self._score_patches(
                patch_emb,
                prototype,
                is_healthy=is_healthy
            )

        ranked = sorted(
            scores.items(),
            key=lambda x: x[1],
            reverse=True
        )
        ranked = ranked[:max(1, top_k)]

        best_class, best_score = ranked[0]

        rejected = (
            min_similarity is not None
            and best_score < min_similarity
        )

        return {
            "prediction": (
                "unknown" if rejected else best_class
            ),
            "similarity": round(best_score, 4),
            "rejected": rejected,
            "matches": {
                category: round(score, 4)
                for category, score in ranked
            }
        }

    def refresh(self):
        print("[VC] Refreshing references...")
        return self.build()

    def info(self):
        return {
            "model": self.model_name,
            "device": self.device,
            "healthy_class": self.healthy_class,
            "patch_top_k": self.patch_top_k,
            "use_multicrop": self.use_multicrop,
            "classes": list(self.prototypes.keys()),
            "reference_counts": self.reference_counts,
            "total_references": sum(
                self.reference_counts.values()
            )
        }


# FOR EXTERNAL USE
def recognize(image, dataset="images"):
    vc = VC(dataset)
    vc.build()
    return vc.recognize(image)