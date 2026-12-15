"""
VISION CLASSIFIER
DINOv2-based few-shot image recognition designed for hydrangea leaf disease recognition.

Dep installation: pip install numpy torch pillow transformers

Dataset:
    images/
        healthy/
        cercospora/
        anthracnose/
        powdery_mildew/
        gray_mold/

Example usage:
    from vc import VC

    vc = VC("images")
    vc.build()

    result = vc.recognize("new_leaf.jpg")
    print(result)
"""

import os
import numpy as np
import torch

from pathlib import Path
from PIL import Image, ImageOps
from transformers import AutoImageProcessor, AutoModel


class VC:

    def __init__(
        self,
        dataset="images",
        model_name="facebook/dinov2-base",
        device=None
    ):

        self.dataset = Path(dataset)
        self.model_name = model_name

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


    def extract(self, image):

        self.load()

        if isinstance(image, (str, Path)):
            image = Image.open(image)

        image = ImageOps.exif_transpose(image)
        image = image.convert("RGB")

        inputs = self.processor(
            images=image,
            return_tensors="pt"
        )

        inputs = {
            key: value.to(self.device)
            for key, value in inputs.items()
        }

        with torch.inference_mode():

            outputs = self.model(**inputs)

            # DINOv2 CLS token
            embedding = outputs.last_hidden_state[:, 0]

            # Normalize embedding
            embedding = torch.nn.functional.normalize(
                embedding,
                p=2,
                dim=1
            )

        return embedding.cpu().numpy()[0]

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

            # Average reference embeddings
            prototype = np.mean(
                embeddings,
                axis=0
            )

            # Normalize prototype
            prototype /= (
                np.linalg.norm(prototype) + 1e-12
            )

            self.prototypes[category.name] = prototype

            self.reference_counts[category.name] = len(
                embeddings
            )

        if len(self.prototypes) < 2:
            raise ValueError(
                "At least two usable disease classes are required."
            )

        print("[VC] Reference database ready!")

        return self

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
            if not Path(image).is_file():
                raise FileNotFoundError(image)

        embedding = self.extract(image)

        scores = {}

        for category, prototype in self.prototypes.items():

            similarity = np.dot(
                embedding,
                prototype
            )

            scores[category] = float(similarity)

        ranked = sorted(
            scores.items(),
            key=lambda x: x[1],
            reverse=True
        )

        ranked = ranked[:max(1, top_k)]

        best_class, best_score = ranked[0]

        # Optional experimental rejection threshold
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