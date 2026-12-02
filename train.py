"""Train and evaluate the StaySathi Hinglish/English intent classifier."""

import json
from pathlib import Path
import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import FeatureUnion, Pipeline

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "data" / "training_data.json"
MODEL_PATH = BASE_DIR / "storage" / "intent_model.joblib"


def load_dataset(path: Path = DATA_PATH):
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    texts, labels = [], []
    for intent, samples in raw["intents"].items():
        for text in samples:
            texts.append(text.strip().lower())
            labels.append(intent)
    return texts, labels


def build_pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
        ]
    )
    return Pipeline(
        [
            ("features", features),
            ("clf", LogisticRegression(C=8.0, max_iter=1000, class_weight="balanced")),
        ]
    )


def train_and_save() -> float:
    texts, labels = load_dataset()
    pipeline = build_pipeline()

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(pipeline, texts, labels, cv=cv, scoring="accuracy")
    mean_acc = float(scores.mean())

    pipeline.fit(texts, labels)
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, MODEL_PATH)

    print(f"Trained intent model on {len(texts)} samples across {len(set(labels))} intents.")
    print(f"5-fold CV accuracy: {mean_acc * 100:.2f}% (scores: {[round(float(s), 3) for s in scores]})")
    print(f"Saved model to: {MODEL_PATH}")
    return mean_acc


if __name__ == "__main__":
    train_and_save()
