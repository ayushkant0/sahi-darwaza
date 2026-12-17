"""Sahi Darwaza evaluation suite.

Entry point: ``python -m evaluation.run --backend local``.
Everything here is plain Python: metrics, BM25/keyword baselines, rule-based
perturbations and report writing. The only model ever used is Param 2
Embedding, reached through ``sahi.embed`` (local open weights by default).
"""
