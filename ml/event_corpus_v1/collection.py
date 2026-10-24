"""Materialize a read-only collection of disjoint corpus cohorts, without inference."""

import argparse

from ml.news_events_v1.pipeline import read_snapshot

from .corpus import ROOT, STORAGE, Corpus
from .report import open_corpus


def compose(name, members, news, storage=STORAGE):
    if not members or any(c.config.get("members") for c in members):
        raise ValueError("nonempty plain corpus members required")
    model, prompt = members[0].config["model"], members[0].config["prompt_version"]
    if any(
        (c.config["model"], c.config["prompt_version"]) != (model, prompt)
        for c in members
    ):
        raise ValueError("collection requires the same model and prompt")
    if any(sum(c.get(n) is not None for c in members) > 1 for n in news):
        raise ValueError("collection cohorts must not overlap")
    corpus = Corpus(
        name,
        {
            "model": model,
            "prompt_version": prompt,
            "collection_version": "collection/1",
            "generation_settings": "per-record; see member configs",
            "members": [{"name": c.path.name, "config": c.config} for c in members],
        },
        storage,
    )
    return corpus.view(
        news, state="complete" if all(corpus.get(n) for n in news) else "partial"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--members", nargs="+", required=True)
    args = parser.parse_args()
    news, _ = read_snapshot(ROOT / "data/news-snapshot/news.jsonl")
    print(compose(args.name, [open_corpus(n) for n in args.members], news))


if __name__ == "__main__":
    main()
