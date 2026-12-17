---
title: Sahi Darwaza
emoji: 🚪
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 7860
pinned: false
license: apache-2.0
short_description: Right door for every complaint, in any Indian language
---

# Sahi Darwaza (सही दरवाज़ा): live demo

Every complaint, in any Indian language, sent to the right door, with what belongs together connected.
Built for the BharatGen Embeddathon 2026 (Techfest, IIT Bombay).

**The only AI model in this product is Param 2 Embedding** (`bharatgenai/Param2-Embedding-1.4B`, Apache-2.0).
In this Space it runs from its open weights on CPU, inside the same container, on `127.0.0.1` only. The
BharatGen event API ended at 6 pm on 17 Dec 2026, so this demo uses the open weights of the same model.
Knowledge-pack vectors are precomputed, so each request makes **one** embedding call for the user's text.
There is no LLM, no translation, no speech recognition and no reranker.

- Source code, README with every model call, and the evaluation: see the project's GitHub repository.
- Synthetic demo data is clearly labelled `synthetic`. Do not enter real personal data.
- Not legal advice. In an emergency call **112**. Cyber fraud: **1930**. Women: **181**. Children: **1098**.
  Mental health: **14416**.

The first request after the Space wakes up can take 1–3 minutes while the model loads on CPU.
