# BottleOS Evaluation Harness (`eval/`)

用于 Stage 1 Prototype 验收阶段，使用真实勃艮第 / 波尔多 / 香槟酒单（Sample Wine Menus）评测：
1. **Layer 1 识别与官方名对齐准确率**（目标 `> 90%`）
2. **专项防错率**：容量识别（`375ml` / `750ml` / `1500ml`）、波尔多正副牌防混淆、香槟 NV/Vintage/Edition 识别
3. **Gemini vs OpenAI AB 对比**（通过 `X-LLM-Provider` 切换）
4. **9 国查价覆盖率与延迟 SLA**（单酒 `< 5s`）

将测试酒单放入 `eval/datasets/` 后运行：
```bash
services/api/.venv/bin/python eval/run_eval.py --provider gemini
services/api/.venv/bin/python eval/run_eval.py --provider openai
```
